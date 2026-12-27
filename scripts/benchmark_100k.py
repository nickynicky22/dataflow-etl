"""Benchmark du pipeline complet sur 100 000 lignes de ventes.

Le jeu de départ est ``data/demo/sales_dirty.csv`` (1 000 lignes, défauts
réalistes) répété jusqu'à 100 000 lignes, avec un ``transaction_id`` unique par
ligne pour éviter les rejets massifs Q1. Le script mesure :

- le temps et le débit de chaque étape (import, transformation, chargement) ;
- la mémoire Python (pic ``tracemalloc``) et le pic du processus ;
- les volumes lus, valides, rejetés et chargés.

Par défaut, toutes les données créées pour le benchmark sont supprimées à la
fin (option ``--garder`` pour les conserver).

Usage :
    python scripts/benchmark_100k.py
    python scripts/benchmark_100k.py --lignes 100000 --batch-size 5000
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import ctypes
import json
import os
import platform
import sys
import tempfile
import time
import tracemalloc
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.db.session import build_engine
from app.extractors import import_file
from app.loaders import charger_run
from app.models import (
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    RawRecord,
    RejectedRecord,
    Sale,
    StagedRecord,
)
from app.transform.pipeline import transformer_run
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

RACINE = Path(__file__).resolve().parents[1]


def _memoire_totale_octets() -> int | None:
    if sys.platform == "win32":

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        statut = MEMORYSTATUSEX()
        statut.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(statut)):
            return int(statut.ullTotalPhys)
    return None


def _memoire_processus_octets() -> int | None:
    """Pic de mémoire résidente du processus (working set Windows ou max RSS)."""
    if sys.platform == "win32":

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        compteurs = PROCESS_MEMORY_COUNTERS()
        compteurs.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        kernel32 = ctypes.WinDLL("kernel32")
        psapi = ctypes.WinDLL("psapi")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            ctypes.c_ulong,
        ]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        handle = kernel32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(compteurs), compteurs.cb):
            return int(compteurs.PeakWorkingSetSize)
        return None
    try:
        import resource

        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024
    except ImportError:  # pragma: no cover
        return None


def infos_machine() -> dict[str, Any]:
    memoire = _memoire_totale_octets()
    return {
        "systeme": platform.system(),
        "version": platform.release(),
        "machine": platform.machine(),
        "processeur": platform.processor() or "inconnu",
        "coeurs_logiques": os.cpu_count(),
        "memoire_ram_go": round(memoire / (1024**3), 1) if memoire else None,
        "python": platform.python_version(),
    }


def generer_csv(nombre_lignes: int, destination: Path, marque_numerique: str) -> Path:
    """Répète sales_dirty.csv jusqu'à N lignes avec transaction_id uniques."""
    source = RACINE / "data" / "demo" / "sales_dirty.csv"
    with source.open("r", encoding="utf-8", newline="") as fichier:
        lecteur = csv.DictReader(fichier)
        colonnes = list(lecteur.fieldnames or [])
        lignes = list(lecteur)
    if not colonnes or not lignes:
        raise RuntimeError("Jeu de démonstration vide ou illisible")
    if nombre_lignes > 999_999:
        raise ValueError("Le benchmark accepte au plus 999 999 lignes")
    with destination.open("w", encoding="utf-8", newline="") as fichier:
        ecrivain = csv.DictWriter(fichier, fieldnames=colonnes, lineterminator="\n")
        ecrivain.writeheader()
        for index in range(nombre_lignes):
            ligne = dict(lignes[index % len(lignes)])
            ligne["transaction_id"] = f"TXN-{marque_numerique}-{index + 1:06d}"
            ecrivain.writerow(ligne)
    return destination


@dataclass
class MesureEtape:
    nom: str
    duree_secondes: float
    lignes_traitees: int
    debit_lignes_par_seconde: float
    pic_memoire_python_mo: float
    detail: dict[str, Any]


def _executer_etape(nom: str, fonction: Any, lignes: int) -> tuple[Any, MesureEtape]:
    tracemalloc.reset_peak()
    debut = time.perf_counter()
    resultat = fonction()
    duree = time.perf_counter() - debut
    courant, pic = tracemalloc.get_traced_memory()
    mesure = MesureEtape(
        nom=nom,
        duree_secondes=duree,
        lignes_traitees=lignes,
        debit_lignes_par_seconde=(lignes / duree) if duree > 0 else 0.0,
        pic_memoire_python_mo=round(pic / (1024 * 1024), 2),
        detail={"pic_courant_mo": round(courant / (1024 * 1024), 2)},
    )
    return resultat, mesure


def nettoyer(
    session: Session, marque_numerique: str, source_id: int, pipeline_id: int, run_id: int
) -> None:
    """Supprime les données créées par le benchmark."""
    prefixe = f"%:TXN-{marque_numerique}-%"
    session.rollback()
    session.execute(delete(Sale).where(Sale.business_key.like(prefixe)))
    session.execute(delete(ImportFile).where(ImportFile.run_id == run_id))
    session.execute(delete(PipelineRun).where(PipelineRun.id == run_id))
    session.execute(delete(Pipeline).where(Pipeline.id == pipeline_id))
    session.execute(delete(DataSource).where(DataSource.id == source_id))
    session.commit()


def main() -> int:
    parseur = argparse.ArgumentParser(description="Benchmark 100 000 lignes DataFlow ETL.")
    parseur.add_argument("--lignes", type=int, default=100_000)
    parseur.add_argument("--batch-size", type=int, default=5000)
    parseur.add_argument(
        "--garder",
        action="store_true",
        help="Conserver les données du benchmark en base.",
    )
    args = parseur.parse_args()
    if args.lignes <= 0:
        print("Erreur : --lignes doit être positif", file=sys.stderr)
        return 1

    marque = uuid.uuid4().hex[:8]
    marque_numerique = str(int(marque, 16) % 9000 + 1000)
    dossier_temp = Path(tempfile.mkdtemp(prefix="dataflow_bench_"))
    fichier_csv = dossier_temp / f"benchmark_{args.lignes}.csv"
    debut_generation = time.perf_counter()
    generer_csv(args.lignes, fichier_csv, marque_numerique)
    duree_generation = time.perf_counter() - debut_generation
    taille_fichier = fichier_csv.stat().st_size

    moteur = build_engine()
    session = Session(moteur, expire_on_commit=False)
    source_id: int | None = None
    pipeline_id: int | None = None
    run_id: int | None = None
    rapport: dict[str, Any] = {}
    try:
        source = DataSource(
            name=f"benchmark-source-{marque}",
            source_type="file",
            description="Source temporaire du benchmark 100k",
        )
        session.add(source)
        session.flush()
        source_id = source.id
        pipeline = Pipeline(
            name=f"benchmark-{marque}",
            data_source_id=source.id,
            description="Pipeline temporaire du benchmark 100k",
        )
        session.add(pipeline)
        session.flush()
        pipeline_id = pipeline.id
        run = PipelineRun(
            pipeline_id=pipeline.id,
            status="pending",
            correlation_id=f"benchmark-{marque}",
        )
        session.add(run)
        session.commit()
        run_id = run.id

        tracemalloc.start()
        memoire_avant = _memoire_processus_octets()

        etapes: list[MesureEtape] = []
        debut_total = time.perf_counter()

        rapport_import, mesure_import = _executer_etape(
            "import",
            lambda: import_file(fichier_csv, session, run_id=run_id),
            args.lignes,
        )
        etapes.append(mesure_import)

        rapport_transform, mesure_transform = _executer_etape(
            "transform",
            lambda: transformer_run(session, run_id=run_id),
            args.lignes,
        )
        etapes.append(mesure_transform)

        lignes_valides = int(rapport_transform.rows_valid)
        rapport_charge, mesure_charge = _executer_etape(
            "load",
            lambda: charger_run(session, run_id=run_id, batch_size=args.batch_size),
            lignes_valides,
        )
        etapes.append(mesure_charge)

        duree_totale = time.perf_counter() - debut_total
        _courant, pic_python = tracemalloc.get_traced_memory()
        pic_python = max(
            pic_python, int(max(etape.pic_memoire_python_mo for etape in etapes) * 1024 * 1024)
        )
        tracemalloc.stop()
        memoire_processus = _memoire_processus_octets()
        session.expire_all()
        compteurs = {
            "raw_records": int(
                session.scalar(
                    select(func.count(RawRecord.id))
                    .join(ImportFile)
                    .where(ImportFile.run_id == run_id)
                )
                or 0
            ),
            "staged_records": int(
                session.scalar(
                    select(func.count(StagedRecord.id)).where(StagedRecord.run_id == run_id)
                )
                or 0
            ),
            "rejected_records": int(
                session.scalar(
                    select(func.count(RejectedRecord.id)).where(RejectedRecord.run_id == run_id)
                )
                or 0
            ),
            "sales": int(
                session.scalar(select(func.count(Sale.id)).where(Sale.run_id == run_id)) or 0
            ),
        }
        rapport = {
            "date_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "machine": infos_machine(),
            "parametres": {
                "lignes_generees": args.lignes,
                "batch_size": args.batch_size,
                "fichier_octets": taille_fichier,
                "duree_generation_secondes": round(duree_generation, 3),
            },
            "import": {
                **rapport_import.to_dict(),
                "duree_secondes": round(mesure_import.duree_secondes, 3),
                "debit_lignes_par_seconde": round(mesure_import.debit_lignes_par_seconde, 1),
                "pic_memoire_python_mo": mesure_import.pic_memoire_python_mo,
            },
            "transform": {
                "rows_read": rapport_transform.rows_read,
                "rows_valid": rapport_transform.rows_valid,
                "rows_rejected": rapport_transform.rows_rejected,
                "rows_skipped": rapport_transform.rows_skipped,
                "warnings_count": rapport_transform.indicators.warnings_count
                if rapport_transform.indicators
                else 0,
                "duree_secondes": round(mesure_transform.duree_secondes, 3),
                "debit_lignes_par_seconde": round(mesure_transform.debit_lignes_par_seconde, 1),
                "pic_memoire_python_mo": mesure_transform.pic_memoire_python_mo,
            },
            "load": {
                "rows_loaded": rapport_charge.rows_loaded,
                "rows_inserted": rapport_charge.rows_inserted,
                "rows_updated": rapport_charge.rows_updated,
                "rows_unchanged": rapport_charge.rows_unchanged,
                "batches_processed": rapport_charge.batches_processed,
                "scd2_versions_created": rapport_charge.scd2_versions_created,
                "failed_batches": len(rapport_charge.failed_batches),
                "duree_secondes": round(mesure_charge.duree_secondes, 3),
                "debit_lignes_par_seconde": round(mesure_charge.debit_lignes_par_seconde, 1),
                "pic_memoire_python_mo": mesure_charge.pic_memoire_python_mo,
            },
            "total": {
                "duree_secondes": round(duree_totale, 3),
                "debit_lignes_par_seconde": round(args.lignes / duree_totale, 1)
                if duree_totale > 0
                else 0.0,
                "pic_memoire_python_mo": round(pic_python / (1024 * 1024), 2),
                "pic_memoire_processus_mo": round(memoire_processus / (1024 * 1024), 1)
                if memoire_processus
                else None,
                "memoire_processus_avant_mo": round(memoire_avant / (1024 * 1024), 1)
                if memoire_avant
                else None,
            },
            "compteurs_base": compteurs,
            "statut_charge": "succes" if not rapport_charge.failed_batches else "echec",
        }
        print(json.dumps(rapport, ensure_ascii=False, indent=2))
        return 0 if not rapport_charge.failed_batches else 1
    except Exception as exc:  # pragma: no cover - diagnostic de benchmark
        print(f"Erreur pendant le benchmark : {exc}", file=sys.stderr)
        return 1
    finally:
        if (
            not args.garder
            and run_id is not None
            and source_id is not None
            and pipeline_id is not None
        ):
            try:
                nettoyer(session, marque_numerique, source_id, pipeline_id, run_id)
            except Exception as exc:  # pragma: no cover
                print(f"Avertissement nettoyage : {exc}", file=sys.stderr)
        session.close()
        moteur.dispose()
        fichier_csv.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            dossier_temp.rmdir()


if __name__ == "__main__":
    raise SystemExit(main())
