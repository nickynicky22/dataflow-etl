"""Limitation de débit en mémoire (fenêtre glissante par clé, sans dépendance).

Le limiteur protège l'API et l'interface contre les rafales et les tentatives
d'authentification répétées. Il vit dans le processus : un déploiement multi-
instances devrait le remplacer par un stockage partagé (Redis), hors périmètre
du MVP.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque


class LimiteurDebit:
    """Fenêtre glissante : au plus ``max_requetes`` par ``fenetre_secondes``."""

    def __init__(self, max_requetes: int, fenetre_secondes: int) -> None:
        if max_requetes <= 0:
            raise ValueError("max_requetes doit être strictement positif")
        if fenetre_secondes <= 0:
            raise ValueError("fenetre_secondes doit être strictement positif")
        self.max_requetes = max_requetes
        self.fenetre_secondes = fenetre_secondes
        self._evenements: dict[str, deque[float]] = {}
        self._verrou = threading.Lock()

    def autoriser(self, cle: str, maintenant: float | None = None) -> tuple[bool, int]:
        """Renvoie (autorisé, secondes avant nouvel essai)."""
        instant = time.monotonic() if maintenant is None else maintenant
        limite = instant - self.fenetre_secondes
        with self._verrou:
            file = self._evenements.get(cle)
            if file is None:
                file = deque()
                self._evenements[cle] = file
            while file and file[0] <= limite:
                file.popleft()
            if len(file) >= self.max_requetes:
                reste = math.ceil(file[0] + self.fenetre_secondes - instant)
                return False, max(reste, 1)
            file.append(instant)
            if len(self._evenements) > 10_000:
                self._purger(limite)
            return True, 0

    def _purger(self, limite: float) -> None:
        """Retire les clés dont tous les événements sont hors fenêtre."""
        for cle in [
            nom for nom, file in self._evenements.items() if not file or file[-1] <= limite
        ]:
            del self._evenements[cle]

    def reinitialiser(self) -> None:
        """Vide tous les compteurs (utile pour les tests)."""
        with self._verrou:
            self._evenements.clear()
