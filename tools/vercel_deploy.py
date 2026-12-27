"""
tools/vercel_deploy.py — Crée / lie le projet Vercel au dépôt GitHub.

Le projet est créé avec :
- Root Directory = « deploy » (le frontend + l'API y vivent) ;
- l'intégration GitHub (déploiement automatique sur push vers « main »).

Utilise le jeton Vercel déjà stocké par la CLI (``com.vercel.cli/Data/auth.json``)
et le team courant (``config.json``). Aucun secret n'est affiché.

Usage : python tools/vercel_deploy.py [create|show]
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.vercel.com"
PROJECT_NAME = "expense-tracker"
ROOT_DIR = "deploy"
REPO = "marielthomasdjossou-coder/Expense-Tracker"
PROD_BRANCH = "main"

CLI_DIR = Path.home() / "AppData" / "Roaming" / "com.vercel.cli" / "Data"


def _token() -> str:
    data = json.loads((CLI_DIR / "auth.json").read_text(encoding="utf-8"))
    token = data.get("token")
    if not token:
        sys.exit("Aucun jeton Vercel trouvé — lancez `vercel login`.")
    return token


def _team() -> str:
    cfg = json.loads((CLI_DIR / "config.json").read_text(encoding="utf-8"))
    return cfg.get("currentTeam", "")


def req(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    url = API + path
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {_token()}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode())
        except Exception:
            return exc.code, {"error": exc.reason}


def _qs() -> str:
    team = _team()
    return f"?teamId={team}" if team else ""


def get_project() -> dict | None:
    status, data = req("GET", f"/v9/projects/{PROJECT_NAME}{_qs()}")
    if status == 200:
        return data
    return None


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "create"
    if mode == "show":
        p = get_project()
        if not p:
            print("Projet introuvable.")
            return
        print(json.dumps({
            "id": p.get("id"),
            "name": p.get("name"),
            "rootDirectory": p.get("rootDirectory"),
            "link": (p.get("link") or {}).get("type"),
        }, ensure_ascii=False, indent=2))
        return

    existing = get_project()
    if existing:
        print(f"Projet existant : {existing.get('id')}")
        # Assure le rootDirectory + l'intégration git.
        patch = {
            "rootDirectory": ROOT_DIR,
            "gitRepository": {
                "type": "github",
                "repo": REPO,
                "productionBranch": PROD_BRANCH,
            },
        }
        status, data = req("PATCH", f"/v9/projects/{PROJECT_NAME}{_qs()}", patch)
        print("PATCH:", status, json.dumps(data.get("error") or {"ok": True}, ensure_ascii=False))
        return

    body = {
        "name": PROJECT_NAME,
        "rootDirectory": ROOT_DIR,
        "gitRepository": {
            "type": "github",
            "repo": REPO,
            "productionBranch": PROD_BRANCH,
        },
    }
    status, data = req("POST", f"/v10/projects{_qs()}", body)
    print("POST /v10/projects ->", status)
    if status in (200, 201):
        print("Créé :", data.get("id"), "-", data.get("name"))
        print("rootDirectory:", data.get("rootDirectory"))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        sys.exit(1)


if __name__ == "__main__":
    main()
