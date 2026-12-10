"""
database.py — Couche d'accès aux données SQLite de Expense Tracker.

Responsabilité unique :
    - création et évolution du schéma de la base ;
    - ouverture/fermeture sécurisée des connexions ;
    - opérations CRUD et agrégations (100 % de requêtes paramétrées) ;
    - sauvegarde / restauration / vérification d'intégrité.

Aucune mise en forme ni affichage dans ce module : il manipule des types
Python standards et du ``Decimal``.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from utils import DEFAULT_CURRENCY, quantize_money, safe_sum

# ---------------------------------------------------------------------------
# Chemins
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_DIR = BASE_DIR / "database"
DEFAULT_DB_PATH = DEFAULT_DB_DIR / "expenses.db"

#: Variable d'environnement permettant de cibler une autre base (tests).
ENV_DB_PATH = "EXPENSE_TRACKER_DB"

#: Variable d'environnement pour déplacer les dossiers de données (tests).
ENV_DATA_ROOT = "EXPENSE_TRACKER_DATA_ROOT"

#: Clé utilisée pour stocker le budget mensuel global dans la table budgets.
GLOBAL_BUDGET_CATEGORY = "__GLOBAL__"

#: Fichiers de base de données créés par l'application.
DB_EXTENSIONS = (".db", ".sqlite", ".sqlite3")


def get_db_path() -> Path:
    """Chemin absolu de la base de données active."""
    override = os.environ.get(ENV_DB_PATH)
    if override:
        return Path(override).expanduser().resolve()
    return DEFAULT_DB_PATH


def get_db_dir() -> Path:
    """Dossier contenant la base de données."""
    return get_db_path().parent


def data_root() -> Path:
    """Racine des dossiers de données (sauvegardes, exports).

    Par défaut la racine du projet. La variable d'environnement
    ``EXPENSE_TRACKER_DATA_ROOT`` permet de la déplacer — c'est ce que
    utilisent les tests automatisés pour ne jamais écrire dans le projet.
    """
    override = os.environ.get(ENV_DATA_ROOT)
    if override:
        return Path(override).expanduser().resolve()
    return BASE_DIR


def get_backups_dir() -> Path:
    """Dossier des sauvegardes."""
    return data_root() / "backups"


def get_exports_dir() -> Path:
    """Dossier des exports CSV."""
    return data_root() / "exports"


# ---------------------------------------------------------------------------
# Schéma
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS expenses (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    amount          REAL    NOT NULL CHECK (amount >= 0),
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
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    category    TEXT    NOT NULL,
    amount      REAL    NOT NULL CHECK (amount >= 0),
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
    default_budget    REAL    NOT NULL DEFAULT 0,
    custom_categories TEXT    NOT NULL DEFAULT '[]',
    created_at        TEXT    NOT NULL,
    updated_at        TEXT
);
"""


def _now() -> str:
    """Horodatage ISO complet ( seconde précise )."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------------
# Connexion
# ---------------------------------------------------------------------------


@contextmanager
def connect(db_path: Optional[Path] = None):
    """Connexion SQLite transactionnelle et sûre.

    Le contexte valide (``commit``) en sortie normale, annule (``rollback``)
    en cas d'exception et ferme toujours la connexion.
    """
    path = Path(db_path) if db_path else get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None) -> None:
    """Crée les tables et index si nécessaire, puis garantit la ligne settings."""
    path = Path(db_path) if db_path else get_db_path()
    with connect(path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.execute(
            """
            INSERT INTO settings (id, currency, default_budget, custom_categories, created_at)
            VALUES (1, ?, 0, '[]', ?)
            ON CONFLICT(id) DO NOTHING
            """,
            (DEFAULT_CURRENCY, _now()),
        )


def _row_to_dict(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def _rows_to_dicts(rows: Iterable[sqlite3.Row]) -> List[Dict[str, Any]]:
    return [{key: row[key] for key in row.keys()} for row in rows]


# ---------------------------------------------------------------------------
# Repository : expenses
# ---------------------------------------------------------------------------

#: Colonnes autorisées pour le tri (protection contre l'injection SQL).
_SORTABLE_COLUMNS = {
    "id", "amount", "date", "category", "description",
    "payment_method", "created_at", "updated_at",
}


def add_expense(
    amount: Any,
    date: str,
    category: str,
    description: str,
    payment_method: str,
    note: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> int:
    """Insère une dépense et renvoie son identifiant."""
    value = quantize_money(amount)
    with connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO expenses (amount, date, category, description,
                                  payment_method, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                float(value),
                str(date),
                str(category).strip(),
                str(description).strip(),
                str(payment_method).strip(),
                (str(note).strip() if note and str(note).strip() else None),
                _now(),
            ),
        )
        return int(cursor.lastrowid)


def update_expense(
    expense_id: int,
    amount: Any,
    date: str,
    category: str,
    description: str,
    payment_method: str,
    note: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> bool:
    """Met à jour une dépense existante. Renvoie ``True`` si modifiée."""
    value = quantize_money(amount)
    with connect(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE expenses
               SET amount = ?, date = ?, category = ?, description = ?,
                   payment_method = ?, note = ?, updated_at = ?
             WHERE id = ?
            """,
            (
                float(value),
                str(date),
                str(category).strip(),
                str(description).strip(),
                str(payment_method).strip(),
                (str(note).strip() if note and str(note).strip() else None),
                _now(),
                int(expense_id),
            ),
        )
        return cursor.rowcount > 0


def delete_expense(expense_id: int, db_path: Optional[Path] = None) -> bool:
    """Supprime une dépense. Renvoie ``True`` si une ligne a été supprimée."""
    with connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM expenses WHERE id = ?", (int(expense_id),))
        return cursor.rowcount > 0


def get_expense(expense_id: int, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Détail d'une dépense (``None`` si introuvable)."""
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM expenses WHERE id = ?", (int(expense_id),)).fetchone()
        return _row_to_dict(row)


def expense_exists(expense_id: int, db_path: Optional[Path] = None) -> bool:
    """Indique si une dépense existe."""
    with connect(db_path) as conn:
        row = conn.execute("SELECT 1 FROM expenses WHERE id = ?", (int(expense_id),)).fetchone()
        return row is not None


def count_expenses(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    category: Optional[str] = None,
    payment_method: Optional[str] = None,
    search: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> int:
    """Nombre de dépenses correspondant aux filtres."""
    clauses, params = _build_filters(start_date, end_date, category, payment_method, search)
    sql = "SELECT COUNT(*) AS total FROM expenses"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    with connect(db_path) as conn:
        row = conn.execute(sql, tuple(params)).fetchone()
        return int(row["total"]) if row else 0


def _build_filters(
    start_date: Optional[str],
    end_date: Optional[str],
    category: Optional[str],
    payment_method: Optional[str],
    search: Optional[str],
) -> Tuple[List[str], List[Any]]:
    """Construit la clause WHERE + les paramètres (requête paramétrée)."""
    clauses: List[str] = []
    params: List[Any] = []
    if start_date:
        clauses.append("date >= ?")
        params.append(str(start_date))
    if end_date:
        clauses.append("date <= ?")
        params.append(str(end_date))
    if category and str(category).strip() and str(category).strip() != "Toutes":
        clauses.append("category = ?")
        params.append(str(category).strip())
    if payment_method and str(payment_method).strip() and str(payment_method).strip() != "Tous":
        clauses.append("payment_method = ?")
        params.append(str(payment_method).strip())
    if search and str(search).strip():
        clauses.append("(description LIKE ? OR note LIKE ? OR category LIKE ?)")
        like = f"%{str(search).strip()}%"
        params.extend([like, like, like])
    return clauses, params


def get_expenses(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    category: Optional[str] = None,
    payment_method: Optional[str] = None,
    search: Optional[str] = None,
    order_by: str = "date",
    order_dir: str = "DESC",
    limit: Optional[int] = None,
    offset: Optional[int] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Liste de dépenses filtrée, triée et paginée.

    ``order_by`` est validé contre une liste blanche : aucune valeur
    utilisateur n'est concaténée telle quelle dans le SQL.
    """
    sort_column = order_by if order_by in _SORTABLE_COLUMNS else "date"
    sort_dir = "ASC" if str(order_dir).upper() == "ASC" else "DESC"
    clauses, params = _build_filters(start_date, end_date, category, payment_method, search)

    sql = """
        SELECT id, amount, date, category, description, payment_method, note, created_at
          FROM expenses
    """
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += f" ORDER BY {sort_column} {sort_dir}, id {sort_dir}"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    if offset is not None:
        sql += " OFFSET ?"
        params.append(int(offset))

    with connect(db_path) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
        return _rows_to_dicts(rows)


def get_all_expenses(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Toutes les dépenses triées par date décroisscente."""
    return get_expenses(order_by="date", order_dir="DESC", db_path=db_path)


def get_date_limits(db_path: Optional[Path] = None) -> Tuple[Optional[str], Optional[str]]:
    """Dates minimale et maximale présentes en base (``None`` si base vide)."""
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT MIN(date) AS first_date, MAX(date) AS last_date FROM expenses"
        ).fetchone()
        if not row or row["first_date"] is None:
            return None, None
        return row["first_date"], row["last_date"]


def total_amount(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    category: Optional[str] = None,
    payment_method: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Decimal:
    """Somme exacte (``Decimal``) des montants filtrés."""
    clauses, params = _build_filters(start_date, end_date, category, payment_method, None)
    sql = "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    with connect(db_path) as conn:
        row = conn.execute(sql, tuple(params)).fetchone()
        raw = row["total"] if row else 0
    return safe_sum([raw])


def totals_by_category(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Totaux par catégorie, du plus élevé au plus faible."""
    clauses, params = _build_filters(start_date, end_date, None, None, None)
    sql = """
        SELECT category,
               COUNT(*) AS transactions,
               SUM(amount) AS total
          FROM expenses
    """
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " GROUP BY category ORDER BY total DESC"
    with connect(db_path) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    out = []
    for row in rows:
        out.append(
            {
                "category": row["category"],
                "transactions": int(row["transactions"]),
                "total": quantize_money(row["total"]),
            }
        )
    return out


def totals_by_payment_method(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Totaux par mode de paiement."""
    clauses, params = _build_filters(start_date, end_date, None, None, None)
    sql = """
        SELECT payment_method,
               COUNT(*) AS transactions,
               SUM(amount) AS total
          FROM expenses
    """
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " GROUP BY payment_method ORDER BY total DESC"
    with connect(db_path) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [
        {
            "payment_method": row["payment_method"],
            "transactions": int(row["transactions"]),
            "total": quantize_money(row["total"]),
        }
        for row in rows
    ]


def totals_by_month(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Évolution mensuelle (année, mois, total, nombre de transactions)."""
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT strftime('%Y', date) AS year,
                   strftime('%m', date) AS month,
                   COUNT(*) AS transactions,
                   SUM(amount) AS total
              FROM expenses
             GROUP BY year, month
             ORDER BY year ASC, month ASC
            """
        ).fetchall()
    return [
        {
            "year": int(row["year"]),
            "month": int(row["month"]),
            "transactions": int(row["transactions"]),
            "total": quantize_money(row["total"]),
        }
        for row in rows
    ]


def daily_totals(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Évolution jour par jour sur une période."""
    clauses, params = _build_filters(start_date, end_date, None, None, None)
    sql = """
        SELECT date,
               COUNT(*) AS transactions,
               SUM(amount) AS total
          FROM expenses
    """
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " GROUP BY date ORDER BY date ASC"
    with connect(db_path) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [
        {
            "date": row["date"],
            "transactions": int(row["transactions"]),
            "total": quantize_money(row["total"]),
        }
        for row in rows
    ]


def largest_expense(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Dépense la plus élevée de la période (``None`` si période vide)."""
    expenses = get_expenses(
        start_date=start_date,
        end_date=end_date,
        order_by="amount",
        order_dir="DESC",
        limit=1,
        db_path=db_path,
    )
    return expenses[0] if expenses else None


# ---------------------------------------------------------------------------
# Repository : budgets
# ---------------------------------------------------------------------------


def set_budget(
    category: str,
    amount: Any,
    month: int,
    year: int,
    db_path: Optional[Path] = None,
) -> None:
    """Crée ou met à jour le budget d'une catégorie pour un mois donné."""
    value = quantize_money(amount)
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO budgets (category, amount, month, year, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(category, month, year)
            DO UPDATE SET amount = excluded.amount, updated_at = ?
            """,
            (
                str(category).strip(),
                float(value),
                int(month),
                int(year),
                _now(),
                _now(),
            ),
        )


def delete_budget(
    category: str,
    month: int,
    year: int,
    db_path: Optional[Path] = None,
) -> bool:
    """Supprime un budget. Renvoie ``True`` si une ligne a été supprimée."""
    with connect(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM budgets WHERE category = ? AND month = ? AND year = ?",
            (str(category).strip(), int(month), int(year)),
        )
        return cursor.rowcount > 0


def get_budget(
    category: str,
    month: int,
    year: int,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Budget d'une catégorie pour un mois (``None`` si non défini)."""
    with connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM budgets
             WHERE category = ? AND month = ? AND year = ?
            """,
            (str(category).strip(), int(month), int(year)),
        ).fetchone()
        return _row_to_dict(row)


def get_budgets(
    month: int,
    year: int,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Tous les budgets définis pour un mois donné."""
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM budgets
             WHERE month = ? AND year = ?
             ORDER BY CASE WHEN category = ? THEN 0 ELSE 1 END, category ASC
            """,
            (int(month), int(year), GLOBAL_BUDGET_CATEGORY),
        ).fetchall()
    return _rows_to_dicts(rows)


def get_budgets_map(
    month: int,
    year: int,
    db_path: Optional[Path] = None,
) -> Dict[str, Decimal]:
    """Dictionnaire ``catégorie -> montant`` des budgets du mois."""
    return {
        row["category"]: quantize_money(row["amount"])
        for row in get_budgets(month, year, db_path=db_path)
    }


# ---------------------------------------------------------------------------
# Repository : settings
# ---------------------------------------------------------------------------


def get_settings(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Réglages de l'application (créés au premier appel si besoin)."""
    init_db(db_path)
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        if row is None:  # sécurité : la ligne doit toujours exister
            conn.execute(
                """
                INSERT INTO settings (id, currency, default_budget, custom_categories, created_at)
                VALUES (1, ?, 0, '[]', ?)
                """,
                (DEFAULT_CURRENCY, _now()),
            )
            row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
    return _row_to_dict(row)


def update_settings(
    db_path: Optional[Path] = None,
    currency: Optional[str] = None,
    default_budget: Optional[Any] = None,
    custom_categories: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Met à jour un ou plusieurs réglages et renvoie l'état final."""
    current = get_settings(db_path)

    new_currency = (currency or current["currency"] or DEFAULT_CURRENCY).upper()
    if default_budget is None:
        new_default = quantize_money(current["default_budget"] or 0)
    else:
        new_default = quantize_money(default_budget)
    if custom_categories is None:
        new_categories = current["custom_categories"] or "[]"
    else:
        import json

        new_categories = json.dumps(list(dict.fromkeys(str(c).strip() for c in custom_categories)))

    with connect(db_path) as conn:
        conn.execute(
            """
            UPDATE settings
               SET currency = ?, default_budget = ?, custom_categories = ?, updated_at = ?
             WHERE id = 1
            """,
            (new_currency, float(new_default), new_categories, _now()),
        )
    return get_settings(db_path)


# ---------------------------------------------------------------------------
# Sauvegarde / restauration / intégrité
# ---------------------------------------------------------------------------


def backup_database(
    dest_path: Optional[Path] = None,
    db_path: Optional[Path] = None,
) -> Path:
    """Crée une sauvegarde cohérente de la base (API ``backup`` de SQLite)."""
    source = Path(db_path) if db_path else get_db_path()
    if dest_path is None:
        get_backups_dir().mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest_path = get_backups_dir() / f"expenses_backup_{stamp}.db"
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    source_conn = sqlite3.connect(str(source))
    try:
        dest_conn = sqlite3.connect(str(dest_path))
        try:
            source_conn.backup(dest_conn)
            dest_conn.commit()
        finally:
            dest_conn.close()
    finally:
        source_conn.close()
    return dest_path


def validate_database_file(path: Path) -> Tuple[bool, str]:
    """Vérifie qu'un fichier est une base Expense Tracker valide."""
    path = Path(path)
    if not path.exists():
        return False, "Le fichier sélectionné est introuvable."
    if path.stat().st_size == 0:
        return False, "Le fichier sélectionné est vide."
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        return False, f"Fichier illisible : {exc}"
    try:
        conn.row_factory = sqlite3.Row
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        missing = {"expenses", "budgets", "settings"} - tables
        if missing:
            return False, (
                "Ce fichier n'est pas une sauvegarde Expense Tracker "
                f"(tables manquantes : {', '.join(sorted(missing))})."
            )
        for table in ("expenses", "budgets", "settings"):
            conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
    except sqlite3.Error as exc:
        return False, f"Base de données corrompue ou incompatible : {exc}"
    finally:
        conn.close()
    return True, "Sauvegarde valide."


def restore_database(source_path: Path, db_path: Optional[Path] = None) -> None:
    """Remplace la base active par une sauvegarde validée.

    Une copie de sécurité de la base actuelle est créée avant l'opération.
    """
    target = Path(db_path) if db_path else get_db_path()
    source = Path(source_path)
    ok, message = validate_database_file(source)
    if not ok:
        raise ValueError(message)

    if target.exists() and target.stat().st_size > 0:
        get_backups_dir().mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safety = get_backups_dir() / f"avant_restauration_{stamp}.db"
        shutil.copyfile(target, safety)

    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(target.suffix + ".restore")
    shutil.copyfile(source, temp)
    try:
        # Vérifie que la copie est bien lisible avant de basculer.
        ok, message = validate_database_file(temp)
        if not ok:
            raise ValueError(message)
        temp.replace(target)
    finally:
        if temp.exists():
            temp.unlink(missing_ok=True)


def list_backups() -> List[Dict[str, Any]]:
    """Sauvegardes disponibles, de la plus récente à la plus ancienne."""
    directory = get_backups_dir()
    if not directory.exists():
        return []
    out: List[Dict[str, Any]] = []
    for path in sorted(directory.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
        stat = path.stat()
        out.append(
            {
                "name": path.name,
                "path": path,
                "size": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime),
            }
        )
    return out


def db_stats(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Statistiques techniques de la base (pour la page Paramètres)."""
    path = Path(db_path) if db_path else get_db_path()
    init_db(db_path)
    stats: Dict[str, Any] = {
        "path": str(path),
        "exists": path.exists(),
        "size": path.stat().st_size if path.exists() else 0,
        "expenses": count_expenses(db_path=db_path),
        "budgets": len(get_budgets(1, 2000, db_path=db_path)),
        "backups": len(list_backups()),
    }
    first, last = get_date_limits(db_path=db_path)
    stats["first_date"] = first
    stats["last_date"] = last
    return stats
