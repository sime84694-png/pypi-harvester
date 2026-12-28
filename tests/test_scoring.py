"""Ugovorni testovi za similarity_score. Namjerno ne fiksiraju točne brojeve, samo svojstva ugovora.

Dok funkcija nije implementirana, testovi su označeni kao xfail (CI ostaje zelen).
Kad je implementiraš, obriši `nedovrseno` i oznake @nedovrseno.
"""
import inspect

import pytest

from harvester.scoring import RULES, similarity_score

nedovrseno = pytest.mark.xfail(raises=NotImplementedError, reason="similarity_score još nije implementirana")

PRIMJERI = [
    ("reqeusts", "requests", "edit_distance"),
    ("requets", "requests", "edit_distance"),
    ("abcde", "abcdf", "edit_distance"),
    ("g00gle-auth", "google-auth", "lookalike"),
    ("jeilyfish", "jellyfish", "lookalike"),
    ("rnodernizr", "modernizr", "lookalike"),
    ("python-requests", "requests", "affix"),
    ("requests-dev", "requests", "affix"),
    ("dateutil", "python-dateutil", "affix"),
    ("zzzzzzzz", "requests", "edit_distance"),
    ("a", "b", "edit_distance"),
    ("x" * 1000, "requests", "edit_distance"),
]


def test_potpis_funkcije():
    params = list(inspect.signature(similarity_score).parameters)
    assert params == ["candidate", "popular", "rule"]
    assert similarity_score.__doc__


def test_rules_sadrzi_tri_pravila():
    assert set(RULES) == {"edit_distance", "lookalike", "affix"}


@nedovrseno
@pytest.mark.parametrize("candidate, popular, rule", PRIMJERI)
def test_ocjena_je_int_u_rasponu_0_100(candidate, popular, rule):
    ocjena = similarity_score(candidate, popular, rule)
    assert type(ocjena) is int
    assert 0 <= ocjena <= 100


@nedovrseno
@pytest.mark.parametrize("candidate, popular, rule", PRIMJERI)
def test_ocjena_je_deterministicka(candidate, popular, rule):
    assert similarity_score(candidate, popular, rule) == similarity_score(candidate, popular, rule)


@nedovrseno
@pytest.mark.parametrize("candidate, popular", [("", "requests"), ("requests", ""), ("", "")])
def test_prazno_ime_baca_value_error(candidate, popular):
    with pytest.raises(ValueError):
        similarity_score(candidate, popular, "edit_distance")


@nedovrseno
def test_nepoznato_pravilo_baca_value_error():
    with pytest.raises(ValueError):
        similarity_score("reqeusts", "requests", "nepostojece_pravilo")


@nedovrseno
def test_tipfeler_je_jasno_iznad_nepovezanog_imena():
    assert similarity_score("reqeusts", "requests", "edit_distance") > similarity_score(
        "zzzzzzzz", "requests", "edit_distance"
    )


@nedovrseno
def test_manja_udaljenost_ne_daje_nizu_ocjenu():
    # "requets" je udaljenost 1 od "requests", "reqets" je udaljenost 2
    blize = similarity_score("requets", "requests", "edit_distance")
    dalje = similarity_score("reqets", "requests", "edit_distance")
    assert blize >= dalje


@nedovrseno
def test_kratko_ime_ne_dobiva_vecu_ocjenu_od_duljeg_za_istu_udaljenost():
    kratko = similarity_score("abcde", "abcdf", "edit_distance")  # udaljenost 1, 5 znakova
    dugo = similarity_score("abcdefghijklm", "abcdefghijkln", "edit_distance")  # udaljenost 1, 13 znakova
    assert kratko <= dugo


@nedovrseno
@pytest.mark.parametrize("candidate, popular, rule", [p for p in PRIMJERI if p[2] == "lookalike"])
def test_zamjena_slicnih_znakova_nije_ocjena_nula(candidate, popular, rule):
    assert similarity_score(candidate, popular, rule) > 0
