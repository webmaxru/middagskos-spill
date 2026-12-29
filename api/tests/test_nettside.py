"""Nettsiden: det som må stemme for at feil, status og tastatur skal virke.

Testene ser på markupen og på app.js som tekst. De er kontrakter, ikke renderingstester: de fanger at
noen fjerner tidsgrensen, den norske feilmeldingen eller «Prøv igjen», som er nettopp det som gjorde at
en død API-sti ble stående som en tom side.
"""

from pathlib import Path

import pytest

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


def test_ingen_leverandornavn_for_besokende():
    """Besøkende skal se hva som ble vurdert, ikke hvem som vurderte det."""
    for navn in ("index.html", "app.js"):
        tekst = _les(navn)
        for ord_ in ("Foundry", "Microsoft-Decision", "deployment", "mock-1"):
            assert ord_ not in tekst, f"{navn} nevner «{ord_}»"


def test_sporsmalet_og_sannsynligheten_blir_staaende():
    js = _les("app.js")
    assert "aarsak.question" in js
    assert "aarsak.probability" in js
    assert "aarsak.band" in js


def test_forklaringen_finnes():
    html = _les("index.html")
    assert 'class="forklaring"' in html
    assert "Ni kvelder, tre valg hver kveld" in html
    assert "telles klokka 18:30" in html


def test_bildet_og_prompten_er_med():
    bilde = NETT / "bilder" / "hero.webp"
    if not bilde.is_file():
        pytest.skip("hero.webp legges inn manuelt, se web/bilder/PROMPT.md")
    assert bilde.stat().st_size < 400_000, "bildet skal ikke være tyngre enn at siden laster raskt"
    prompt = (NETT / "bilder" / "PROMPT.md").read_text(encoding="utf-8")
    assert "Five plain white plates" in prompt, "prompten skal stå ordrett, ikke som en beskrivelse"
    assert "3:2" in prompt


def test_bildet_har_alt_tekst():
    html = _les("index.html")
    assert 'alt="Et dekket spisebord' in html
    assert 'width="900"' in html and 'height="600"' in html


def test_vrien_vises_naar_den_finnes():
    html = _les("index.html")
    assert 'id="vri"' in html and 'hidden' in html, "seksjonen skal vaere skjult til den har innhold"
    js = _les("app.js")
    assert "data.vri" in js
    assert "vri.bevis" in js, "verdien som utloeste vrien skal vises"
    assert 'seksjon.hidden = true' in js, "dager uten vri skal se ut som foer"


def test_pameldingen_spoer_om_samtykke():
    """Samtykket skal krysses av, ikke antas, og skjemaet skal sende det med."""
    html = _les("index.html")
    assert 'id="pamelding-skjema"' in html
    assert 'type="checkbox"' in html
    assert 'type="email"' in html
    js = _les("app.js")
    assert "/paamelding" in js
    assert "samtykke: true" in js
    assert 'id="pamelding-tid"' in html


def test_skjemaet_er_skjult_til_pameldingen_er_aapen():
    """Står påmeldingen stengt, skal ingen se et skjema som ikke virker."""
    html = _les("index.html")
    skjema = html[html.index('id="pamelding-skjema"'):]
    assert "hidden" in skjema.split(">")[0]
    assert 'id="pamelding-stengt"' in html
    js = _les("app.js")
    assert "apen.aapen" in js
    assert "pameldingSkjema.hidden = false" in js


def test_helseteksten_staar_oeverst_og_sier_hva_dette_er():
    """Første skjermbilde skal svare på hva dette er, i én åndedrett."""
    html = _les("index.html")
    assert 'class="helt"' in html
    start = html.index("<h1")
    assert start < html.index('class="forklaring"'), "helseteksten skal stå over forklaringen"
    helt = html[start:html.index('class="forklaring"')]
    assert 'id="helt-tittel"' in helt, "det er helseteksten som er sidens h1"
    for ord_ in ("gåte", "bygge", "løse", "18:00", "18:30"):
        assert ord_ in helt, f"helseteksten skal nevne «{ord_}»"


def test_knappen_sier_hvorfor_den_ikke_virker():
    js = _les("app.js")
    for tekst in ("Stemmene er talt klokka", "Stemmingen er stengt for denne kvelden",
                  "Stemmevinduet åpner når kvelden før er talt",
                  "Stemmevinduet står åpent til da"):
        assert tekst in js, f"en lukket stemmeknapp mangler «{tekst}»"


def test_vrien_sier_naar_den_slaar_inn():
    js = _les("app.js")
    assert "vri_status" in js
    assert "Vrien slår inn klokka" in js
    assert "Slo inn klokka" in js


def test_pameldingen_lover_brevet_om_resultatet():
    html = _les("index.html")
    tekst = html[html.index('id="pamelding"'):html.index("</main>")]
    for ord_ in ("vri", "lenke", "neste kveld", "18:45"):
        assert ord_ in tekst, f"påmeldingen skal nevne «{ord_}»"
