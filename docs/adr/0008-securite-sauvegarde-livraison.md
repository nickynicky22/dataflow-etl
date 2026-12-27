# ADR 0008 — Authentification, rôles, en-têtes de sécurité, limitation de débit et livraison

## Statut

Accepté — semaine 6 (dernière semaine du MVP).

## Contexte

Le MVP expose une API et cinq écrans de suivi sans contrôle d'accès. Avant une
démonstration ou une mise en ligne, il faut protéger les routes, limiter les
rafales, publier des preuves de performance, rendre la sauvegarde/restauration
reproductible et livrer un dossier lisible pour un recruteur.

## Décision

1. **Comptes locaux et rôles** (`app/security/auth.py`, table `app_users`,
   migration `0006`) : comptes stockés en base, mot de passe haché avec
   `hashlib.scrypt` (bibliothèque standard, sel aléatoire, comparaison en temps
   constant). Deux rôles : `reader` (écrans `/ui`, API de suivi en lecture,
   exports CSV/HTML, lignée) et `admin` (en plus : reprise de run
   `POST /api/v1/runs/{id}/resume`, liste des comptes
   `GET /api/v1/auth/users`).
2. **Authentification HTTP Basic** : simple, native dans les navigateurs et
   `curl` sur Windows (`curl -u utilisateur:motdepasse`). Aucun service externe,
   aucun fournisseur payant. En production, l'application doit être servie en
   HTTPS (reverse proxy) ; le mot de passe n'est jamais journalisé.
3. **Commandes de gestion** : `dataflow user create <nom> --role reader|admin`,
   `dataflow user list`, `dataflow user disable <nom>`,
   `dataflow user set-password <nom>` (saisie masquée si `--password` est omis).
4. **Routes publiques minimales** : `/`, `/health`, `/api/v1/health`, `/docs` et
   `/openapi.json`. Tout le reste exige un compte actif ; un compte désactivé
   ou un mauvais mot de passe reçoit `401` avec `WWW-Authenticate: Basic`.
5. **En-têtes de sécurité** (middleware) sur toutes les réponses :
   `Content-Security-Policy`, `X-Content-Type-Options: nosniff`,
   `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`,
   `Cross-Origin-Opener-Policy`, et `Strict-Transport-Security` en
   environnement `production`. La page `/docs` reçoit une CSP adaptée pour
   charger Swagger UI depuis le CDN.
6. **Limitation de débit en mémoire** (`app/security/rate_limit.py`) : fenêtre
   glissante par adresse client, configurable
   (`DATAFLOW_RATE_LIMIT_ENABLED`, `DATAFLOW_RATE_LIMIT_REQUESTS` = 120,
   `DATAFLOW_RATE_LIMIT_WINDOW_SECONDS` = 60 par défaut), réponse `429` avec
   `Retry-After` et `X-RateLimit-Limit`. `/health` et `/api/v1/health` ne sont
   pas limités. Limite assumée : le compteur est local au processus (un
   déploiement multi-instances utiliserait Redis, hors MVP).
7. **Sauvegarde et restauration** (`app/sauvegarde.py`,
   `scripts/backup_db.py`, `scripts/restore_db.py`) : `pg_dump` format
   personnalisé vérifié par SHA-256, `pg_restore` contrôlé, test automatique
   réel sur un schéma temporaire (`tests/test_backup_restore_db.py`). Procédure
   et objectifs RPO 24 h / RTO 2 h dans `docs/backup_restore.md`.
8. **Durcissement révélé par le benchmark** : la transformation découpe la
   requête des identifiants bruts par lots de 5 000 pour rester sous la limite
   PostgreSQL de 65 535 paramètres (100 000 lignes testées).
9. **Livraison** : README orienté recruteur avec captures des 5 écrans
   (`docs/screenshots/`), benchmark 100 000 lignes (`docs/performance.md`),
   script de démo minuté (`docs/demo_script.md`), tag `v1.0`.

## Conséquences

- Le MVP est protégé par défaut, sans dépendance payante ni service externe.
- Un recruteur peut lire le README, regarder les captures, lancer le projet en
  quelques commandes et vérifier chaque chiffre par les tests et le benchmark.
- La sauvegarde est testée à chaque CI dès que les outils PostgreSQL sont
  présents ; la restauration complète d'une base dédiée reste documentée.
