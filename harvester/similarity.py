"""Čiste pomoćne funkcije za usporedbu imena paketa (bez I/O-a i bez vanjskih ovisnosti)."""
import re

# Ime paketa po PEP 508: slova, znamenke, '.', '_' i '-', a počinje i završava slovom ili znamenkom.
_VALID_NAME = re.compile(r"[A-Z0-9]|[A-Z0-9][A-Z0-9._-]*[A-Z0-9]", re.IGNORECASE | re.ASCII)
_SEPARATORS = re.compile(r"[-_.]+")

# Redoslijed je bitan: višeznakovne zamjene idu prije jednoznakovnih.
_MULTI_CHAR = (("rn", "m"), ("vv", "w"))
# Normalizacija pretvara veliko I u i, pa i, 1 i l moraju završiti kao isti znak.
_SINGLE_CHAR = str.maketrans({"0": "o", "1": "l", "i": "l"})


def normalize_name(name: str) -> str:
    """Normaliziraj ime paketa po PEP 503: nizovi '-', '_' i '.' postaju jedan '-', sve malim slovima.

    Baca ValueError ako ime nije string ili nije valjano ime PyPI paketa
    (prazno, ne-ASCII znakovi, razmaci, separator na početku ili kraju).
    """
    if not isinstance(name, str) or not _VALID_NAME.fullmatch(name):
        raise ValueError(f"nevaljano ime paketa: {name!r}")
    return _SEPARATORS.sub("-", name).lower()


def fold_confusables(name: str) -> str:
    """Svedi znakove koji se lako brkaju na zajednički oblik ("kostur" imena).

    rn→m, vv→w, 0→o te i, 1 i l → l. Primjenjuje se na oba imena prije usporedbe,
    pa npr. "g00gle" i "google" te "jeIlyfish" i "jellyfish" imaju isti kostur.
    """
    name = name.lower()
    for src, dst in _MULTI_CHAR:
        name = name.replace(src, dst)
    return name.translate(_SINGLE_CHAR)


def damerau_levenshtein(a: str, b: str) -> int:
    """Puna (neograničena) Damerau-Levenshtein udaljenost: umetanje, brisanje, zamjena i
    zamjena susjednih znakova, svaka košta 1. Susjedna zamjena može se kombinirati s
    daljnjim izmjenama (razlika prema OSA varijanti: "ca" → "abc" je 2, ne 3).
    """
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    last_row: dict[str, int] = {}  # zadnji redak u kojem se znak iz `a` pojavio
    inf = len(a) + len(b)
    # d ima dodatni rub (indeksi pomaknuti za 1) koji sadrži `inf`
    d = [[0] * (len(b) + 2) for _ in range(len(a) + 2)]
    d[0][0] = inf
    for i in range(len(a) + 1):
        d[i + 1][0] = inf
        d[i + 1][1] = i
    for j in range(len(b) + 1):
        d[0][j + 1] = inf
        d[1][j + 1] = j
    for i in range(1, len(a) + 1):
        last_col = 0  # zadnji stupac u kojem se a[i-1] pojavio u `b`
        for j in range(1, len(b) + 1):
            i1 = last_row.get(b[j - 1], 0)
            j1 = last_col
            if a[i - 1] == b[j - 1]:
                cost = 0
                last_col = j
            else:
                cost = 1
            d[i + 1][j + 1] = min(
                d[i][j] + cost,  # zamjena
                d[i + 1][j] + 1,  # umetanje
                d[i][j + 1] + 1,  # brisanje
                d[i1][j1] + (i - i1 - 1) + 1 + (j - j1 - 1),  # susjedna zamjena
            )
        last_row[a[i - 1]] = i
    return d[len(a) + 1][len(b) + 1]
