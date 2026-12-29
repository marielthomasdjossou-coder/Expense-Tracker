"""
deploy/index.py — Point d'entrée unique de l'application web Vercel.

Expose une application WSGI (variable ``app``) qui :
- route ``/api/<nom>`` vers le handler correspondant (module ``api/_shared``) ;
- sert les fichiers statiques (``index.html``, ``styles.css``, ``app.js``).

C'est le mode « framework preset » du runtime Python de Vercel : un seul
point d'entrée gère toutes les routes.
"""

import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, "api"))

from _shared import make_app  # noqa: E402

_ENDPOINTS = ("health", "meta", "expenses", "summary", "analytics", "budgets", "settings")
_APPS = {name: make_app(name) for name in _ENDPOINTS}

_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
}

#: Fichiers statiques autorisés (liste blanche — pas de parcours de répertoire).
_STATIC_FILES = {
    "": "index.html",
    "index.html": "index.html",
    "styles.css": "styles.css",
    "app.js": "app.js",
    "sw.js": "sw.js",
    "manifest.webmanifest": "manifest.webmanifest",
    "icon.svg": "icon.svg",
}


def _static(path: str):
    """Renvoie (contenu, type_mime) d'un fichier statique embarqué, ou None."""
    safe = os.path.normpath(path).lstrip("/\\").replace("\\", "/")
    filename = _STATIC_FILES.get(safe)
    if filename is None:
        return None
    full = os.path.join(BASE, filename)
    if not os.path.isfile(full):
        return None
    with open(full, "rb") as fh:
        body = fh.read()
    ext = os.path.splitext(filename)[1].lower()
    return body, _MIME.get(ext, "application/octet-stream")


def _plain(status: str, body: bytes, content_type: str = "text/plain; charset=utf-8"):
    def respond(environ, start_response):
        start_response(
            status,
            [
                ("Content-Type", content_type),
                ("Content-Length", str(len(body))),
            ],
        )
        return [body]

    return respond


def app(environ, start_response):
    path = environ.get("PATH_INFO", "/")

    # API
    if path.startswith("/api/"):
        name = path[len("/api/"):].split("/", 1)[0]
        handler = _APPS.get(name)
        if handler is not None:
            return handler(environ, start_response)
        return _plain("404 Not Found", b'{"error":"Endpoint inconnu"}',
                      "application/json; charset=utf-8")(environ, start_response)

    # Favicon silencieux
    if path == "/favicon.ico":
        return _plain("204 No Content", b"")(environ, start_response)

    # Statique
    static = _static(path)
    if static is None:
        body = b"Not found"
        return _plain("404 Not Found", body)(environ, start_response)
    body, content_type = static
    return _plain("200 OK", body, content_type)(environ, start_response)
