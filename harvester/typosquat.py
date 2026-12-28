"""Pravila za otkrivanje typosquattinga: je li ime novog paketa sumnjivo slično popularnom paketu.

Koriste se samo imena paketa. Ništa se ne preuzima, ne instalira i ne pokreće.
Ocjenu sličnosti računa harvester.scoring.similarity_score; ovdje se samo biraju parovi
koje je vrijedno ocijeniti i odlučuje se koji nalazi ostaju (MIN_SCORE, najviše MAX_FINDINGS).
"""
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from harvester.scoring import similarity_score
from harvester.similarity import damerau_levenshtein, fold_confusables, normalize_name

DATA_PATH = Path(__file__).resolve().parent / "data" / "top-pypi-packages.json"

MIN_SCORE = 50  # privremeno; konačna vrijednost se određuje na stvarnim podacima
MAX_FINDINGS = 3  # najviše nalaza po paketu

# Zatvoreni popis afiksa. Namjerno nije "bilo koji prefiks": inače bi svaki legitimni
# dodatak (flask-cors, pytest-cov) bio lažna uzbuna.
PREFIXES = ("python", "py")
SUFFIXES = ("dev", "python", "py", "lib", "official")
MIN_AFFIX_BASE_LEN = 4  # ime kojem se dodaje/oduzima afiks mora imati barem toliko znakova

_RULE_ORDER = {"edit_distance": 0, "lookalike": 1, "affix": 2}


def max_distance(length: int) -> int:
    """Najveća dopuštena Damerau-Levenshtein udaljenost za ime te duljine (kraće ime = stroži prag).

    Manje od 5 znakova: pravilo se ne primjenjuje (0). 5–8 znakova: 1. 9 i više: 2.
    """
    if length < 5:
        return 0
    return 1 if length <= 8 else 2


@dataclass(frozen=True)
class Finding:
    package: str  # normalizirano ime provjerenog paketa
    similar_to: str  # popularni paket
    rule: str
    score: int
    explanation: str


@dataclass(frozen=True)
class Popular:
    """Popis popularnih imena s indeksima za brzo traženje."""

    names: frozenset[str]
    by_length: dict[int, tuple[str, ...]] = field(repr=False)
    by_skeleton: dict[str, tuple[str, ...]] = field(repr=False)
    # ime bez afiksa -> popularna imena koja su to ime + afiks: {"dateutil": (("python-dateutil", "prefiks 'python-'"),)}
    by_stripped: dict[str, tuple[tuple[str, str], ...]] = field(repr=False)

    @classmethod
    def from_names(cls, names) -> "Popular":
        names = list(dict.fromkeys(names))  # makni duplikate, zadrži redoslijed
        by_length: dict[int, list[str]] = {}
        by_skeleton: dict[str, list[str]] = {}
        by_stripped: dict[str, list[tuple[str, str]]] = {}
        for name in names:
            by_length.setdefault(len(name), []).append(name)
            by_skeleton.setdefault(fold_confusables(name), []).append(name)
            for affix in PREFIXES:
                if name.startswith(affix + "-"):
                    base = name[len(affix) + 1:]
                    if len(base) >= MIN_AFFIX_BASE_LEN:
                        by_stripped.setdefault(base, []).append((name, f"prefiks '{affix}-'"))
            for affix in SUFFIXES:
                if name.endswith("-" + affix):
                    base = name[: -len(affix) - 1]
                    if len(base) >= MIN_AFFIX_BASE_LEN:
                        by_stripped.setdefault(base, []).append((name, f"sufiks '-{affix}'"))
        return cls(
            names=frozenset(names),
            by_length={k: tuple(v) for k, v in by_length.items()},
            by_skeleton={k: tuple(v) for k, v in by_skeleton.items()},
            by_stripped={k: tuple(v) for k, v in by_stripped.items()},
        )


class PopularListMissing(FileNotFoundError):
    """Lokalna datoteka s popisom popularnih paketa ne postoji (nije u repozitoriju, preuzima se zasebno)."""


def load_popular(path: Path | None = None) -> Popular:
    """Učitaj lokalnu kopiju popisa popularnih paketa (bez mreže).

    Baca PopularListMissing s uputom za preuzimanje ako datoteke nema.
    """
    path = Path(path or DATA_PATH)
    if not path.is_file():
        raise PopularListMissing(
            f"Popis popularnih paketa nije pronađen: {path}\n"
            "Preuzmi ga iz korijena projekta naredbom: python -m scripts.update_top_packages"
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    return Popular.from_names(data["packages"])


@lru_cache(maxsize=1)
def default_popular() -> Popular:
    return load_popular()


def _edit_distance_candidates(name: str, popular: Popular):
    """Popularna imena unutar praga udaljenosti. Duljine koje se razlikuju za više od praga
    preskaču se bez računanja, jer udaljenost nikad nije manja od razlike u duljini."""
    length = len(name)
    for other_len in range(max(1, length - 2), length + 3):
        allowed = max_distance(min(length, other_len))
        if allowed == 0 or abs(length - other_len) > allowed:
            continue
        for other in popular.by_length.get(other_len, ()):
            d = damerau_levenshtein(name, other)
            if 0 < d <= allowed:
                yield other, "edit_distance", f"Damerau-Levenshtein udaljenost {d} od popularnog paketa '{other}'"


def _lookalike_candidates(name: str, popular: Popular):
    for other in popular.by_skeleton.get(fold_confusables(name), ()):
        if other != name:
            yield other, "lookalike", f"zamjena sličnih znakova (0/o, 1/l/i, rn/m, vv/w) daje isto ime kao '{other}'"


def _affix_candidates(name: str, popular: Popular):
    # smjer 1: kandidat = popularno ime + afiks ("python-requests", "requests-dev")
    for affix in PREFIXES:
        if name.startswith(affix + "-"):
            base = name[len(affix) + 1:]
            if len(base) >= MIN_AFFIX_BASE_LEN and base in popular.names:
                yield base, "affix", f"popularni paket '{base}' s dodanim prefiksom '{affix}-'"
    for affix in SUFFIXES:
        if name.endswith("-" + affix):
            base = name[: -len(affix) - 1]
            if len(base) >= MIN_AFFIX_BASE_LEN and base in popular.names:
                yield base, "affix", f"popularni paket '{base}' s dodanim sufiksom '-{affix}'"
    # smjer 2: popularno ime = kandidat + afiks ("dateutil" -> "python-dateutil")
    for other, what in popular.by_stripped.get(name, ()):
        yield other, "affix", f"popularni paket '{other}' bez njegovog dijela: {what}"


def check_package(name: str, popular: Popular | None = None) -> list[Finding]:
    """Provjeri jedno ime paketa. Vraća najviše MAX_FINDINGS nalaza s ocjenom >= MIN_SCORE.

    Ime se normalizira po PEP 503 (nevaljano ime baca ValueError). Paket koji je i sam
    na popisu popularnih nije sumnjiv: vraća se prazan popis.
    """
    popular = popular or default_popular()
    name = normalize_name(name)
    if name in popular.names:
        return []
    found: dict[tuple[str, str], str] = {}  # (similar_to, rule) -> objašnjenje
    for gen in (_edit_distance_candidates, _lookalike_candidates, _affix_candidates):
        for other, rule, explanation in gen(name, popular):
            found.setdefault((other, rule), explanation)
    findings = []
    for (other, rule), explanation in found.items():
        score = similarity_score(name, other, rule)
        if score >= MIN_SCORE:
            findings.append(Finding(name, other, rule, score, explanation))
    findings.sort(key=lambda f: (-f.score, _RULE_ORDER[f.rule], f.similar_to))
    return findings[:MAX_FINDINGS]
