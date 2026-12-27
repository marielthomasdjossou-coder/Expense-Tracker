"""
tools/neon_provision.py — Provisionnement de la base PostgreSQL sur Neon.

Utilisation (nécessite la variable d'environnement NEON_API_KEY) :

    python tools/neon_provision.py

Le script est idempotent : il réutilise le projet « expense-tracker » s'il
existe déjà. Il crée au besoin :

- le projet Neon « expense-tracker » (région Europe, AWS eu-west-1) ;
- la branche par défaut « main » ;
- la base de données « expense_tracker » ;
- puis enregistre la chaîne de connexion « pooled » dans
  ``deploy/.env.local`` (fichier ignoré par Git, jamais commité).

Aucune clé n'est affichée en clair : les mots de passe sont masqués.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

API = "https://console.neon.tech/api/v2"
PROJECT_NAME = "expense-tracker"
DB_NAME = "expense_tracker"
REGION = "aws-eu-west-1"  # Irlande — la plus proche de l'Afrique de l'Ouest
PG_VERSION = 17

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / "deploy" / ".env.local"


def _key() -> str:
    key = os.environ.get("NEON_API_KEY", "")
    if not key:
        sys.exit("ERREUR : la variable d'environnement NEON_API_KEY est vide.")
    return key


def req(method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {_key()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(r, timeout=60) as resp:
        return json.loads(resp.read().decode())


def mask(uri: str | None) -> str | None:
    """Masque le mot de passe d'une URI postgresql://user:pass@host/db."""
    if not uri:
        return None
    return re.sub(r"(://[^:/]+:)[^@]+(@)", r"\1********\2", uri)


def main() -> None:
    # 1. Lister les régions (sanity check de la clé API).
    regions = req("GET", "/regions")["regions"]
    print("Regions disponibles :", ", ".join(r["id"] for r in regions))
    if REGION not in {r["id"] for r in regions}:
        REGION = regions[0]["id"]
        print(f"Region {REGION!r} indisponible, repli sur {REGION}")

    # 2. Projet (idempotent).
    projects = req("GET", "/projects")["projects"]
    project = next((p for p in projects if p["name"] == PROJECT_NAME), None)
    if project is None:
        project = req(
            "POST",
            "/projects",
            {"project": {"name": PROJECT_NAME, "region_id": REGION, "pg_version": PG_VERSION}},
        )["project"]
        print(f"Projet cree : {project['id']} ({project['name']}, {project['region_id']})")
    else:
        print(f"Projet existant reutilise : {project['id']}")
    pid = project["id"]

    # 3. Branche par défaut.
    branches = req("GET", f"/projects/{pid}/branches")["branches"]
    branch = next(b for b in branches if b["name"] == "main")
    bid = branch["id"]
    print(f"Branche : {branch['name']} ({bid})")

    # 4. Base de données dédiée.
    dbs = req("GET", f"/projects/{pid}/branches/{bid}/databases")["databases"]
    if not any(d["name"] == DB_NAME for d in dbs):
        req(
            "POST",
            f"/projects/{pid}/branches/{bid}/databases",
            {"database": {"name": DB_NAME, "owner_name": "neondb_owner"}},
        )
        print(f"Base de donnees creee : {DB_NAME}")
    else:
        print(f"Base de donnees existante : {DB_NAME}")

    # 5. Chaînes de connexion.
    cs = req(
        "GET",
        f"/projects/{pid}/branches/{bid}/connection_strings?database_name={DB_NAME}",
    )
    entries = cs.get("connection_strings") or [cs]
    entry = next(
        (s for s in entries if s.get("database_name") == DB_NAME),
        entries[0],
    )
    pooled = entry.get("pooled_connection_string") or entry.get("connection_string")
    direct = entry.get("connection_string") or entry.get("connection_uri")
    if pooled and "sslmode" not in pooled:
        pooled += ("&" if "?" in pooled else "?") + "sslmode=require"

    print("POOLED :", mask(pooled))
    print("DIRECT :", mask(direct))

    # 6. Sauvegarde locale (jamais commitée).
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    ENV_FILE.write_text(f"DATABASE_URL={pooled}\n", encoding="utf-8")
    print(f"Chaine pooled enregistree dans {ENV_FILE.relative_to(ROOT)} (gitignore)")

    print("\nProjet Neon pret :", project["id"])
    print("Console : https://console.neon.tech/app/projects/" + pid)


if __name__ == "__main__":
    main()
