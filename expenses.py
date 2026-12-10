"""
expenses.py — Logique métier des dépenses + formulaire Streamlit.

Responsabilité :
    - validation et orchestration des opérations CRUD sur les dépenses ;
    - rendu du formulaire d'ajout / de modification ;
    - rendu du sélecteur de filtres (catégorie, mode de paiement, dates) ;
    - rendu des lignes de dépenses (partagé avec l'historique) ;
    - rendu de la page « Gestion des dépenses ».
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

import streamlit as st

import database as db
from utils import (
    alert,
    appbar,
    category_icon,
    detail_card,
    esc,
    format_int,
    format_money,
    french_short_date,
    html_block,
    iso,
    list_row,
    normalize_label,
    panel,
    payment_icon,
    quantize_money,
    safe_sum,
    to_decimal,
    validate_expense_form,
)

#: Clé de session utilisée pour mémoriser la dépense en cours d'édition.
EDIT_STATE_KEY = "expense_edit_id"

#: Clé de session utilisée pour la confirmation de suppression.
CONFIRM_STATE_KEY = "expense_confirm_delete"

#: Clé de session pour la fiche détaillée ouverte.
DETAILS_STATE_KEY = "expense_details_id"


# ---------------------------------------------------------------------------
# Catégories disponibles (par défaut + personnalisées)
# ---------------------------------------------------------------------------


def available_categories(db_path=None) -> List[str]:
    """Catégories utilisables : celles par défaut + les personnalisées."""
    from utils import DEFAULT_CATEGORIES

    settings = db.get_settings(db_path)
    raw = settings.get("custom_categories") or "[]"
    try:
        import json

        custom = [str(c) for c in json.loads(raw)]
    except (ValueError, TypeError):
        custom = []
    names = [c["name"] for c in DEFAULT_CATEGORIES] + [
        normalize_label(c) for c in custom if normalize_label(c)
    ]
    out: List[str] = []
    for name in names:
        if name and name not in out:
            out.append(name)
    return out


def category_names(db_path=None) -> List[str]:
    """Alias lisible de :func:`available_categories`."""
    return available_categories(db_path)


def payment_method_names() -> List[str]:
    """Liste des modes de paiement."""
    from utils import PAYMENT_METHODS

    return [m["name"] for m in PAYMENT_METHODS]


def is_custom_category(name: str, db_path=None) -> bool:
    """Indique si une catégorie a été créée par l'utilisateur."""
    from utils import DEFAULT_CATEGORIES

    return name not in {c["name"] for c in DEFAULT_CATEGORIES}


def category_usage(name: str, db_path=None) -> int:
    """Nombre de dépenses utilisant une catégorie."""
    return db.count_expenses(category=name, db_path=db_path)


# ---------------------------------------------------------------------------
# Opérations métier
# ---------------------------------------------------------------------------


class ExpenseResult:
    """Résultat d'une opération sur une dépense."""

    def __init__(self, success: bool, message: str, expense_id: Optional[int] = None):
        self.success = success
        self.message = message
        self.expense_id = expense_id

    def __bool__(self) -> bool:  # pragma: no cover - trivial
        return self.success


def create_expense(
    amount: Any,
    expense_date: Any,
    category: str,
    description: str,
    payment_method: str,
    note: Optional[str] = None,
    db_path=None,
) -> ExpenseResult:
    """Valide puis enregistre une nouvelle dépense."""
    errors = validate_expense_form(
        amount, expense_date, category, description, payment_method, note
    )
    if errors:
        return ExpenseResult(False, " / ".join(errors))

    if category not in available_categories(db_path):
        return ExpenseResult(False, "La catégorie sélectionnée n'existe pas.")
    if payment_method not in payment_method_names():
        return ExpenseResult(False, "Le mode de paiement sélectionné n'existe pas.")

    try:
        expense_id = db.add_expense(
            amount=quantize_money(amount),
            date=iso(_as_date(expense_date)),
            category=normalize_label(category, 60),
            description=normalize_label(description, 120),
            payment_method=normalize_label(payment_method, 40),
            note=note,
            db_path=db_path,
        )
    except Exception as exc:  # pragma: no cover - dépend de la base
        return ExpenseResult(False, f"Erreur lors de l'enregistrement : {exc}")

    return ExpenseResult(
        True,
        f"Dépense de {format_money(amount)} enregistrée avec succès ({category}).",
        expense_id,
    )


def modify_expense(
    expense_id: int,
    amount: Any,
    expense_date: Any,
    category: str,
    description: str,
    payment_method: str,
    note: Optional[str] = None,
    db_path=None,
) -> ExpenseResult:
    """Valide puis met à jour une dépense existante."""
    if not db.expense_exists(expense_id, db_path=db_path):
        return ExpenseResult(False, "Cette dépense n'existe plus (elle a peut-être été supprimée).")

    errors = validate_expense_form(
        amount, expense_date, category, description, payment_method, note
    )
    if errors:
        return ExpenseResult(False, " / ".join(errors))

    try:
        ok = db.update_expense(
            expense_id=expense_id,
            amount=quantize_money(amount),
            date=iso(_as_date(expense_date)),
            category=normalize_label(category, 60),
            description=normalize_label(description, 120),
            payment_method=normalize_label(payment_method, 40),
            note=note,
            db_path=db_path,
        )
    except Exception as exc:  # pragma: no cover
        return ExpenseResult(False, f"Erreur lors de la modification : {exc}")

    if not ok:
        return ExpenseResult(False, "Aucune modification n'a été appliquée.")
    return ExpenseResult(True, f"Dépense n° {expense_id} modifiée avec succès.", expense_id)


def remove_expense(expense_id: int, db_path=None) -> ExpenseResult:
    """Supprime une dépense (appelée après confirmation explicite)."""
    expense = db.get_expense(expense_id, db_path=db_path)
    if expense is None:
        return ExpenseResult(False, "Cette dépense n'existe plus.")
    try:
        ok = db.delete_expense(expense_id, db_path=db_path)
    except Exception as exc:  # pragma: no cover
        return ExpenseResult(False, f"Erreur lors de la suppression : {exc}")
    if not ok:
        return ExpenseResult(False, "La suppression a échoué.")
    return ExpenseResult(
        True,
        f"Dépense n° {expense_id} ({expense['description']}) supprimée avec succès.",
        expense_id,
    )


def _as_date(value: Any) -> date:
    """Convertit une saisie en ``date`` (accepte ``date`` ou ``datetime``)."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


# ---------------------------------------------------------------------------
# Interface : formulaire d'ajout / modification
# ---------------------------------------------------------------------------


def _index_of(options: List[str], value: Optional[str]) -> int:
    """Index d'une valeur dans une liste (0 par défaut)."""
    if value and value in options:
        return options.index(value)
    return 0


def render_expense_form(
    expense: Optional[Dict[str, Any]] = None,
    key_prefix: str = "expense",
    on_saved=None,
    on_cancel=None,
    db_path=None,
) -> None:
    """Formulaire d'ajout (``expense=None``) ou de modification.

    Le formulaire est enveloppé dans un ``st.form`` : aucune réexécution
    intempestive pendant la saisie, et validation côté serveur obligatoire.
    """
    editing = expense is not None
    categories = available_categories(db_path)
    methods = payment_method_names()
    currency = db.get_settings(db_path)["currency"]

    title = "Modifier la dépense" if editing else "Nouvelle dépense"
    subtitle = (
        "Mettez à jour les informations puis enregistrez."
        if editing
        else "Renseignez les informations de votre dépense. Les champs marqués * sont obligatoires."
    )
    st.markdown(
        html_block(
            f"""
            <div class="form-card">
                <div class="form-head">
                    <div class="form-title">{esc(title)}</div>
                    <div class="form-sub">{esc(subtitle)}</div>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )

    with st.form(key=f"{key_prefix}_form"):
        # --- Ligne 1 : montant / date -------------------------------------
        col_a, col_b = st.columns(2)
        with col_a:
            amount = st.number_input(
                "Montant *",
                min_value=0.0,
                max_value=float(Decimal("1000000000")),
                value=float(expense["amount"]) if editing else 0.0,
                step=500.0,
                help=f"Montant en {currency}.",
            )
        with col_b:
            expense_date = st.date_input(
                "Date de la dépense *",
                value=_as_date(expense["date"]) if editing else date.today(),
                max_value=date.today(),
                help="Une dépense ne peut pas être enregistrée dans le futur.",
            )

        # --- Ligne 2 : catégorie / mode de paiement -----------------------
        col_c, col_d = st.columns(2)
        with col_c:
            category = st.selectbox(
                "Catégorie *",
                options=categories,
                index=_index_of(categories, expense["category"] if editing else None),
                format_func=lambda c: f"{category_icon(c)}  {c}",
            )
        with col_d:
            payment_method = st.selectbox(
                "Mode de paiement *",
                options=methods,
                index=_index_of(methods, expense["payment_method"] if editing else None),
                format_func=lambda m: f"{payment_icon(m)}  {m}",
            )

        # --- Ligne 3 : description / note ---------------------------------
        description = st.text_input(
            "Description *",
            value=expense["description"] if editing else "",
            max_chars=120,
            placeholder="Ex. Courses au supermarché",
            help="120 caractères maximum.",
        )
        note = st.text_area(
            "Note (facultative)",
            value=(expense.get("note") or "") if editing else "",
            max_chars=500,
            height=88,
            placeholder="Précisions utiles (lieu, bénéficiaire, référence…)",
        )

        st.markdown("<div class='form-actions'></div>", unsafe_allow_html=True)
        col_submit, col_cancel = st.columns([1, 1])
        with col_submit:
            submitted = st.form_submit_button(
                "💾 Enregistrer" if editing else "➕ Ajouter la dépense",
                type="primary",
            )
        with col_cancel:
            cancelled = st.form_submit_button("Annuler")

        if cancelled:
            if on_cancel:
                on_cancel()
            st.rerun()

        if submitted:
            if editing:
                result = modify_expense(
                    expense_id=int(expense["id"]),
                    amount=amount,
                    expense_date=expense_date,
                    category=category,
                    description=description,
                    payment_method=payment_method,
                    note=note,
                    db_path=db_path,
                )
            else:
                result = create_expense(
                    amount=amount,
                    expense_date=expense_date,
                    category=category,
                    description=description,
                    payment_method=payment_method,
                    note=note,
                    db_path=db_path,
                )
            _report(result, on_saved)


def _report(result: ExpenseResult, on_saved=None) -> None:
    """Affiche le retour d'une opération puis déclenche le callback."""
    if result.success:
        st.success(result.message)
        if on_saved:
            on_saved()
    else:
        st.error(result.message)


# ---------------------------------------------------------------------------
# Interface : filtres
# ---------------------------------------------------------------------------


def render_filter_bar(
    currency: str,
    db_path=None,
    key_prefix: str = "hist",
) -> Dict[str, Any]:
    """Barre de filtres (recherche, catégorie, mode de paiement, dates).

    Renvoie un dictionnaire décrivant les filtres actifs, consommé par les
    pages « Gestion des dépenses » et « Historique ».
    """
    categories = ["Toutes"] + available_categories(db_path)
    methods = ["Tous"] + payment_method_names()

    st.markdown("<div class='filterbar'>", unsafe_allow_html=True)
    col1, col2 = st.columns([2, 1])
    with col1:
        search = st.text_input(
            "Rechercher",
            key=f"{key_prefix}_search",
            placeholder="Description, note ou catégorie…",
            label_visibility="collapsed",
        )
    with col2:
        raw_min = st.text_input(
            "Montant minimal",
            key=f"{key_prefix}_min",
            placeholder=f"Montant min. ({currency})",
            label_visibility="collapsed",
        )

    col3, col4, col5, col6 = st.columns(4)
    with col3:
        category = st.selectbox(
            "Catégorie", categories, key=f"{key_prefix}_cat", label_visibility="collapsed"
        )
    with col4:
        method = st.selectbox(
            "Mode de paiement", methods, key=f"{key_prefix}_method", label_visibility="collapsed"
        )
    with col5:
        start = st.date_input("Du", value=None, key=f"{key_prefix}_start", format="DD/MM/YYYY")
    with col6:
        end = st.date_input("Au", value=None, key=f"{key_prefix}_end", format="DD/MM/YYYY")
    st.markdown("</div>", unsafe_allow_html=True)

    # Montant minimal : validation tolérante (le filtre est ignoré si invalide)
    min_amount: Optional[Decimal] = None
    if raw_min and str(raw_min).strip():
        try:
            candidate = to_decimal(raw_min, "montant minimal")
            min_amount = candidate if candidate >= 0 else Decimal("0")
        except ValueError:
            st.warning("Le montant minimal saisi n'est pas un nombre : filtre ignoré.")

    return {
        "search": (search or "").strip() or None,
        "category": None if category == "Toutes" else category,
        "payment_method": None if method == "Tous" else method,
        "start_date": iso(start) if start else None,
        "end_date": iso(end) if end else None,
        "min_amount": min_amount,
    }


# ---------------------------------------------------------------------------
# Interface : confirmation de suppression
# ---------------------------------------------------------------------------


def render_delete_confirmation(expense_id: int, currency: str, db_path=None) -> None:
    """Bloc de confirmation explicite avant suppression."""
    expense = db.get_expense(expense_id, db_path=db_path)
    if expense is None:
        st.info("Cette dépense n'existe plus.")
        return

    st.markdown(
        html_block(
            f"""
            <div class="alert alert-danger">
                <span>⚠️</span>
                <span>
                    <strong>Confirmer la suppression</strong> — vous êtes sur le point de supprimer
                    définitivement la dépense <strong>n° {int(expense["id"])}</strong>
                    « <strong>{esc(expense["description"])}</strong> » de
                    <strong>{esc(format_money(expense["amount"], currency))}</strong>
                    du {esc(french_short_date(expense["date"]))}. Cette action est irréversible.
                </span>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    col1, col2, _ = st.columns([1, 1, 4])
    with col1:
        if st.button("🗑️ Supprimer définitivement", type="primary", width="stretch"):
            result = remove_expense(expense_id, db_path=db_path)
            st.session_state.pop(CONFIRM_STATE_KEY, None)
            _report(result)
            st.rerun()
    with col2:
        if st.button("Annuler", width="stretch"):
            st.session_state.pop(CONFIRM_STATE_KEY, None)
            st.rerun()


# ---------------------------------------------------------------------------
# Interface : fiche détaillée
# ---------------------------------------------------------------------------


def render_expense_details(expense_id: int, currency: str, db_path=None) -> None:
    """Fiche détaillée d'une dépense."""
    expense = db.get_expense(expense_id, db_path=db_path)
    if expense is None:
        st.warning("Dépense introuvable.")
        return

    note = (expense.get("note") or "").strip() or "—"
    st.markdown(
        detail_card(
            icon=category_icon(expense["category"]),
            title=expense["description"],
            subtitle=f'{expense["category"]} · n° {int(expense["id"])}',
            amount=esc(format_money(expense["amount"], currency)),
            fields=(
                ("Date", french_short_date(expense["date"])),
                ("Mode de paiement", f'{payment_icon(expense["payment_method"])} {expense["payment_method"]}'),
                ("Enregistrée le", str(expense["created_at"])[:16]),
                ("Note", note),
            ),
        ),
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Interface : lignes de dépenses réutilisables
# ---------------------------------------------------------------------------


def render_expense_rows(
    expenses: List[Dict[str, Any]],
    currency: str,
    key_prefix: str = "row",
    db_path=None,
) -> None:
    """Affiche une liste de dépenses avec les actions Modifier / Supprimer / Détails.

    Ce composant est partagé par les modules « Gestion des dépenses » et
    « Historique » afin d'éviter toute duplication de code.
    """
    if not expenses:
        st.markdown(
            "<div class='empty-inline'>Aucune dépense à afficher.</div>",
            unsafe_allow_html=True,
        )
        return

    for expense in expenses:
        note = (expense.get("note") or "").strip()
        meta_parts = [
            expense["category"],
            french_short_date(expense["date"]),
            f'{payment_icon(expense["payment_method"])} {expense["payment_method"]}',
        ]
        if note:
            meta_parts.append(f'📝 {note[:40]}')
        st.markdown(
            list_row(
                icon=category_icon(expense["category"]),
                title=expense["description"],
                meta=" · ".join(str(part) for part in meta_parts),
                amount=esc(format_money(expense["amount"], currency)),
                tag=f'n° {int(expense["id"])}',
            ),
            unsafe_allow_html=True,
        )
        st.markdown("<div class='row-actions'></div>", unsafe_allow_html=True)
        col1, col2, col3 = st.columns([1, 1, 1])
        with col1:
            if st.button("✏️ Modifier", key=f"{key_prefix}_edit_{expense['id']}", width="stretch"):
                st.session_state[EDIT_STATE_KEY] = int(expense["id"])
                st.session_state.pop(CONFIRM_STATE_KEY, None)
                st.session_state.pop(DETAILS_STATE_KEY, None)
                st.rerun()
        with col2:
            if st.button("🗑️ Supprimer", key=f"{key_prefix}_delete_{expense['id']}", width="stretch"):
                st.session_state[CONFIRM_STATE_KEY] = int(expense["id"])
                st.session_state.pop(EDIT_STATE_KEY, None)
                st.session_state.pop(DETAILS_STATE_KEY, None)
                st.rerun()
        with col3:
            if st.button("🔍 Détails", key=f"{key_prefix}_details_{expense['id']}", width="stretch"):
                st.session_state[DETAILS_STATE_KEY] = int(expense["id"])
                st.session_state.pop(EDIT_STATE_KEY, None)
                st.session_state.pop(CONFIRM_STATE_KEY, None)
                st.rerun()
        st.markdown("<div class='divider'></div>", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Page « Gestion des dépenses »
# ---------------------------------------------------------------------------


def render_expenses_page(db_path=None) -> None:
    """Rend le MODULE 2 : gestion des dépenses.

    Regroupe le formulaire d'ajout, l'édition d'une dépense existante, la
    recherche, les filtres et les actions de suppression (avec confirmation).
    """
    currency = db.get_settings(db_path)["currency"]

    st.markdown(
        appbar(
            title="Gestion des dépenses",
            subtitle="Enregistrez, modifiez ou consultez le détail de vos dépenses.",
            eyebrow="Expense Tracker",
        ),
        unsafe_allow_html=True,
    )

    edit_id = st.session_state.get(EDIT_STATE_KEY)
    confirm_id = st.session_state.get(CONFIRM_STATE_KEY)

    # --- Confirmation de suppression (priorité sur les autres panneaux) ----
    if confirm_id:
        render_delete_confirmation(confirm_id, currency, db_path=db_path)
        st.markdown("<div class='block-gap'></div>", unsafe_allow_html=True)

    # --- Formulaire d'ajout / modification ---------------------------------
    expense = db.get_expense(edit_id, db_path=db_path) if edit_id else None
    if edit_id and expense is None:
        st.warning("Cette dépense n'existe plus.")
        st.session_state.pop(EDIT_STATE_KEY, None)
        expense = None

    render_expense_form(
        expense=expense,
        key_prefix="page_expense",
        on_saved=None,
        on_cancel=(
            (lambda: st.session_state.pop(EDIT_STATE_KEY, None)) if expense is not None else None
        ),
        db_path=db_path,
    )

    # --- Fiche détaillée ---------------------------------------------------
    details_id = st.session_state.get(DETAILS_STATE_KEY)
    if details_id and not confirm_id:
        st.markdown("<div class='block-gap'></div>", unsafe_allow_html=True)
        render_expense_details(details_id, currency, db_path=db_path)
        if st.button("Fermer le détail", key="exp_close_details"):
            st.session_state.pop(DETAILS_STATE_KEY, None)
            st.rerun()

    # --- Recherche et filtres ---------------------------------------------
    st.markdown("<div class='block-gap'></div>", unsafe_allow_html=True)
    st.markdown(
        panel(
            "Rechercher une dépense",
            "",
            subtitle="Filtrez par mot-clé, catégorie, mode de paiement, dates ou montant.",
            tight=True,
        ),
        unsafe_allow_html=True,
    )
    filters = render_filter_bar(currency=currency, db_path=db_path, key_prefix="exp")

    results = db.get_expenses(
        start_date=filters["start_date"],
        end_date=filters["end_date"],
        category=filters["category"],
        payment_method=filters["payment_method"],
        search=filters["search"],
        order_by="date",
        order_dir="DESC",
        db_path=db_path,
    )
    if filters["min_amount"] is not None and results:
        results = [e for e in results if to_decimal(e["amount"]) >= filters["min_amount"]]

    total = safe_sum([to_decimal(e["amount"]) for e in results])
    st.markdown(
        alert(
            f'<strong>{format_int(len(results))}</strong> dépense(s) trouvée(s) pour un total de '
            f'<strong>{esc(format_money(total, currency))}</strong>'
            + (" — 20 plus récentes affichées" if len(results) > 20 else ""),
            "accent",
        ),
        unsafe_allow_html=True,
    )

    if not results:
        st.markdown(
            html_block(
                """
                <div class="empty">
                    <div class="empty-icon">🔍</div>
                    <div class="empty-title">Aucune dépense trouvée</div>
                    <div class="empty-text">
                        Aucune dépense ne correspond à votre recherche. Utilisez le formulaire
                        ci-dessus pour en ajouter une, ou élargissez vos filtres.
                    </div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
    else:
        render_expense_rows(results[:20], currency, key_prefix="exp_page", db_path=db_path)
        if len(results) > 20:
            st.markdown(
                "<div class='empty-inline'>Affinez votre recherche ou consultez l'onglet « Historique » "
                "pour paginer l'ensemble des résultats.</div>",
                unsafe_allow_html=True,
            )