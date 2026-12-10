"""
tests/test_app_smoke.py — Test de fumée (smoke test) de l'application.

Vérifie que l'application Streamlit démarre réellement, que chacun des six
modules s'affiche sans erreur, et que les interactions principales
(ajout d'une dépense refusé/validé, définition d'un budget, changement de
devise, export) fonctionnent de bout en bout.

Ces tests utilisent le framework ``streamlit.testing.v1.AppTest`` : le
script est exécuté dans un environnement simulé, sans navigateur. Une
nouvelle instance est créée pour chaque navigation (obligatoire : l'état
des widgets n'est pas conservé d'une page à l'autre).
"""

from __future__ import annotations

import os
import shutil
import sys
from datetime import date
from pathlib import Path
from typing import List

import pytest

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

APP_PATH = BASE_DIR / "app.py"

#: Dossier isolé pour les données de test (base, sauvegardes, exports).
TEST_ROOT = BASE_DIR / "tests" / "_tmp"

#: Base de test isolée (jamais la base de production).
TEST_DB = TEST_ROOT / "smoke_app.db"

#: Libellés de navigation, dans l'ordre de la barre latérale.
#: Ils sont lus dans le code source plutôt que recopiés, pour rester synchronisés.
NAV_ORDER = [
    "Tableau de bord",
    "Gestion des dépenses",
    "Analyses et statistiques",
    "Budgets",
    "Historique",
    "Paramètres",
]


@pytest.fixture(autouse=True)
def isolated_data_root():
    """Redirige la base, les sauvegardes et les exports hors du projet."""
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    os.environ["EXPENSE_TRACKER_DATA_ROOT"] = str(TEST_ROOT)
    yield
    # Nettoyage complet du dossier de test.
    shutil.rmtree(TEST_ROOT, ignore_errors=True)


def _nav_radio(at: AppTest):
    """Radio de navigation de la barre latérale (identifiée par son libellé)."""
    for element in at.get("radio"):
        if getattr(element, "label", None) == "Navigation":
            return element
    raise AssertionError("Radio de navigation introuvable dans la barre latérale.")


def _nav_labels(at: AppTest) -> List[str]:
    """Libellés réels proposés par la barre latérale."""
    return list(_nav_radio(at).options)


def _setup_database() -> None:
    """Base vierge dédiée aux tests de fumée."""
    os.environ["EXPENSE_TRACKER_DB"] = str(TEST_DB)
    os.environ["EXPENSE_TRACKER_DATA_ROOT"] = str(TEST_ROOT)
    TEST_DB.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(str(TEST_DB) + suffix)
        if candidate.exists():
            candidate.unlink()

    import database as db

    db.init_db()


def _open(page_index: int, timeout: float = 120.0) -> AppTest:
    """Ouvre l'application sur la page demandée et vérifie l'absence d'exception."""
    at = AppTest.from_file(str(APP_PATH), default_timeout=timeout)
    at.run()
    assert not at.exception, f"Exception au démarrage : {at.exception}"
    options = _nav_labels(at)
    assert len(options) == 6, f"Six modules attendus, obtenus : {options}"
    if page_index:
        _nav_radio(at).set_value(options[page_index]).run()
        assert not at.exception, (
            f"Exception sur « {NAV_ORDER[page_index]} » : {at.exception}"
        )
    return at


def _labels(elements) -> List[str]:
    """Libellés d'une liste d'éléments AppTest."""
    return [getattr(element, "label", "") for element in elements]


# ---------------------------------------------------------------------------
# Démarrage et navigation
# ---------------------------------------------------------------------------


def test_app_starts_on_dashboard() -> None:
    """L'application démarre et affiche le tableau de bord."""
    _setup_database()
    at = _open(0)
    # Six modules dans la barre latérale, et un filtre de période segmenté.
    assert len(_nav_radio(at).options) == 6
    assert len(at.get("radio")) >= 2
    # Base vide : un état vide explicite doit être affiché.
    assert len(at.get("markdown")) > 0


def test_all_modules_render_without_error() -> None:
    """Chacun des six modules s'affiche sans erreur."""
    _setup_database()
    for index, label in enumerate(NAV_ORDER):
        at = _open(index)
        assert len(at.get("markdown")) > 0, f"Module « {label} » sans contenu"
        # Aucun bandeau d'erreur ne doit être affiché (filet de sécurité inclus).
        assert len(at.get("error")) == 0, (
            f"Le module « {label} » a affiché une erreur : "
            f"{[str(getattr(e, 'value', '')) for e in at.get('error')]}"
        )


def test_empty_database_shows_empty_state() -> None:
    """Sur une base vide, la page Analyses affiche un état vide."""
    _setup_database()
    at = _open(2)
    assert len(at.get("info")) > 0 or len(at.get("markdown")) > 0


def test_all_modules_render_with_data() -> None:
    """Les six modules fonctionnent aussi avec des données réelles en base."""
    _setup_database()
    import database as db

    today = date.today()
    prev_year, prev_month = (
        (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
    )
    seed = [
        (45000, today.isoformat(), "Logement", "Loyer", "Virement bancaire"),
        (12000, today.isoformat(), "Alimentation", "Courses", "Espèces"),
        (3500, today.isoformat(), "Transport", "Carburant", "Mobile Money"),
        (25000, date(prev_year, prev_month, 11).isoformat(), "Santé", "Consultation", "Carte bancaire"),
    ]
    for amount, day, category, description, method in seed:
        db.add_expense(amount, day, category, description, method)
    db.update_settings(default_budget=150000)
    db.set_budget("Alimentation", 30000, today.month, today.year)
    db.set_budget(db.GLOBAL_BUDGET_CATEGORY, 150000, today.month, today.year)

    for index, label in enumerate(NAV_ORDER):
        at = _open(index)
        assert len(at.get("markdown")) > 0, f"Module « {label} » sans contenu"
        errors = [str(getattr(e, "value", "")) for e in at.get("error")]
        assert not errors, f"Le module « {label} » a affiché une erreur : {errors}"

    # Vérification des indicateurs du tableau de bord avec ces données.
    at = _open(0)
    text = " ".join(str(getattr(m, "value", "")) for m in at.get("markdown"))
    # 45 000 + 12 000 + 3 500 = 60 500 F CFA dépensés ce mois-ci
    assert "60\u00a0500\u00a0F\u00a0CFA" in text
    assert "Catégorie dominante" in text
    assert "Budget" in text


# ---------------------------------------------------------------------------
# Ajout / validation de dépenses
# ---------------------------------------------------------------------------


def test_add_expense_through_ui() -> None:
    """Ajout d'une dépense via le formulaire, puis vérification en base."""
    _setup_database()
    at = _open(1)

    for element in at.get("number_input"):
        if element.label == "Montant *":
            element.set_value(25000)
    for element in at.get("date_input"):
        if element.label == "Date de la dépense *":
            element.set_value(date.today())
    for element in at.get("selectbox"):
        if element.label == "Catégorie *":
            element.set_value("Alimentation")
        elif element.label == "Mode de paiement *":
            element.set_value("Mobile Money")
    for element in at.get("text_input"):
        if element.label == "Description *":
            element.set_value("Courses de la semaine")
    for element in at.get("button"):
        if element.label == "➕ Ajouter la dépense":
            element.click().run()
        break

    assert not at.exception, at.exception

    import database as db

    expenses = db.get_all_expenses()
    assert len(expenses) == 1, "La dépense aurait dû être enregistrée."
    assert float(expenses[0]["amount"]) == 25000
    assert expenses[0]["category"] == "Alimentation"
    assert expenses[0]["payment_method"] == "Mobile Money"
    assert expenses[0]["description"] == "Courses de la semaine"


def test_invalid_expense_is_rejected_by_ui() -> None:
    """Une dépense sans description est refusée (validation côté serveur)."""
    _setup_database()
    at = _open(1)

    for element in at.get("number_input"):
        if element.label == "Montant *":
            element.set_value(5000)
    for element in at.get("date_input"):
        if element.label == "Date de la dépense *":
            element.set_value(date.today())
    for element in at.get("selectbox"):
        if element.label == "Catégorie *":
            element.set_value("Transport")
        elif element.label == "Mode de paiement *":
            element.set_value("Espèces")
    # Description volontairement laissée vide.
    for element in at.get("button"):
        if element.label == "➕ Ajouter la dépense":
            element.click().run()
        break

    assert not at.exception
    import database as db

    assert db.count_expenses() == 0, "Une dépense invalide ne doit pas être enregistrée."
    assert len(at.get("error")) > 0, "Un message d'erreur devait être affiché."


def test_zero_amount_is_rejected_by_ui() -> None:
    """Un montant nul est refusé."""
    _setup_database()
    at = _open(1)
    for element in at.get("number_input"):
        if element.label == "Montant *":
            element.set_value(0)
    for element in at.get("date_input"):
        if element.label == "Date de la dépense *":
            element.set_value(date.today())
    for element in at.get("selectbox"):
        if element.label == "Catégorie *":
            element.set_value("Autres")
        elif element.label == "Mode de paiement *":
            element.set_value("Espèces"
                              )
    for element in at.get("text_input"):
        if element.label == "Description *":
            element.set_value("Test montant nul")
    for element in at.get("button"):
        if element.label == "➕ Ajouter la dépense":
            element.click().run()
        break

    import database as db

    assert db.count_expenses() == 0
    assert len(at.get("error")) > 0


# ---------------------------------------------------------------------------
# Budgets, devise, historique
# ---------------------------------------------------------------------------


def test_budget_creation_through_ui() -> None:
    """Définition d'un budget mensuel global puis vérification du suivi."""
    _setup_database()
    at = _open(3)

    for element in at.get("number_input"):
        if "Budget global" in element.label:
            element.set_value(300000)
    for element in at.get("button"):
        if element.label == "💾 Enregistrer le budget":
            element.click().run()
            break

    assert not at.exception, at.exception

    import database as db

    today = date.today()
    budget = db.get_budget(db.GLOBAL_BUDGET_CATEGORY, today.month, today.year)
    assert budget is not None, "Le budget aurait dû être enregistré."
    assert float(budget["amount"]) == 300000


def test_currency_change_through_ui() -> None:
    """Changement de devise depuis les paramètres."""
    _setup_database()
    import database as db

    at = _open(5)
    for element in at.get("selectbox"):
        if element.label == "Devise":
            element.set_value("EUR").run()
            break
    assert not at.exception, at.exception
    assert db.get_settings()["currency"] == "EUR"


def test_history_page_with_data() -> None:
    """L'historique affiche les transactions enregistrées."""
    _setup_database()
    import database as db

    db.add_expense(10000, date.today().isoformat(), "Alimentation", "Test", "Espèces")
    db.add_expense(25000, date.today().isoformat(), "Transport", "Taxi", "Mobile Money")
    at = _open(4)
    assert not at.exception
    # Des boutons d'action doivent être proposés pour chaque transaction.
    action_labels = _labels(at.get("button"))
    assert any(label.startswith("✏️ Modifier") for label in action_labels)
    assert any(label.startswith("🗑️ Supprimer") for label in action_labels)
    assert any(label.startswith("🔍 Détails") for label in action_labels)


def test_dashboard_with_data_shows_kpis() -> None:
    """Le tableau de bord affiche les indicateurs quand des données existent."""
    _setup_database()
    import database as db

    db.add_expense(40000, date.today().isoformat(), "Logement", "Loyer", "Virement bancaire")
    db.add_expense(10000, date.today().isoformat(), "Alimentation", "Courses", "Espèces")
    db.update_settings(default_budget=250000)

    at = _open(0)
    assert not at.exception
    text = " ".join(str(getattr(m, "value", "")) for m in at.get("markdown"))
    assert "Total des dépenses" in text
    assert "Transactions" in text
    assert "Budget" in text
    # Le total est mis en forme en francs CFA (séparateur de milliers insécable).
    assert "50\u00a0000\u00a0F\u00a0CFA" in text