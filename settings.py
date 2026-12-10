"""
settings.py — MODULE 6 : Paramètres.

Responsabilité :
    - choix de la devise ;
    - gestion des catégories personnalisées ;
    - définition du budget mensuel par défaut ;
    - informations sur l'application et la base de données ;
    - sauvegarde et restauration de la base SQLite (avec validation).
"""

from __future__ import annotations

import json
import platform
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import streamlit as st

import database as db
from utils import (
    APP_DESCRIPTION,
    APP_NAME,
    APP_VERSION,
    CURRENCIES,
    DEFAULT_CATEGORIES,
    DEFAULT_CURRENCY,
    alert,
    appbar,
    category_icon,
    esc,
    format_int,
    format_money,
    human_size,
    html_block,
    normalize_label,
    panel,
    validate_budget,
    validate_category_name,
)

#: Clé de session : fichier de restauration en attente de confirmation.
PENDING_RESTORE = "pending_restore"


# ---------------------------------------------------------------------------
# Catégories personnalisées
# ---------------------------------------------------------------------------


def get_custom_categories(db_path=None) -> List[str]:
    """Catégories créées par l'utilisateur."""
    settings = db.get_settings(db_path)
    raw = settings.get("custom_categories") or "[]"
    try:
        values = json.loads(raw)
    except (ValueError, TypeError):
        values = []
    return [str(v) for v in values if str(v).strip()]


def add_custom_category(name: str, db_path=None) -> Tuple[bool, str]:
    """Ajoute une catégorie personnalisée."""
    errors = validate_category_name(name)
    if errors:
        return False, " / ".join(errors)
    cleaned = normalize_label(name, 40)
    defaults = {c["name"] for c in DEFAULT_CATEGORIES}
    existing = get_custom_categories(db_path)
    if cleaned in defaults or cleaned in existing:
        return False, f"La catégorie « {cleaned} » existe déjà."
    try:
        db.update_settings(custom_categories=existing + [cleaned], db_path=db_path)
    except Exception as exc:  # pragma: no cover
        return False, f"Erreur lors de l'enregistrement : {exc}"
    return True, f"Catégorie « {cleaned} » ajoutée avec succès."


def remove_custom_category(name: str, db_path=None) -> Tuple[bool, str]:
    """Supprime une catégorie personnalisée (si aucune dépense ne l'utilise)."""
    if name not in get_custom_categories(db_path):
        return False, "Cette catégorie n'est pas une catégorie personnalisée."
    usage = db.count_expenses(category=name, db_path=db_path)
    if usage > 0:
        return False, (
            f"Impossible de supprimer « {name} » : {usage} dépense(s) l'utilisent encore. "
            "Réaffectez ou supprimez ces dépenses d'abord."
        )
    remaining = [c for c in get_custom_categories(db_path) if c != name]
    try:
        db.update_settings(custom_categories=remaining, db_path=db_path)
    except Exception as exc:  # pragma: no cover
        return False, f"Erreur lors de la suppression : {exc}"
    return True, f"Catégorie « {name} » supprimée."


# ---------------------------------------------------------------------------
# Sauvegarde / restauration
# ---------------------------------------------------------------------------


def create_backup(db_path=None) -> Tuple[bool, str, Optional[Path]]:
    """Crée une sauvegarde horodatée de la base de données."""
    try:
        path = db.backup_database(db_path=db_path)
    except Exception as exc:  # pragma: no cover
        return False, f"Échec de la sauvegarde : {exc}", None
    size = human_size(path.stat().st_size)
    return True, f"Sauvegarde créée avec succès : {path.name} ({size}).", path


def prepare_restore(source: Path, db_path=None) -> Tuple[bool, str]:
    """Valide un fichier de restauration et le met en attente de confirmation."""
    ok, message = db.validate_database_file(source)
    if not ok:
        return False, message
    st.session_state[PENDING_RESTORE] = str(Path(source).resolve())
    return True, message


def confirm_restore(db_path=None) -> Tuple[bool, str]:
    """Restaure la base après confirmation explicite de l'utilisateur."""
    pending = st.session_state.get(PENDING_RESTORE)
    if not pending:
        return False, "Aucune sauvegarde en attente de restauration."
    try:
        db.restore_database(Path(pending), db_path=db_path)
    except Exception as exc:
        return False, f"Échec de la restauration : {exc}"
    finally:
        st.session_state.pop(PENDING_RESTORE, None)
    return True, (
        "Base de données restaurée avec succès. Une copie de sécurité de "
        "l'ancienne base a été enregistrée dans le dossier « backups »."
    )


# ---------------------------------------------------------------------------
# Rendu des sections
# ---------------------------------------------------------------------------


def _render_currency_section(db_path=None) -> None:
    """Sélection de la devise d'affichage."""
    settings = db.get_settings(db_path)
    current = (settings.get("currency") or DEFAULT_CURRENCY).upper()

    st.markdown(
        panel(
            "Devise",
            "",
            subtitle="Utilisée pour afficher tous les montants de l'application",
        ),
        unsafe_allow_html=True,
    )
    options = list(CURRENCIES.keys())
    index = options.index(current) if current in options else options.index(DEFAULT_CURRENCY)

    choice = st.selectbox(
        "Devise",
        options=options,
        index=index,
        format_func=lambda code: f"{code} — {CURRENCIES[code]['name']}",
        key="settings_currency",
        help="Le franc CFA (XOF) est la devise par défaut.",
    )
    # Le changement de devise est appliqué immédiatement : Streamlit relance
    # déjà le script après un changement de widget, pas de st.rerun() ici.
    if choice != current:
        db.update_settings(currency=choice, db_path=db_path)
        st.success(f"Devise changée : tous les montants sont maintenant affichés en {choice}.")

    preview = CURRENCIES[choice]
    st.markdown(
        html_block(
            f'<div class="callout">Aperçu : '
            f'<strong>{esc(format_money(1234567, choice))}</strong> '
            f'({esc(preview["name"])}).</div>'
        ),
        unsafe_allow_html=True,
    )


def _render_categories_section(db_path=None) -> None:
    """Gestion des catégories personnalisées."""
    st.markdown(
        panel(
            "Catégories",
            "",
            subtitle="Les 10 catégories par défaut sont toujours disponibles",
        ),
        unsafe_allow_html=True,
    )

    with st.expander("➕ Ajouter une catégorie personnalisée", expanded=False):
        with st.form(key="add_category_form", clear_on_submit=True):
            new_name = st.text_input(
                "Nom de la catégorie",
                max_chars=40,
                placeholder="Ex. Épargne, Cadeaux, Animaux…",
            )
            if st.form_submit_button("✅ Ajouter la catégorie", type="primary"):
                ok, message = add_custom_category(new_name, db_path=db_path)
                if ok:
                    st.success(message)
                    st.rerun()
                else:
                    st.error(message)

    defaults = [c["name"] for c in DEFAULT_CATEGORIES]
    custom = get_custom_categories(db_path)

    col_default, col_custom = st.columns(2)
    with col_default:
        st.markdown("<div class='sub-label'>Catégories par défaut</div>", unsafe_allow_html=True)
        st.markdown(
            "<ul class='cat-list'>"
            + "".join(
                f"<li><span>{category_icon(name)}</span><span>{esc(name)}</span></li>"
                for name in defaults
            )
            + "</ul>",
            unsafe_allow_html=True,
        )
    with col_custom:
        st.markdown(
            "<div class='sub-label'>Catégories personnalisées</div>", unsafe_allow_html=True
        )
        if not custom:
            st.markdown(
                "<div class='empty-inline'>Aucune catégorie personnalisée pour le moment.</div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                "<ul class='cat-list'>"
                + "".join(
                    f"<li><span>{category_icon(name)}</span><span>{esc(name)}</span></li>"
                    for name in custom
                )
                + "</ul>",
                unsafe_allow_html=True,
            )
            for name in custom:
                usage = db.count_expenses(category=name, db_path=db_path)
                label = f"🗑️ Supprimer « {name} »" + (f" ({usage} dépense(s))" if usage else "")
                if st.button(label, key=f"del_cat_{name}"):
                    ok, message = remove_custom_category(name, db_path=db_path)
                    if ok:
                        st.success(message)
                        st.rerun()
                    else:
                        st.error(message)


def _render_budget_section(db_path=None) -> None:
    """Budget mensuel par défaut."""
    settings = db.get_settings(db_path)
    current = Decimal(str(settings.get("default_budget") or 0))

    st.markdown(
        panel(
            "Budget mensuel par défaut",
            "",
            subtitle="Appliqué aux mois sans budget spécifique",
        ),
        unsafe_allow_html=True,
    )
    with st.form(key="default_budget_form", clear_on_submit=False):
        col1, col2 = st.columns([2, 1])
        with col1:
            amount = st.number_input(
                "Montant",
                min_value=0.0,
                value=float(current),
                step=1000.0,
                help="0 signifie qu'aucun budget par défaut n'est appliqué.",
            )
        with col2:
            st.markdown("<div class='form-spacer'></div>", unsafe_allow_html=True)
            if st.form_submit_button("💾 Enregistrer", type="primary", width="stretch"):
                errors = validate_budget(amount) if amount > 0 else []
                if errors:
                    for err in errors:
                        st.error(err)
                else:
                    db.update_settings(default_budget=amount, db_path=db_path)
                    if amount > 0:
                        st.success(
                            f"Budget mensuel par défaut enregistré : "
                            f"{format_money(amount, settings['currency'])}."
                        )
                    else:
                        st.success("Budget par défaut désactivé.")
                    st.rerun()


def _render_info_section(db_path=None) -> None:
    """Informations sur l'application et la base de données."""
    st.markdown(
        panel("Informations sur l'application", "", subtitle="Version, système et base de données"),
        unsafe_allow_html=True,
    )
    stats = db.db_stats(db_path=db_path)
    settings = db.get_settings(db_path)
    currency = settings["currency"]

    col1, col2 = st.columns(2)
    with col1:
        rows = [
            ("Application", APP_NAME),
            ("Version", APP_VERSION),
            ("Description", APP_DESCRIPTION),
            ("Langue", "Français"),
            ("Devise", f"{currency} — {CURRENCIES[currency]['name']}"),
            ("Python", sys.version.split()[0]),
            ("Système", f"{platform.system()} {platform.release()}"),
        ]
        st.markdown(_info_grid(rows), unsafe_allow_html=True)
    with col2:
        stats_rows = [
            ("Fichier de base", Path(stats["path"]).name),
            ("Emplacement", str(Path(stats["path"]).parent)),
            ("Taille", human_size(stats["size"])),
            ("Dépenses enregistrées", format_int(stats["expenses"])),
            ("Budgets définis", format_int(stats["budgets"])),
            ("Sauvegardes", format_int(stats["backups"])),
            ("Première dépense", stats["first_date"] or "—"),
            ("Dernière dépense", stats["last_date"] or "—"),
        ]
        st.markdown(_info_grid(stats_rows), unsafe_allow_html=True)


def _info_grid(rows: Sequence[Tuple[str, str]]) -> str:
    """Grille d'informations clé/valeur."""
    cells = "".join(
        f'<div class="info-row"><span>{esc(key)}</span><strong>{esc(value)}</strong></div>'
        for key, value in rows
    )
    return f'<div class="info-grid">{cells}</div>'


def _render_backup_section(db_path=None) -> None:
    """Sauvegarde, historique et restauration."""
    st.markdown(
        panel(
            "Sauvegarde et restauration",
            "",
            subtitle="Vos données restent sur votre machine : pensez à les sauvegarder",
        ),
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns([1, 2])
    with col1:
        if st.button("💾 Créer une sauvegarde", type="primary", width="stretch"):
            ok, message, _path = create_backup(db_path=db_path)
            if ok:
                st.success(message)
                st.rerun()
            else:
                st.error(message)
    with col2:
        st.caption(
            "La sauvegarde copie l'intégralité de la base SQLite (dépenses, budgets, "
            "réglages) dans le dossier « backups »."
        )

    st.markdown("<div class='sub-label'>Sauvegardes disponibles</div>", unsafe_allow_html=True)
    backups = db.list_backups()
    if not backups:
        st.markdown(
            "<div class='empty-inline'>Aucune sauvegarde pour le moment.</div>",
            unsafe_allow_html=True,
        )
    else:
        rows = [
            {
                "": backup["name"],
                "Créée le": backup["created_at"].strftime("%d/%m/%Y à %H:%M"),
                "Taille": human_size(backup["size"]),
            }
            for backup in backups
        ]
        st.dataframe(rows, width="stretch", hide_index=True, column_config={"": st.column_config.TextColumn("Fichier")})

        selected = st.selectbox(
            "Choisir une sauvegarde à restaurer",
            options=[b["name"] for b in backups],
            key="restore_choice",
        )
        chosen = next((b for b in backups if b["name"] == selected), None)

        col_restore, col_download = st.columns([1, 2])
        with col_restore:
            if chosen and st.button("♻️ Restaurer cette sauvegarde", type="primary", width="stretch"):
                ok, message = prepare_restore(chosen["path"], db_path=db_path)
                if ok:
                    st.rerun()
                st.error(message)
        with col_download:
            if chosen:
                st.download_button(
                    label="⬇️ Télécharger la sauvegarde",
                    data=chosen["path"].read_bytes(),
                    file_name=chosen["name"],
                    mime="application/x-sqlite3",
                    width="stretch",
                )

    # --- Confirmation de restauration -------------------------------------
    pending = st.session_state.get(PENDING_RESTORE)
    if pending:
        st.markdown(
            alert(
                f"<strong>Confirmer la restauration</strong> — vous êtes sur le point de remplacer "
                f"<strong>toutes les données actuelles</strong> par le contenu de "
                f"<strong>{esc(Path(pending).name)}</strong>. Une copie de sécurité de la base "
                f"actuelle sera créée automatiquement avant l'opération.",
                "warn",
            ),
            unsafe_allow_html=True,
        )
        col_yes, col_no = st.columns([1, 3])
        with col_yes:
            if st.button("♻️ Restaurer maintenant", type="primary", width="stretch"):
                ok, message = confirm_restore(db_path=db_path)
                if ok:
                    st.success(message)
                    st.rerun()
                else:
                    st.error(message)
        with col_no:
            if st.button("Annuler la restauration", width="stretch"):
                st.session_state.pop(PENDING_RESTORE, None)
                st.rerun()

    # --- Restauration depuis un fichier externe ---------------------------
    st.markdown(
        "<div class='sub-label'>Restaurer depuis un fichier</div>", unsafe_allow_html=True
    )
    uploaded = st.file_uploader(
        "Sélectionnez un fichier de sauvegarde (.db, .sqlite, .sqlite3)",
        type=["db", "sqlite", "sqlite3"],
        key="restore_upload",
        help="Le fichier est vérifié avant toute modification de vos données.",
    )
    if uploaded is not None:
        temp_dir = db.get_backups_dir() / "_uploads"
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp_path = temp_dir / f"upload_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uploaded.name}"
        temp_path.write_bytes(uploaded.getvalue())
        ok, message = prepare_restore(temp_path, db_path=db_path)
        if ok:
            st.success(f"Fichier valide : {message}")
            st.rerun()
        else:
            st.error(message)
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:  # pragma: no cover
                pass


# ---------------------------------------------------------------------------
# Page Streamlit
# ---------------------------------------------------------------------------


def render_settings_page(db_path=None) -> None:
    """Rend le MODULE 6 : Paramètres."""
    st.markdown(
        appbar(
            title="Paramètres",
            subtitle="Personnalisez la devise, les catégories et le budget par défaut.",
            eyebrow="Expense Tracker",
        ),
        unsafe_allow_html=True,
    )

    _render_currency_section(db_path=db_path)
    st.markdown("<div class='block-gap-lg'></div>", unsafe_allow_html=True)
    _render_categories_section(db_path=db_path)
    st.markdown("<div class='block-gap-lg'></div>", unsafe_allow_html=True)
    _render_budget_section(db_path=db_path)
    st.markdown("<div class='block-gap-lg'></div>", unsafe_allow_html=True)
    _render_info_section(db_path=db_path)
    st.markdown("<div class='block-gap-lg'></div>", unsafe_allow_html=True)
    _render_backup_section(db_path=db_path)