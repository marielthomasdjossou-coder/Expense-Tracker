"""
budgets.py — MODULE 4 : Gestion des budgets.

Responsabilité :
    - calcul de l'état d'un budget (consommé, restant, dépassement) ;
    - définition / modification du budget mensuel global et des budgets
      par catégorie ;
    - alertes visuelles à 75 %, 90 % et 100 % du budget ;
    - rendu de la page « Budgets ».

Règle métier importante : un budget restant n'est JAMAIS affiché comme une
valeur positive lorsqu'il est dépassé — le dépassement est affiché tel quel.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

import database as db
from utils import (
    MONTHS_FR,
    alert,
    appbar,
    budget_panel,
    category_icon,
    esc,
    format_int,
    format_money,
    format_percent,
    html_block,
    iso,
    month_bounds,
    month_label,
    panel,
    quantize_money,
    safe_ratio,
    safe_sum,
    validate_budget,
)

#: Seuils d'alerte (en pourcentage du budget consommé).
THRESHOLD_WARNING = Decimal("75")
THRESHOLD_DANGER = Decimal("90")
THRESHOLD_EXCEEDED = Decimal("100")


# ---------------------------------------------------------------------------
# Logique métier
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BudgetStatus:
    """État d'un budget pour un mois donné."""

    label: str
    budget: Decimal
    spent: Decimal
    percent: float          # 0 → ∞ (non borné)
    remaining: Decimal      # toujours >= 0
    overrun: Decimal        # > 0 uniquement en cas de dépassement
    state: str              # "none" | "ok" | "warning" | "danger" | "exceeded"

    @property
    def is_defined(self) -> bool:
        """Budget effectivement défini (montant > 0)."""
        return self.budget > 0

    @property
    def is_exceeded(self) -> bool:
        """Budget atteint ou dépassé."""
        return self.is_defined and self.spent >= self.budget

    @property
    def display_percent(self) -> str:
        """Pourcentage affichable."""
        return format_percent(self.percent)

    @property
    def bar_percent(self) -> float:
        """Progression affichée dans la barre (bornée à 100 %)."""
        return min(max(self.percent, 0.0), 100.0)

    @property
    def css_state(self) -> str:
        """État traduit en classe CSS."""
        return {
            "none": "none",
            "ok": "ok",
            "warning": "warn",
            "danger": "crit",
            "exceeded": "over",
        }[self.state]


def compute_budget_status(
    label: str,
    budget: Optional[Any],
    spent: Optional[Any],
) -> BudgetStatus:
    """Calcule l'état d'un budget à partir du montant alloué et du dépensé."""
    budget_d = quantize_money(budget or 0)
    spent_d = quantize_money(spent or 0)
    percent = safe_ratio(spent_d, budget_d, default=0.0) * 100
    percent_dec = Decimal(str(round(percent, 6)))

    if budget_d <= 0:
        state = "none"
    elif percent_dec >= THRESHOLD_EXCEEDED:
        state = "exceeded"
    elif percent_dec >= THRESHOLD_DANGER:
        state = "danger"
    elif percent_dec >= THRESHOLD_WARNING:
        state = "warning"
    else:
        state = "ok"

    return BudgetStatus(
        label=label,
        budget=budget_d,
        spent=spent_d,
        percent=percent,
        remaining=max(budget_d - spent_d, Decimal("0")),
        overrun=max(spent_d - budget_d, Decimal("0")),
        state=state,
    )


def month_budget_report(
    year: int,
    month: int,
    currency: str,
    db_path=None,
) -> Dict[str, Any]:
    """Rapport complet des budgets d'un mois (global + catégories).

    Le budget global retenu est celui du mois ; à défaut, le budget mensuel
    par défaut défini dans les paramètres est appliqué.
    """
    start, end = month_bounds(year, month)
    start_iso, end_iso = iso(start), iso(end)

    settings = db.get_settings(db_path)
    default_budget = quantize_money(settings.get("default_budget") or 0)
    budgets = db.get_budgets_map(month, year, db_path=db_path)

    global_stored = budgets.get(db.GLOBAL_BUDGET_CATEGORY)
    global_budget = global_stored if global_stored else default_budget
    global_source = "défini pour ce mois" if global_stored else "budget par défaut"

    global_spent = db.total_amount(start_iso, end_iso, db_path=db_path)
    global_status = compute_budget_status("Budget mensuel global", global_budget, global_spent)

    category_totals = {
        item["category"]: item["total"]
        for item in db.totals_by_category(start_iso, end_iso, db_path=db_path)
    }
    category_counts = {
        item["category"]: int(item["transactions"])
        for item in db.totals_by_category(start_iso, end_iso, db_path=db_path)
    }

    from expenses import available_categories

    categories = [c for c in available_categories(db_path) if c != db.GLOBAL_BUDGET_CATEGORY]

    lines: List[Dict[str, Any]] = []
    for name in categories:
        stored = budgets.get(name)
        status = compute_budget_status(name, stored, category_totals.get(name, Decimal("0")))
        lines.append(
            {
                "category": name,
                "status": status,
                "stored": stored,
                "spent": category_totals.get(name, Decimal("0")),
                "transactions": category_counts.get(name, 0),
            }
        )

    # Catégories orphelines : budget défini pour une catégorie supprimée.
    for name, amount in budgets.items():
        if name == db.GLOBAL_BUDGET_CATEGORY or any(l["category"] == name for l in lines):
            continue
        status = compute_budget_status(name, amount, category_totals.get(name, Decimal("0")))
        lines.append(
            {
                "category": name,
                "status": status,
                "stored": amount,
                "spent": category_totals.get(name, Decimal("0")),
                "transactions": category_counts.get(name, 0),
            }
        )

    defined = [l for l in lines if l["stored"]]
    exceeded = [l for l in lines if l["status"].is_exceeded]

    return {
        "year": year,
        "month": month,
        "start": start_iso,
        "end": end_iso,
        "currency": currency,
        "global": global_status,
        "global_source": global_source,
        "global_stored": global_stored,
        "lines": lines,
        "defined_count": len(defined),
        "exceeded_count": len(exceeded),
        "alert_count": len(
            [l for l in lines if l["status"].state in ("warning", "danger", "exceeded")]
        ),
        "total_budget": safe_sum([l["stored"] for l in defined]),
        "total_spent_categories": safe_sum(category_totals.values()),
    }


# ---------------------------------------------------------------------------
# Rendu : alertes et panneaux
# ---------------------------------------------------------------------------


def _state_label(state: str) -> str:
    """Libellé lisible d'un état de budget."""
    return {
        "none": "Non défini",
        "ok": "Sur la bonne voie",
        "warning": "75 % atteint",
        "danger": "90 % atteint",
        "exceeded": "Dépassé",
    }[state]


def _alert_block(status: "BudgetStatus", currency: str) -> str:
    """Bandeau d'alerte selon le seuil franchi."""
    if status.state == "exceeded":
        return alert(
            f"<strong>Budget dépassé</strong> — vous avez dépassé de "
            f"<strong>{esc(format_money(status.overrun, currency))}</strong> "
            f"({esc(status.display_percent)} du budget).",
            "danger",
        )
    if status.state == "danger":
        return alert(
            f"<strong>90 % du budget consommé</strong> — il ne reste que "
            f"<strong>{esc(format_money(status.remaining, currency))}</strong>.",
            "warn",
        )
    if status.state == "warning":
        return alert(
            f"<strong>75 % du budget consommé</strong> — il reste "
            f"<strong>{esc(format_money(status.remaining, currency))}</strong>.",
            "warn",
        )
    return ""


def _budget_card(
    title: str,
    icon: str,
    subtitle: str,
    status: "BudgetStatus",
    currency: str,
    budget_defined: bool,
) -> str:
    """Panneau de budget (global ou catégorie)."""
    if not budget_defined:
        return budget_panel(
            title=title,
            icon=icon,
            subtitle=subtitle,
            budget=None,
            spent=format_money(status.spent, currency),
            remaining="—",
            percent=status.percent,
            state="none",
            badge=_state_label("none"),
        )
    return budget_panel(
        title=title,
        icon=icon,
        subtitle=subtitle,
        budget=format_money(status.budget, currency),
        spent=format_money(status.spent, currency),
        remaining=(
            f"−{format_money(status.overrun, currency)}"
            if status.is_exceeded
            else format_money(status.remaining, currency)
        ),
        percent=status.percent,
        state=status.css_state,
        badge=_state_label(status.state),
        meta=(
            f"{status.display_percent} consommé"
            + (
                f" · dépassement de {format_money(status.overrun, currency)}"
                if status.is_exceeded
                else ""
            )
        ),
        alert_block=_alert_block(status, currency),
    )


# ---------------------------------------------------------------------------
# Page Streamlit
# ---------------------------------------------------------------------------


def render_budgets_page(db_path=None) -> None:
    """Rend le MODULE 4 : Budgets."""
    currency = db.get_settings(db_path)["currency"]
    today = date.today()

    st.markdown(
        appbar(
            title="Budgets",
            subtitle="Fixez un plafond mensuel global et par catégorie, puis suivez votre consommation.",
            eyebrow="Expense Tracker",
        ),
        unsafe_allow_html=True,
    )

    # --- Sélection du mois -------------------------------------------------
    years = _available_years(db_path)
    default_year_index = years.index(today.year) if today.year in years else len(years) - 1
    st.markdown("<div class='seg-wrap'>", unsafe_allow_html=True)
    col_m, col_y = st.columns([1, 1])
    with col_m:
        month_name = st.selectbox(
            "Mois",
            options=list(MONTHS_FR),
            index=today.month - 1,
            key="budget_month",
        )
    with col_y:
        year = st.selectbox(
            "Année", options=years, index=default_year_index, key="budget_year"
        )
    st.markdown("</div>", unsafe_allow_html=True)
    month = MONTHS_FR.index(month_name) + 1

    report = month_budget_report(year, month, currency, db_path=db_path)
    global_status = report["global"]

    # --- Budget global -----------------------------------------------------
    st.markdown(
        _budget_card(
            title="Budget mensuel global",
            icon="🎯",
            subtitle=f"{month_label(year, month)} · {report['global_source']}",
            status=global_status,
            currency=currency,
            budget_defined=global_status.is_defined,
        ),
        unsafe_allow_html=True,
    )

    if not global_status.is_defined:
        st.markdown(
            alert(
                "Aucun budget mensuel n'est encore défini. Renseignez le formulaire "
                "ci-dessous pour activer le suivi.",
                "info",
            ),
            unsafe_allow_html=True,
        )

    with st.expander(
        "✏️ Définir ou modifier le budget mensuel global",
        expanded=not global_status.is_defined,
    ):
        with st.form(key="global_budget_form", clear_on_submit=False):
            col1, col2 = st.columns([2, 1])
            with col1:
                amount = st.number_input(
                    f"Budget global pour {month_label(year, month)}",
                    min_value=0.0,
                    value=float(global_status.budget) if global_status.is_defined else 0.0,
                    step=1000.0,
                    help="Montant maximum que vous souhaitez dépenser ce mois.",
                )
            with col2:
                apply_default = st.checkbox(
                    "En faire aussi le budget par défaut",
                    value=False,
                    help="Les mois sans budget spécifique utiliseront ce montant.",
                )
            if st.form_submit_button("💾 Enregistrer le budget", type="primary"):
                errors = validate_budget(amount)
                if errors:
                    for err in errors:
                        st.error(err)
                else:
                    db.set_budget(db.GLOBAL_BUDGET_CATEGORY, amount, month, year, db_path=db_path)
                    if apply_default:
                        db.update_settings(default_budget=amount, db_path=db_path)
                    st.success(
                        f"Budget global de {month_label(year, month)} enregistré : "
                        f"{format_money(amount, currency)}."
                    )
                    st.rerun()

    st.markdown("<div class='block-gap-lg'></div>", unsafe_allow_html=True)

    # --- Budgets par catégorie --------------------------------------------
    st.markdown(
        panel(
            "Budgets par catégorie",
            _summary_row(report, currency),
            subtitle="Définissez un plafond pour chaque poste de dépenses",
        ),
        unsafe_allow_html=True,
    )
    if report["lines"]:
        _render_budget_table(report)
    else:
        st.info("Aucune catégorie disponible.", icon="ℹ️")

    st.markdown("<div class='block-gap'></div>", unsafe_allow_html=True)

    defined_lines = [l for l in report["lines"] if l["stored"]]
    if defined_lines:
        for line in defined_lines:
            status = line["status"]
            st.markdown(
                _budget_card(
                    title=line["category"],
                    icon=category_icon(line["category"]),
                    subtitle=f"{format_int(line['transactions'])} transaction(s) ce mois",
                    status=status,
                    currency=currency,
                    budget_defined=True,
                ),
                unsafe_allow_html=True,
            )
    else:
        st.markdown(
            "<div class='empty-inline'>Aucun budget par catégorie défini pour ce mois. "
            "Ajoutez-en un avec le formulaire ci-dessous.</div>",
            unsafe_allow_html=True,
        )

    st.markdown("<div class='block-gap'></div>", unsafe_allow_html=True)

    # --- Formulaire : budget par catégorie --------------------------------
    st.markdown(
        panel(
            "Définir un budget par catégorie",
            "",
            subtitle=f"Le budget s'appliquera à {month_label(year, month)}.",
        ),
        unsafe_allow_html=True,
    )
    from expenses import available_categories

    options = [c for c in available_categories(db_path) if c != db.GLOBAL_BUDGET_CATEGORY]
    existing = {l["category"]: l for l in report["lines"]}
    if not options:
        options = list(existing.keys())

    with st.form(key="category_budget_form", clear_on_submit=True):
        col1, col2, col3 = st.columns([2, 1.2, 1])
        with col1:
            category = st.selectbox(
                "Catégorie",
                options=options,
                format_func=lambda c: f"{category_icon(c)}  {c}",
            )
        with col2:
            default_value = 0.0
            if category in existing and existing[category]["stored"]:
                default_value = float(existing[category]["stored"])
            amount = st.number_input(
                f"Budget ({currency})",
                min_value=0.0,
                value=default_value,
                step=500.0,
            )
        with col3:
            st.markdown("<div class='form-spacer'></div>", unsafe_allow_html=True)
            submitted_category = st.form_submit_button(
                "💾 Enregistrer", type="primary", width="stretch"
            )

    if submitted_category:
        errors = validate_budget(amount)
        if errors:
            for err in errors:
                st.error(err)
        elif not category:
            st.error("Sélectionnez une catégorie.")
        else:
            db.set_budget(category, amount, month, year, db_path=db_path)
            st.success(
                f"Budget « {category} » enregistré pour {month_label(year, month)} : "
                f"{format_money(amount, currency)}."
            )
            st.rerun()


def _summary_row(report: Dict[str, Any], currency: str) -> str:
    """Trois mini-statistiques récapitulatives des budgets du mois."""
    cells = [
        ("Budgets définis", format_int(report["defined_count"]), ""),
        ("Budget cumulé", format_money(report["total_budget"], currency), ""),
        ("Dépassements", format_int(report["exceeded_count"]), "danger"),
    ]
    blocks = []
    for label, value, tone in cells:
        tone_class = " text-danger" if tone == "danger" else ""
        blocks.append(
            html_block(
                f"""
                <div class="mini-stat">
                    <span>{esc(label)}</span>
                    <strong class="{tone_class.strip()}">{value}</strong>
                </div>
                """
            )
        )
    return f'<div class="stat-grid">{"".join(blocks)}</div>'


def _render_budget_table(report: Dict[str, Any]) -> None:
    """Tableau récapitulatif des budgets du mois."""
    currency = report["currency"]
    rows = []
    for line in report["lines"]:
        status = line["status"]
        rows.append(
            {
                "": f'{category_icon(line["category"])} {line["category"]}',
                "Budget": format_money(status.budget, currency) if status.is_defined else "—",
                "Dépensé": format_money(status.spent, currency),
                "Restant": (
                    f"−{format_money(status.overrun, currency)}"
                    if status.is_exceeded
                    else (format_money(status.remaining, currency) if status.is_defined else "—")
                ),
                "Consommé": status.display_percent if status.is_defined else "—",
                "État": _state_label(status.state),
            }
        )
    st.dataframe(
        pd.DataFrame(rows),
        width="stretch",
        hide_index=True,
        column_config={"": st.column_config.TextColumn("Catégorie")},
    )


def _available_years(db_path=None) -> List[int]:
    """Années proposées dans le sélecteur (année en cours + années utilisées)."""
    years = {date.today().year}
    try:
        with db.connect(db_path) as conn:
            for row in conn.execute("SELECT DISTINCT year FROM budgets"):
                years.add(int(row["year"]))
            for row in conn.execute(
                "SELECT DISTINCT strftime('%Y', date) AS y FROM expenses"
            ):
                if row["y"]:
                    years.add(int(row["y"]))
    except Exception:  # pragma: no cover - base illisible
        pass
    return sorted(years)