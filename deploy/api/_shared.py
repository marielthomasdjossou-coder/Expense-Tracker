"""
deploy/api/_shared.py — Backend serverless Expense Tracker (PostgreSQL / Neon).

Ce module est autonome : il ne dépend d'aucun fichier du projet Streamlit
(le dossier ``deploy/`` est la racine du projet Vercel). Il fournit :

- une mini-couche WSGI (``make_app``) qui route chaque endpoint ;
- une couche d'accès PostgreSQL via ``psycopg`` (requêtes 100 % paramétrées) ;
- la logique métier (montants ``Decimal``, budgets 75/90/100 %, filtres).

Chaque fichier ``api/<nom>.py`` expose ``app = make_app("<nom>")``.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs, parse_qsl, urlencode, urlparse, urlunparse

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

#: Clé utilisée pour stocker le budget mensuel global dans la table budgets.
GLOBAL_BUDGET_CATEGORY = "__GLOBAL__"

#: Seuils d'alerte (en pourcentage).
THRESHOLD_WARNING = Decimal("75")
THRESHOLD_DANGER = Decimal("90")
THRESHOLD_EXCEEDED = Decimal("100")

MAX_FUTURE_DAYS = 0  # une dépense ne peut pas être dans le futur

# ---------------------------------------------------------------------------
# Constantes métier (dupliquées de utils.py pour rester autonome)
# ---------------------------------------------------------------------------

CURRENCIES: Dict[str, Dict[str, Any]] = {
    "XOF": {"name": "Franc CFA (BCEAO)", "symbol": "F\u00a0CFA", "decimals": 0, "position": "suffix"},
    "XAF": {"name": "Franc CFA (BEAC)", "symbol": "F\u00a0CFA", "decimals": 0, "position": "suffix"},
    "EUR": {"name": "Euro", "symbol": "\u20ac", "decimals": 2, "position": "suffix"},
    "USD": {"name": "Dollar am\u00e9ricain", "symbol": "$", "decimals": 2, "position": "prefix"},
    "GBP": {"name": "Livre sterling", "symbol": "\u00a3", "decimals": 2, "position": "prefix"},
    "CHF": {"name": "Franc suisse", "symbol": "CHF", "decimals": 2, "position": "suffix"},
    "CAD": {"name": "Dollar canadien", "symbol": "$ CA", "decimals": 2, "position": "prefix"},
    "MAD": {"name": "Dirham marocain", "symbol": "DH", "decimals": 2, "position": "suffix"},
    "DZD": {"name": "Dinar alg\u00e9rien", "symbol": "DA", "decimals": 2, "position": "suffix"},
    "TND": {"name": "Dinar tunisien", "symbol": "DT", "decimals": 3, "position": "suffix"},
    "NGN": {"name": "Naira nig\u00e9rian", "symbol": "\u20a6", "decimals": 2, "position": "prefix"},
    "GHS": {"name": "Cedi ghan\u00e9en", "symbol": "\u20b5", "decimals": 2, "position": "prefix"},
    "JPY": {"name": "Yen japonais", "symbol": "\u00a5", "decimals": 0, "position": "prefix"},
    "CNY": {"name": "Yuan chinois", "symbol": "\u00a5", "decimals": 2, "position": "prefix"},
}

DEFAULT_CURRENCY = "XOF"

DEFAULT_CATEGORIES: List[str] = [
    "Alimentation", "Transport", "Logement", "Sant\u00e9", "\u00c9ducation",
    "Shopping", "Loisirs et divertissement", "Factures et abonnements",
    "Communication", "Autres",
]

CHART_PALETTE: List[str] = [
    "#10b981", "#0ea5e9", "#6366f1", "#ef4444", "#f59e0b",
    "#ec4899", "#8b5cf6", "#14b8a6", "#3b82f6", "#64748b",
    "#84cc16", "#f97316", "#06b6d4", "#a855f7", "#eab308",
]

PAYMENT_METHODS: List[str] = [
    "Esp\u00e8ces", "Mobile Money", "Carte bancaire", "Virement bancaire", "Autre",
]

MONTHS_FR: List[str] = [
    "Janvier", "F\u00e9vrier", "Mars", "Avril", "Mai", "Juin",
    "Juillet", "Ao\u00fbt", "Septembre", "Octobre", "Novembre", "D\u00e9cembre",
]

MONTHS_FR_SHORT: List[str] = [
    "janv.", "f\u00e9vr.", "mars", "avr.", "mai", "juin",
    "juil.", "ao\u00fbt", "sept.", "oct.", "nov.", "d\u00e9c.",
]

#: Colonnes autorisées pour le tri (protection contre l'injection SQL).
_SORTABLE_COLUMNS = {
    "id", "amount", "date", "category", "description",
    "payment_method", "created_at", "updated_at",
}


# ---------------------------------------------------------------------------
# Schéma PostgreSQL
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS expenses (
    id              BIGSERIAL PRIMARY KEY,
    amount          NUMERIC(14,2) NOT NULL CHECK (amount >= 0),
    date            TEXT    NOT NULL,
    category        TEXT    NOT NULL,
    description     TEXT    NOT NULL,
    payment_method  TEXT    NOT NULL,
    note            TEXT,
    created_at      TEXT    NOT NULL,
    updated_at      TEXT
);

CREATE INDEX IF NOT EXISTS idx_expenses_date     ON expenses(date);
CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category);

CREATE TABLE IF NOT EXISTS budgets (
    id          BIGSERIAL PRIMARY KEY,
    category    TEXT    NOT NULL,
    amount      NUMERIC(14,2) NOT NULL CHECK (amount >= 0),
    month       INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    year        INTEGER NOT NULL,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT,
    UNIQUE (category, month, year)
);

CREATE INDEX IF NOT EXISTS idx_budgets_period ON budgets(year, month);

CREATE TABLE IF NOT EXISTS settings (
    id                INTEGER PRIMARY KEY CHECK (id = 1),
    currency          TEXT    NOT NULL DEFAULT 'XOF',
    default_budget    NUMERIC(14,2) NOT NULL DEFAULT 0,
    custom_categories TEXT    NOT NULL DEFAULT '[]',
    created_at        TEXT    NOT NULL,
    updated_at        TEXT
);
"""


# ---------------------------------------------------------------------------
# Outils monétaires exacts
# ---------------------------------------------------------------------------


def to_decimal(value: Any, field: str = "montant") -> Decimal:
    """Convertit une valeur en Decimal de façon stricte (message en français)."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError(f"Le {field} doit \u00eatre un nombre valide.")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, str):
        cleaned = value.strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
        if not cleaned:
            raise ValueError(f"Le {field} est obligatoire.")
        try:
            return Decimal(cleaned)
        except InvalidOperation:
            raise ValueError(f"Le {field} doit \u00eatre un nombre valide.")
    raise ValueError(f"Le {field} doit \u00eatre un nombre valide.")


def quantize_money(value: Any) -> Decimal:
    """Arrondit un montant à 2 décimales (ROUND_HALF_UP)."""
    return to_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def safe_sum(values: Any) -> Decimal:
    """Somme exacte d'une série de montants."""
    total = Decimal("0")
    for v in values:
        total += to_decimal(v)
    return quantize_money(total)


def safe_ratio(part: Any, whole: Any, default: float = 0.0) -> float:
    """Rapport part/whole protégé contre la division par zéro."""
    whole_d = to_decimal(whole)
    if whole_d == 0:
        return default
    return float(to_decimal(part) / whole_d)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Type non sérialisable : {type(obj)!r}")


# ---------------------------------------------------------------------------
# Accès PostgreSQL
# ---------------------------------------------------------------------------


class ApiError(Exception):
    """Erreur applicative renvoyée au client (statut HTTP + message)."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


_db_status: Optional[bool] = None
_db_error: Optional[str] = None


def _connection_url() -> str:
    if not DATABASE_URL:
        raise ApiError(503, "Base de donn\u00e9es non configur\u00e9e (DATABASE_URL absent).")
    url = DATABASE_URL
    # « channel_binding » est un paramètre Neon que libpq/psycopg ne reconnaît
    # pas (erreur « invalid URI query parameter »). On le retire s'il est là.
    if "channel_binding" in url:
        parts = urlparse(url)
        query = [(k, v) for k, v in parse_qsl(parts.query) if k != "channel_binding"]
        url = urlunparse(parts._replace(query=urlencode(query)))
    if "sslmode" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def _connect():
    import psycopg

    return psycopg.connect(_connection_url(), autocommit=True, connect_timeout=10)


def init_db() -> None:
    """Crée les tables et garantit la ligne settings (idempotent)."""
    global _db_status, _db_error
    try:
        with _connect() as conn:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)
                cur.execute(
                    """
                    INSERT INTO settings (id, currency, default_budget, custom_categories, created_at)
                    VALUES (1, %s, 0, '[]', %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (DEFAULT_CURRENCY, _now()),
                )
        _db_status = True
        _db_error = None
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001
        _db_status = False
        _db_error = str(exc)


def _fetchall(sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            if cur.description is None:
                return []
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


def _fetchone(sql: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
    rows = _fetchall(sql, params)
    return rows[0] if rows else None


def _execute(sql: str, params: tuple = ()) -> int:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.rowcount


# ---------------------------------------------------------------------------
# Petite couche WSGI
# ---------------------------------------------------------------------------

STATUS_REASONS = {
    200: "OK", 201: "Created", 204: "No Content",
    400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed",
    409: "Conflict", 422: "Unprocessable Entity", 500: "Internal Server Error",
    503: "Service Unavailable",
}

_CORS_HEADERS = [
    ("Access-Control-Allow-Origin", "*"),
    ("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS"),
    ("Access-Control-Allow-Headers", "Content-Type, Authorization"),
]


class Request:
    def __init__(self, environ: Dict[str, Any]):
        self.environ = environ
        self.method = environ.get("REQUEST_METHOD", "GET").upper()
        self.query = {
            k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()
        }
        self.body = environ.get("wsgi.input")
        self._json: Optional[Dict[str, Any]] = None

    @property
    def json(self) -> Dict[str, Any]:
        if self._json is not None:
            return self._json
        try:
            length = int(self.environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        raw = self.body.read(length) if (self.body and length) else b""
        if not raw:
            self._json = {}
            return self._json
        try:
            self._json = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            raise ApiError(400, "Corps de requ\u00eate JSON invalide.")
        return self._json

    def arg(self, name: str, default: Optional[str] = None) -> Optional[str]:
        return self.query.get(name, default)

    def arg_int(self, name: str, default: Optional[int] = None) -> Optional[int]:
        raw = self.arg(name)
        if raw is None or raw == "":
            return default
        try:
            return int(raw)
        except ValueError:
            raise ApiError(400, f"Le param\u00e8tre \u00ab {name} \u00bb doit \u00eatre un entier.")


def json_response(payload: Any, status: int = 200):
    body = json.dumps(payload, ensure_ascii=False, default=_json_default).encode("utf-8")

    def app(environ, start_response):
        reason = STATUS_REASONS.get(status, "OK")
        start_response(
            f"{status} {reason}",
            [
                ("Content-Type", "application/json; charset=utf-8"),
                ("Content-Length", str(len(body))),
                *_CORS_HEADERS,
            ],
        )
        return [body]

    return app


def _route(handler: Callable[[Request], Any]) -> Callable[[Request], Any]:
    return handler


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _validate_expense_payload(payload: Dict[str, Any], require_id: bool = False) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ApiError(400, "Corps JSON attendu : un objet.")

    amount = payload.get("amount")
    date_ = payload.get("date")
    category = payload.get("category")
    description = payload.get("description")
    payment_method = payload.get("payment_method")
    note = payload.get("note")

    if amount is None:
        raise ApiError(422, "Le montant est obligatoire.")
    try:
        value = quantize_money(amount)
    except ValueError as exc:
        raise ApiError(422, str(exc))
    if value < 0:
        raise ApiError(422, "Le montant ne peut pas \u00eatre n\u00e9gatif.")

    if not date_ or not str(date_).strip():
        raise ApiError(422, "La date est obligatoire.")
    date_str = str(date_).strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_str):
        raise ApiError(422, "La date doit \u00eatre au format AAAA-MM-JJ.")
    try:
        parsed = date.fromisoformat(date_str)
    except ValueError:
        raise ApiError(422, "Date invalide.")
    if (parsed - date.today()).days > MAX_FUTURE_DAYS:
        raise ApiError(422, "La date ne peut pas \u00eatre dans le futur.")

    category = str(category).strip() if category else ""
    if not category:
        raise ApiError(422, "La cat\u00e9gorie est obligatoire.")
    description = str(description).strip() if description else ""
    if not description:
        raise ApiError(422, "La description est obligatoire.")
    payment_method = str(payment_method).strip() if payment_method else ""
    if not payment_method:
        raise ApiError(422, "Le mode de paiement est obligatoire.")

    note = str(note).strip() if note else None

    out: Dict[str, Any] = {
        "amount": value,
        "date": date_str,
        "category": category,
        "description": description,
        "payment_method": payment_method,
        "note": note,
    }
    if require_id:
        expense_id = payload.get("id")
        if expense_id is None:
            raise ApiError(422, "L'identifiant de la d\u00e9pense est obligatoire.")
        try:
            out["id"] = int(expense_id)
        except (TypeError, ValueError):
            raise ApiError(422, "Identifiant de d\u00e9pense invalide.")
    return out


# ---------------------------------------------------------------------------
# Handlers : meta / health
# ---------------------------------------------------------------------------


def handle_health(req: Request) -> Any:
    if req.method != "GET":
        raise ApiError(405, "M\u00e9thode non autoris\u00e9e.")
    global _db_status, _db_error
    if not DATABASE_URL:
        _db_status = False
        _db_error = "DATABASE_URL non configur\u00e9e."
    elif _db_status is not True:
        try:
            init_db()
        except Exception as exc:  # noqa: BLE001
            _db_status = False
            _db_error = str(exc)
    return {
        "ok": _db_status is True,
        "db": _db_status is True,
        "db_error": _db_error,
        "time": _now(),
        "service": "expense-tracker-api",
    }


def handle_meta(req: Request) -> Any:
    if req.method != "GET":
        raise ApiError(405, "M\u00e9thode non autoris\u00e9e.")
    custom: List[str] = []
    try:
        settings = _get_settings()
        custom = json.loads(settings.get("custom_categories") or "[]")
    except (ApiError, json.JSONDecodeError, Exception):  # noqa: BLE001
        custom = []
    categories = DEFAULT_CATEGORIES + [c for c in custom if c not in DEFAULT_CATEGORIES]
    return {
        "currencies": CURRENCIES,
        "default_currency": DEFAULT_CURRENCY,
        "categories": categories,
        "default_categories": DEFAULT_CATEGORIES,
        "custom_categories": custom,
        "payment_methods": PAYMENT_METHODS,
        "months_fr": MONTHS_FR,
        "months_fr_short": MONTHS_FR_SHORT,
        "global_budget_category": GLOBAL_BUDGET_CATEGORY,
        "chart_palette": CHART_PALETTE,
    }


# ---------------------------------------------------------------------------
# Handlers : expenses
# ---------------------------------------------------------------------------


def _build_filters(
    start: Optional[str],
    end: Optional[str],
    category: Optional[str],
    payment_method: Optional[str],
    search: Optional[str],
) -> tuple:
    clauses: List[str] = []
    params: List[Any] = []
    if start:
        clauses.append("date >= %s")
        params.append(start)
    if end:
        clauses.append("date <= %s")
        params.append(end)
    if category and category.strip() and category.strip() != "Toutes":
        clauses.append("category = %s")
        params.append(category.strip())
    if payment_method and payment_method.strip() and payment_method.strip() != "Tous":
        clauses.append("payment_method = %s")
        params.append(payment_method.strip())
    if search and search.strip():
        clauses.append("(description ILIKE %s OR note ILIKE %s OR category ILIKE %s)")
        like = f"%{search.strip()}%"
        params.extend([like, like, like])
    return clauses, params


def _expense_to_dict(row: Dict[str, Any]) -> Dict[str, Any]:
    row["amount"] = float(row["amount"])
    return row


def handle_expenses(req: Request) -> Any:
    method = req.method
    if method == "GET":
        start = req.arg("start")
        end = req.arg("end")
        category = req.arg("category")
        payment_method = req.arg("payment_method")
        search = req.arg("q")
        order_by = req.arg("sort", "date")
        order_dir = req.arg("dir", "DESC")
        limit = req.arg_int("limit")
        offset = req.arg_int("offset", 0)

        sort_column = order_by if order_by in _SORTABLE_COLUMNS else "date"
        sort_dir = "ASC" if str(order_dir).upper() == "ASC" else "DESC"
        clauses, params = _build_filters(start, end, category, payment_method, search)

        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        total_row = _fetchone(
            "SELECT COUNT(*) AS total FROM expenses" + where, tuple(params)
        )
        total = int(total_row["total"]) if total_row else 0

        sql = (
            "SELECT id, amount, date, category, description, payment_method, note, created_at "
            "FROM expenses" + where
            + f" ORDER BY {sort_column} {sort_dir}, id {sort_dir}"
        )
        if limit is not None:
            sql += " LIMIT %s"
            params.append(int(limit))
        if offset:
            sql += " OFFSET %s"
            params.append(int(offset))

        rows = _fetchall(sql, tuple(params))
        return {"items": [_expense_to_dict(r) for r in rows], "total": total}

    if method == "POST":
        payload = _validate_expense_payload(req.json)
        _execute(
            """
            INSERT INTO expenses (amount, date, category, description, payment_method, note, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload["amount"], payload["date"], payload["category"],
                payload["description"], payload["payment_method"], payload["note"], _now(),
            ),
        )
        row = _fetchone(
            "SELECT id, amount, date, category, description, payment_method, note, created_at "
            "FROM expenses ORDER BY id DESC LIMIT 1"
        )
        return json_response({"created": _expense_to_dict(row)}, status=201)

    if method == "PUT":
        payload = _validate_expense_payload(req.json, require_id=True)
        expense_id = payload.pop("id")
        rowcount = _execute(
            """
            UPDATE expenses
               SET amount = %s, date = %s, category = %s, description = %s,
                   payment_method = %s, note = %s, updated_at = %s
             WHERE id = %s
            """,
            (
                payload["amount"], payload["date"], payload["category"],
                payload["description"], payload["payment_method"], payload["note"],
                _now(), expense_id,
            ),
        )
        if rowcount == 0:
            raise ApiError(404, "D\u00e9pense introuvable.")
        row = _fetchone(
            "SELECT id, amount, date, category, description, payment_method, note, created_at, updated_at "
            "FROM expenses WHERE id = %s",
            (expense_id,),
        )
        return {"updated": _expense_to_dict(row)}

    if method == "DELETE":
        expense_id = req.arg_int("id")
        if expense_id is None:
            raise ApiError(422, "Le param\u00e8tre \u00ab id \u00bb est obligatoire.")
        rowcount = _execute("DELETE FROM expenses WHERE id = %s", (expense_id,))
        if rowcount == 0:
            raise ApiError(404, "D\u00e9pense introuvable.")
        return {"deleted": expense_id}

    raise ApiError(405, "M\u00e9thode non autoris\u00e9e.")


# ---------------------------------------------------------------------------
# Handlers : summary (tableau de bord)
# ---------------------------------------------------------------------------


def handle_summary(req: Request) -> Any:
    if req.method != "GET":
        raise ApiError(405, "M\u00e9thode non autoris\u00e9e.")
    start = req.arg("start")
    end = req.arg("end")

    clauses, params = _build_filters(start, end, None, None, None)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    row = _fetchone(
        "SELECT COUNT(*) AS total, COALESCE(SUM(amount), 0) AS amount FROM expenses" + where,
        tuple(params),
    )
    total = int(row["total"]) if row else 0
    amount = Decimal(str(row["amount"])) if row else Decimal("0")

    # Plus grosse dépense de la période.
    largest = _fetchone(
        "SELECT id, amount, date, category, description, payment_method "
        "FROM expenses" + where + " ORDER BY amount DESC, id DESC LIMIT 1",
        tuple(params),
    )

    # Moyenne par jour (sur la période réelle couverte).
    days = 1
    if start and end:
        try:
            d0 = date.fromisoformat(start)
            d1 = date.fromisoformat(end)
            days = max((d1 - d0).days + 1, 1)
        except ValueError:
            days = 1
    avg_per_day = quantize_money(amount / days) if days else Decimal("0")

    # Période précédente (même durée), pour le delta.
    prev_amount = Decimal("0")
    if start and end:
        try:
            d0 = date.fromisoformat(start)
            d1 = date.fromisoformat(end)
            span = (d1 - d0).days + 1
            p0 = d0 - _delta_days(span)
            p1 = d0 - _delta_days(1)
            prev_clauses, prev_params = _build_filters(p0.isoformat(), p1.isoformat(), None, None, None)
            prev_where = (" WHERE " + " AND ".join(prev_clauses)) if prev_clauses else ""
            prev_row = _fetchone(
                "SELECT COALESCE(SUM(amount), 0) AS amount FROM expenses" + prev_where,
                tuple(prev_params),
            )
            prev_amount = Decimal(str(prev_row["amount"])) if prev_row else Decimal("0")
        except ValueError:
            prev_amount = Decimal("0")

    delta = amount - prev_amount
    delta_pct = safe_ratio(delta, prev_amount, default=0.0) * 100 if prev_amount else None

    # Top catégories.
    by_cat = _fetchall(
        "SELECT category, COUNT(*) AS transactions, SUM(amount) AS total "
        "FROM expenses" + where + " GROUP BY category ORDER BY total DESC LIMIT 6",
        tuple(params),
    )
    top_categories = [
        {"category": r["category"], "transactions": int(r["transactions"]), "total": float(r["total"])}
        for r in by_cat
    ]

    # Dernières dépenses.
    recent = _fetchall(
        "SELECT id, amount, date, category, description, payment_method, note, created_at "
        "FROM expenses" + where + " ORDER BY date DESC, id DESC LIMIT 8",
        tuple(params),
    )

    # Budget global du mois courant (contexte).
    today = date.today()
    global_budget = _get_budget(GLOBAL_BUDGET_CATEGORY, today.month, today.year)
    settings = _get_settings()
    default_budget = Decimal(str(settings.get("default_budget") or 0))
    budget_amount = (
        Decimal(str(global_budget["amount"])) if global_budget else default_budget
    )
    month_start = date(today.year, today.month, 1).isoformat()
    month_row = _fetchone(
        "SELECT COALESCE(SUM(amount), 0) AS amount FROM expenses WHERE date >= %s",
        (month_start,),
    )
    month_spent = Decimal(str(month_row["amount"])) if month_row else Decimal("0")

    return {
        "period": {"start": start, "end": end},
        "total": total,
        "amount": float(amount),
        "avg_per_day": float(avg_per_day),
        "largest": _expense_to_dict(largest) if largest else None,
        "delta": float(delta),
        "delta_pct": delta_pct,
        "top_categories": top_categories,
        "recent": [_expense_to_dict(r) for r in recent],
        "budget": {
            "month": today.month,
            "year": today.year,
            "amount": float(budget_amount),
            "spent": float(month_spent),
            "has_global": global_budget is not None,
        },
    }


def _delta_days(n: int):
    from datetime import timedelta

    return timedelta(days=n)


# ---------------------------------------------------------------------------
# Handlers : analytics
# ---------------------------------------------------------------------------


def handle_analytics(req: Request) -> Any:
    if req.method != "GET":
        raise ApiError(405, "M\u00e9thode non autoris\u00e9e.")
    month = req.arg_int("month")
    year = req.arg_int("year")
    today = date.today()
    if month is None:
        month = today.month
    if year is None:
        year = today.year

    month_start = f"{year:04d}-{month:02d}-01"
    if month == 12:
        month_end = f"{year:04d}-12-31"
    else:
        month_end = f"{year:04d}-{month + 1:02d}-01"
        # fin du mois = dernier jour
        from datetime import timedelta

        month_end = (date.fromisoformat(month_end) - timedelta(days=1)).isoformat()

    by_category = _fetchall(
        "SELECT category, COUNT(*) AS transactions, SUM(amount) AS total FROM expenses "
        "WHERE date >= %s AND date <= %s GROUP BY category ORDER BY total DESC",
        (month_start, month_end),
    )
    by_payment = _fetchall(
        "SELECT payment_method, COUNT(*) AS transactions, SUM(amount) AS total FROM expenses "
        "WHERE date >= %s AND date <= %s GROUP BY payment_method ORDER BY total DESC",
        (month_start, month_end),
    )
    daily = _fetchall(
        "SELECT date, COUNT(*) AS transactions, SUM(amount) AS total FROM expenses "
        "WHERE date >= %s AND date <= %s GROUP BY date ORDER BY date ASC",
        (month_start, month_end),
    )
    by_month = _fetchall(
        "SELECT substr(date, 1, 4)::int AS year, substr(date, 6, 2)::int AS month, "
        "COUNT(*) AS transactions, SUM(amount) AS total FROM expenses "
        "GROUP BY substr(date, 1, 4), substr(date, 6, 2) ORDER BY 1, 2"
    )
    top5 = _fetchall(
        "SELECT id, amount, date, category, description, payment_method FROM expenses "
        "WHERE date >= %s AND date <= %s ORDER BY amount DESC, id DESC LIMIT 5",
        (month_start, month_end),
    )

    return {
        "month": month,
        "year": year,
        "month_start": month_start,
        "month_end": month_end,
        "by_category": [
            {"category": r["category"], "transactions": int(r["transactions"]), "total": float(r["total"])}
            for r in by_category
        ],
        "by_payment_method": [
            {"payment_method": r["payment_method"], "transactions": int(r["transactions"]), "total": float(r["total"])}
            for r in by_payment
        ],
        "daily": [
            {"date": r["date"], "transactions": int(r["transactions"]), "total": float(r["total"])}
            for r in daily
        ],
        "by_month": [
            {"year": int(r["year"]), "month": int(r["month"]), "transactions": int(r["transactions"]), "total": float(r["total"])}
            for r in by_month
        ],
        "top5": [_expense_to_dict(r) for r in top5],
    }


# ---------------------------------------------------------------------------
# Handlers : budgets
# ---------------------------------------------------------------------------


def _get_budget(category: str, month: int, year: int) -> Optional[Dict[str, Any]]:
    return _fetchone(
        "SELECT * FROM budgets WHERE category = %s AND month = %s AND year = %s",
        (category, month, year),
    )


def _compute_status(spent: Decimal, budget: Decimal) -> Dict[str, Any]:
    percent = safe_ratio(spent, budget, default=0.0) * 100
    if percent >= float(THRESHOLD_EXCEEDED):
        state = "exceeded"
    elif percent >= float(THRESHOLD_DANGER):
        state = "danger"
    elif percent >= float(THRESHOLD_WARNING):
        state = "warning"
    else:
        state = "ok"
    remaining = max(budget - spent, Decimal("0"))
    overrun = max(spent - budget, Decimal("0"))
    return {
        "spent": float(spent),
        "budget": float(budget),
        "percent": round(percent, 1),
        "display_percent": round(min(max(percent, 0.0), 100.0), 1),
        "remaining": float(remaining),
        "overrun": float(overrun),
        "state": state,
    }


def handle_budgets(req: Request) -> Any:
    method = req.method

    if method == "GET":
        month = req.arg_int("month")
        year = req.arg_int("year")
        today = date.today()
        if month is None:
            month = today.month
        if year is None:
            year = today.year
        if month < 1 or month > 12:
            raise ApiError(422, "Le mois doit \u00eatre entre 1 et 12.")

        month_start = f"{year:04d}-{month:02d}-01"
        if month == 12:
            month_end = f"{year:04d}-12-31"
        else:
            from datetime import timedelta

            month_end = (date(year, month + 1, 1) - timedelta(days=1)).isoformat()

        budgets = _fetchall(
            "SELECT * FROM budgets WHERE month = %s AND year = %s "
            "ORDER BY CASE WHEN category = %s THEN 0 ELSE 1 END, category ASC",
            (month, year, GLOBAL_BUDGET_CATEGORY),
        )
        spent_by_cat = {
            r["category"]: Decimal(str(r["total"]))
            for r in _fetchall(
                "SELECT category, SUM(amount) AS total FROM expenses "
                "WHERE date >= %s AND date <= %s GROUP BY category",
                (month_start, month_end),
            )
        }
        total_spent = safe_sum(spent_by_cat.values())

        global_budget = None
        categories: List[Dict[str, Any]] = []
        for b in budgets:
            amount = Decimal(str(b["amount"]))
            if b["category"] == GLOBAL_BUDGET_CATEGORY:
                global_budget = {
                    "amount": float(amount),
                    "status": _compute_status(total_spent, amount),
                }
            else:
                spent = spent_by_cat.get(b["category"], Decimal("0"))
                categories.append(
                    {
                        "category": b["category"],
                        "amount": float(amount),
                        "status": _compute_status(spent, amount),
                    }
                )

        return {
            "month": month,
            "year": year,
            "month_start": month_start,
            "month_end": month_end,
            "total_spent": float(total_spent),
            "global": global_budget,
            "categories": categories,
        }

    if method == "POST":
        payload = req.json
        category = str(payload.get("category", "")).strip()
        if not category:
            raise ApiError(422, "La cat\u00e9gorie est obligatoire.")
        if payload.get("amount") is None:
            raise ApiError(422, "Le montant est obligatoire.")
        try:
            amount = quantize_money(payload["amount"])
        except ValueError as exc:
            raise ApiError(422, str(exc))
        if amount < 0:
            raise ApiError(422, "Le montant ne peut pas \u00eatre n\u00e9gatif.")
        month = payload.get("month")
        year = payload.get("year")
        if month is None or year is None:
            raise ApiError(422, "Le mois et l'ann\u00e9e sont obligatoires.")
        month, year = int(month), int(year)
        if month < 1 or month > 12:
            raise ApiError(422, "Le mois doit \u00eatre entre 1 et 12.")

        _execute(
            """
            INSERT INTO budgets (category, amount, month, year, created_at)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (category, month, year)
            DO UPDATE SET amount = EXCLUDED.amount, updated_at = %s
            """,
            (category, amount, month, year, _now(), _now()),
        )
        return json_response({"saved": True, "category": category}, status=201)

    if method == "DELETE":
        category = req.arg("category")
        month = req.arg_int("month")
        year = req.arg_int("year")
        if not category or month is None or year is None:
            raise ApiError(422, "Les param\u00e8tres category, month et year sont obligatoires.")
        rowcount = _execute(
            "DELETE FROM budgets WHERE category = %s AND month = %s AND year = %s",
            (category.strip(), month, year),
        )
        if rowcount == 0:
            raise ApiError(404, "Budget introuvable.")
        return {"deleted": category}

    raise ApiError(405, "M\u00e9thode non autoris\u00e9e.")


# ---------------------------------------------------------------------------
# Handlers : settings
# ---------------------------------------------------------------------------


def _get_settings() -> Dict[str, Any]:
    row = _fetchone("SELECT * FROM settings WHERE id = 1")
    if row is None:
        init_db()
        row = _fetchone("SELECT * FROM settings WHERE id = 1")
    return row or {}


def handle_settings(req: Request) -> Any:
    if req.method == "GET":
        s = _get_settings()
        return {
            "currency": s.get("currency") or DEFAULT_CURRENCY,
            "default_budget": float(s.get("default_budget") or 0),
            "custom_categories": json.loads(s.get("custom_categories") or "[]"),
        }

    if req.method == "PUT":
        payload = req.json
        current = _get_settings()
        currency = (payload.get("currency") or current.get("currency") or DEFAULT_CURRENCY)
        currency = str(currency).upper()
        if currency not in CURRENCIES:
            raise ApiError(422, f"Devise inconnue : {currency}.")

        if "default_budget" in payload and payload["default_budget"] is not None:
            try:
                default_budget = quantize_money(payload["default_budget"])
            except ValueError as exc:
                raise ApiError(422, str(exc))
        else:
            default_budget = Decimal(str(current.get("default_budget") or 0))

        if "custom_categories" in payload and payload["custom_categories"] is not None:
            raw = payload["custom_categories"]
            if not isinstance(raw, list):
                raise ApiError(422, "custom_categories doit \u00eatre une liste.")
            custom = list(dict.fromkeys(str(c).strip() for c in raw if str(c).strip()))
        else:
            try:
                custom = json.loads(current.get("custom_categories") or "[]")
            except json.JSONDecodeError:
                custom = []

        _execute(
            "UPDATE settings SET currency = %s, default_budget = %s, custom_categories = %s, updated_at = %s WHERE id = 1",
            (currency, default_budget, json.dumps(custom), _now()),
        )
        return {
            "currency": currency,
            "default_budget": float(default_budget),
            "custom_categories": custom,
        }

    raise ApiError(405, "M\u00e9thode non autoris\u00e9e.")


# ---------------------------------------------------------------------------
# Routage
# ---------------------------------------------------------------------------

ROUTES: Dict[str, Callable[[Request], Any]] = {
    "health": handle_health,
    "meta": handle_meta,
    "expenses": handle_expenses,
    "summary": handle_summary,
    "analytics": handle_analytics,
    "budgets": handle_budgets,
    "settings": handle_settings,
}


def make_app(endpoint: str):
    """Construit l'application WSGI d'un endpoint donné."""
    handler = ROUTES[endpoint]

    def application(environ, start_response):
        req = Request(environ)
        if req.method == "OPTIONS":
            start_response("204 No Content", [*_CORS_HEADERS, ("Content-Length", "0")])
            return [b""]
        try:
            result = handler(req)
            if callable(result) and hasattr(result, "__call__"):
                # Un handler peut renvoyer une réponse WSGI (ex. json_response).
                return result(environ, start_response)
            return json_response(result)(environ, start_response)
        except ApiError as exc:
            return json_response({"error": exc.message}, exc.status)(environ, start_response)
        except Exception as exc:  # noqa: BLE001
            return json_response({"error": f"Erreur interne : {exc}"}, 500)(environ, start_response)

    return application
