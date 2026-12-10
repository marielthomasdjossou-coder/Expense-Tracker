"""
utils.py — Utilitaires transverses de l'application Expense Tracker.

Responsabilité unique :
    - mise en forme (monnaie, nombres, dates en français) ;
    - validation des saisies utilisateur ;
    - constantes métier (devises, catégories, modes de paiement, palettes) ;
    - petits assistants d'affichage (cartes, états vides, injection CSS).

Ce module ne contient AUCUNE requête SQL et AUCUN code de page Streamlit :
il est volontairement réutilisable et testable unitairement.
"""

from __future__ import annotations

import html
import math
import re
import textwrap
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Constantes générales de l'application
# ---------------------------------------------------------------------------

APP_NAME = "Expense Tracker"
APP_VERSION = "1.0.0"
APP_DESCRIPTION = "Application intelligente de gestion des dépenses personnelles"

#: Montant maximal accepté (garde-fou contre les erreurs de saisie).
MAX_AMOUNT = Decimal("1000000000")  # 1 milliard
MIN_AMOUNT = Decimal("0.01")

#: Dates extrêmes acceptées.
MIN_DATE = date(2000, 1, 1)
MAX_FUTURE_DAYS = 0  # une dépense ne peut pas être dans le futur

# ---------------------------------------------------------------------------
# Devises
# ---------------------------------------------------------------------------

#: Configuration des devises proposées dans les paramètres.
#: « decimals » = nombre de décimales affichées, « position » = place du symbole.
CURRENCIES: Dict[str, Dict[str, Any]] = {
    "XOF": {"name": "Franc CFA (BCEAO)", "symbol": "F\u00a0CFA", "decimals": 0, "position": "suffix"},
    "XAF": {"name": "Franc CFA (BEAC)", "symbol": "F\u00a0CFA", "decimals": 0, "position": "suffix"},
    "EUR": {"name": "Euro", "symbol": "€", "decimals": 2, "position": "suffix"},
    "USD": {"name": "Dollar américain", "symbol": "$", "decimals": 2, "position": "prefix"},
    "GBP": {"name": "Livre sterling", "symbol": "£", "decimals": 2, "position": "prefix"},
    "CHF": {"name": "Franc suisse", "symbol": "CHF", "decimals": 2, "position": "suffix"},
    "CAD": {"name": "Dollar canadien", "symbol": "$ CA", "decimals": 2, "position": "prefix"},
    "MAD": {"name": "Dirham marocain", "symbol": "DH", "decimals": 2, "position": "suffix"},
    "DZD": {"name": "Dinar algérien", "symbol": "DA", "decimals": 2, "position": "suffix"},
    "TND": {"name": "Dinar tunisien", "symbol": "DT", "decimals": 3, "position": "suffix"},
    "NGN": {"name": "Naira nigérian", "symbol": "₦", "decimals": 2, "position": "prefix"},
    "GHS": {"name": "Cedi ghanéen", "symbol": "₵", "decimals": 2, "position": "prefix"},
    "JPY": {"name": "Yen japonais", "symbol": "¥", "decimals": 0, "position": "prefix"},
    "CNY": {"name": "Yuan chinois", "symbol": "¥", "decimals": 2, "position": "prefix"},
}

DEFAULT_CURRENCY = "XOF"

# ---------------------------------------------------------------------------
# Catégories et modes de paiement
# ---------------------------------------------------------------------------

#: Catégories fournies par défaut (icône + couleur pour les graphiques).
DEFAULT_CATEGORIES: List[Dict[str, str]] = [
    {"name": "Alimentation", "icon": "🛒", "color": "#10b981"},
    {"name": "Transport", "icon": "🚌", "color": "#0ea5e9"},
    {"name": "Logement", "icon": "🏠", "color": "#6366f1"},
    {"name": "Santé", "icon": "💊", "color": "#ef4444"},
    {"name": "Éducation", "icon": "📚", "color": "#f59e0b"},
    {"name": "Shopping", "icon": "🛍️", "color": "#ec4899"},
    {"name": "Loisirs et divertissement", "icon": "🎬", "color": "#8b5cf6"},
    {"name": "Factures et abonnements", "icon": "🧾", "color": "#14b8a6"},
    {"name": "Communication", "icon": "📱", "color": "#3b82f6"},
    {"name": "Autres", "icon": "📦", "color": "#64748b"},
]

#: Palette utilisée pour les graphiques lorsque la catégorie est personnalisée.
CHART_PALETTE: List[str] = [
    "#10b981", "#0ea5e9", "#6366f1", "#ef4444", "#f59e0b",
    "#ec4899", "#8b5cf6", "#14b8a6", "#3b82f6", "#64748b",
    "#84cc16", "#f97316", "#06b6d4", "#a855f7", "#eab308",
]

#: Modes de paiement autorisés.
PAYMENT_METHODS: List[Dict[str, str]] = [
    {"name": "Espèces", "icon": "💵"},
    {"name": "Mobile Money", "icon": "📲"},
    {"name": "Carte bancaire", "icon": "💳"},
    {"name": "Virement bancaire", "icon": "🏦"},
    {"name": "Autre", "icon": "❔"},
]

#: Couleurs sémantiques de l'interface.
COLORS: Dict[str, str] = {
    "emerald": "#059669",
    "emerald_dark": "#047857",
    "emerald_light": "#10b981",
    "warning": "#f59e0b",
    "danger": "#dc2626",
    "info": "#0ea5e9",
    "muted": "#64748b",
    "border": "#e2e8f0",
    "background": "#f6f8fa",
}

# ---------------------------------------------------------------------------
# Mois et dates en français
# ---------------------------------------------------------------------------

MONTHS_FR: Tuple[str, ...] = (
    "Janvier", "Février", "Mars", "Avril", "Mai", "Juin",
    "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre",
)

MONTHS_FR_SHORT: Tuple[str, ...] = (
    "janv.", "févr.", "mars", "avr.", "mai", "juin",
    "juil.", "août", "sept.", "oct.", "nov.", "déc.",
)

WEEKDAYS_FR: Tuple[str, ...] = (
    "Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche",
)

#: Espace insécable utilisée comme séparateur de milliers à l'écran.
THIN_NBSP = "\u00a0"


# ---------------------------------------------------------------------------
# Représentation monétaire précise
# ---------------------------------------------------------------------------


def to_decimal(value: Any, field: str = "montant") -> Decimal:
    """Convertit une valeur en :class:`decimal.Decimal` de façon stricte.

    Lève ``ValueError`` (message en français) si la valeur n'est pas un nombre.
    Le passage par ``Decimal(str(...))`` évite les artefacts binaires des
    flottants (``0.1 + 0.2 != 0.3`` avec des ``float``).
    """
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError(f"Le {field} doit être un nombre valide.")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError(f"Le {field} doit être un nombre valide.")
        return Decimal(str(value))
    if isinstance(value, str):
        cleaned = value.strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
        if not cleaned:
            raise ValueError(f"Le {field} est obligatoire.")
        try:
            return Decimal(cleaned)
        except (InvalidOperation, ValueError):
            raise ValueError(f"Le {field} doit être un nombre valide.")
    raise ValueError(f"Le {field} doit être un nombre valide.")


def quantize_money(value: Any) -> Decimal:
    """Arrondit un montant à 2 décimales (ROUND_HALF_UP)."""
    return to_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def safe_sum(values: Iterable[Any]) -> Decimal:
    """Somme exacte d'une série de montants (aucune erreur d'arrondi)."""
    total = Decimal("0")
    for v in values:
        total += to_decimal(v)
    return quantize_money(total)


def safe_ratio(part: Any, whole: Any, default: float = 0.0) -> float:
    """Rapport ``part / whole`` protégé contre la division par zéro."""
    whole_d = to_decimal(whole)
    if whole_d == 0:
        return default
    return float(to_decimal(part) / whole_d)


def safe_divide(part: Any, whole: Any, default: Decimal = Decimal("0")) -> Decimal:
    """Division décimale protégée contre la division par zéro."""
    whole_d = to_decimal(whole)
    if whole_d == 0:
        return default
    return quantize_money(to_decimal(part) / whole_d)


# ---------------------------------------------------------------------------
# Mise en forme
# ---------------------------------------------------------------------------


def _fr_number(value: Any, decimals: int) -> str:
    """Formate un nombre à la française (espace = milliers, virgule = décimale)."""
    quantum = Decimal(1).scaleb(-decimals)
    v = to_decimal(value).quantize(quantum, rounding=ROUND_HALF_UP)
    text = f"{v:,.{decimals}f}"           # ex. « 12,500.50 »
    text = text.replace(",", THIN_NBSP)   # « 12 500.50 »
    text = text.replace(".", ",")         # « 12 500,50 »
    return text


def currency_decimals(currency: str) -> int:
    """Nombre de décimales à afficher pour une devise donnée."""
    cfg = CURRENCIES.get((currency or "").upper(), CURRENCIES[DEFAULT_CURRENCY])
    return int(cfg.get("decimals", 0))


def currency_symbol(currency: str) -> str:
    """Symbole d'une devise (« F CFA », « € », …)."""
    cfg = CURRENCIES.get((currency or "").upper(), CURRENCIES[DEFAULT_CURRENCY])
    return str(cfg.get("symbol", currency or ""))


def format_money(
    value: Any,
    currency: str = DEFAULT_CURRENCY,
    decimals: Optional[int] = None,
    with_code: bool = False,
) -> str:
    """Met en forme un montant avec la devise choisie.

    >>> format_money(12500, "XOF")
    '12 500 F CFA'
    >>> format_money(1234.5, "EUR")
    '1 234,50 €'
    """
    code = (currency or DEFAULT_CURRENCY).upper()
    if code not in CURRENCIES:
        code = DEFAULT_CURRENCY
    if decimals is None:
        decimals = currency_decimals(code)
    amount = _fr_number(value, decimals)
    symbol = currency_symbol(code)
    if CURRENCIES[code].get("position") == "prefix":
        return f"{symbol}{THIN_NBSP}{amount}"
    if with_code and symbol == code:
        return f"{amount}{THIN_NBSP}{code}"
    return f"{amount}{THIN_NBSP}{symbol}"


def format_amount_short(value: Any, currency: str = DEFAULT_CURRENCY) -> str:
    """Formate un montant de façon compacte pour les axes de graphiques."""
    code = (currency or DEFAULT_CURRENCY).upper()
    if code not in CURRENCIES:
        code = DEFAULT_CURRENCY
    decimals = currency_decimals(code)
    symbol = currency_symbol(code)
    amount = abs(to_decimal(value))
    sign = "-" if to_decimal(value) < 0 else ""
    if amount >= Decimal("1000000"):
        num = _fr_number(to_decimal(amount) / Decimal("1000000"), max(decimals, 1))
        text = f"{num}{THIN_NBSP}M"
    elif amount >= Decimal("1000"):
        num = _fr_number(to_decimal(amount) / Decimal("1000"), max(decimals, 1))
        text = f"{num}{THIN_NBSP}k"
    else:
        text = _fr_number(amount, decimals)
    if CURRENCIES.get(code, {}).get("position") == "prefix":
        return f"{sign}{symbol}{text}"
    return f"{sign}{text}{THIN_NBSP}{symbol}"


def format_number(value: Any, decimals: int = 0) -> str:
    """Formate un nombre simple à la française."""
    return _fr_number(value, decimals)


def format_int(value: Any) -> str:
    """Formate un entier avec séparateur de milliers."""
    return _fr_number(value, 0)


def format_percent(value: Any, decimals: int = 1) -> str:
    """Formate un pourcentage (« 43,7 % »)."""
    if value is None:
        return "—"
    return f"{_fr_number(to_decimal(value), decimals)}{THIN_NBSP}%"


def format_ratio_percent(part: Any, whole: Any, decimals: int = 1) -> str:
    """Pourcentage sécurisé de ``part`` par rapport à ``whole``."""
    return format_percent(safe_ratio(part, whole) * 100, decimals)


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------


def iso(value: date) -> str:
    """Date → chaîne ISO ``YYYY-MM-DD``."""
    return value.strftime("%Y-%m-%d")


def parse_iso(value: Any) -> Optional[date]:
    """Chaîne ISO → :class:`datetime.date` (``None`` si invalide)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def french_long_date(value: Any) -> str:
    """« 12 mars 2026 »."""
    d = parse_iso(value)
    if d is None:
        return "—"
    return f"{d.day}{THIN_NBSP}{MONTHS_FR[d.month - 1].lower()} {d.year}"


def french_short_date(value: Any) -> str:
    """« 12/03/2026 »."""
    d = parse_iso(value)
    if d is None:
        return "—"
    return d.strftime("%d/%m/%Y")


def month_label(year: int, month: int) -> str:
    """« mars 2026 »."""
    return f"{MONTHS_FR[month - 1]} {year}"


def month_label_short(year: int, month: int) -> str:
    """« mars 26 » (pour les graphiques)."""
    return f"{MONTHS_FR[month - 1][:4]}. {str(year)[2:]}"


def month_bounds(year: int, month: int) -> Tuple[date, date]:
    """Premier et dernier jour d'un mois."""
    start = date(year, month, 1)
    if month == 12:
        end = date(year, 12, 31)
    else:
        end = date(year, month + 1, 1) - timedelta(days=1)
    return start, end


def previous_month(year: int, month: int) -> Tuple[int, int]:
    """Mois précédent sous forme ``(année, mois)``."""
    return (year - 1, 12) if month == 1 else (year, month - 1)


def next_month(year: int, month: int) -> Tuple[int, int]:
    """Mois suivant sous forme ``(année, mois)``."""
    return (year + 1, 1) if month == 12 else (year, month + 1)


def period_days(start: Optional[date], end: Optional[date], fallback: int = 1) -> int:
    """Nombre de jours couverts par une période (bornes incluses)."""
    if start is None or end is None:
        return fallback
    return max((end - start).days + 1, 1)


def months_between(start: Optional[date], end: Optional[date]) -> List[Tuple[int, int]]:
    """Liste des ``(année, mois)`` couverts par une période."""
    if start is None or end is None or end < start:
        return []
    out: List[Tuple[int, int]] = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        y, m = next_month(y, m)
    return out


@dataclass(frozen=True)
class Period:
    """Période de filtrage résolue en bornes de dates."""

    mode: str
    start: Optional[date]
    end: Optional[date]
    label: str

    @property
    def days(self) -> int:
        """Nombre de jours de la période (minimum 1)."""
        if self.start is None or self.end is None:
            return 1
        return max((self.end - self.start).days + 1, 1)

    def months(self) -> List[Tuple[int, int]]:
        """Mois couverts par la période."""
        return months_between(self.start, self.end)


def resolve_period(
    mode: str,
    custom_start: Optional[date] = None,
    custom_end: Optional[date] = None,
) -> Period:
    """Transforme le choix de filtre en bornes de dates concrètes.

    « Toute la période » renvoie des bornes ``None`` : l'appelant les
    remplacera par les dates réelles présentes en base.
    """
    today = date.today()
    if mode == "Ce mois-ci":
        start, end = month_bounds(today.year, today.month)
        return Period(mode, start, end, f"{MONTHS_FR[today.month - 1]} {today.year}")
    if mode == "Le mois précédent":
        y, m = previous_month(today.year, today.month)
        start, end = month_bounds(y, m)
        return Period(mode, start, end, f"{MONTHS_FR[m - 1]} {y}")
    if mode == "Cette année":
        return Period(mode, date(today.year, 1, 1), date(today.year, 12, 31), f"Année {today.year}")
    if mode == "Les 30 derniers jours":
        return Period(mode, today - timedelta(days=29), today, "30 derniers jours")
    if mode == "Personnalisée":
        start = parse_iso(custom_start)
        end = parse_iso(custom_end)
        if start and end and start > end:
            start, end = end, start
        return Period(mode, start, end, "Période personnalisée")
    # « Toute la période »
    return Period("Toute la période", None, None, "Toute la période")


PERIOD_OPTIONS: Tuple[str, ...] = (
    "Ce mois-ci",
    "Le mois précédent",
    "Cette année",
    "Les 30 derniers jours",
    "Toute la période",
    "Personnalisée",
)


# ---------------------------------------------------------------------------
# Catégories / modes de paiement
# ---------------------------------------------------------------------------

_CATEGORY_INDEX = {c["name"]: c for c in DEFAULT_CATEGORIES}


def category_meta(name: str, position: int = 0) -> Dict[str, str]:
    """Icône et couleur associées à une catégorie (même personnalisée)."""
    key = (name or "").strip()
    if key in _CATEGORY_INDEX:
        return dict(_CATEGORY_INDEX[key])
    color = CHART_PALETTE[position % len(CHART_PALETTE)]
    return {"name": key, "icon": "🏷️", "color": color}


def category_icon(name: str) -> str:
    """Icône emoji d'une catégorie."""
    return category_meta(name)["icon"]


def category_color(name: str, position: int = 0) -> str:
    """Couleur hexadécimale d'une catégorie."""
    return category_meta(name, position)["color"]


def payment_icon(name: str) -> str:
    """Icône emoji d'un mode de paiement."""
    for method in PAYMENT_METHODS:
        if method["name"] == (name or "").strip():
            return method["icon"]
    return "❔"


def normalize_label(text: Any, max_length: int = 40) -> str:
    """Nettoie une catégorie saisie par l'utilisateur."""
    if text is None:
        return ""
    cleaned = re.sub(r"\s+", " ", str(text)).strip()
    return cleaned[:max_length]


# ---------------------------------------------------------------------------
# Validation des formulaires
# ---------------------------------------------------------------------------


def validate_expense_form(
    amount: Any,
    expense_date: Any,
    category: Any,
    description: Any,
    payment_method: Any,
    note: Any = None,
) -> List[str]:
    """Valide une dépense et renvoie la liste des erreurs (vide = valide).

    Contrôles : montant obligatoire, positif et plausible ; date valide,
    au format ISO, non future et non trop ancienne ; catégorie, description
    et mode de paiement obligatoires ; longueurs maximales respectées.
    """
    errors: List[str] = []

    # --- Montant -----------------------------------------------------------
    if amount is None or (isinstance(amount, str) and not amount.strip()):
        errors.append("Le montant est obligatoire.")
    else:
        try:
            value = to_decimal(amount, "montant")
            if value < MIN_AMOUNT:
                errors.append(
                    f"Le montant doit être supérieur ou égal à {format_money(MIN_AMOUNT)}."
                )
            elif value > MAX_AMOUNT:
                errors.append(f"Le montant ne peut pas dépasser {format_money(MAX_AMOUNT)}.")
        except ValueError as exc:
            errors.append(str(exc))

    # --- Date --------------------------------------------------------------
    if expense_date is None or (isinstance(expense_date, str) and not expense_date.strip()):
        errors.append("La date de la dépense est obligatoire.")
    else:
        parsed = parse_iso(expense_date) if not isinstance(expense_date, date) else expense_date
        if parsed is None:
            errors.append("La date de la dépense est invalide (format attendu : JJ/MM/AAAA).")
        else:
            if parsed < MIN_DATE:
                errors.append(
                    f"La date ne peut pas être antérieure au {french_long_date(MIN_DATE)}."
                )
            if parsed > date.today() + timedelta(days=MAX_FUTURE_DAYS):
                errors.append("La date de la dépense ne peut pas être dans le futur.")

    # --- Catégorie ---------------------------------------------------------
    if not category or not str(category).strip():
        errors.append("La catégorie est obligatoire.")

    # --- Description -------------------------------------------------------
    if not description or not str(description).strip():
        errors.append("La description est obligatoire.")
    elif len(str(description).strip()) > 120:
        errors.append("La description ne peut pas dépasser 120 caractères.")

    # --- Mode de paiement --------------------------------------------------
    if not payment_method or not str(payment_method).strip():
        errors.append("Le mode de paiement est obligatoire.")

    # --- Note (facultative) ------------------------------------------------
    if note and len(str(note).strip()) > 500:
        errors.append("La note ne peut pas dépasser 500 caractères.")

    return errors


def validate_budget(amount: Any) -> List[str]:
    """Valide un montant de budget (0 est autorisé : budget désactivé)."""
    errors: List[str] = []
    if amount is None or (isinstance(amount, str) and not str(amount).strip()):
        errors.append("Le montant du budget est obligatoire.")
        return errors
    try:
        value = to_decimal(amount, "budget")
        if value < 0:
            errors.append("Le budget ne peut pas être négatif.")
        elif value > MAX_AMOUNT:
            errors.append(f"Le budget ne peut pas dépasser {format_money(MAX_AMOUNT)}.")
    except ValueError as exc:
        errors.append(str(exc))
    return errors


def validate_category_name(name: Any) -> List[str]:
    """Valide un nom de catégorie personnalisée."""
    errors: List[str] = []
    raw = re.sub(r"\s+", " ", str(name or "")).strip()
    if not raw:
        errors.append("Le nom de la catégorie est obligatoire.")
    elif len(raw) < 2:
        errors.append("Le nom de la catégorie doit contenir au moins 2 caractères.")
    elif len(raw) > 40:
        errors.append("Le nom de la catégorie ne peut pas dépasser 40 caractères.")
    return errors


# ---------------------------------------------------------------------------
# Helpers d'affichage HTML / CSS
# ---------------------------------------------------------------------------

_ASSETS_CSS = Path(__file__).resolve().parent / "assets" / "style.css"


def esc(value: Any) -> str:
    """Échappe une chaîne pour un affichage HTML sûr."""
    return html.escape(str(value if value is not None else ""))


def html_block(markup: str) -> str:
    """Prépare un bloc HTML multi-ligne pour un rendu fiable dans Streamlit.

    **Pourquoi cette fonction existe.** Markdown interrompt un bloc HTML
    dès qu'il rencontre une ligne vide. Une interpolation conditionnelle
    placée seule sur sa ligne (``{note_html if note else ''}``) produit
    justement une ligne ne contenant que des espaces : tout le HTML qui
    suit est alors affiché en texte littéral (``</div>`` visible à l'écran).

    Le remède consiste à :

    1. retirer l'indentation commune (``dedent``) pour que la première
       balise commence en colonne 0 — sinon Markdown voit un bloc de code ;
    2. **supprimer les lignes vides ou ne contenant que des espaces** ;
    3. normaliser les espaces de début et de fin de bloc.
    """
    cleaned = textwrap.dedent(str(markup))
    lines = [line for line in cleaned.splitlines() if line.strip()]
    return "\n".join(lines).strip()


def truncate(text: Any, length: int = 60) -> str:
    """Tronque un texte long en ajoutant une ellipse."""
    s = str(text if text is not None else "")
    return s if len(s) <= length else s[: length - 1].rstrip() + "…"


def inject_custom_css() -> None:
    """Charge ``assets/style.css`` et l'injecte dans le document Streamlit.

    L'injection passe par ``st.markdown(..., unsafe_allow_html=True)`` : une
    balise ``<style>`` placée dans le document parent s'applique à toute
    l'application (contrairement à un composant rendu dans une iframe).
    """
    try:
        css = _ASSETS_CSS.read_text(encoding="utf-8")
    except OSError:
        css = ""
    import streamlit as st  # import local : le module reste utilisable hors Streamlit

    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def kpi_card(
    label: str,
    value: str,
    sub: str = "",
    icon: str = "📊",
    accent: str = "#059669",
) -> str:
    """Carte statistique (coins arrondis, ombre douce, icône colorée)."""
    sub_html = f'<div class="kpi-sub">{esc(sub)}</div>' if sub else ""
    return f"""
    <div class="kpi-card" style="--accent:{esc(accent)}">
        <div class="kpi-top">
            <span class="kpi-label">{esc(label)}</span>
            <span class="kpi-icon">{icon}</span>
        </div>
        <div class="kpi-value">{value}</div>
        {sub_html}
    </div>"""


# ---------------------------------------------------------------------------
# Composants du système de design
# ---------------------------------------------------------------------------


def appbar(
    title: str,
    subtitle: str = "",
    eyebrow: str = "",
    tools: str = "",
) -> str:
    """Barre supérieure : contexte à gauche, contrôles à droite."""
    eyebrow_html = f'<div class="appbar-eyebrow">{esc(eyebrow)}</div>' if eyebrow else ""
    sub_html = f'<div class="appbar-sub">{esc(subtitle)}</div>' if subtitle else ""
    tools_html = f'<div class="appbar-right">{tools}</div>' if tools else ""
    return html_block(
        f"""
        <div class="appbar">
            <div class="appbar-left">
                {eyebrow_html}
                <div class="appbar-title">{esc(title)}</div>
                {sub_html}
            </div>
            {tools_html}
        </div>
        """
    )


def hero_card(
    label: str,
    amount: str,
    currency_suffix: str = "",
    delta: str = "",
    delta_direction: str = "flat",
    progress_percent: Optional[float] = None,
    progress_title: str = "",
    progress_value: str = "",
    metrics: Sequence[Tuple[str, str]] = (),
    alert: str = "",
) -> str:
    """Carte héros en dégradé émeraude (montant phare de la page)."""
    delta_html = ""
    if delta:
        arrow = {"up": "▲", "down": "▼", "flat": "—"}.get(delta_direction, "—")
        delta_html = (
            f'<div class="hero-delta {esc(delta_direction)}">'
            f'<span>{arrow}</span><span>{esc(delta)}</span></div>'
        )

    progress_html_block = ""
    if progress_percent is not None:
        pct = max(0.0, min(float(progress_percent), 100.0))
        fill_class = "hero-fill"
        if float(progress_percent) >= 100:
            fill_class += " is-crit"
        elif float(progress_percent) >= 90:
            fill_class += " is-warn"
        progress_html_block = html_block(
            f"""
            <div class="hero-progress">
                <div class="hero-progress-head">
                    <span class="hero-progress-title">{esc(progress_title)}</span>
                    <span class="hero-progress-value">{esc(progress_value)}</span>
                </div>
                <div class="hero-track">
                    <div class="{fill_class}" style="width:{pct:.1f}%"></div>
                </div>
                <div class="hero-scale"><span>0 %</span><span>75 %</span><span>100 %</span></div>
            </div>
            """
        )

    metrics_html = ""
    if metrics:
        cells = "".join(
            f'<div class="hero-metric"><span>{esc(label_m)}</span>'
            f"<strong>{esc(value_m)}</strong></div>"
            for label_m, value_m in metrics
        )
        metrics_html = f'<div class="hero-metrics">{cells}</div>'

    alert_html = f'<div class="hero-alert">{alert}</div>' if alert else ""
    suffix = (
        f'<span class="hero-currency">{esc(currency_suffix)}</span>' if currency_suffix else ""
    )

    return html_block(
        f"""
        <div class="hero">
            <div class="hero-body">
                <div class="hero-grid">
                    <div>
                        <div class="hero-label">{esc(label)}</div>
                        <div class="hero-amount">{amount}{suffix}</div>
                        {delta_html}
                        {alert_html}
                    </div>
                    <div>{progress_html_block}{metrics_html}</div>
                </div>
            </div>
        </div>
        """
    )


def stat_card(
    label: str,
    value: str,
    foot: str = "",
    icon: str = "📊",
    accent: bool = False,
    small: bool = False,
) -> str:
    """Carte de statistique secondaire (surface blanche)."""
    size_class = "stat-value sm" if small else "stat-value"
    icon_class = "stat-icon accent" if accent else "stat-icon"
    foot_html = f'<div class="stat-foot">{foot}</div>' if foot else ""
    return html_block(
        f"""
        <div class="stat">
            <div class="stat-top">
                <span class="stat-label">{esc(label)}</span>
                <span class="{icon_class}">{icon}</span>
            </div>
            <div class="{size_class}">{value}</div>
            {foot_html}
        </div>
        """
    )


def stat_grid(cards: Sequence[str]) -> str:
    """Grille responsive de cartes de statistiques."""
    return f'<div class="stat-grid">{"".join(cards)}</div>'


def panel(title: str, body: str, subtitle: str = "", tools: str = "", tight: bool = False) -> str:
    """Panneau blanc à en-tête, conteneur d'un graphique ou d'une liste."""
    sub_html = f'<div class="panel-sub">{esc(subtitle)}</div>' if subtitle else ""
    tools_html = f'<div class="panel-tools">{tools}</div>' if tools else ""
    tight_class = "panel tight" if tight else "panel"
    return html_block(
        f"""
        <div class="{tight_class}">
            <div class="panel-head">
                <div>
                    <div class="panel-title">{esc(title)}</div>
                    {sub_html}
                </div>
                {tools_html}
            </div>
            {body}
        </div>
        """
    )


def section_rule(text: str) -> str:
    """Séparateur de section en petites capitales."""
    return html_block(f'<div class="section-rule"><span>{esc(text)}</span></div>')


def list_row(
    icon: str,
    title: str,
    meta: str,
    amount: str,
    amount_sub: str = "",
    tag: str = "",
) -> str:
    """Ligne de liste (transaction, élément de classement…)."""
    tag_html = f'<span class="row-id">{esc(tag)}</span>' if tag else ""
    sub_html = f"<small>{amount_sub}</small>" if amount_sub else ""
    return html_block(
        f"""
        <div class="row">
            <div class="row-lead">
                <span class="row-avatar">{icon}</span>
                <div style="min-width:0">
                    <div class="row-title">{esc(title)}{tag_html}</div>
                    <div class="row-meta">{esc(meta)}</div>
                </div>
            </div>
            <div class="row-amount">{amount}{sub_html}</div>
        </div>
        """
    )


def rank_row(icon: str, name: str, percent: float, amount: str, share: str, color: str) -> str:
    """Ligne de classement avec barre de progression."""
    pct = max(0.0, min(float(percent), 100.0))
    return html_block(
        f"""
        <div class="rank">
            <div class="rank-label">
                <span class="row-avatar" style="width:26px;height:26px;min-width:26px;font-size:14px">{icon}</span>
                <span class="rank-name">{esc(name)}</span>
            </div>
            <div class="rank-bar"><div class="track thin"><div class="track-fill" style="width:{pct:.1f}%;background:{esc(color)}"></div></div></div>
            <div class="rank-values"><strong>{amount}</strong><span>{share}</span></div>
        </div>
        """
    )


def method_row(icon: str, name: str, amount: str, share: str) -> str:
    """Ligne de répartition par mode de paiement."""
    return html_block(
        f"""
        <div class="method">
            <span class="method-icon">{icon}</span>
            <span class="method-name">{esc(name)}</span>
            <span class="method-amount">{amount}</span>
            <span class="method-share">{esc(share)}</span>
        </div>
        """
    )


def results_bar(count: str, total: str, extra: str = "") -> str:
    """Bandeau de résultats (nombre + total de la sélection)."""
    extra_html = f'<span class="chip">{extra}</span>' if extra else ""
    return html_block(
        f"""
        <div class="results">
            <div><strong>{count}</strong> — total <strong>{total}</strong></div>
            {extra_html}
        </div>
        """
    )


def alert(text: str, kind: str = "info") -> str:
    """Bandeau d'alerte sémantique."""
    icons = {"warn": "⚠️", "danger": "⛔", "info": "ℹ️", "accent": "✅"}
    return html_block(f'<div class="alert alert-{esc(kind)}"><span>{icons.get(kind, "ℹ️")}</span><span>{text}</span></div>')


def segmented_control(options: Sequence[str], key: str, label: str = "") -> str:
    """Contrôle segmenté (barre de choix) construit sur ``st.radio``.

    Remplace un menu déroulant par une barre de segments cliquable : le
    segment actif est mis en évidence, et la valeur est conservée dans
    ``st.session_state[key]``.
    """
    import streamlit as st

    if label:
        st.markdown(html_block(f'<div class="seg-label">{esc(label)}</div>'), unsafe_allow_html=True)
    options = list(options)
    current = st.session_state.get(key, options[0])
    if current not in options:
        current = options[0]
    st.radio(
        label or key,
        options=options,
        index=options.index(current),
        key=key,
        horizontal=True,
        label_visibility="collapsed",
    )
    return st.session_state.get(key, current)


def detail_card(
    icon: str,
    title: str,
    subtitle: str,
    amount: str,
    fields: Sequence[Tuple[str, str]],
) -> str:
    """Fiche détaillée d'une dépense."""
    cells = "".join(
        f'<div><span class="detail-label">{esc(label)}</span>'
        f'<span class="detail-value">{esc(value)}</span></div>'
        for label, value in fields
    )
    return html_block(
        f"""
        <div class="detail">
            <div class="detail-head">
                <span class="detail-avatar">{icon}</span>
                <div>
                    <div class="detail-title">{esc(title)}</div>
                    <div class="detail-sub">{esc(subtitle)}</div>
                </div>
                <div class="detail-amount">{amount}</div>
            </div>
            <div class="detail-grid">{cells}</div>
        </div>
        """
    )


def budget_panel(
    title: str,
    icon: str,
    subtitle: str,
    budget: Optional[str],
    spent: str,
    remaining: str,
    percent: float,
    state: str,
    badge: str,
    meta: str = "",
    alert_block: str = "",
) -> str:
    """Panneau de budget avec barre de progression et badge d'état."""
    if budget is None:
        body = '<div class="empty-inline">Aucun budget défini pour ce poste.</div>'
    else:
        pct = max(0.0, min(float(percent), 100.0))
        fill_class = "track-fill"
        if percent >= 100:
            fill_class += " is-over"
        elif percent >= 90:
            fill_class += " is-crit"
        elif percent >= 75:
            fill_class += " is-warn"
        meta_html = f'<div class="budget-meta"><span>{esc(meta)}</span><span>{badge}</span></div>' if meta else ""
        body = html_block(
            f"""
            <div class="budget-stats">
                <div class="budget-stat"><span>Budget</span><strong>{esc(budget)}</strong></div>
                <div class="budget-stat"><span>Dépensé</span><strong>{esc(spent)}</strong></div>
                <div class="budget-stat"><span>Restant</span><strong class="{esc("text-danger" if percent >= 100 else "text-success")}">{esc(remaining)}</strong></div>
            </div>
            <div class="track thick"><div class="{fill_class}" style="width:{pct:.1f}%"></div></div>
            {meta_html}
            """
        )
    alert_html = alert_block or ""
    return html_block(
        f"""
        <div class="budget-panel state-{esc(state)}">
            <div class="budget-head">
                <div>
                    <div class="budget-title"><span>{icon}</span>{esc(title)}</div>
                    <div class="budget-sub">{esc(subtitle)}</div>
                </div>
                <span class="badge badge-{esc(_badge_kind(state))}">{esc(badge)}</span>
            </div>
            {body}
            {alert_html}
        </div>
        """
    )


def _badge_kind(state: str) -> str:
    return {"ok": "ok", "warn": "warn", "crit": "warn", "over": "danger"}.get(state, "")


def section_header(title: str, subtitle: str = "", icon: str = "") -> str:
    """Titre de section avec barre d'accent émeraude."""
    icon_html = f'<span class="section-icon">{icon}</span>' if icon else ""
    sub_html = f'<div class="section-sub">{esc(subtitle)}</div>' if subtitle else ""
    return f"""
    <div class="section-header">
        <div class="section-title-row">{icon_html}<h3 class="section-title">{esc(title)}</h3></div>
        {sub_html}
    </div>"""


def empty_state(title: str, message: str, icon: str = "🗂️", hint: str = "") -> str:
    """État vide illustré lorsqu'aucune donnée n'est disponible."""
    hint_html = f'<div class="empty-hint">{esc(hint)}</div>' if hint else ""
    return f"""
    <div class="empty-state">
        <div class="empty-icon">{icon}</div>
        <div class="empty-title">{esc(title)}</div>
        <div class="empty-message">{esc(message)}</div>
        {hint_html}
    </div>"""


def badge(text: str, kind: str = "neutral") -> str:
    """Petit badge coloré (``success``, ``warning``, ``danger``, ``info``)."""
    return f'<span class="badge badge-{esc(kind)}">{esc(text)}</span>'


def progress_html(percent: float, color: str = "#059669", height: int = 10) -> str:
    """Barre de progression HTML (largeur bornée à 100 %)."""
    pct = max(0.0, min(float(percent), 100.0))
    return f"""
    <div class="progress-track" style="height:{height}px">
        <div class="progress-fill" style="width:{pct:.1f}%;background:{esc(color)}"></div>
    </div>"""


def human_size(num_bytes: int) -> str:
    """Taille de fichier lisible (« 1,4 Mo »)."""
    size = Decimal(max(int(num_bytes), 0))
    for unit in ("o", "Ko", "Mo", "Go"):
        if size < Decimal(1024) or unit == "Go":
            decimals = 0 if unit == "o" else 1
            return f"{_fr_number(size, decimals)}{THIN_NBSP}{unit}"
        size = size / Decimal(1024)
    return f"{_fr_number(size, 1)}{THIN_NBSP}Go"


# ---------------------------------------------------------------------------
# Export CSV
# ---------------------------------------------------------------------------


def build_csv(expenses: Sequence[Dict[str, Any]], currency: str) -> bytes:
    """Contenu CSV des dépenses (séparateur « ; », compatible Excel français).

    Les montants sont quantifiés à 2 décimales et écrits sans séparateur de
    milliers : jamais de notation scientifique, toujours lisibles par Excel.
    """
    header = [
        "id", "date", "categorie", "description",
        "mode_paiement", "montant", "devise", "note", "cree_le",
    ]
    lines = [";".join(header)]
    for e in expenses:
        amount = f"{quantize_money(e['amount']):.2f}".replace(".", ",")
        lines.append(
            ";".join(
                [
                    str(e["id"]),
                    french_short_date(e["date"]),
                    str(e["category"]),
                    str(e["description"]).replace(";", ","),
                    str(e["payment_method"]),
                    amount,
                    currency,
                    str(e.get("note") or "").replace(";", ","),
                    str(e.get("created_at") or ""),
                ]
            )
        )
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def export_csv_file(
    expenses: Sequence[Dict[str, Any]],
    currency: str,
) -> Tuple[bytes, str, Optional[str]]:
    """Prépare l'export CSV et enregistre une copie dans ``exports/``.

    Renvoie ``(contenu, nom_fichier, chemin_local)``.
    """
    import database as db

    data = build_csv(expenses, currency)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"depenses_{stamp}.csv"
    saved_path: Optional[str] = None
    try:
        db.get_exports_dir().mkdir(parents=True, exist_ok=True)
        target = db.get_exports_dir() / filename
        target.write_bytes(data)
        saved_path = str(target)
    except OSError:  # pragma: no cover - dossier en lecture seule
        saved_path = None
    return data, filename, saved_path


def list_unique(values: Iterable[Any]) -> List[Any]:
    """Dédoublonne une liste en conservant l'ordre."""
    seen: set = set()
    out: List[Any] = []
    for v in values:
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out
