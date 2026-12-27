"""Thème visuel partagé : CSS sobre, échappement HTML et petits formateurs."""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any

CSS_BASE = """
:root {
  --fond: #f4f6f9;
  --surface: #ffffff;
  --bord: #dde3ea;
  --texte: #1c2733;
  --texte-doux: #5b6b7b;
  --accent: #1f5f8b;
  --accent-fonce: #164868;
  --ok: #1b7f4c;
  --ok-fond: #e3f4ea;
  --erreur: #a42b2b;
  --erreur-fond: #fbe7e7;
  --avert: #8a5a00;
  --avert-fond: #fdf3dc;
  --neutre: #52606d;
  --neutre-fond: #e9eef3;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: "Segoe UI", system-ui, -apple-system, Arial, sans-serif;
  color: var(--texte);
  background: var(--fond);
  line-height: 1.5;
  font-size: 15px;
}
header.barre {
  background: #14273a;
  color: #fff;
  padding: 0.75rem 1rem;
}
header.barre .contenu {
  max-width: 1100px;
  margin: 0 auto;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem 1.25rem;
}
header.barre .marque { font-weight: 600; letter-spacing: 0.02em; }
header.barre .marque small { color: #b9c9d9; font-weight: 400; margin-left: 0.4rem; }
nav.principale { display: flex; flex-wrap: wrap; gap: 0.35rem; }
nav.principale a {
  color: #dbe7f2;
  text-decoration: none;
  padding: 0.35rem 0.65rem;
  border-radius: 6px;
  font-size: 0.92rem;
}
nav.principale a:hover { background: #22405c; color: #fff; }
nav.principale a.actif { background: #2f5f88; color: #fff; }
main {
  max-width: 1100px;
  margin: 0 auto;
  padding: 1.25rem 1rem 3rem;
}
h1 { font-size: 1.45rem; margin: 0 0 0.25rem; }
h2 { font-size: 1.1rem; margin: 1.5rem 0 0.6rem; }
p.sous-titre { color: var(--texte-doux); margin: 0 0 1.25rem; }
.cartes {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 0.75rem;
}
.carte {
  background: var(--surface);
  border: 1px solid var(--bord);
  border-radius: 10px;
  padding: 0.9rem 1rem;
}
.carte .valeur { font-size: 1.6rem; font-weight: 600; line-height: 1.2; }
.carte .libelle { color: var(--texte-doux); font-size: 0.85rem; }
.panneau {
  background: var(--surface);
  border: 1px solid var(--bord);
  border-radius: 10px;
  padding: 1rem;
  margin-bottom: 1rem;
  overflow-x: auto;
}
table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
th, td { text-align: left; padding: 0.5rem 0.6rem; border-bottom: 1px solid var(--bord); vertical-align: top; }
th { color: var(--texte-doux); font-weight: 600; font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.03em; }
tr:last-child td { border-bottom: none; }
td.nombre, th.nombre { text-align: right; font-variant-numeric: tabular-nums; }
.badge {
  display: inline-block;
  padding: 0.12rem 0.5rem;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 600;
  background: var(--neutre-fond);
  color: var(--neutre);
}
.badge.success { background: var(--ok-fond); color: var(--ok); }
.badge.failed { background: var(--erreur-fond); color: var(--erreur); }
.badge.partial, .badge.running, .badge.pending { background: var(--avert-fond); color: var(--avert); }
code, .mono { font-family: Consolas, "SFMono-Regular", Menlo, monospace; font-size: 0.85em; word-break: break-word; }
a { color: var(--accent); }
a:hover { color: var(--accent-fonce); }
.boutons { display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 0.75rem 0; }
.bouton {
  display: inline-block;
  padding: 0.45rem 0.8rem;
  border-radius: 7px;
  background: var(--accent);
  color: #fff;
  text-decoration: none;
  font-size: 0.88rem;
}
.bouton:hover { background: var(--accent-fonce); color: #fff; }
.bouton.secondaire { background: #e6edf4; color: var(--accent-fonce); }
.bouton.secondaire:hover { background: #d6e2ee; }
.filtres { display: flex; flex-wrap: wrap; gap: 0.4rem; margin-bottom: 0.9rem; }
.filtres a {
  padding: 0.25rem 0.65rem;
  border: 1px solid var(--bord);
  border-radius: 999px;
  text-decoration: none;
  font-size: 0.82rem;
  background: var(--surface);
}
.filtres a.actif { background: var(--accent); color: #fff; border-color: var(--accent); }
.etapes { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 0.75rem; }
.etape { background: var(--surface); border: 1px solid var(--bord); border-left: 4px solid var(--accent); border-radius: 8px; padding: 0.75rem 0.9rem; }
.etape strong { display: block; margin-bottom: 0.2rem; }
.etape span { color: var(--texte-doux); font-size: 0.85rem; }
.logs { list-style: none; margin: 0; padding: 0; }
.logs li { border-bottom: 1px solid var(--bord); padding: 0.45rem 0; font-size: 0.86rem; }
.logs li:last-child { border-bottom: none; }
.logs .meta { color: var(--texte-doux); font-size: 0.78rem; }
.vide { color: var(--texte-doux); font-style: italic; }
.liste-liens { margin: 0; padding-left: 1.1rem; }
.liste-liens li { margin: 0.15rem 0; }
.petit-texte { color: var(--texte-doux); font-size: 0.82rem; margin: 0.35rem 0 0; }
.parcours { display: flex; flex-direction: column; gap: 0; max-width: 780px; }
.parcours-etape { display: flex; gap: 0.8rem; align-items: flex-start; }
.parcours-puce {
  flex: 0 0 2rem;
  height: 2rem;
  border-radius: 999px;
  background: var(--accent);
  color: #fff;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-top: 0.9rem;
}
.parcours-carte {
  flex: 1;
  background: var(--surface);
  border: 1px solid var(--bord);
  border-left: 4px solid var(--accent);
  border-radius: 10px;
  padding: 0.8rem 1rem;
}
.parcours-titre { display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center; margin-bottom: 0.35rem; }
.parcours-details { margin: 0; display: grid; grid-template-columns: minmax(120px, 180px) 1fr; gap: 0.2rem 0.8rem; font-size: 0.88rem; }
.parcours-details dt { color: var(--texte-doux); font-weight: 600; }
.parcours-details dd { margin: 0; word-break: break-word; }
.parcours-fleche { display: flex; align-items: center; gap: 0.4rem; color: var(--texte-doux); padding: 0.25rem 0 0.25rem 0.55rem; font-size: 0.8rem; }
.parcours-fleche span { color: var(--accent); font-size: 1.2rem; line-height: 0.8; }
@media (max-width: 640px) {
  .parcours-details { grid-template-columns: 1fr; }
  .parcours-details dt { margin-top: 0.3rem; }
  .parcours-puce { flex-basis: 1.6rem; height: 1.6rem; font-size: 0.85rem; }
}
footer.pied { max-width: 1100px; margin: 0 auto; padding: 0 1rem 2rem; color: var(--texte-doux); font-size: 0.8rem; }
@media (max-width: 640px) {
  body { font-size: 14px; }
  main { padding: 0.9rem 0.65rem 2rem; }
  .panneau { padding: 0.65rem; border-radius: 8px; }
  th, td { padding: 0.45rem 0.4rem; }
  .carte .valeur { font-size: 1.3rem; }
}
@media print {
  header.barre, footer.pied, .boutons, .filtres { display: none; }
  body { background: #fff; }
  .panneau, .carte { border-color: #ccc; }
}
"""


def echapper(valeur: Any) -> str:
    """Échappe une valeur pour insertion dans du HTML."""
    if valeur is None:
        return ""
    return escape(str(valeur), quote=True)


def format_datetime(valeur: datetime | None) -> str:
    """Formate un horodatage en date lisible UTC."""
    if valeur is None:
        return "—"
    return valeur.strftime("%Y-%m-%d %H:%M:%S UTC")


def format_taux(valeur: float) -> str:
    """Formate un taux (0..1) en pourcentage lisible."""
    return f"{valeur * 100:.1f} %"


def badge_statut(statut: str) -> str:
    """Retourne un badge HTML pour un statut de run."""
    return f'<span class="badge {echapper(statut)}">{echapper(statut)}</span>'
