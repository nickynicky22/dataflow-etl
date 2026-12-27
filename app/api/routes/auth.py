"""Endpoints d'identité : utilisateur courant et liste des comptes (admin)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models.auth import AppUser
from app.security.auth import Utilisateur, exiger_admin, exiger_lecture, lister_utilisateurs

router = APIRouter(tags=["authentification"])

DbSession = Annotated[Session, Depends(get_db)]
UtilisateurLecture = Annotated[Utilisateur, Depends(exiger_lecture)]
UtilisateurAdmin = Annotated[Utilisateur, Depends(exiger_admin)]


class MoiResponse(BaseModel):
    """Identité et rôle de la requête authentifiée."""

    username: str
    role: str


class UtilisateurResponse(BaseModel):
    """Compte local exposé à l'administration (jamais l'empreinte du mot de passe)."""

    id: int
    username: str
    role: str
    is_active: bool
    created_at: datetime | None = None


def _vers_reponse(compte: AppUser) -> UtilisateurResponse:
    return UtilisateurResponse(
        id=compte.id,
        username=compte.username,
        role=compte.role,
        is_active=compte.is_active,
        created_at=compte.created_at,
    )


@router.get("/auth/me", response_model=MoiResponse, summary="Utilisateur courant")
def moi(utilisateur: UtilisateurLecture) -> MoiResponse:
    """Renvoie le nom et le rôle du compte authentifié."""
    return MoiResponse(username=utilisateur.username, role=utilisateur.role)


@router.get(
    "/auth/users",
    response_model=list[UtilisateurResponse],
    summary="Lister les comptes (administration)",
)
def utilisateurs(db: DbSession, _admin: UtilisateurAdmin) -> list[UtilisateurResponse]:
    """Liste des comptes locaux : réservé au rôle administration."""
    return [_vers_reponse(compte) for compte in lister_utilisateurs(db)]
