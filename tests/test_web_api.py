"""
Tests de l'API web (déploiement Vercel + Neon).

Ces tests s'exécutent HORS LIGNE : ils valident le routage WSGI, la
sérialisation JSON et la logique de validation sans PostgreSQL (le pilote
``psycopg`` n'est importé qu'au premier accès réel à la base).
"""
import json
import sys
from pathlib import Path

import pytest

API_DIR = Path(__file__).resolve().parent.parent / "deploy" / "api"
sys.path.insert(0, str(API_DIR))

from _shared import make_app  # noqa: E402


class _FakeInput:
    def __init__(self, data: bytes):
        self._data = data

    def read(self, size: int = -1) -> bytes:
        return self._data if size < 0 else self._data[:size]


def _call(app, method="GET", query="", body=None):
    captured = {}

    def start_response(status, headers):
        captured["status"] = status

    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": "/",
        "SCRIPT_NAME": "",
        "QUERY_STRING": query,
        "CONTENT_TYPE": "application/json",
        "CONTENT_LENGTH": str(len(body) if body else 0),
        "wsgi.input": _FakeInput(body or b""),
        "wsgi.url_scheme": "http",
        "SERVER_NAME": "localhost",
        "SERVER_PORT": "80",
    }
    out = b"".join(app(environ, start_response))
    payload = json.loads(out.decode("utf-8")) if out else None
    return captured["status"], payload


@pytest.fixture(autouse=True)
def _no_db(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)


def test_health_repond_sans_base():
    status, body = _call(make_app("health"), "GET")
    assert status.startswith("200")
    assert body["db"] is False
    assert body["service"] == "expense-tracker-api"


def test_meta_expose_les_constantes():
    status, body = _call(make_app("meta"), "GET")
    assert status.startswith("200")
    assert "XOF" in body["currencies"]
    assert "Alimentation" in body["categories"]
    assert "Mobile Money" in body["payment_methods"]
    assert body["global_budget_category"] == "__GLOBAL__"


def test_options_renvoie_204_cors():
    status, _ = _call(make_app("health"), "OPTIONS")
    assert status.startswith("204")


@pytest.mark.parametrize(
    "payload,expected_field",
    [
        ({"date": "2026-01-01", "category": "Logement", "description": "Loyer", "payment_method": "Espèces"}, "montant"),
        ({"amount": 100, "category": "Logement", "description": "Loyer", "payment_method": "Espèces"}, "date"),
        ({"amount": -5, "date": "2026-01-01", "category": "Logement", "description": "Loyer", "payment_method": "Espèces"}, "montant"),
        ({"amount": 100, "date": "2099-01-01", "category": "Logement", "description": "Loyer", "payment_method": "Espèces"}, "futur"),
        ({"amount": 100, "date": "2026-01-01", "description": "Loyer", "payment_method": "Espèces"}, "catégorie"),
    ],
)
def test_validation_depense_refusee(payload, expected_field):
    status, body = _call(make_app("expenses"), "POST", body=json.dumps(payload).encode())
    assert status.startswith("422")
    assert "error" in body


def test_methode_non_autorisee():
    status, body = _call(make_app("health"), "POST")
    assert status.startswith("405")


def test_corps_json_invalide():
    status, body = _call(make_app("expenses"), "POST", body=b"{pas du json")
    assert status.startswith("400")
