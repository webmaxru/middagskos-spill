"""Tilgjengelighet og mobil: trefflister, tastatur og resultatet etter tellingen.

Samme slag som test_nettside.py: kontrakter på markup og CSS, ikke rendering. Det de vokter er ting som
ellers forsvinner stille — en hopplenke, store nok trefflister på mobil, og at resultatet dukker opp uten
at noen laster siden på nytt.
"""

from pathlib import Path

NETT = Path(__file__).resolve().parents[2] / "web"


def _les(navn: str) -> str:
    return (NETT / navn).read_text(encoding="utf-8")


def test_hopp_til_valgene():
    html = _les("index.html")
    assert 'class="hopp"' in html
    assert 'href="#beslutninger"' in html


def test_trefflister_paa_mobil():
    css = _les("stil.css")
    assert "@media (pointer: coarse)" in css
    assert "min-height: 44px" in css


def test_toppteksten_bryter_paa_smal_skjerm():
    assert "flex-wrap: wrap" in _les("stil.css")


def test_provenansen_stables_under_420_piksler():
    css = _les("stil.css")
    assert "@media (max-width: 420px)" in css
    assert "grid-template-columns: 1fr" in css


def test_resultatet_hentes_uten_omlasting():
    js = _les("app.js")
    assert 'API + "/telling"' in js
    assert "TELLING_MAKS" in js, "uten tak kan siden spørre i det uendelige"


def test_neste_kveld_er_skjult_til_det_finnes():
    """Seksjonen for i morgen skal ikke ta plass før API-et har en kveld å vise."""
    html = _les("index.html")
    seksjon = html[html.index('id="neste"'):]
    assert "hidden" in seksjon.split(">")[0]
