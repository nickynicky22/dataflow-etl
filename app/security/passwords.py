"""Hachage et vérification des mots de passe (scrypt de la bibliothèque standard).

Aucune dépendance externe : ``hashlib.scrypt`` est fourni par Python. Le format
stocké est ``scrypt$n$r$p$sel_hex$empreinte_hex``.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
TAILLE_SEL = 16
TAILLE_CLE = 32
LONGUEUR_MOT_DE_PASSE_MIN = 8


class MotDePasseInvalide(ValueError):
    """Mot de passe refusé par la politique minimale."""


def hash_password(mot_de_passe: str) -> str:
    """Calcule une empreinte scrypt salée pour un mot de passe."""
    if len(mot_de_passe) < LONGUEUR_MOT_DE_PASSE_MIN:
        raise MotDePasseInvalide(
            f"Le mot de passe doit contenir au moins {LONGUEUR_MOT_DE_PASSE_MIN} caractères"
        )
    sel = secrets.token_bytes(TAILLE_SEL)
    empreinte = hashlib.scrypt(
        mot_de_passe.encode("utf-8"),
        salt=sel,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=TAILLE_CLE,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${sel.hex()}${empreinte.hex()}"


def verify_password(mot_de_passe: str, empreinte_stockee: str) -> bool:
    """Vérifie un mot de passe contre une empreinte stockée (comparaison constante)."""
    parties = empreinte_stockee.split("$")
    if len(parties) != 6 or parties[0] != "scrypt":
        return False
    try:
        n = int(parties[1])
        r = int(parties[2])
        p = int(parties[3])
        sel = bytes.fromhex(parties[4])
        attendue = bytes.fromhex(parties[5])
    except ValueError:
        return False
    try:
        calculee = hashlib.scrypt(
            mot_de_passe.encode("utf-8"),
            salt=sel,
            n=n,
            r=r,
            p=p,
            dklen=len(attendue),
        )
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(calculee, attendue)
