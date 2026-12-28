"""Ocjena sličnosti imena paketa s popularnim paketom. Funkciju implementira vlasnik projekta."""

from harvester.similarity import damerau_levenshtein

RULES = ("edit_distance", "lookalike", "affix")


def similarity_score(candidate: str, popular: str, rule: str) -> int:
    """Ocjena sličnosti kandidata s popularnim paketom, 0–100 (100 = gotovo sigurno typosquat).

    Ugovor:
    - Oba imena su već PEP 503 normalizirana, a candidate != popular
      (paket koji je i sam popularan nikad ne stiže ovamo).
    - rule je jedan od RULES: "edit_distance", "lookalike", "affix"; nepoznat rule → ValueError.
    - Prazan niz (candidate ili popular) → ValueError.
    - Čista funkcija: bez I/O-a i slučajnosti, isti ulaz uvijek daje isti izlaz.
    - Vraća int u [0, 100].
    - Ista udaljenost na kraćem imenu ne smije dati višu ocjenu nego na duljem
      (kratka imena = više lažnih uzbuna).
    - Manja udaljenost ne smije dati nižu ocjenu od veće.
    - Ne odlučuje je li paket "sumnjiv"; prag je MIN_SCORE u typosquat.py.

    Pomoćne funkcije (damerau_levenshtein, fold_confusables) su u harvester.similarity.
    """
    if rule not in RULES:
        raise ValueError("nepoznato pravilo")
    if not candidate or not popular:
        raise ValueError("ime ne smije biti prazno")
    if rule == "lookalike":
        return 95

    if rule == "affix":
        return 60                                                
    distance = damerau_levenshtein(candidate, popular)
    shortest = min(len(candidate), len(popular))
    score = 100 - 200 * distance / shortest

    return max(0, min(100, round(score)))




