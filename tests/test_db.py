"""Testovi spajanja na bazu bez prave baze: psycopg.connect je zamijenjen lažnim."""
import pytest

from harvester import db


def test_dsn_cita_postavke_iz_okoline_tek_pri_pozivu(monkeypatch):
    monkeypatch.setenv("POSTGRES_HOST", "db.test")
    monkeypatch.setenv("POSTGRES_PORT", "6543")
    monkeypatch.setenv("POSTGRES_PASSWORD", "pa ss'w")
    dsn = db.dsn()
    assert "host=db.test" in dsn and "port=6543" in dsn and "dbname=harvest" in dsn and "user=harvester" in dsn
    assert "password='pa ss\\'w'" in dsn  # lozinka s razmakom i navodnikom je ispravno citirana


def test_dsn_bez_lozinke_baca_gresku(monkeypatch):
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(KeyError):
        db.dsn()


def test_connect_otvara_vezu_s_autocommitom(monkeypatch):
    monkeypatch.setenv("POSTGRES_PASSWORD", "x")
    pozivi = []
    monkeypatch.setattr(db.psycopg, "connect", lambda dsn, **kw: pozivi.append((dsn, kw)) or "veza")
    assert db.connect() == "veza"
    assert pozivi[0][1] == {"autocommit": True}


class LazanaVeza:
    def __init__(self):
        self.zatvorena = False

    def close(self):
        self.zatvorena = True


def test_reconnecting_db_spaja_tek_pri_prvom_get_i_pamti_vezu():
    veze = []
    r = db.ReconnectingDb(lambda: veze.append(LazanaVeza()) or veze[-1])
    assert veze == []
    assert r.get() is r.get()
    assert len(veze) == 1


def test_reconnecting_db_reset_zatvara_i_sljedeci_get_spaja_ponovno():
    veze = []
    r = db.ReconnectingDb(lambda: veze.append(LazanaVeza()) or veze[-1])
    prva = r.get()
    r.reset()
    assert prva.zatvorena
    assert r.get() is not prva
    assert len(veze) == 2


def test_reconnecting_db_reset_ignorira_gresku_pri_zatvaranju():
    class Pokvarena:
        def close(self):
            raise RuntimeError("već prekinuta")
    r = db.ReconnectingDb(Pokvarena)
    r.get()
    r.reset()  # ne smije baciti
    r.reset()  # a ni bez veze
