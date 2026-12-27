"""Authentification HTTP Basic et contrôle des rôles.

Trois rôles : ``reader`` (lecture des écrans et de l'API de suivi),
``operator`` (en plus : lancer un run et reprendre un lot) et ``admin`` (tout,
plus la gestion des comptes). Les comptes sont stockés dans la table
``app_users`` ; le mot de passe est vérifié à chaque requête à partir de
l'en-tête ``Authorization: Basic``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.auth import AppUser
from app.security.passwords import (
    MotDePasseInvalide,
    hash_password,
    verify_password,
)

ROLE_LECTURE = "reader"
ROLE_EXPLOITATION = "operator"
ROLE_ADMIN = "admin"
ROLES: tuple[str, ...] = (ROLE_LECTURE, ROLE_EXPLOITATION, ROLE_ADMIN)
REALM = "DataFlow ETL"

security = HTTPBasic(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


class AuthError(ValueError):
    """Erreur de gestion des comptes (utilisateur inconnu, rôle invalide...)."""


@dataclass(frozen=True)
class Utilisateur:
    """Identité authentifiée exposée aux routes."""

    id: int
    username: str
    role: str

    @property
    def est_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    @property
    def est_exploitant(self) -> bool:
        return self.role in (ROLE_EXPLOITATION, ROLE_ADMIN)


def _verifier_username(username: str) -> str:
    propre = username.strip()
    if not propre:
        raise AuthError("Le nom d'utilisateur ne peut pas être vide")
    if len(propre) > 100:
        raise AuthError("Le nom d'utilisateur dépasse 100 caractères")
    return propre


def _verifier_role(role: str) -> str:
    if role not in ROLES:
        raise AuthError(f"Rôle inconnu : {role!r} (attendu : {', '.join(ROLES)})")
    return role


def creer_utilisateur(
    session: Session,
    username: str,
    mot_de_passe: str,
    *,
    role: str = ROLE_LECTURE,
) -> AppUser:
    """Crée un compte local avec mot de passe haché et rôle validé."""
    nom = _verifier_username(username)
    role_valide = _verifier_role(role)
    existant = session.scalar(select(AppUser).where(AppUser.username == nom))
    if existant is not None:
        raise AuthError(f"Utilisateur déjà existant : {nom}")
    try:
        empreinte = hash_password(mot_de_passe)
    except MotDePasseInvalide as exc:
        raise AuthError(str(exc)) from exc
    utilisateur = AppUser(
        username=nom,
        password_hash=empreinte,
        role=role_valide,
        is_active=True,
    )
    session.add(utilisateur)
    session.commit()
    session.refresh(utilisateur)
    return utilisateur


def lister_utilisateurs(session: Session) -> list[AppUser]:
    """Liste les comptes par nom d'utilisateur."""
    return list(session.scalars(select(AppUser).order_by(AppUser.username)).all())


def desactiver_utilisateur(session: Session, username: str) -> AppUser:
    """Désactive un compte (connexion refusée dès la requête suivante)."""
    utilisateur = session.scalar(select(AppUser).where(AppUser.username == username.strip()))
    if utilisateur is None:
        raise AuthError(f"Utilisateur introuvable : {username}")
    utilisateur.is_active = False
    session.commit()
    return utilisateur


def changer_mot_de_passe(session: Session, username: str, mot_de_passe: str) -> AppUser:
    """Remplace l'empreinte du mot de passe d'un compte."""
    utilisateur = session.scalar(select(AppUser).where(AppUser.username == username.strip()))
    if utilisateur is None:
        raise AuthError(f"Utilisateur introuvable : {username}")
    try:
        utilisateur.password_hash = hash_password(mot_de_passe)
    except MotDePasseInvalide as exc:
        raise AuthError(str(exc)) from exc
    session.commit()
    return utilisateur


def authentifier(session: Session, username: str, mot_de_passe: str) -> AppUser | None:
    """Vérifie identifiant, mot de passe et compte actif ; renvoie le compte ou None."""
    utilisateur = session.scalar(select(AppUser).where(AppUser.username == username.strip()))
    if utilisateur is None or not utilisateur.is_active:
        return None
    if not verify_password(mot_de_passe, utilisateur.password_hash):
        return None
    return utilisateur


def _refuser_401(detail: str = "Authentification requise") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": f'Basic realm="{REALM}", charset="UTF-8"'},
    )


def utilisateur_courant(
    request: Request,
    db: DbSession,
    credentials: Annotated[HTTPBasicCredentials | None, Depends(security)],
) -> Utilisateur:
    """Valide l'en-tête HTTP Basic et renvoie l'utilisateur authentifié."""
    if credentials is None:
        raise _refuser_401()
    compte = authentifier(db, credentials.username, credentials.password)
    if compte is None:
        raise _refuser_401("Identifiants invalides ou compte désactivé")
    return Utilisateur(id=compte.id, username=compte.username, role=compte.role)


def exiger_lecture(
    utilisateur: Annotated[Utilisateur, Depends(utilisateur_courant)],
) -> Utilisateur:
    """Autorise tout compte actif (rôle ``reader`` ou ``admin``)."""
    return utilisateur


def exiger_exploitation(
    utilisateur: Annotated[Utilisateur, Depends(utilisateur_courant)],
) -> Utilisateur:
    """Exige le rôle ``operator`` ou ``admin`` ; renvoie 403 sinon."""
    if not utilisateur.est_exploitant:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Droits insuffisants : rôle exploitation ou administration requis",
        )
    return utilisateur


def exiger_admin(
    utilisateur: Annotated[Utilisateur, Depends(utilisateur_courant)],
) -> Utilisateur:
    """Exige le rôle ``admin`` ; renvoie 403 sinon."""
    if not utilisateur.est_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Droits insuffisants : rôle administration requis",
        )
    return utilisateur
