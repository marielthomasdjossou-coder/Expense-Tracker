"""
app.py — Point d'entrée de l'application Expense Tracker.

Responsabilité :
    - configuration de la page Streamlit (titre, icône, layout large) ;
    - initialisation de la base SQLite ;
    - injection de la feuille de style ;
    - navigation latérale entre les 6 modules ;
    - distribution des pages (routage) et gestion globale des erreurs.

Lancement :  streamlit run app.py
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path
from typing import Dict, List

import streamlit as st

# ---------------------------------------------------------------------------
# Garantit que les modules du projet sont importables quel que soit le
# répertoire depuis lequel l'application est lancée.
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import analytics
import budgets as budgets_module
import dashboard
import database as db
import expenses as expenses_module
import history as history_module
import settings as settings_module
from utils import (
    APP_NAME,
    APP_VERSION,
    format_int,
    format_money,
    html_block,
    inject_custom_css,
)

# ---------------------------------------------------------------------------
# Configuration des modules de navigation
# ---------------------------------------------------------------------------

PAGES: List[Dict[str, str]] = [
    {"id": "dashboard", "label": "Tableau de bord", "icon": "📊", "hint": "Vue d'ensemble"},
    {"id": "expenses", "label": "Gestion des dépenses", "icon": "➕", "hint": "Ajouter / modifier"},
    {"id": "analytics", "label": "Analyses", "icon": "📈", "hint": "Graphiques"},
    {"id": "budgets", "label": "Budgets", "icon": "🎯", "hint": "Plafonds et alertes"},
    {"id": "history", "label": "Historique", "icon": "🧾", "hint": "Transactions"},
    {"id": "settings", "label": "Paramètres", "icon": "⚙️", "hint": "Devise et sauvegardes"},
]

PAGE_BY_LABEL = {page["label"]: page for page in PAGES}


# ---------------------------------------------------------------------------
# Rendu
# ---------------------------------------------------------------------------


def configure_page() -> None:
    """Configuration Streamlit de la page (doit précéder tout autre appel)."""
    st.set_page_config(
        page_title=f"{APP_NAME} — Gestion intelligente des dépenses",
        page_icon="💸",
        layout="wide",
        initial_sidebar_state="expanded",
        menu_items={
            "Get Help": None,
            "Report a bug": None,
            "About": f"{APP_NAME} v{APP_VERSION} — application locale de gestion des dépenses.",
        },
    )


def render_sidebar() -> str:
    """Navigation latérale + résumé rapide. Renvoie l'identifiant du module."""
    with st.sidebar:
        st.markdown(_brand_html(), unsafe_allow_html=True)

        st.markdown('<div class="nav-label">Navigation</div>', unsafe_allow_html=True)
        labels = [f'{page["icon"]}  {page["label"]}' for page in PAGES]

        # Page ciblée par un bouton interne (ex. « ajouter une dépense »)
        target = st.session_state.pop("nav_target", None)
        default_index = 0
        if target:
            for index, page in enumerate(PAGES):
                if page["id"] == target or page["label"] == target:
                    default_index = index
                    break

        selection = st.radio(
            "Navigation",
            options=labels,
            index=default_index,
            key="main_nav",
            label_visibility="collapsed",
        )
        chosen = selection.split("  ", 1)[1] if "  " in selection else selection

        st.markdown('<div class="sidebar-sep"></div>', unsafe_allow_html=True)
        st.markdown('<div class="nav-label">Aperçu rapide</div>', unsafe_allow_html=True)
        _render_sidebar_stats()

        st.markdown(_footer_html(), unsafe_allow_html=True)

    page = PAGE_BY_LABEL.get(chosen, PAGES[0])
    return page["id"]


def _brand_html() -> str:
    """Logo + nom de l'application dans la barre latérale."""
    return html_block(
        f"""
        <div class="brand">
            <div class="brand-logo">💸</div>
            <div class="brand-text">
                <div class="brand-name">{APP_NAME}</div>
                <div class="brand-tag">Gestion intelligente des dépenses</div>
            </div>
        </div>
        """
    )


def _footer_html() -> str:
    """Pied de la barre latérale (version + rappel de confidentialité)."""
    return html_block(
        f"""
        <div class="sidebar-footer">
            <div class="sidebar-footer-version">Version {APP_VERSION}</div>
            <div class="sidebar-footer-note">Données stockées localement · SQLite</div>
        </div>
        """
    )


def _render_sidebar_stats() -> None:
    """Statistiques condensées affichées en bas de la barre latérale."""
    try:
        settings = db.get_settings()
        currency = settings["currency"]
        count = db.count_expenses()
        bounds = db.get_date_limits()
        if bounds[0] is None:
            st.markdown(
                _side_stat("Dépenses", "0", ""),
                unsafe_allow_html=True,
            )
        else:
            total = db.total_amount()
            st.markdown(
                _side_stat("Dépenses", format_int(count), "")
                + _side_stat("Total enregistré", format_money(total, currency), "accent")
                + _side_stat("Depuis le", bounds[0], ""),
                unsafe_allow_html=True,
            )
    except Exception:  # pragma: no cover - la base doit rester fonctionnelle
        st.markdown(
            _side_stat("Statistiques", "indisponibles", ""),
            unsafe_allow_html=True,
        )


def _side_stat(label: str, value: str, accent: str = "") -> str:
    """Ligne de statistique condensée pour la barre latérale."""
    value_class = "side-stat-value accent" if accent else "side-stat-value"
    return html_block(
        f"""
        <div class="side-stat">
            <span class="side-stat-label">{label}</span>
            <span class="{value_class}">{value}</span>
        </div>
        """
    )


def dispatch(page_id: str, db_path=None) -> None:
    """Affiche le module demandé."""
    if page_id == "dashboard":
        dashboard.render_dashboard_page(db_path=db_path)
    elif page_id == "expenses":
        expenses_module.render_expenses_page(db_path=db_path)
    elif page_id == "analytics":
        analytics.render_analytics_page(db_path=db_path)
    elif page_id == "budgets":
        budgets_module.render_budgets_page(db_path=db_path)
    elif page_id == "history":
        history_module.render_history_page(db_path=db_path)
    elif page_id == "settings":
        settings_module.render_settings_page(db_path=db_path)
    else:  # pragma: no cover - page inconnue
        st.error("Module inconnu.")


def main() -> None:
    """Point d'entrée principal de l'application."""
    configure_page()

    try:
        db.init_db()
    except Exception as exc:  # pragma: no cover - problème disque/permissions
        st.error(
            f"Impossible d'initialiser la base de données : {exc}\n\n"
            "Vérifiez les permissions du dossier du projet."
        )
        st.stop()

    inject_custom_css()

    page_id = render_sidebar()

    try:
        dispatch(page_id)
    except Exception as exc:  # pragma: no cover - filet de sécurité
        st.error(
            "Une erreur est survenue lors de l'affichage de ce module. "
            "Vos données restent intactes."
        )
        with st.expander("Détails techniques (à communiquer en cas de problème)"):
            st.code("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))


if __name__ == "__main__":
    main()