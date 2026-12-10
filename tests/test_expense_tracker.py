"""
tests/test_expense_tracker.py — Tests automatisés de Expense Tracker.

Couverture :
    - validation des saisies (montants, dates, champs obligatoires) ;
    - ajout / modification / suppression de dépenses ;
    - calcul des totaux, moyennes et agrégations ;
    - gestion des budgets (seuils 75 / 90 / 100 %, jamais de reste négatif) ;
    - statistiques et graphiques sur données réelles ;
    - réglages (devise, catégories, budget par défaut) ;
    - sauvegarde / restauration / intégrité de la base ;
    - export CSV.

Les tests utilisent une base temporaire (variable d'environnement
``EXPENSE_TRACKER_DB``) : la base de production n'est jamais touchée.
"""

from __future__ import annotations

import csv
import io
import os
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

# Le projet doit être importable quel que soit le répertoire d'exécution.
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# La base temporaire doit être définie AVANT tout appel aux fonctions de database.
# Les sauvegardes et exports sont eux aussi redirigés hors du projet.
TEST_ROOT = BASE_DIR / "tests" / "_tmp"
TEST_ROOT.mkdir(parents=True, exist_ok=True)
TEST_DB_DIR = TEST_ROOT
TEST_DB = TEST_DB_DIR / "test_expenses.db"
os.environ["EXPENSE_TRACKER_DB"] = str(TEST_DB)
os.environ["EXPENSE_TRACKER_DATA_ROOT"] = str(TEST_ROOT)

import analytics  # noqa: E402
import budgets as budgets_module  # noqa: E402
import dashboard  # noqa: E402
import database as db  # noqa: E402
import expenses as expenses_module  # noqa: E402
import history as history_module  # noqa: E402
import settings as settings_module  # noqa: E402
from utils import (  # noqa: E402
    APP_NAME,
    CURRENCIES,
    DEFAULT_CATEGORIES,
    MONTHS_FR,
    Period,
    format_amount_short,
    format_money,
    build_csv,
    html_block,
    month_bounds,
    quantize_money,
    resolve_period,
    safe_divide,
    safe_ratio,
    safe_sum,
    validate_budget,
    validate_category_name,
    validate_expense_form,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session", autouse=True)
def database_lifecycle():
    """Crée la base de test une seule fois, puis nettoie le dossier de test."""
    db.init_db()
    yield
    import shutil

    shutil.rmtree(TEST_ROOT, ignore_errors=True)


def _reset_database() -> None:
    """Vide les tables (une seule connexion, plus rapide)."""
    with db.connect() as conn:
        conn.executescript(db.SCHEMA_SQL)
        conn.execute("DELETE FROM expenses")
        conn.execute("DELETE FROM budgets")
        conn.execute("DELETE FROM settings")
        conn.execute("DELETE FROM sqlite_sequence")
        conn.execute(
            """
            INSERT INTO settings (id, currency, default_budget, custom_categories, created_at)
            VALUES (1, 'XOF', 0, '[]', datetime('now'))
            """
        )


@pytest.fixture(autouse=True)
def fresh_database():
    """Base vierge avant chaque test."""
    _reset_database()
    yield


def _today() -> date:
    return date.today()


def _month(year: int, month: int) -> date:
    """15 du mois demandé."""
    return date(year, month, 15)


def seed_expenses() -> None:
    """Jeu de données de test reproductible (mois courant + précédent)."""
    today = _today()
    prev_year, prev_month = (
        (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
    )

    # Ce mois : 3 dépenses
    db.add_expense(20000, _month(today.year, today.month).isoformat(), "Alimentation",
                   "Courses hebdomadaires", "Espèces", "marché du coin")
    db.add_expense(5000, _month(today.year, today.month).isoformat(), "Transport",
                   "Carburant taxi", "Mobile Money")
    db.add_expense(150000, _month(today.year, today.month).isoformat(), "Logement",
                   "Loyer du mois", "Virement bancaire", "échéance 05")
    # Mois précédent : 2 dépenses
    db.add_expense(12000, _month(prev_year, prev_month).isoformat(), "Alimentation",
                   "Réapprovisionnement", "Carte bancaire")
    db.add_expense(8000, _month(prev_year, prev_month).isoformat(), "Santé",
                   "Consultation", "Espèces")


# ---------------------------------------------------------------------------
# 1. Utilitaires monétaires et formats
# ---------------------------------------------------------------------------


class TestMoneyFormatting:
    def test_quantize(self):
        assert quantize_money(10.126) == Decimal("10.13")
        assert quantize_money("1250") == Decimal("1250.00")

    def test_safe_sum_is_exact(self):
        # 0.1 + 0.2 avec des flottants donne 0.30000000000000004
        assert safe_sum([0.1, 0.2]) == Decimal("0.30")
        assert safe_sum([1, 2, 3]) == Decimal("6.00")

    def test_safe_ratio_no_division_by_zero(self):
        assert safe_ratio(10, 0) == 0.0
        assert safe_ratio(5, 10) == 0.5

    def test_format_money_xof(self):
        assert format_money(12500, "XOF") == "12\u00a0500\u00a0F\u00a0CFA"
        assert format_money(0, "XOF") == "0\u00a0F\u00a0CFA"

    def test_format_money_eur(self):
        assert format_money(1234.5, "EUR") == "1\u00a0234,50\u00a0€"

    def test_format_money_short(self):
        assert format_amount_short(1250000, "XOF") == "1,3\u00a0M\u00a0F\u00a0CFA"
        assert format_amount_short(15000, "XOF") == "15,0\u00a0k\u00a0F\u00a0CFA"

    def test_unknown_currency_falls_back_to_xof(self):
        assert format_money(1000, "ZZZ") == format_money(1000, "XOF")


# ---------------------------------------------------------------------------
# 2. Validation des saisies
# ---------------------------------------------------------------------------


class TestValidation:
    def test_valid_expense(self):
        errors = validate_expense_form(1000, _today(), "Alimentation", "Courses", "Espèces")
        assert errors == []

    def test_negative_amount_rejected(self):
        errors = validate_expense_form(-50, _today(), "Alimentation", "Courses", "Espèces")
        assert any("montant" in e.lower() for e in errors)

    def test_zero_amount_rejected(self):
        errors = validate_expense_form(0, _today(), "Alimentation", "Courses", "Espèces")
        assert errors

    def test_text_amount_rejected(self):
        errors = validate_expense_form("abc", _today(), "Alimentation", "Courses", "Espèces")
        assert errors

    def test_missing_amount_rejected(self):
        errors = validate_expense_form(None, _today(), "Alimentation", "Courses", "Espèces")
        assert any("montant" in e.lower() for e in errors)

    def test_empty_description_rejected(self):
        errors = validate_expense_form(1000, _today(), "Alimentation", "   ", "Espèces")
        assert any("description" in e.lower() for e in errors)

    def test_empty_category_rejected(self):
        errors = validate_expense_form(1000, _today(), "", "Courses", "Espèces")
        assert any("catégorie" in e.lower() for e in errors)

    def test_empty_payment_method_rejected(self):
        errors = validate_expense_form(1000, _today(), "Alimentation", "Courses", "")
        assert any("paiement" in e.lower() for e in errors)

    def test_future_date_rejected(self):
        errors = validate_expense_form(
            1000, _today() + timedelta(days=5), "Alimentation", "Courses", "Espèces"
        )
        assert any("futur" in e.lower() for e in errors)

    def test_invalid_date_string_rejected(self):
        errors = validate_expense_form(1000, "31/02/2026", "Alimentation", "Courses", "Espèces")
        assert any("invalide" in e.lower() for e in errors)

    def test_too_old_date_rejected(self):
        errors = validate_expense_form(1000, date(1950, 1, 1), "Alimentation", "Courses", "Espèces")
        assert errors

    def test_optional_note_accepted(self):
        errors = validate_expense_form(1000, _today(), "Alimentation", "Courses", "Espèces", None)
        assert errors == []

    def test_budget_validation(self):
        assert validate_budget(50000) == []
        assert validate_budget(0) == []
        assert validate_budget(-10)
        assert validate_budget("abc")

    def test_category_name_validation(self):
        assert validate_category_name("Épargne") == []
        assert validate_category_name("")
        assert validate_category_name("A")
        assert validate_category_name("x" * 50)


# ---------------------------------------------------------------------------
# 3. Base de données : ajout, modification, suppression
# ---------------------------------------------------------------------------


class TestExpenseCrud:
    def test_add_expense(self):
        expense_id = db.add_expense(20000, _today().isoformat(), "Alimentation", "Courses", "Espèces")
        assert expense_id > 0
        expense = db.get_expense(expense_id)
        assert expense is not None
        assert expense["category"] == "Alimentation"
        assert expense["date"] == _today().isoformat()

    def test_update_expense(self):
        expense_id = db.add_expense(1000, _today().isoformat(), "Transport", "Taxi", "Espèces")
        assert db.update_expense(expense_id, 2500, _today().isoformat(), "Transport",
                                 "Taxi + bagage", "Mobile Money", "note test")
        updated = db.get_expense(expense_id)
        assert quantize_money(updated["amount"]) == Decimal("2500.00")
        assert updated["payment_method"] == "Mobile Money"
        assert updated["note"] == "note test"
        assert updated["updated_at"] is not None

    def test_delete_expense(self):
        expense_id = db.add_expense(1000, _today().isoformat(), "Transport", "Taxi", "Espèces")
        assert db.delete_expense(expense_id) is True
        assert db.get_expense(expense_id) is None
        assert db.delete_expense(expense_id) is False

    def test_delete_unknown_expense_is_safe(self):
        assert db.delete_expense(999999) is False

    def test_persistence_between_connections(self):
        expense_id = db.add_expense(7500, _today().isoformat(), "Santé", "Pharmacie", "Espèces")
        # Nouvelle connexion implicite : la donnée doit toujours exister.
        assert db.expense_exists(expense_id)
        assert db.count_expenses() == 1

    def test_count_and_filters(self):
        seed_expenses()
        today = _today()
        assert db.count_expenses() == 5
        assert db.count_expenses(category="Alimentation") == 2
        assert db.count_expenses(payment_method="Espèces") == 2
        start, end = month_bounds(today.year, today.month)
        assert db.count_expenses(start.isoformat(), end.isoformat()) == 3

    def test_search(self):
        seed_expenses()
        assert len(db.get_expenses(search="Loyer")) == 1
        # SQLite LIKE est insensible à la casse pour les caractères ASCII
        assert len(db.get_expenses(search="loyer")) == 1
        assert len(db.get_expenses(search="zzz-inconnu")) == 0
        # La recherche couvre aussi la note
        assert len(db.get_expenses(search="marché")) == 1

    def test_order_and_pagination(self):
        seed_expenses()
        page1 = db.get_expenses(order_by="date", order_dir="DESC", limit=2, offset=0)
        page2 = db.get_expenses(order_by="date", order_dir="DESC", limit=2, offset=2)
        assert len(page1) == 2 and len(page2) == 2
        ids = {e["id"] for e in page1} & {e["id"] for e in page2}
        assert ids == set()

    def test_invalid_sort_column_is_ignored(self):
        seed_expenses()
        # Une colonne inconnue ne doit pas casser la requête (retour au tri par date).
        assert db.get_expenses(order_by="id; DROP TABLE expenses", order_dir="DESC")

    def test_date_limits_on_empty_db(self):
        assert db.get_date_limits() == (None, None)


# ---------------------------------------------------------------------------
# 4. Totaux, agrégations et statistiques
# ---------------------------------------------------------------------------


class TestTotalsAndStats:
    def test_total_amount(self):
        seed_expenses()
        assert db.total_amount() == Decimal("195000.00")

    def test_totals_by_category(self):
        seed_expenses()
        totals = {t["category"]: t["total"] for t in db.totals_by_category()}
        assert totals["Alimentation"] == Decimal("32000.00")
        assert totals["Logement"] == Decimal("150000.00")
        # Tri décroissant garanti
        ordered = [t["category"] for t in db.totals_by_category()]
        assert ordered[0] == "Logement"

    def test_totals_by_month(self):
        seed_expenses()
        monthly = db.totals_by_month()
        assert len(monthly) == 2
        assert sum(m["total"] for m in monthly) == Decimal("195000.00")

    def test_daily_totals(self):
        db.add_expense(1000, _today().isoformat(), "Autres", "Test", "Espèces")
        db.add_expense(2000, _today().isoformat(), "Autres", "Test 2", "Espèces")
        daily = db.daily_totals(_today().isoformat(), _today().isoformat())
        assert len(daily) == 1
        assert daily[0]["total"] == Decimal("3000.00")
        assert daily[0]["transactions"] == 2

    def test_empty_database_stats(self):
        assert db.total_amount() == Decimal("0")
        assert db.totals_by_category() == []
        assert db.totals_by_month() == []
        assert db.largest_expense() is None

    def test_analytics_summary_on_empty_db(self):
        summary = analytics.analytics_summary(None, None, "XOF")
        assert summary["count"] == 0
        assert summary["total"] == Decimal("0")
        assert summary["median"] == Decimal("0")
        assert summary["max_expense"] is None

    def test_analytics_summary_values(self):
        seed_expenses()
        today = _today()
        start, end = month_bounds(today.year, today.month)
        summary = analytics.analytics_summary(start.isoformat(), end.isoformat(), "XOF")
        assert summary["count"] == 3
        assert summary["total"] == Decimal("175000.00")
        assert summary["average"] == Decimal("58333.33")
        assert summary["median"] == Decimal("20000.00")
        assert summary["max_expense"] == Decimal("150000.00")
        assert summary["min_expense"] == Decimal("5000.00")

    def test_median_even_count(self):
        for amount in (10, 20, 30, 40):
            db.add_expense(amount, _today().isoformat(), "Autres", f"T{amount}", "Espèces")
        start, end = month_bounds(_today().year, _today().month)
        summary = analytics.analytics_summary(start.isoformat(), end.isoformat(), "XOF")
        assert summary["median"] == Decimal("25.00")

    def test_dashboard_metrics_empty_db(self):
        metrics = dashboard.dashboard_metrics(resolve_period("Ce mois-ci"))
        assert metrics["empty"] is True
        assert metrics["total"] == Decimal("0")
        assert metrics["count"] == 0
        assert metrics["top_category"] is None
        # Aucun budget inventé
        assert metrics["budget"] == Decimal("0")

    def test_dashboard_metrics_with_data(self):
        seed_expenses()
        db.update_settings(default_budget=250000)
        metrics = dashboard.dashboard_metrics(resolve_period("Ce mois-ci"))
        assert metrics["empty"] is False
        assert metrics["total"] == Decimal("175000.00")
        assert metrics["count"] == 3
        assert metrics["top_category"] == "Logement"
        assert metrics["budget"] == Decimal("250000.00")
        assert metrics["remaining"] == Decimal("75000.00")
        assert metrics["budget_percent"] == pytest.approx(70.0)

    def test_dashboard_daily_average(self):
        db.add_expense(30000, _today().isoformat(), "Autres", "Test", "Espèces")
        metrics = dashboard.dashboard_metrics(resolve_period("Ce mois-ci"))
        assert metrics["daily_average"] == Decimal(safe_divide(30000, metrics["days"]))

    def test_period_resolution(self):
        today = _today()
        period = resolve_period("Ce mois-ci")
        assert period.start == date(today.year, today.month, 1)
        assert period.end == month_bounds(today.year, today.month)[1]
        assert period.days >= 28

        prev = resolve_period("Le mois précédent")
        if today.month == 1:
            assert (prev.start.year, prev.start.month) == (today.year - 1, 12)
        else:
            assert (prev.start.year, prev.start.month) == (today.year, today.month - 1)

        year_period = resolve_period("Cette année")
        assert year_period.start == date(today.year, 1, 1)
        assert year_period.end == date(today.year, 12, 31)
        assert len(year_period.months()) == 12

        whole = resolve_period("Toute la période")
        assert whole.start is None and whole.end is None

        custom = resolve_period("Personnalisée", date(2026, 1, 10), date(2026, 1, 5))
        assert custom.start == date(2026, 1, 5)  # bornes inversées corrigées
        assert custom.end == date(2026, 1, 10)

    def test_no_month_without_data(self):
        """Un mois sans dépense ne doit jamais apparaître dans les totaux."""
        db.add_expense(1000, _today().isoformat(), "Autres", "Test", "Espèces")
        monthly = db.totals_by_month()
        assert len(monthly) == 1


# ---------------------------------------------------------------------------
# 5. Budgets
# ---------------------------------------------------------------------------


class TestBudgets:
    def test_set_and_get_budget(self):
        today = _today()
        db.set_budget("Alimentation", 50000, today.month, today.year)
        budget = db.get_budget("Alimentation", today.month, today.year)
        assert budget is not None
        assert quantize_money(budget["amount"]) == Decimal("50000.00")

    def test_update_budget_same_month(self):
        today = _today()
        db.set_budget("Alimentation", 50000, today.month, today.year)
        db.set_budget("Alimentation", 60000, today.month, today.year)
        budgets = db.get_budgets(today.month, today.year)
        assert len([b for b in budgets if b["category"] == "Alimentation"]) == 1
        assert quantize_money(db.get_budget("Alimentation", today.month, today.year)["amount"]) == Decimal("60000.00")

    def test_delete_budget(self):
        today = _today()
        db.set_budget("Transport", 10000, today.month, today.year)
        assert db.delete_budget("Transport", today.month, today.year) is True
        assert db.get_budget("Transport", today.month, today.year) is None

    def test_global_budget_separated_from_categories(self):
        today = _today()
        db.set_budget(db.GLOBAL_BUDGET_CATEGORY, 200000, today.month, today.year)
        db.set_budget("Alimentation", 50000, today.month, today.year)
        report = budgets_module.month_budget_report(today.year, today.month, "XOF")
        assert report["global"].budget == Decimal("200000.00")
        categories = {l["category"]: l for l in report["lines"]}
        assert db.GLOBAL_BUDGET_CATEGORY not in categories

    def test_thresholds_75_90_100(self):
        # 75 %
        status = budgets_module.compute_budget_status("Test", 1000, 750)
        assert status.state == "warning" and status.remaining == Decimal("250.00")
        # 90 %
        status = budgets_module.compute_budget_status("Test", 1000, 900)
        assert status.state == "danger" and status.remaining == Decimal("100.00")
        # 100 %
        status = budgets_module.compute_budget_status("Test", 1000, 1000)
        assert status.state == "exceeded" and status.remaining == Decimal("0")
        # > 100 %
        status = budgets_module.compute_budget_status("Test", 1000, 1200)
        assert status.state == "exceeded"
        assert status.overrun == Decimal("200.00")

    def test_remaining_never_negative(self):
        status = budgets_module.compute_budget_status("Test", 100, 5000)
        assert status.remaining == Decimal("0")
        assert status.overrun == Decimal("4900.00")
        assert status.percent == pytest.approx(5000.0)
        assert status.bar_percent == 100.0  # barre bornée

    def test_zero_budget_is_none_state(self):
        status = budgets_module.compute_budget_status("Test", 0, 500)
        assert status.state == "none"
        assert status.is_defined is False
        assert status.remaining == Decimal("0")

    def test_budget_report_uses_default_when_unset(self):
        today = _today()
        db.update_settings(default_budget=180000)
        report = budgets_module.month_budget_report(today.year, today.month, "XOF")
        assert report["global"].budget == Decimal("180000.00")
        assert report["global_source"] == "budget par défaut"

    def test_budget_report_specific_wins(self):
        today = _today()
        db.update_settings(default_budget=180000)
        db.set_budget(db.GLOBAL_BUDGET_CATEGORY, 90000, today.month, today.year)
        report = budgets_module.month_budget_report(today.year, today.month, "XOF")
        assert report["global"].budget == Decimal("90000.00")
        assert report["global_source"] == "défini pour ce mois"

    def test_budget_report_spent(self):
        today = _today()
        db.set_budget(db.GLOBAL_BUDGET_CATEGORY, 200000, today.month, today.year)
        db.add_expense(50000, _today().isoformat(), "Alimentation", "Courses", "Espèces")
        report = budgets_module.month_budget_report(today.year, today.month, "XOF")
        assert report["global"].spent == Decimal("50000.00")
        assert report["global"].percent == pytest.approx(25.0)
        assert report["global"].state == "ok"


# ---------------------------------------------------------------------------
# 6. Réglages, catégories, sauvegarde / restauration
# ---------------------------------------------------------------------------


class TestSettings:
    def test_default_currency_is_xof(self):
        settings = db.get_settings()
        assert settings["currency"] == "XOF"
        assert settings["default_budget"] == 0

    def test_change_currency(self):
        db.update_settings(currency="EUR")
        assert db.get_settings()["currency"] == "EUR"
        assert format_money(100, db.get_settings()["currency"]).endswith("€")

    def test_all_currencies_are_formattable(self):
        for code, config in CURRENCIES.items():
            text = format_money(123456, code)
            assert config["symbol"] in text or config["symbol"] == code

    def test_custom_categories(self):
        ok, message = settings_module.add_custom_category("Épargne")
        assert ok is True
        custom = settings_module.get_custom_categories()
        assert "Épargne" in custom

        ok, _ = settings_module.add_custom_category("Épargne")
        assert ok is False  # doublon refusé

        ok, _ = settings_module.add_custom_category("Alimentation")
        assert ok is False  # catégorie par défaut protégée

        ok, _ = settings_module.add_custom_category("")
        assert ok is False

    def test_custom_category_in_expense_list(self):
        settings_module.add_custom_category("Animaux")
        names = expenses_module.available_categories()
        assert names[-1] == "Animaux"
        assert len(names) == len(DEFAULT_CATEGORIES) + 1

    def test_remove_custom_category_blocked_by_usage(self):
        settings_module.add_custom_category("Animaux")
        db.add_expense(5000, _today().isoformat(), "Animaux", "Croquettes", "Espèces")
        ok, message = settings_module.remove_custom_category("Animaux")
        assert ok is False
        assert "utilisent encore" in message

    def test_remove_custom_category_when_unused(self):
        settings_module.add_custom_category("Animaux")
        ok, _ = settings_module.remove_custom_category("Animaux")
        assert ok is True
        assert "Animaux" not in settings_module.get_custom_categories()

    def test_expense_business_layer_success(self):
        result = expenses_module.create_expense(
            15000, _today(), "Alimentation", "Marché", "Mobile Money", None
        )
        assert result.success is True
        assert result.expense_id is not None
        assert db.count_expenses() == 1

    def test_expense_business_layer_rejects_invalid(self):
        result = expenses_module.create_expense(
            -100, _today(), "Alimentation", "Marché", "Mobile Money"
        )
        assert result.success is False
        assert "montant" in result.message.lower()

    def test_expense_business_layer_rejects_unknown_category(self):
        result = expenses_module.create_expense(
            100, _today(), "Catégorie inexistante", "Test", "Espèces"
        )
        assert result.success is False

    def test_modify_expense_unknown_id(self):
        result = expenses_module.modify_expense(
            99999, 100, _today(), "Autres", "Test", "Espèces"
        )
        assert result.success is False
        assert "n'existe plus" in result.message

    def test_remove_expense(self):
        expense_id = db.add_expense(1000, _today().isoformat(), "Autres", "Test", "Espèces")
        result = expenses_module.remove_expense(expense_id)
        assert result.success is True
        assert db.count_expenses() == 0

    def test_backup_and_restore(self):
        seed_expenses()
        ok, message, path = settings_module.create_backup()
        assert ok is True and path is not None and path.exists()

        # On modifie les données, puis on restaure la sauvegarde.
        db.delete_expense(db.get_expenses()[0]["id"])
        assert db.count_expenses() == 4

        ok, message = settings_module.prepare_restore(path)
        assert ok is True
        st_state = {settings_module.PENDING_RESTORE: str(path)}
        original = dict(_snapshot_session())
        try:
            _snapshot_session().update(st_state)
            ok, message = settings_module.confirm_restore()
        finally:
            _restore_session(original)
        assert ok is True
        assert db.count_expenses() == 5

    def test_restore_rejects_invalid_file(self):
        bogus = TEST_DB_DIR / "bogus.db"
        bogus.write_bytes(b"ceci n'est pas une base sqlite")
        ok, message = db.validate_database_file(bogus)
        assert ok is False
        assert "n'est pas une sauvegarde" in message or "corrompue" in message

    def test_restore_rejects_empty_file(self):
        empty = TEST_DB_DIR / "empty.db"
        empty.write_bytes(b"")
        ok, message = db.validate_database_file(empty)
        assert ok is False

    def test_restore_rejects_missing_tables(self):
        import sqlite3

        partial = TEST_DB_DIR / "partial.db"
        if partial.exists():
            partial.unlink()
        conn = sqlite3.connect(str(partial))
        conn.execute("CREATE TABLE autre (id INTEGER)")
        conn.commit()
        conn.close()
        ok, message = db.validate_database_file(partial)
        assert ok is False
        assert "tables manquantes" in message

    def test_db_stats(self):
        seed_expenses()
        stats = db.db_stats()
        assert stats["expenses"] == 5
        assert stats["size"] > 0
        assert stats["first_date"] is not None


def _snapshot_session():
    """Accès neutre à ``st.session_state`` (indisponible hors runtime Streamlit)."""
    try:
        import streamlit as st

        return st.session_state
    except Exception:  # pragma: no cover
        return {}


def _restore_session(original) -> None:
    try:
        import streamlit as st

        st.session_state.clear()
        st.session_state.update(original)
    except Exception:  # pragma: no cover
        pass


# ---------------------------------------------------------------------------
# 7. Export CSV
# ---------------------------------------------------------------------------


class TestExport:
    def test_csv_export(self):
        seed_expenses()
        expenses = db.get_all_expenses()
        data = build_csv(expenses, "XOF")
        text = data.decode("utf-8-sig")
        assert text.count("\n") >= len(expenses)
        assert "categorie" in text.splitlines()[0]
        assert "montant" in text.splitlines()[0]

        rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
        assert len(rows) == len(expenses)
        assert all(row["devise"] == "XOF" for row in rows)

    def test_csv_amounts_are_not_scientific(self):
        db.add_expense(Decimal("1000000.50"), _today().isoformat(), "Autres", "Gros", "Espèces")
        data = build_csv(db.get_all_expenses(), "XOF").decode("utf-8-sig")
        assert "1000000,50" in data
        assert "E+" not in data

    def test_dataframe_build(self):
        seed_expenses()
        frame = history_module.build_dataframe(db.get_all_expenses(), "XOF")
        assert list(frame.columns) == [
            "ID", "Date", "Catégorie", "Description", "Mode de paiement", "Montant", "Note"
        ]
        assert len(frame) == 5


# ---------------------------------------------------------------------------
# 8. Graphiques sur données réelles
# ---------------------------------------------------------------------------


class TestCharts:
    def test_charts_on_empty_data_do_not_crash(self):
        fig = analytics.chart_pie_by_category([], "XOF")
        assert fig is not None
        fig2 = analytics.chart_monthly_bars([], "XOF")
        assert fig2 is not None
        fig3 = analytics.chart_category_ranking([], "XOF")
        assert fig3 is not None
        plot = analytics.chart_month_comparison([], (2026, 1), (2026, 2), "XOF")
        assert plot is not None
        plot2 = analytics.chart_daily_timeline([], "XOF")
        assert plot2 is not None

    def test_charts_with_data(self):
        seed_expenses()
        totals = db.totals_by_category()
        monthly = db.totals_by_month()
        daily = db.daily_totals()

        assert analytics.chart_pie_by_category(totals, "XOF") is not None
        assert analytics.chart_monthly_bars(monthly, "XOF") is not None
        assert analytics.chart_category_ranking(totals, "XOF") is not None

        today = _today()
        if len(monthly) >= 2:
            month_a = (monthly[-1]["year"], monthly[-1]["month"])
            month_b = (monthly[-2]["year"], monthly[-2]["month"])
        else:
            month_a, month_b = (today.year, today.month), (today.year, today.month)
        assert analytics.chart_month_comparison(monthly, month_a, month_b, "XOF") is not None
        assert analytics.chart_daily_timeline(daily, "XOF") is not None

    def test_chart_values_match_database(self):
        seed_expenses()
        totals = db.totals_by_category()
        total_in_charts = sum(t["total"] for t in totals)
        assert total_in_charts == db.total_amount()


# ---------------------------------------------------------------------------
# 9. Robustesse et périodes
# ---------------------------------------------------------------------------


class TestRobustness:
    def test_period_with_all_data(self):
        seed_expenses()
        period = Period("Toute la période", None, None, "Toute la période")
        # L'appelant remplace les bornes par les dates réelles.
        first, last = db.get_date_limits()
        period = Period(period.mode, analytics._parse(first), analytics._parse(last), period.label)
        metrics = dashboard.dashboard_metrics(period)
        assert metrics["total"] == Decimal("195000.00")
        assert metrics["count"] == 5

    def test_month_bounds_edges(self):
        assert month_bounds(2026, 2) == (date(2026, 2, 1), date(2026, 2, 28))
        assert month_bounds(2024, 2) == (date(2024, 2, 1), date(2024, 2, 29))
        assert month_bounds(2026, 12) == (date(2026, 12, 1), date(2026, 12, 31))

    def test_available_years_includes_current_and_used(self):
        years = budgets_module._available_years()
        assert _today().year in years

    def test_month_names_french(self):
        assert MONTHS_FR[0] == "Janvier"
        assert MONTHS_FR[11] == "Décembre"
        assert len(MONTHS_FR) == 12

    def test_app_metadata(self):
        assert APP_NAME == "Expense Tracker"

    def test_expense_rows_render_helper_is_shared(self):
        """Le rendu des lignes est mutualisé (une seule implémentation)."""
        assert history_module._render_transaction_rows is expenses_module.render_expense_rows


# ---------------------------------------------------------------------------
# 10. Rendu HTML (régression : pas de HTML échappé en texte littéral)
# ---------------------------------------------------------------------------


class TestHtmlRendering:
    """Markdown interrompt un bloc HTML à la première ligne vide.

    Une interpolation conditionnelle placée seule sur sa ligne produit une
    ligne ne contenant que des espaces : tout le HTML suivant serait alors
    affiché en texte littéral. Ces tests verrouillent le correctif.
    """

    def test_html_block_removes_blank_lines(self):
        # Simulation exacte du cas buggué : une interpolation conditionnelle
        # qui ne renvoie rien laisse une ligne ne contenant que des espaces.
        conditionnel = ""
        markup = f"""
    <div class="outer">
        <div class="inner">Texte</div>
        {conditionnel}
        <div class="after">Après</div>
    </div>
    """
        cleaned = html_block(markup)
        assert all(line.strip() for line in cleaned.splitlines())
        assert cleaned.startswith("<div")
        assert cleaned.endswith("</div>")
        # Les deux blocs sont bien conservés autour de l'interpolation vide.
        assert '<div class="inner">Texte</div>' in cleaned
        assert '<div class="after">Après</div>' in cleaned

    def test_html_block_removes_indentation(self):
        cleaned = html_block('    <div class="a">\n        <span>x</span>\n    </div>')
        assert cleaned.splitlines()[0] == '<div class="a">'

    def test_html_block_is_idempotent(self):
        once = html_block('<div class="a"><span>x</span></div>')
        assert html_block(once) == once

    def test_html_block_handles_single_line(self):
        assert html_block("<div>x</div>") == "<div>x</div>"

    def test_html_block_preserves_structure(self):
        markup = '<div class="row"><div class="main"><span>a</span></div><div class="amount">1</div></div>'
        cleaned = html_block(markup)
        assert cleaned.count("</div>") == 3

    def test_real_row_html_has_no_blank_line(self):
        """Le HTML produit pour une ligne de transaction ne contient aucune ligne vide."""
        db.add_expense(
            21000, _today().isoformat(), "Transport", "Taxi course", "Espèces"
        )
        expense = db.get_expenses()[0]
        # Reconstitution du bloc HTML produit par render_expense_rows
        from utils import category_icon, payment_icon

        note = (expense.get("note") or "").strip()
        markup = f"""
        <div class="tx-row tx-row-action" style="border-left-color:#10b981">
            <div class="tx-main">
                <div class="tx-title">
                    {category_icon(expense["category"])} {expense["description"]}
                    <span class="tx-id">n° {int(expense["id"])}</span>
                </div>
                <div class="tx-meta">
                    {expense["category"]} · 01/01/2026 ·
                    {payment_icon(expense["payment_method"])} {expense["payment_method"]} ·
                    créée le 01/01/2026
                    {(" · 📝 " + note[:60]) if note else ""}
                </div>
            </div>
            <div class="tx-amount">21 000 F CFA</div>
        </div>
        """
        cleaned = html_block(markup)
        assert all(line.strip() for line in cleaned.splitlines()), (
            "Une ligne vide dans le HTML ferait échapper le reste en texte littéral."
        )
        assert '<div class="tx-amount">' in cleaned

    def test_conditional_note_does_not_leave_blank_line(self):
        """La note facultative ne doit jamais créer de ligne vide."""
        for note in (None, "", "une note"):
            markup = html_block(
                f"""
            <div class="tx-meta">
                Transport · 01/01/2026
                {(" · 📝 " + note[:60]) if note else ""}
            </div>
            """
            )
            assert all(line.strip() for line in markup.splitlines())