"""
Outil de maintenance : répare un fichier dont les caractères UTF-8 ont été
relus par erreur en Windows-1252 (mojibake « é », « ð »…).

Inverse exactement l'opération : texte -> octets cp1252 -> décodage UTF-8.

Usage :  python tools/repair_encoding.py <fichier.py> [...]
"""

from __future__ import annotations

import sys
from pathlib import Path

# Table complète octet -> caractère pour cp1252.
# Python lève une erreur sur 5 octets non assignés : on les mappe sur eux-mêmes.
_CP1252_BY_BYTE: dict[int, str] = {}
for _b in range(256):
    try:
        _CP1252_BY_BYTE[_b] = bytes([_b]).decode("cp1252")
    except UnicodeDecodeError:
        _CP1252_BY_BYTE[_b] = chr(_b)


def repair(text: str) -> tuple[str, int]:
    """Répare un texte mojibake. Renvoie (texte_réparé, caractères_irrécupérables)."""
    reverse = {c: b for b, c in _CP1252_BY_BYTE.items()}
    raw = bytearray()
    lost = 0
    for ch in text:
        byte = reverse.get(ch)
        if byte is None:
            # Caractère absent de cp1252 : déjà du texte correct, on le conserve.
            raw.extend(ch.encode("utf-8"))
            lost += 1
        else:
            raw.append(byte)
    try:
        return raw.decode("utf-8"), lost
    except UnicodeDecodeError:
        # Séquence non récupérable : on renvoie le texte d'origine.
        return text, len(text)


def repair_file(path: Path) -> tuple[bool, str]:
    original = path.read_text(encoding="utf-8")
    fixed, lost = repair(original)
    if fixed == original:
        return False, "rien à réparer"
    path.write_text(fixed, encoding="utf-8", newline="")
    return True, f"réparé ({lost} caractère(s) conservés tels quels)"


def main(argv: list[str]) -> int:
    for name in argv[1:]:
        path = Path(name)
        if not path.exists():
            print(f"IGNORÉ (fichier absent) : {path}")
            continue
        changed, message = repair_file(path)
        print(f"{'OK   ' if changed else 'SKIP '} {path} — {message}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))