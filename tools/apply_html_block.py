"""
Outil de maintenance : enveloppe les appels ``st.markdown(..., unsafe_allow_html=True)``
avec ``html_block(...)`` afin d'éviter l'affichage de HTML en texte littéral.

Le script analyse le code source Python (sans l'exécuter), repère chaque
appel à ``st.markdown`` dont un argument est ``unsafe_allow_html=True``, et
enveloppe le premier argument positionnel avec ``html_block(...)``.

Usage :  python tools/apply_html_block.py <fichier.py> [...]
"""

from __future__ import annotations

import sys
from pathlib import Path

CALL = "st.markdown("
SKIP_CSS = "<style>"


def skip_string(text: str, index: int) -> int:
    """Retourne l'index suivant un littéral de chaîne commençant à ``index``."""
    quote = text[index]
    if text[index:index + 3] == quote * 3:
        end = text.find(quote * 3, index + 3)
        return len(text) if end == -1 else end + 3
    cursor = index + 1
    while cursor < len(text):
        if text[cursor] == "\\":
            cursor += 2
            continue
        if text[cursor] == quote:
            return cursor + 1
        cursor += 1
    return len(text)


def find_matching_paren(text: str, start: int) -> int:
    """Index du ``)`` fermant le ``(`` situé à ``start``."""
    depth = 0
    cursor = start
    while cursor < len(text):
        char = text[cursor]
        if char in "\"'":
            cursor = skip_string(text, cursor)
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return cursor
        cursor += 1
    return -1


def split_first_argument(text: str, start: int, end: int):
    """Sépare le premier argument positionnel du reste.

    Renvoie ``(debut, fin, position_virgule)`` ou ``None``.
    """
    depth = 0
    cursor = start
    while cursor < end:
        char = text[cursor]
        if char in "\"'":
            cursor = skip_string(text, cursor)
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            return start, cursor, cursor
        cursor += 1
    return None


def transform(source: str) -> tuple[str, int]:
    """Applique la transformation. Renvoie (code, nombre_de_modifications)."""
    count = 0
    result = source
    search_from = 0

    while True:
        position = result.find(CALL, search_from)
        if position == -1:
            break

        open_paren = position + len(CALL) - 1
        close_paren = find_matching_paren(result, open_paren)
        if close_paren == -1:
            break

        body = result[open_paren + 1:close_paren]
        if "unsafe_allow_html" not in body:
            search_from = close_paren
            continue

        # On ne touche pas à l'injection de la feuille de style (bloc <style>).
        if SKIP_CSS in body:
            search_from = close_paren
            continue

        split = split_first_argument(result, open_paren + 1, close_paren)
        if split is None:
            search_from = close_paren
            continue

        arg_start, arg_end, comma = split
        argument = result[arg_start:arg_end]
        # Déjà transformé : on saute.
        if argument.lstrip().startswith("html_block("):
            search_from = close_paren
            continue

        wrapped = f"html_block({argument})"
        result = result[:arg_start] + wrapped + result[arg_end:]
        count += 1
        search_from = arg_start + len(wrapped)

    return result, count


def main(argv: list[str]) -> int:
    for name in argv[1:]:
        path = Path(name)
        if not path.exists():
            print(f"IGNORÉ (absent) : {path}")
            continue
        source = path.read_text(encoding="utf-8")
        updated, count = transform(source)
        if count == 0:
            print(f"SKIP {path} — aucune modification")
            continue
        path.write_text(updated, encoding="utf-8", newline="")
        print(f"OK   {path} — {count} appel(s) enveloppé(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))