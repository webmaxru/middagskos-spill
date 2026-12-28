"""Nettsiden: det som må stemme for at feil, status og tastatur skal virke.

Testene ser på markupen og på app.js som tekst. De er kontrakter, ikke renderingstester: de fanger at
noen fjerner tidsgrensen, den norske feilmeldingen eller «Prøv igjen», som er nettopp det som gjorde at
en død API-sti ble stående som en tom side.
"""

from pathlib import Path

NETT = Path(__file__).resolve().parents[2] / "web"


def _les(navn: str) -> str:
    return (NETT / navn).read_text(encoding="utf-8")


def test_forsiden_har_sprak_og_landemerker():
    html = _les("index.html")
    assert 'lang="nb"' in html
    for landemerke in ("<header", "<main", "<footer"):
        assert landemerke in html
    assert 'name="viewport"' in html


def test_statusomraadet_er_live():
    """Stemmen skal bli lest opp, ikke bare skifte farge."""
    html = _les("index.html")
    assert 'role="status"' in html
    assert 'aria-live="polite"' in html


def test_uten_javascript_sies_det_fra():
    assert "<noscript" in _les("index.html")


def test_kallene_har_tidsgrense():
    js = _les("app.js")
    assert "AbortController" in js
    assert "TIDSGRENSE_MS" in js


def test_nettfeil_far_norsk_tekst():
    js = _les("app.js")
    assert "Fikk ikke kontakt med kjøkkenet" in js
    assert "brukte for lang tid" in js


def test_feil_kan_proeves_igjen():
    js = _les("app.js")
    assert "Prøv igjen" in js
    assert "lastDagen" in js


def test_svaret_taales_uten_beslutninger():
    js = _les("app.js")
    assert "Array.isArray(data.beslutninger)" in js
