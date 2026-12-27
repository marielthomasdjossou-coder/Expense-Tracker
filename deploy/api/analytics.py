"""Endpoint /api/analytics — données pour les graphiques."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _shared import make_app  # noqa: E402

app = make_app("analytics")
