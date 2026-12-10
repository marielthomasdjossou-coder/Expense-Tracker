"""
history.py — MODULE 5 : Historique des transactions.

Responsabilité :
    - affichage tabulaire de toutes les dépenses ;
    - recherche par mot-clé, filtres (catégorie, mode de paiement, dates,
      montant minimal) et tri (montant, date) ;
    - pagination ;
    - modification / suppression / consultation du détail d'une dépense ;
    - export CSV (téléchargement + copie dans le dossier ``exports/``).
"""

from __future__ import annotations

from typing import Any, Dict, Sequence, Tuple

import pandas as pd
import streamlit as st

import database as db
import expenses as expenses_module
from expenses import (
    CONFIRM_STATE_KEY,
    DETAILS_STATE_KEY,
    EDIT_STATE_KEY,
    render_delete_confirmation,
    render_expense_details,
    render_expense_form,
)
from utils import (
    appbar,
    category_icon,
    esc,
    export_csv_file,
    format_int,
    format_money,
    french_short_date,
    html_block,
    panel,
    payment_icon,
    results_bar,
    to_decimal,
)

#: Options de pagination.
PAGE_SIZES = (10, 25, 50, 100)

#: Options de tri disponibles : (clé, colonne SQL, sens).
SORT_OPTIONS: Tuple[Tuple[str, str, str], ...] = (
    ("date_desc", "date", "DESC"),
    ("date_asc", "date", "ASC"),
    ("amount_desc", "amount", "DESC"),
    ("amount_asc", "amount", "ASC"),
)

_SORT_LABELS = {
    "date_desc": "Date ↓",
    "date_asc": "Date ↑",
    "amount_desc": "Montant ↓",
    "amount_asc": "Montant ↑",
}


def _sort_params(key: str) -> Tuple[str, str]:
    """Colonne SQL et sens de tri correspondant à une clé de tri."""
    for sort_key, column, direction in SORT_OPTIONS:
        if sort_key == key:
            return column, direction
    return "date", "DESC"


# ---------------------------------------------------------------------------
# Construction des données
# ---------------------------------------------------------------------------


def build_dataframe(
    expenses: Sequence[Dict[str, Any]],
    currency: str,
) -> pd.DataFrame:
    """DataFrame d'affichage (montants formatés, dates en français)."""
    columns = ["ID", "Date", "Catégorie", "Description", "Mode de paiement", "Montant", "Note"]
    rows = [
        {
            "ID": int(e["id"]),
            "Date": french_short_date(e["date"]),
            "Catégorie": f'{category_icon(e["category"])} {e["category"]}',
            "Description": e["description"],
            "Mode de paiement": f'{payment_icon(e["payment_method"])} {e["payment_method"]}',
            "Montant": format_money(e["amount"], currency),
            "Note": (e.get("note") or "—"),
        }
        for e in expenses
    ]
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows)[columns]


#: Le rendu des lignes avec actions est partagé avec le module
#: « Gestion des dépenses » (source unique de vérité : ``expenses.py``).
_render_transaction_rows = expenses_module.render_expense_rows


# ---------------------------------------------------------------------------
# Page Streamlit
# ---------------------------------------------------------------------------


def render_history_page(db_path=None) -> None:
    """Rend le MODULE 5 : Historique des transactions."""
    currency = db.get_settings(db_path)["currency"]

    st.markdown(
        appbar(
            title="Historique des transactions",
            subtitle="Consultez, filtrez, triez, modifiez ou exportez toutes vos dépenses.",
            eyebrow="Expense Tracker",
        ),
        unsafe_allow_html=True,
    )

    # --- Filtres ------------------------------------------------------------
    filters = expenses_module.render_filter_bar(
        currency=currency, db_path=db_path, key_prefix="hist"
    )

    # --- Barre d'outils : tri + pagination ---------------------------------
    st.markdown("<div class='toolbar'>", unsafe_allow_html=True)
    col_sort, col_size, col_reset = st.columns([1.4, 1, 1])
    with col_sort:
        st.selectbox(
            "Trier par",
            options=[k for k, _, _ in SORT_OPTIONS],
            format_func=lambda k: _SORT_LABELS[k],
            index=0,
            key="hist_sort",
            label_visibility="collapsed",
        )
    with col_size:
        st.selectbox(
            "Lignes par page",
            options=list(PAGE_SIZES),
            index=0,
            key="hist_page_size",
            label_visibility="collapsed",
        )
    with col_reset:
        if st.button("↺ Réinitialiser", width="stretch"):
            for key in (
                "hist_search", "hist_cat", "hist_method", "hist_start",
                "hist_end", "hist_min", "hist_page",
            ):
                st.session_state.pop(key, None)
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

    order_by, order_dir = _sort_params(st.session_state.get("hist_sort", "date_desc"))
    page_size = int(st.session_state.get("hist_page_size", PAGE_SIZES[0]))

    total_matching = db.count_expenses(
        start_date=filters["start_date"],
        end_date=filters["end_date"],
        category=filters["category"],
        payment_method=filters["payment_method"],
        search=filters["search"],
        db_path=db_path,
    )
    total_amount = db.total_amount(
        start_date=filters["start_date"],
        end_date=filters["end_date"],
        category=filters["category"],
        payment_method=filters["payment_method"],
        db_path=db_path,
    )

    # --- Pagination ---------------------------------------------------------
    total_pages = max(1, (total_matching + page_size - 1) // page_size)
    page = max(1, min(int(st.session_state.get("hist_page", 1)), total_pages))
    st.session_state["hist_page"] = page
    offset = (page - 1) * page_size

    expenses = db.get_expenses(
        start_date=filters["start_date"],
        end_date=filters["end_date"],
        category=filters["category"],
        payment_method=filters["payment_method"],
        search=filters["search"],
        order_by=order_by,
        order_dir=order_dir,
        limit=page_size,
        offset=offset,
        db_path=db_path,
    )

    # Filtre sur le montant minimal (contrôle complémentaire côté application)
    min_amount = filters["min_amount"]
    if min_amount is not None and expenses:
        expenses = [e for e in expenses if to_decimal(e["amount"]) >= min_amount]

    # --- Bandeau de résultats ---------------------------------------------
    st.markdown(
        results_bar(
            count=f"{total_matching} transaction(s)",
            total=esc(format_money(total_amount, currency)),
            extra=f"Page {page} / {total_pages}",
        ),
        unsafe_allow_html=True,
    )

    # --- Zone d'action : confirmation / édition / détails -------------------
    confirm_id = st.session_state.get(CONFIRM_STATE_KEY)
    edit_id = st.session_state.get(EDIT_STATE_KEY)
    details_id = st.session_state.get(DETAILS_STATE_KEY)

    if confirm_id:
        render_delete_confirmation(confirm_id, currency, db_path=db_path)
        st.markdown("<div class='block-gap'></div>", unsafe_allow_html=True)
    elif edit_id:
        expense = db.get_expense(edit_id, db_path=db_path)
        if expense is None:
            st.warning("Cette dépense n'existe plus.")
            st.session_state.pop(EDIT_STATE_KEY, None)
        else:
            render_expense_form(
                expense=expense,
                key_prefix="hist_edit",
                on_saved=None,
                on_cancel=lambda: st.session_state.pop(EDIT_STATE_KEY, None),
                db_path=db_path,
            )
        st.markdown("<div class='block-gap'></div>", unsafe_allow_html=True)
    elif details_id:
        render_expense_details(details_id, currency, db_path=db_path)
        if st.button("Fermer le détail", key="close_details"):
            st.session_state.pop(DETAILS_STATE_KEY, None)
            st.rerun()
        st.markdown("<div class='block-gap'></div>", unsafe_allow_html=True)

    # --- Liste des transactions -------------------------------------------
    if total_matching == 0:
        st.markdown(
            html_block(
                """
                <div class="empty">
                    <div class="empty-icon">🔍</div>
                    <div class="empty-title">Aucun résultat</div>
                    <div class="empty-text">
                        Aucune dépense ne correspond à vos critères de recherche.
                        Élargissez la période, changez de catégorie ou effacez le mot-clé saisi.
                    </div>
                    <div class="empty-hint">Astuce : laissez les filtres vides pour tout afficher.</div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
    else:
        _render_transaction_rows(expenses, currency, key_prefix="hist", db_path=db_path)

    # --- Contrôles de pagination -------------------------------------------
    if total_pages > 1:
        col_prev, col_indicator, col_next = st.columns([1, 2, 1])
        with col_prev:
            if st.button("◀ Précédent", disabled=page <= 1, width="stretch"):
                st.session_state["hist_page"] = max(1, page - 1)
                st.rerun()
        with col_indicator:
            st.markdown(
                f"<div class='pager-info'>Page {page} sur {total_pages}</div>",
                unsafe_allow_html=True,
            )
        with col_next:
            if st.button("Suivant ▶", disabled=page >= total_pages, width="stretch"):
                st.session_state["hist_page"] = min(total_pages, page + 1)
                st.rerun()

    # --- Export CSV ---------------------------------------------------------
    st.markdown("<div class='block-gap-lg'></div>", unsafe_allow_html=True)
    if total_matching:
        all_filtered = db.get_expenses(
            start_date=filters["start_date"],
            end_date=filters["end_date"],
            category=filters["category"],
            payment_method=filters["payment_method"],
            search=filters["search"],
            order_by="date",
            order_dir="DESC",
            db_path=db_path,
        )
        if min_amount is not None:
            all_filtered = [e for e in all_filtered if to_decimal(e["amount"]) >= min_amount]
        data, filename, saved_path = export_csv_file(all_filtered, currency)
        st.markdown(
            panel(
                "Exporter les données",
                "",
                subtitle="Exportez les transactions filtrées au format CSV",
            ),
            unsafe_allow_html=True,
        )
        col_dl, col_info = st.columns([1, 2])
        with col_dl:
            st.download_button(
                label=f"⬇️ Télécharger {len(all_filtered)} transaction(s) (CSV)",
                data=data,
                file_name=filename,
                mime="text/csv",
                type="primary",
                width="stretch",
            )
        with col_info:
            if saved_path:
                st.caption(f"Une copie a également été enregistrée dans : `{saved_path}`")
            else:
                st.caption("Le fichier sera téléchargé dans votre dossier de téléchargements.")
    else:
        st.markdown(
            "<div class='empty-inline'>Aucune donnée à exporter avec les filtres actuels.</div>",
            unsafe_allow_html=True,
        )

    # --- Tableau complet (vue tabulaire) ------------------------------------
    if total_matching:
        with st.expander("📋 Voir aussi sous forme de tableau", expanded=False):
            st.dataframe(
                build_dataframe(all_filtered[:200], currency),
                width="stretch",
                hide_index=True,
            )
            if len(all_filtered) > 200:
                st.caption(
                    f"Seules les 200 premières lignes sont affichées ici ; "
                    f"l'export CSV contient les {format_int(len(all_filtered))} transactions filtrées."
                )