"""Testovi bez mreže i baze: vanjske pozive zamjenjujemo lažnima (monkeypatch)."""
import httpx
import pytest
from defusedxml import EntitiesForbidden

from harvester import crawler, worker

FEED = """<?xml version="1.0"?>
<rss version="2.0"><channel>
<item><title>alpha added to PyPI</title><link>https://pypi.org/project/alpha/</link><pubDate>Wed, 09 Dec 2026 12:00:00 GMT</pubDate></item>
<item><title>beta-pkg added to PyPI</title><link>https://pypi.org/project/beta-pkg/</link><pubDate>Wed, 09 Dec 2026 12:01:00 GMT</pubDate></item>
</channel></rss>"""


def _resp(status, text=""):
    return httpx.Response(status, text=text, request=httpx.Request("GET", "https://example.test"))


def test_parse_feed_vadi_imena_paketa():
    items = crawler.parse_feed(FEED)
    assert [i["package"] for i in items] == ["alpha", "beta-pkg"]
    assert items[0]["link"] == "https://pypi.org/project/alpha/"


def test_parse_feed_odbija_xml_bombu():
    bomba = """<?xml version="1.0"?>
<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>
<rss><channel><item><link>&lol2;</link></item></channel></rss>"""
    with pytest.raises(EntitiesForbidden):
        crawler.parse_feed(bomba)


def test_fetch_ponavlja_nakon_503(monkeypatch):
    odgovori = iter([_resp(503), _resp(200, "ok")])
    monkeypatch.setattr(crawler.httpx, "get", lambda *a, **k: next(odgovori))
    monkeypatch.setattr(crawler.time, "sleep", lambda s: None)
    assert crawler.fetch("https://example.test") == "ok"


def test_fetch_odustaje_nakon_tri_pokusaja(monkeypatch):
    monkeypatch.setattr(crawler.httpx, "get", lambda *a, **k: _resp(503))
    monkeypatch.setattr(crawler.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError):
        crawler.fetch("https://example.test")


def test_fetch_404_ne_ponavlja_nego_odmah_javlja_gresku(monkeypatch):
    monkeypatch.setattr(crawler.httpx, "get", lambda *a, **k: _resp(404))
    with pytest.raises(httpx.HTTPStatusError):
        crawler.fetch("https://example.test")


def test_nestali_paket_vraca_none(monkeypatch):
    def lazni_fetch(url):
        raise httpx.HTTPStatusError("404", request=httpx.Request("GET", url), response=_resp(404))
    monkeypatch.setattr(worker, "fetch", lazni_fetch)
    assert worker.get_metadata("obrisani-paket") is None


def test_pokvarena_poruka_ne_rusi_workera(monkeypatch):
    monkeypatch.setattr(worker.time, "sleep", lambda s: None)
    assert worker.process(db=None, body=b"ovo nije json") is False
