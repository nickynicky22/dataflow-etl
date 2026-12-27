"""Sécurité : comptes, rôles, authentification HTTP Basic et limitation de débit."""

from __future__ import annotations

from app.security.auth import (
    ROLE_ADMIN,
    ROLE_EXPLOITATION,
    ROLE_LECTURE,
    ROLES,
    AuthError,
    Utilisateur,
    authentifier,
    changer_mot_de_passe,
    creer_utilisateur,
    desactiver_utilisateur,
    exiger_admin,
    exiger_exploitation,
    exiger_lecture,
    lister_utilisateurs,
)
from app.security.passwords import hash_password, verify_password
from app.security.rate_limit import LimiteurDebit

__all__ = [
    "ROLES",
    "ROLE_ADMIN",
    "ROLE_EXPLOITATION",
    "ROLE_LECTURE",
    "AuthError",
    "LimiteurDebit",
    "Utilisateur",
    "authentifier",
    "changer_mot_de_passe",
    "creer_utilisateur",
    "desactiver_utilisateur",
    "exiger_admin",
    "exiger_exploitation",
    "exiger_lecture",
    "hash_password",
    "lister_utilisateurs",
    "verify_password",
]
