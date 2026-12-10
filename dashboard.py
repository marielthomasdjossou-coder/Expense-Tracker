"""
dashboard.py — MODULE 1 : Tableau de bord.

Responsabilité :
    - calcul des indicateurs clés (total, transactions, moyenne journalière,
      catégorie dominante, budget restant, part du budget consommée) ;
    - filtres de période (« ce mois-ci », « mois précédent », « cette année »,
      « toute la période », « période personnalisée ») avec recalcul automatique ;
    - rendu de la page d'accueil.

Mise en page : barre supérieure (contexte + filtre segmenté), carte héros en
dégradé (montant phare + progression du budget), cartes de statistiques, puis
les panneaux « tendance », « top catégories », « modes de paiement » et
« dernières transactions ».

Les indicateurs sont recalculés à chaque changement de filtre car Streamlit
réexécute le script : aucune valeur n'est mise en cache artificiellement.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")  # backend non interactif

import matplotlib.pyplot as plt
import matplotlib.ticker
import streamlit as st

import database as db
from utils import (
    alert,
    appbar,
    category_color,
    category_icon,
    esc,
    format_amount_short,
    format_int,
    format_money,
    format_percent,
    format_ratio_percent,
    french_long_date,
    french_short_date,
    hero_card,
    html_block,
    iso,
    list_row,
    method_row,
    month_label_short,
    panel,
    payment_icon,
    Period,
    quantize_money,
    rank_row,
    resolve_period,
    safe_divide,
    safe_ratio,
    safe_sum,
    segmented_control,
    stat_card,
    stat_grid,
    to_decimal,
)

EMERALD = "#059669"
EMERALD_LIGHT = "#10b981"
EMERALD_SOFT = "#a7f3d0"
GRID_COLOR = "#eef0f3"
MPL_RC = {
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.edgecolor": "#d7dae0",
    "text.color": "#475467",
    "xtick.color": "#667085",
    "ytick.color": "#667085",
    "axes.grid": True,
    "grid.color": "#eef0f3",
    "grid.linewidth": 0.9,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "axes.titlelocation": "left",
}

#: Filtres courts affichés dans le contrôle segmenté.
PERIOD_SEGMENTS: Tuple[str, ...] = ("Ce mois-ci", "Mois préc.", "Cette année", "Tout")


# ---------------------------------------------------------------------------
# Calculs
# ---------------------------------------------------------------------------


def period_budget(
    period: Period,
    db_path=None,
) -> Tuple[Decimal, str]:
    """Budget global cumulé couvrant la période + description de la source."""
    settings = db.get_settings(db_path)
    default_budget = quantize_money(settings.get("default_budget") or 0)

    months = period.months()
    if not months:  # période « Toute la période » ou période vide
        months = [(date.today().year, date.today().month)]

    total = Decimal("0")
    sources = set()
    for year, month in months:
        budgets = db.get_budgets_map(month, year, db_path=db_path)
        stored = budgets.get(db.GLOBAL_BUDGET_CATEGORY)
        if stored:
            total += stored
            sources.add("mois")
        elif default_budget > 0:
            total += default_budget
            sources.add("defaut")
    if not sources:
        return Decimal("0"), "aucun budget"
    if sources == {"defaut"}:
        return total, "budget par défaut"
    if sources == {"mois"}:
        return total, "budget mensuel"
    return total, "budget mensuel + défaut"


def dashboard_metrics(
    period: Period,
    db_path=None,
) -> Dict[str, Any]:
    """Calcule l'ensemble des indicateurs du tableau de bord."""
    start_iso = iso(period.start) if period.start else None
    end_iso = iso(period.end) if period.end else None

    bounds = db.get_date_limits(db_path=db_path)
    if bounds[0] is None:
        # Base vide : tous les indicateurs sont à zéro, aucune invention.
        return {
            "empty": True,
            "period": period,
            "total": Decimal("0"),
            "count": 0,
            "daily_average": Decimal("0"),
            "days": max(period.days, 1),
            "top_category": None,
            "top_category_amount": Decimal("0"),
            "categories": [],
            "budget": Decimal("0"),
            "budget_source": "aucun budget",
            "remaining": Decimal("0"),
            "overrun": Decimal("0"),
            "budget_percent": 0.0,
            "average_transaction": Decimal("0"),
            "largest": None,
            "payment_methods": [],
            "monthly": [],
            "previous_total": Decimal("0"),
            "currency_suffix": "",
        }

    # Période « Toute la période » : on se cale sur les données réelles.
    if period.mode == "Toute la période":
        first, last = bounds
        start_iso, end_iso = first, last
        period = Period(
            "Toute la période",
            datetime.strptime(first, "%Y-%m-%d").date(),
            datetime.strptime(last, "%Y-%m-%d").date(),
            "Toute la période",
        )

    expenses = db.get_expenses(start_iso, end_iso, db_path=db_path)
    amounts = [to_decimal(e["amount"]) for e in expenses]
    total = safe_sum(amounts)
    count = len(expenses)
    categories = db.totals_by_category(start_iso, end_iso, db_path=db_path)
    top_category = categories[0]["category"] if categories else None
    top_amount = categories[0]["total"] if categories else Decimal("0")

    days = max(period.days, 1)
    daily_average = safe_divide(total, days)

    budget, budget_source = period_budget(period, db_path=db_path)
    remaining = max(budget - total, Decimal("0"))
    overrun = max(total - budget, Decimal("0"))
    budget_percent = safe_ratio(total, budget) * 100 if budget > 0 else 0.0

    return {
        "empty": False,
        "period": period,
        "start": start_iso,
        "end": end_iso,
        "total": total,
        "count": count,
        "daily_average": daily_average,
        "days": days,
        "top_category": top_category,
        "top_category_amount": top_amount,
        "categories": categories,
        "budget": budget,
        "budget_source": budget_source,
        "remaining": remaining,
        "overrun": overrun,
        "budget_percent": budget_percent,
        "average_transaction": safe_divide(total, count),
        "largest": max(expenses, key=lambda e: to_decimal(e["amount"])) if expenses else None,
        "payment_methods": db.totals_by_payment_method(start_iso, end_iso, db_path=db_path),
        "monthly": db.totals_by_month(db_path=db_path),
        "previous_total": _previous_period_total(period, db_path=db_path),
        "currency_suffix": _currency_suffix(db_path),
        "expenses": expenses,
    }


def _currency_suffix(db_path=None) -> str:
    """Suffixe compact de devise (« F CFA ») pour la carte héros."""
    from utils import currency_symbol

    return currency_symbol(db.get_settings(db_path)["currency"])


def _previous_period_total(period: Period, db_path=None) -> Decimal:
    """Total de la période immédiatement antérieure (pour la tendance)."""
    if period.start is None or period.end is None:
        return Decimal("0")
    length = (period.end - period.start).days + 1
    previous_end = period.start - timedelta_days(1)
    previous_start = previous_end - timedelta_days(length - 1)
    return db.total_amount(
        iso(previous_start), iso(previous_end), db_path=db_path
    )


def timedelta_days(value: int):
    """Petit utilitaire pour rester lisible sans importer datetime ici."""
    from datetime import timedelta

    return timedelta(days=value)


# ---------------------------------------------------------------------------
# Graphique : tendance des derniers mois
# ---------------------------------------------------------------------------


def sparkline_months(monthly: Sequence[Dict[str, Any]], currency: str) -> plt.Figure:
    """Courbe compacte des derniers mois (visuel d'appui)."""
    if not monthly:
        with plt.rc_context(MPL_RC):
            fig, ax = plt.subplots(figsize=(7.4, 2.9))
            ax.set_axis_off()
            ax.text(
                0.5, 0.5, "Aucune donnée",
                ha="center", va="center", fontsize=11, color="#98a2b3",
            )
        return fig

    data = monthly[-8:]
    labels = [month_label_short(int(m["year"]), int(m["month"])) for m in data]
    values = [float(to_decimal(m["total"])) for m in data]
    positions = list(range(len(values)))

    with plt.rc_context(MPL_RC):
        fig, ax = plt.subplots(figsize=(7.4, 2.9))
        ax.plot(
            positions, values,
            color=EMERALD, linewidth=2.4, marker="o",
            markersize=6, markerfacecolor="white", markeredgewidth=2.2, zorder=3,
        )
        ax.fill_between(positions, values, color=EMERALD_LIGHT, alpha=0.12, zorder=2)
        for x, y in zip(positions, values):
            ax.annotate(
                format_amount_short(y, currency),
                xy=(x, y), xytext=(0, 9), textcoords="offset points",
                ha="center", fontsize=8, color="#475467",
            )
        ax.set_xticks(positions)
        ax.set_xticklabels(labels, fontsize=8.5)
        ax.set_ylim(0, max(values) * 1.35)
        ax.yaxis.set_major_formatter(
            matplotlib.ticker.FuncFormatter(lambda v, _p: format_amount_short(v, currency))
        )
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        ax.set_axisbelow(True)
        fig.tight_layout()
        return fig


# ---------------------------------------------------------------------------
# Rendu des blocs
# ---------------------------------------------------------------------------


def _budget_progress(percent: float) -> Tuple[str, str]:
    """Couleur + libellé d'état selon le pourcentage de budget consommé."""
    if percent >= 100:
        return "#dc2626", "exceeded"
    if percent >= 90:
        return "#ea580c", "danger"
    if percent >= 75:
        return "#f59e0b", "warning"
    return "#10b981", "ok"


def _kpi_cards(metrics: Dict[str, Any], currency: str) -> str:
    """Les quatre cartes de statistiques autour du héros."""
    top_text = metrics["top_category"] or "—"
    top_sub = (
        f'{format_money(metrics["top_category_amount"], currency)} · '
        f'{format_ratio_percent(metrics["top_category_amount"], metrics["total"])} du total'
        if metrics["top_category"]
        else "Aucune dépense sur la période"
    )

    variation = ""
    previous = metrics["previous_total"]
    if previous > 0 and metrics["total"] > 0:
        delta = safe_divide(metrics["total"] - previous, previous) * Decimal(100)
        if delta > 0:
            variation = f'<span class="up">▲ {format_percent(delta)}</span> vs période précédente'
        elif delta < 0:
            variation = f'<span class="down">▼ {format_percent(abs(delta))}</span> vs période précédente'
        else:
            variation = "Stable vs période précédente"

    cards = [
        stat_card(
            "Transactions",
            esc(format_int(metrics["count"])),
            variation or f"sur {format_int(metrics['days'])} jour(s)",
            icon="🧾",
            accent=True,
        ),
        stat_card(
            "Moyenne par jour",
            esc(format_money(metrics["daily_average"], currency)),
            f'panier moyen {esc(format_money(metrics["average_transaction"], currency))}',
            icon="📅",
        ),
        stat_card(
            "Catégorie dominante",
            f'{category_icon(top_text)} {esc(top_text)}',
            esc(top_sub),
            icon="🏆",
            small=True,
        ),
        stat_card(
            "Budget restant",
            esc(
                f'−{format_money(metrics["overrun"], currency)}'
                if metrics["overrun"] > 0
                else (format_money(metrics["remaining"], currency) if metrics["budget"] > 0 else "—")
            ),
            f'{esc(format_percent(metrics["budget_percent"]))} du budget consommé'
            if metrics["budget"] > 0
            else "aucun budget défini",
            icon="🪙",
        ),
    ]
    return stat_grid(cards)


def _top_categories_block(metrics: Dict[str, Any], currency: str) -> str:
    """Top 5 des catégories avec barres de progression."""
    categories = metrics["categories"][:5]
    if not categories:
        return '<div class="empty-inline">Aucune catégorie à afficher pour cette période.</div>'
    total = metrics["total"]
    rows = []
    for position, item in enumerate(categories, start=1):
        share = safe_ratio(item["total"], total) * 100
        rows.append(
            rank_row(
                icon=category_icon(item["category"]),
                name=f'{position}. {item["category"]}',
                percent=share,
                amount=esc(format_money(item["total"], currency)),
                share=esc(format_percent(share)),
                color=category_color(item["category"], position),
            )
        )
    return f'<div class="list">{"".join(rows)}</div>'


def _payment_methods_block(metrics: Dict[str, Any], currency: str) -> str:
    """Répartition par mode de paiement."""
    methods = metrics["payment_methods"]
    if not methods:
        return '<div class="empty-inline">Aucun mode de paiement enregistré.</div>'
    total = safe_sum([m["total"] for m in methods])
    rows = [
        method_row(
            icon=payment_icon(item["payment_method"]),
            name=item["payment_method"],
            amount=esc(format_money(item["total"], currency)),
            share=esc(format_percent(safe_ratio(item["total"], total) * 100)),
        )
        for item in methods
    ]
    return f'<div class="list-methods">{"".join(rows)}</div>'


def _recent_transactions_block(metrics: Dict[str, Any], currency: str) -> str:
    """Cinq dépenses les plus récentes de la période."""
    expenses = metrics.get("expenses", [])[:5]
    if not expenses:
        return '<div class="empty-inline">Aucune dépense sur la période sélectionnée.</div>'
    rows = []
    for expense in expenses:
        note = (expense.get("note") or "").strip()
        meta_parts = [
            expense["category"],
            french_short_date(expense["date"]),
            f'{payment_icon(expense["payment_method"])} {expense["payment_method"]}',
        ]
        if note:
            meta_parts.append(f'📝 {note[:30]}')
        rows.append(
            list_row(
                icon=category_icon(expense["category"]),
                title=expense["description"],
                meta=" · ".join(str(p) for p in meta_parts),
                amount=esc(format_money(expense["amount"], currency)),
                tag=f'n° {int(expense["id"])}',
            )
        )
    return f'<div class="list">{"".join(rows)}</div>'


def _details_panel(metrics: Dict[str, Any], currency: str) -> None:
    """Panneau repliable expliquant chaque calcul de la période."""
    period = metrics["period"]
    span = (
        f'du {french_long_date(period.start)} au {french_long_date(period.end)}'
        if period.start and period.end
        else "sur l'ensemble des données enregistrées"
    )
    items = [
        ("Période analysée", f'{period.label} ({span})'),
        ("Jours retenus", format_int(metrics["days"])),
        ("Total des dépenses", f'{format_money(metrics["total"], currency)} sur {format_int(metrics["count"])} transactions'),
        ("Moyenne par jour", f'total ÷ jours = {format_money(metrics["daily_average"], currency)}'),
        ("Panier moyen", f'total ÷ transactions = {format_money(metrics["average_transaction"], currency)}'),
        (
            "Dépense la plus élevée",
            f'{format_money(to_decimal(metrics["largest"]["amount"]), currency)} ({metrics["largest"]["description"]})'
            if metrics["largest"]
            else "—",
        ),
        ("Budget retenu", f'{format_money(metrics["budget"], currency)} ({metrics["budget_source"]})'),
        ("Part du budget consommée", format_percent(metrics["budget_percent"])),
    ]
    st.markdown(
        html_block(
            "".join(
                f'<li><strong>{esc(label)}</strong> — {esc(value)}</li>' for label, value in items
            ).join(["<ul class='calc-list'>", "</ul>"])
        ),
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Page Streamlit
# ---------------------------------------------------------------------------


def render_dashboard_page(db_path=None) -> None:
    """Rend le MODULE 1 : Tableau de bord."""
    currency = db.get_settings(db_path)["currency"]

    _render_appbar(db_path=db_path)
    period = _resolve_period_from_state(db_path=db_path)
    metrics = dashboard_metrics(period, db_path=db_path)

    if metrics["empty"]:
        _render_empty_state()
        return

    # --- Carte héros -------------------------------------------------------
    st.markdown(
        hero_card(
            label=f'Total des dépenses · {period.label}',
            amount=esc(format_money(metrics["total"], currency)),
            currency_suffix="",
            delta=_hero_delta(metrics),
            delta_direction=_hero_delta_direction(metrics),
            progress_percent=metrics["budget_percent"],
            progress_title="Budget consommé",
            progress_value=esc(format_percent(metrics["budget_percent"])),
            metrics=(
                ("Budget", format_money(metrics["budget"], currency)),
                ("Restant", format_money(metrics["remaining"], currency)),
                ("Dépassement", format_money(metrics["overrun"], currency)),
            ),
        ),
        unsafe_allow_html=True,
    )
    if metrics["overrun"] > 0:
        st.markdown(
            alert(
                f'Budget dépassé de <strong>{esc(format_money(metrics["overrun"], currency))}</strong> '
                f'sur la période « {esc(period.label)} ».',
                "danger",
            ),
            unsafe_allow_html=True,
        )
    elif metrics["budget_percent"] >= 90:
        st.markdown(
            alert(
                f'90 % du budget consommé : il reste '
                f'<strong>{esc(format_money(metrics["remaining"], currency))}</strong>.',
                "warn",
            ),
            unsafe_allow_html=True,
        )
    elif metrics["budget_percent"] >= 75:
        st.markdown(
            alert(
                f'75 % du budget consommé : il reste '
                f'<strong>{esc(format_money(metrics["remaining"], currency))}</strong>.',
                "warn",
            ),
            unsafe_allow_html=True,
        )

    # --- Cartes de statistiques -------------------------------------------
    st.markdown('<div class="block-gap"></div>', unsafe_allow_html=True)
    st.markdown(_kpi_cards(metrics, currency), unsafe_allow_html=True)

    # --- Tendance + top catégories -----------------------------------------
    st.markdown('<div class="block-gap-lg"></div>', unsafe_allow_html=True)
    col_trend, col_top = st.columns([1.55, 1])
    with col_trend:
        _render_trend(metrics, currency)
    with col_top:
        st.markdown(
            panel(
                "Top catégories",
                _top_categories_block(metrics, currency),
                subtitle="Sur la période sélectionnée",
            ),
            unsafe_allow_html=True,
        )

    # --- Modes de paiement + transactions récentes -------------------------
    st.markdown('<div class="block-gap-lg"></div>', unsafe_allow_html=True)
    col_methods, col_recent = st.columns([1, 1.55])
    with col_methods:
        st.markdown(
            panel(
                "Modes de paiement",
                _payment_methods_block(metrics, currency),
                subtitle="Répartition des dépenses",
            ),
            unsafe_allow_html=True,
        )
    with col_recent:
        st.markdown(
            panel(
                "Dernières transactions",
                _recent_transactions_block(metrics, currency),
                subtitle="Les 5 plus récentes de la période",
            ),
            unsafe_allow_html=True,
        )

    # --- Détail des calculs -------------------------------------------------
    st.markdown('<div class="block-gap-lg"></div>', unsafe_allow_html=True)
    with st.expander("🔍 Détail des calculs de la période", expanded=False):
        _details_panel(metrics, currency)


def _render_appbar(db_path=None) -> None:
    """Barre supérieure : titre de page + filtre de période segmenté."""
    tools = f'<span class="chip">Devise : {esc(db.get_settings(db_path)["currency"])}</span>'
    st.markdown(
        appbar(
            title="Tableau de bord",
            subtitle="Vue d'ensemble de vos finances : où en est votre budget et où va votre argent.",
            eyebrow="Expense Tracker",
            tools=tools,
        ),
        unsafe_allow_html=True,
    )
    st.markdown('<div class="seg-wrap">', unsafe_allow_html=True)
    # Le contrôle segmenté met à jour st.session_state : Streamlit relance
    # déjà le script de lui-même. Aucun st.rerun() ici — un second rerun
    # immédiat provoquerait une désynchronisation du DOM React.
    segmented_control(PERIOD_SEGMENTS, "dash_period", label="Période")
    st.markdown("</div>", unsafe_allow_html=True)


def _resolve_period_from_state(db_path=None) -> Period:
    """Résout la période choisie (segment + période personnalisée éventuelle)."""
    segment = st.session_state.get("dash_period", "Ce mois-ci")
    mapping = {
        "Ce mois-ci": "Ce mois-ci",
        "Mois préc.": "Le mois précédent",
        "Cette année": "Cette année",
        "Tout": "Toute la période",
    }
    if segment in mapping:
        return resolve_period(mapping[segment])

    # Période personnalisée : sélection explicite des bornes.
    bounds = db.get_date_limits(db_path=db_path)
    default_start = (
        datetime.strptime(bounds[0], "%Y-%m-%d").date() if bounds[0] else date.today().replace(day=1)
    )
    default_end = (
        datetime.strptime(bounds[1], "%Y-%m-%d").date() if bounds[1] else date.today()
    )
    col1, col2 = st.columns(2)
    with col1:
        start = st.date_input("Du", value=default_start, key="dash_start", format="DD/MM/YYYY")
    with col2:
        end = st.date_input("Au", value=default_end, key="dash_end", format="DD/MM/YYYY")
    return resolve_period("Personnalisée", start, end)


def _render_trend(metrics: Dict[str, Any], currency: str) -> None:
    """Panneau de tendance sur les derniers mois."""
    fig = sparkline_months(metrics["monthly"], currency)
    st.markdown(
        panel(
            "Tendance des derniers mois",
            "",
            subtitle="Total dépensé par mois",
        ),
        unsafe_allow_html=True,
    )
    st.pyplot(fig, use_container_width=True)
    plt.close(fig)


def _hero_delta(metrics: Dict[str, Any]) -> str:
    """Variation affichée dans le héros, comparé à la période précédente."""
    previous = metrics["previous_total"]
    if previous <= 0 or metrics["total"] <= 0:
        return ""
    delta = safe_divide(metrics["total"] - previous, previous) * Decimal(100)
    if delta == 0:
        return "stable vs période précédente"
    sign = "+" if delta > 0 else "−"
    return f"{sign}{format_percent(abs(delta))} vs période précédente"


def _hero_delta_direction(metrics: Dict[str, Any]) -> str:
    """Sens de la variation (pour la flèche du badge)."""
    previous = metrics["previous_total"]
    if previous <= 0 or metrics["total"] <= 0:
        return "flat"
    if metrics["total"] > previous:
        return "up"
    if metrics["total"] < previous:
        return "down"
    return "flat"


def _render_empty_state() -> None:
    """État vide lorsque la base ne contient aucune dépense."""
    st.markdown(
        html_block(
            """
            <div class="empty">
                <div class="empty-icon">🌱</div>
                <div class="empty-title">Aucune dépense enregistrée</div>
                <div class="empty-text">
                    Votre base de données est vide. Ajoutez votre première dépense pour
                    voir apparaître vos statistiques, vos graphiques et votre suivi de budget.
                </div>
                <div class="empty-hint">Rendez-vous dans « Gestion des dépenses » dans le menu de gauche.</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    col_add, col_budget = st.columns(2)
    with col_add:
        if st.button("➕ Ajouter ma première dépense", type="primary", width="stretch"):
            st.session_state["nav_target"] = "expenses"
            st.rerun()
    with col_budget:
        if st.button("🎯 Définir mon budget mensuel", width="stretch"):
            st.session_state["nav_target"] = "budgets"
            st.rerun()