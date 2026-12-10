"""
analytics.py — MODULE 3 : Analyses et statistiques.

Responsabilité :
    - produire les graphiques (Matplotlib + Plotly) à partir des données
      réelles stockées dans SQLite ;
    - calculer les indicateurs d'analyse (répartitions, évolutions, moyennes) ;
    - rendre la page « Analyses et statistiques ».

Mise en page : barre supérieure + filtre segmenté, bandeau d'indicateurs, puis
cinq panneaux (A à E) contenant chacun un graphique ou un tableau.

Aucune donnée n'est inventée : si la base est vide, des états vides
explicites sont affichés à la place des graphiques.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")  # backend non interactif : obligatoire hors GUI

import matplotlib.pyplot as plt
import matplotlib.ticker
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import database as db
from utils import (
    Period,
    appbar,
    category_icon,
    esc,
    format_amount_short,
    format_int,
    format_money,
    format_percent,
    french_long_date,
    html_block,
    iso,
    month_bounds,
    month_label,
    panel,
    quantize_money,
    resolve_period,
    safe_ratio,
    safe_sum,
    segmented_control,
    stat_card,
    stat_grid,
    to_decimal,
)

#: Style global des graphiques Matplotlib.
MPL_RC = {
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.edgecolor": "#d7dae0",
    "axes.labelcolor": "#475467",
    "axes.titlecolor": "#101828",
    "text.color": "#475467",
    "xtick.color": "#667085",
    "ytick.color": "#667085",
    "axes.grid": True,
    "grid.color": "#eef0f3",
    "grid.linewidth": 0.9,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "savefig.facecolor": "white",
}

EMERALD = "#059669"
EMERALD_LIGHT = "#10b981"
EMERALD_SOFT = "#a7f3d0"
SLATE = "#98a2b3"
GRID = dict(gridcolor="#eef0f3", zerolinecolor="#e7e9ee")

PLOTLY_LAYOUT = dict(
    template="plotly_white",
    font=dict(family="Segoe UI, Arial, sans-serif", size=12, color="#475467"),
    plot_bgcolor="white",
    paper_bgcolor="white",
    margin=dict(l=8, r=8, t=48, b=36),
    hovermode="x unified",
    hoverlabel=dict(bgcolor="white", bordercolor="#e7e9ee", font=dict(color="#101828")),
)

PERIOD_SEGMENTS = ("Ce mois-ci", "Mois préc.", "Cette année", "Tout")


# ---------------------------------------------------------------------------
# Utilitaires internes
# ---------------------------------------------------------------------------


def _empty_figure(message: str, height: float = 3.4) -> plt.Figure:
    """Figure Matplotlib neutre affichant un message d'état vide."""
    with plt.rc_context(MPL_RC):
        fig, ax = plt.subplots(figsize=(7.2, height))
        ax.set_axis_off()
        ax.text(
            0.5, 0.5, message,
            ha="center", va="center", fontsize=11, color=SLATE, wrap=True,
        )
        return fig


def _frame(expenses: Sequence[Dict[str, Any]]) -> pd.DataFrame:
    """Convertit des dépenses en DataFrame pandas (montants en Decimal)."""
    if not expenses:
        return pd.DataFrame(
            columns=["id", "amount", "date", "category", "description", "payment_method", "note"]
        )
    df = pd.DataFrame(list(expenses))
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    return df.dropna(subset=["date"])


def _decorate(ax, title: str = "", ylabel: str = "", xlabel: str = "") -> None:
    """Harmonise les titres et axes d'un graphique Matplotlib."""
    if title:
        ax.set_title(title, fontsize=12, fontweight="bold", pad=14, loc="left")
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=9)
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=9)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)


def _money_axis(ax, values: Sequence[Any], currency: str) -> None:
    """Axe Y formaté en montants compacts (« 12,5 k F CFA »)."""
    ticks = ax.get_yticks()
    ax.set_yticks(ticks)
    ax.set_yticklabels([format_amount_short(v, currency) for v in ticks])


# ---------------------------------------------------------------------------
# A. Graphique circulaire — répartition par catégorie
# ---------------------------------------------------------------------------


def chart_pie_by_category(
    totals: Sequence[Dict[str, Any]],
    currency: str,
    title: str = "Répartition des dépenses par catégorie",
) -> plt.Figure:
    """Anneau (donut) des dépenses par catégorie."""
    if not totals:
        return _empty_figure("Aucune dépense sur la période sélectionnée.")

    from utils import category_color

    labels = [t["category"] for t in totals]
    values = [float(to_decimal(t["total"])) for t in totals]
    colors = [category_color(label, i) for i, label in enumerate(labels)]
    total = safe_sum(values)

    with plt.rc_context(MPL_RC):
        fig, ax = plt.subplots(figsize=(8.2, 4.2))
        wedges, _texts, autotexts = ax.pie(
            values,
            colors=colors,
            startangle=90,
            counterclock=False,
            autopct=lambda pct: f"{pct:.1f}%" if pct >= 5 else "",
            pctdistance=0.78,
            wedgeprops=dict(width=0.4, edgecolor="white", linewidth=2),
            textprops=dict(color="white", fontsize=9, fontweight="bold"),
        )
        ax.axis("equal")
        ax.text(
            0, 0.08, format_amount_short(total, currency),
            ha="center", va="center", fontsize=14, fontweight="bold", color="#101828",
        )
        ax.text(0, -0.14, "Total", ha="center", va="center", fontsize=9, color="#667085")

        # Pas d'emoji dans les libellés Matplotlib (police DejaVu Sans).
        legend_labels = [
            f"{label} — {format_money(value, currency)}"
            for label, value in zip(labels, values)
        ]
        ax.legend(
            wedges,
            legend_labels,
            loc="center left",
            bbox_to_anchor=(1.0, 0.5),
            frameon=False,
            fontsize=9,
            handlelength=1.1,
            handleheight=1.1,
            labelspacing=0.6,
        )
        ax.set_title(title, fontsize=12, fontweight="bold", loc="left", pad=12)
        fig.tight_layout()
        return fig


# ---------------------------------------------------------------------------
# B. Graphique en barres — évolution par mois
# ---------------------------------------------------------------------------


def chart_monthly_bars(
    monthly: Sequence[Dict[str, Any]],
    currency: str,
    title: str = "Évolution des dépenses par mois",
) -> plt.Figure:
    """Histogramme des totaux mensuels."""
    if not monthly:
        return _empty_figure("Aucune dépense enregistrée : le graphique apparaîtra ici.")

    from utils import month_label_short

    labels = [month_label_short(int(m["year"]), int(m["month"])) for m in monthly]
    values = [float(to_decimal(m["total"])) for m in monthly]
    positions = list(range(len(values)))

    with plt.rc_context(MPL_RC):
        fig, ax = plt.subplots(figsize=(9.6, 4.0))
        bars = ax.bar(
            positions, values,
            width=0.6, color=EMERALD_LIGHT, edgecolor="none", zorder=3,
        )
        best = max(values)
        for bar, value in zip(bars, values):
            # Le mois le plus élevé est mis en avant par une teinte plus soutenue.
            bar.set_color(EMERALD if value == best else EMERALD_SOFT)
            ax.annotate(
                format_amount_short(value, currency),
                xy=(bar.get_x() + bar.get_width() / 2, value),
                xytext=(0, 5), textcoords="offset points",
                ha="center", va="bottom", fontsize=8, color="#475467",
            )
        ax.set_xticks(positions)
        ax.set_xticklabels(labels, fontsize=9)
        ax.set_ylim(0, best * 1.2)
        _decorate(ax, title, ylabel="Montant dépensé")
        ax.yaxis.set_major_formatter(
            matplotlib.ticker.FuncFormatter(lambda v, _p: format_amount_short(v, currency))
        )
        ax.set_axisbelow(True)
        fig.tight_layout()
        return fig


# ---------------------------------------------------------------------------
# C. Graphique comparatif — deux mois (Plotly interactif)
# ---------------------------------------------------------------------------


def chart_month_comparison(
    monthly: Sequence[Dict[str, Any]],
    month_a: Tuple[int, int],
    month_b: Tuple[int, int],
    currency: str,
) -> go.Figure:
    """Comparaison des dépenses par catégorie entre deux mois (Plotly)."""
    fig = go.Figure()
    fig.update_layout(
        **PLOTLY_LAYOUT,
        barmode="group",
        bargap=0.22,
        height=420,
        legend=dict(orientation="h", yanchor="bottom", y=1.03, xanchor="right", x=1),
    )
    fig.update_xaxes(**GRID, showline=True, linecolor="#e7e9ee", tickangle=-30)
    fig.update_yaxes(**GRID, showline=True, linecolor="#e7e9ee")

    start_a, end_a = month_bounds(*month_a)
    start_b, end_b = month_bounds(*month_b)
    totals_a = {
        t["category"]: to_decimal(t["total"])
        for t in db.totals_by_category(iso(start_a), iso(end_a))
    }
    totals_b = {
        t["category"]: to_decimal(t["total"])
        for t in db.totals_by_category(iso(start_b), iso(end_b))
    }

    label_a = month_label(*month_a)
    label_b = month_label(*month_b)

    if not totals_a and not totals_b:
        fig.update_layout(
            annotations=[
                dict(
                    text="Aucune dépense enregistrée sur l'un des deux mois sélectionnés.",
                    xref="paper", yref="paper", x=0.5, y=0.5,
                    showarrow=False, font=dict(size=13, color="#667085"),
                )
            ]
        )
        return fig

    categories = list(dict.fromkeys(list(totals_a) + list(totals_b)))
    values_a = [float(totals_a.get(c, Decimal("0"))) for c in categories]
    values_b = [float(totals_b.get(c, Decimal("0"))) for c in categories]

    for values, name, color in (
        (values_a, label_a, EMERALD),
        (values_b, label_b, SLATE),
    ):
        fig.add_trace(
            go.Bar(
                x=categories,
                y=values,
                name=name,
                marker_color=color,
                customdata=[[format_money(v, currency) for v in [values[i]]] for i in range(len(categories))],
                hovertemplate="<b>%{x}</b><br>" + name + " : %{customdata[0]}<extra></extra>",
            )
        )

    total_a = safe_sum(values_a)
    total_b = safe_sum(values_b)
    fig.update_layout(
        title=dict(
            text=(
                f"{label_a} ({format_amount_short(total_a, currency)}) "
                f"contre {label_b} ({format_amount_short(total_b, currency)})"
            ),
            font=dict(size=13.5, color="#101828"),
            x=0,
        )
    )
    return fig


# ---------------------------------------------------------------------------
# D. Graphique chronologique — évolution au fil des jours (Plotly)
# ---------------------------------------------------------------------------


def chart_daily_timeline(
    daily: Sequence[Dict[str, Any]],
    currency: str,
    title: str = "Évolution des dépenses au fil des jours",
) -> go.Figure:
    """Courbe temporelle interactive avec sélecteur de plage."""
    fig = go.Figure()
    fig.update_layout(
        **PLOTLY_LAYOUT,
        height=400,
        xaxis=dict(
            rangeselector=dict(
                buttons=[
                    dict(count=7, label="7 j", step="day", stepmode="backward"),
                    dict(count=1, label="30 j", step="month", stepmode="backward"),
                    dict(count=3, label="3 mois", step="month", stepmode="backward"),
                    dict(step="all", label="Tout"),
                ],
                font=dict(size=11),
            ),
            rangeslider=dict(visible=True, thickness=0.05),
            type="date",
        ),
    )
    fig.update_xaxes(**GRID)
    fig.update_yaxes(**GRID)

    if not daily:
        fig.update_layout(
            annotations=[
                dict(
                    text="Aucune dépense sur la période sélectionnée.",
                    xref="paper", yref="paper", x=0.5, y=0.5,
                    showarrow=False, font=dict(size=13, color="#667085"),
                )
            ]
        )
        return fig

    dates = [datetime.strptime(d["date"], "%Y-%m-%d") for d in daily]
    values = [float(to_decimal(d["total"])) for d in daily]
    labels = [french_long_date(d["date"]) for d in daily]

    fig.add_trace(
        go.Scatter(
            x=dates,
            y=values,
            mode="lines+markers",
            name="Montant dépensé",
            line=dict(color=EMERALD, width=2.6, shape="spline", smoothing=0.5),
            marker=dict(size=7, color=EMERALD, line=dict(color="white", width=1.5)),
            fill="tozeroy",
            fillcolor="rgba(16, 185, 129, 0.12)",
            customdata=labels,
            hovertemplate="<b>%{customdata}</b><br>%{y:,.2f} " + currency + "<extra></extra>",
        )
    )
    fig.update_layout(
        title=dict(text=title, font=dict(size=13.5, color="#101828"), x=0),
        yaxis=dict(tickformat=",.0f"),
    )
    return fig


# ---------------------------------------------------------------------------
# E. Classement des catégories
# ---------------------------------------------------------------------------


def chart_category_ranking(
    totals: Sequence[Dict[str, Any]],
    currency: str,
    title: str = "Classement des catégories les plus coûteuses",
) -> plt.Figure:
    """Barres horizontales classant les catégories par montant total."""
    if not totals:
        return _empty_figure("Aucune catégorie à classer pour cette période.")

    from utils import category_color

    ordered = list(totals)[::-1]  # la plus forte en haut
    labels = [t["category"] for t in ordered]
    values = [float(to_decimal(t["total"])) for t in ordered]
    positions = list(range(len(values)))
    colors = [category_color(t["category"], i) for i, t in enumerate(ordered)]
    grand_total = safe_sum(values)

    with plt.rc_context(MPL_RC):
        fig, ax = plt.subplots(figsize=(8.6, max(3.0, 0.42 * len(values) + 1.1)))
        bars = ax.barh(positions, values, color=colors, height=0.62, zorder=3)
        span = max(values) if values else 1
        for bar, value in zip(bars, values):
            share = safe_ratio(value, grand_total) * 100
            ax.annotate(
                f"{format_amount_short(value, currency)}  ({share:.1f} %)",
                xy=(value, bar.get_y() + bar.get_height() / 2),
                xytext=(6, 0), textcoords="offset points",
                va="center", ha="left", fontsize=8.5, color="#475467",
            )
        ax.set_yticks(positions)
        ax.set_yticklabels(labels, fontsize=9)
        ax.set_xlim(0, span * 1.32)
        ax.xaxis.set_major_formatter(
            matplotlib.ticker.FuncFormatter(lambda v, _p: format_amount_short(v, currency))
        )
        _decorate(ax, title)
        ax.set_axisbelow(True)
        fig.tight_layout()
        return fig


# ---------------------------------------------------------------------------
# Indicateurs d'analyse
# ---------------------------------------------------------------------------


def analytics_summary(
    start: Optional[str],
    end: Optional[str],
    currency: str,
    db_path=None,
) -> Dict[str, Any]:
    """Indicateurs textes associés aux graphiques (moyennes, records…)."""
    expenses = db.get_expenses(start, end, db_path=db_path)
    df = _frame(expenses)
    if df.empty:
        return {
            "total": Decimal("0"),
            "count": 0,
            "average": Decimal("0"),
            "median": Decimal("0"),
            "max_expense": None,
            "min_expense": None,
            "distinct_days": 0,
            "active_days_ratio": 0.0,
            "daily_average": Decimal("0"),
        }

    amounts = [to_decimal(v) for v in df["amount"]]
    days = sorted({d.date().isoformat() for d in df["date"]})
    total = safe_sum(amounts)
    return {
        "total": total,
        "count": len(amounts),
        "average": quantize_money(total / Decimal(len(amounts))),
        "median": _median(amounts),
        "max_expense": max(amounts),
        "min_expense": min(amounts),
        "distinct_days": len(days),
        "active_days_ratio": safe_ratio(len(days), _period_days(_parse(start), _parse(end), len(days))),
        "daily_average": quantize_money(total / Decimal(max(len(days), 1))),
    }


def _median(values: Sequence[Decimal]) -> Decimal:
    """Médiane exacte d'une série de montants."""
    if not values:
        return Decimal("0")
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return quantize_money(ordered[mid])
    return quantize_money((ordered[mid - 1] + ordered[mid]) / Decimal(2))


def _parse(value: Optional[str]) -> Optional[date]:
    """Chaîne ISO → date."""
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%d").date()


def _period_days(start, end, fallback: int) -> int:
    """Nombre de jours couverts par une période."""
    from utils import period_days

    return period_days(start, end, fallback)


# ---------------------------------------------------------------------------
# Page Streamlit
# ---------------------------------------------------------------------------


def render_analytics_page(db_path=None) -> None:
    """Rend le MODULE 3 : Analyses et statistiques."""
    currency = db.get_settings(db_path)["currency"]

    st.markdown(
        appbar(
            title="Analyses et statistiques",
            subtitle="Tous les graphiques sont calculés à partir de vos dépenses réellement enregistrées.",
            eyebrow="Expense Tracker",
        ),
        unsafe_allow_html=True,
    )

    st.markdown("<div class='seg-wrap'>", unsafe_allow_html=True)
    segment = segmented_control(PERIOD_SEGMENTS, "analytics_period", label="Période analysée")
    st.markdown("</div>", unsafe_allow_html=True)

    period = _resolve_period(segment, db_path=db_path)

    bounds = db.get_date_limits(db_path=db_path)
    if bounds[0] is None:
        st.markdown(
            html_block(
                """
                <div class="empty">
                    <div class="empty-icon">🗂️</div>
                    <div class="empty-title">Aucune donnnée à analyser</div>
                    <div class="empty-text">
                        Enregistrez une première dépense pour débloquer l'analyse.
                        Les graphiques apparaîtront automatiquement ensuite.
                    </div>
                    <div class="empty-hint">Rendez-vous dans « Gestion des dépenses ».</div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
        return

    # Période « Toute la période » : on s'aligne sur les dates réelles.
    if period.mode == "Toute la période":
        period = Period(
            "Toute la période", _parse(bounds[0]), _parse(bounds[1]), "Toute la période"
        )

    start_iso, end_iso = iso(period.start), iso(period.end)
    summary = analytics_summary(start_iso, end_iso, currency, db_path=db_path)

    _render_kpi_row(summary, period, currency)
    _render_section_a(start_iso, end_iso, currency, db_path)
    _render_section_b(currency, db_path)
    _render_section_c(currency)
    _render_section_d(start_iso, end_iso, period, currency, db_path)
    _render_section_e(start_iso, end_iso, currency, db_path)


def _resolve_period(segment: str, db_path=None) -> Period:
    """Résout la période choisie via le contrôle segmenté."""
    mapping = {
        "Ce mois-ci": "Ce mois-ci",
        "Mois préc.": "Le mois précédent",
        "Cette année": "Cette année",
        "Tout": "Toute la période",
    }
    if segment in mapping:
        return resolve_period(mapping[segment])

    bounds = db.get_date_limits(db_path=db_path)
    default_start = _parse(bounds[0]) or date.today().replace(day=1)
    default_end = _parse(bounds[1]) or date.today()
    col1, col2 = st.columns(2)
    with col1:
        start = st.date_input("Du", value=default_start, key="analytics_start", format="DD/MM/YYYY")
    with col2:
        end = st.date_input("Au", value=default_end, key="analytics_end", format="DD/MM/YYYY")
    return resolve_period("Personnalisée", start, end)


def _render_kpi_row(summary: Dict[str, Any], period: Period, currency: str) -> None:
    """Bandeau d'indicateurs de la période analysée."""
    cards = [
        stat_card(
            "Total dépensé",
            esc(format_amount_short(summary["total"], currency)),
            period.label,
            icon="💰",
            accent=True,
        ),
        stat_card(
            "Transactions",
            esc(format_int(summary["count"])),
            "sur la période",
            icon="🧾",
        ),
        stat_card(
            "Panier moyen",
            esc(format_amount_short(summary["average"], currency)),
            "par transaction",
            icon="📦",
        ),
        stat_card(
            "Dépense max",
            esc(format_amount_short(summary["max_expense"] or Decimal("0"), currency)),
            "record de la période",
            icon="🔝",
        ),
    ]
    st.markdown(stat_grid(cards), unsafe_allow_html=True)
    st.markdown("<div class='block-gap'></div>", unsafe_allow_html=True)


def _chart_panel(letter: str, title: str, subtitle: str, figure) -> None:
    """Panneau contenant un graphique Matplotlib."""
    st.markdown(
        panel(f"{letter}. {title}", "", subtitle=subtitle),
        unsafe_allow_html=True,
    )
    st.pyplot(figure, width="stretch")
    plt.close(figure)


def _plotly_panel(letter: str, title: str, subtitle: str, figure) -> None:
    """Panneau contenant un graphique Plotly."""
    st.markdown(
        panel(f"{letter}. {title}", "", subtitle=subtitle),
        unsafe_allow_html=True,
    )
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False, "locale": "fr"})


def _render_section_a(start, end, currency, db_path) -> None:
    """A. Répartition des dépenses par catégorie."""
    totals = db.totals_by_category(start, end, db_path=db_path)
    _chart_panel(
        "A",
        "Répartition des dépenses par catégorie",
        "Part de chaque catégorie dans le total de la période",
        chart_pie_by_category(totals, currency),
    )


def _render_section_b(currency, db_path) -> None:
    """B. Évolution des dépenses par mois."""
    monthly = db.totals_by_month(db_path=db_path)
    _chart_panel(
        "B",
        "Évolution des dépenses par mois",
        "Histogramme des totaux mensuels depuis le début de votre suivi",
        chart_monthly_bars(monthly, currency),
    )


def _render_section_c(currency) -> None:
    """C. Comparaison entre deux mois."""
    monthly = db.totals_by_month()
    if not monthly:
        st.markdown(
            panel(
                "C. Comparaison entre deux mois",
                "<div class='empty-inline'>Aucun mois avec des dépenses n'est disponible "
                "pour la comparaison.</div>",
                subtitle="Comparez vos dépenses catégorie par catégorie",
            ),
            unsafe_allow_html=True,
        )
        return

    available = [(int(m["year"]), int(m["month"])) for m in monthly]
    options = [month_label(*m) for m in available]
    lookup = {month_label(*m): m for m in available}

    st.markdown(
        "<div class='seg-wrap'>", unsafe_allow_html=True
    )
    col1, col2 = st.columns(2)
    with col1:
        label_a = st.selectbox(
            "Premier mois",
            options=options,
            index=len(options) - 1,
            key="cmp_month_a",
        )
    with col2:
        label_b = st.selectbox(
            "Second mois",
            options=options,
            index=max(len(options) - 2, 0),
            key="cmp_month_b",
        )
    st.markdown("</div>", unsafe_allow_html=True)

    month_a = lookup.get(label_a, available[-1])
    month_b = lookup.get(label_b, available[-1])
    figure = chart_month_comparison(monthly, month_a, month_b, currency)
    _plotly_panel(
        "C",
        "Comparaison entre deux mois",
        "Comparez vos dépenses catégorie par catégorie",
        figure,
    )

    # Synthèse chiffrée de la comparaison
    start_a, end_a = month_bounds(*month_a)
    start_b, end_b = month_bounds(*month_b)
    total_a = db.total_amount(iso(start_a), iso(end_a))
    total_b = db.total_amount(iso(start_b), iso(end_b))
    diff = total_a - total_b
    if total_b > 0:
        variation = (diff / total_b) * Decimal(100)
        text = (
            f"Entre <strong>{esc(month_label(*month_a))}</strong> et "
            f"<strong>{esc(month_label(*month_b))}</strong>, vos dépenses ont "
            f"{'augmenté' if diff > 0 else 'diminué' if diff < 0 else 'été stables'} de "
            f"<strong>{esc(format_amount_short(abs(diff), currency))}</strong> "
            f"({esc(format_percent(variation))})."
        )
    else:
        text = (
            f"Aucune dépense enregistrée en {esc(month_label(*month_b))} : "
            "la comparaison n'est pas significative."
        )
    st.markdown(html_block(f'<div class="callout">{text}</div>'), unsafe_allow_html=True)


def _render_section_d(start, end, period, currency, db_path) -> None:
    """D. Évolution des dépenses au fil des jours."""
    daily = db.daily_totals(start, end, db_path=db_path)
    _plotly_panel(
        "D",
        "Évolution des dépenses au fil des jours",
        f"Montant total dépensé chaque jour ({period.label})",
        chart_daily_timeline(daily, currency),
    )


def _render_section_e(start, end, currency, db_path) -> None:
    """E. Classement des catégories."""
    totals = db.totals_by_category(start, end, db_path=db_path)
    _chart_panel(
        "E",
        "Classement des catégories",
        "Dans quelles catégories votre argent s'en va le plus",
        chart_category_ranking(totals, currency),
    )
    _render_ranking_table(totals, currency, db_path=db_path)


def _render_ranking_table(totals, currency, db_path=None) -> None:
    """Tableau récapitulatif du classement des catégories."""
    if not totals:
        return
    grand_total = safe_sum([t["total"] for t in totals])
    rows = []
    for position, item in enumerate(totals, start=1):
        share = safe_ratio(item["total"], grand_total) * 100
        rows.append(
            {
                "": position,
                "Catégorie": f'{category_icon(item["category"])} {item["category"]}',
                "Total": format_money(item["total"], currency),
                "Part": format_percent(share),
                "Transactions": format_int(item["transactions"]),
                "Moyenne": format_money(
                    quantize_money(item["total"] / Decimal(item["transactions"])), currency
                ),
            }
        )
    st.markdown(
        panel(
            "Récapitulatif du classement",
            "",
            subtitle="Détail chiffré par catégorie",
        ),
        unsafe_allow_html=True,
    )
    st.dataframe(
        pd.DataFrame(rows),
        width="stretch",
        hide_index=True,
        column_config={"": st.column_config.NumberColumn("Rang", width="small")},
    )