from datetime import date, datetime

import pytest

from spill import konfig as konfig_modul, stemmer
from spill.lager import MinneLager

DATO = date(2027, 3, 21)
KONF = konfig_modul.Konfig(ki_leverandor="mock", lagringskonto="")
ALTERNATIVER = [{"id": "a", "retning": "husets"}, {"id": "b", "retning": "husets"},
                {"id": "c", "retning": "annet"}]


def _naa(time: int, minutt: int = 0):
    return datetime(2027, 3, 21, time, minutt, tzinfo=konfig_modul.TIDSSONE)


def test_kommitment_er_deterministisk():
    en = stemmer.kommitment("nonce-1234", "middag", "a", "klient-1234")
    to = stemmer.kommitment("nonce-1234", "middag", "a", "klient-1234")
    annen = stemmer.kommitment("nonce-1234", "middag", "b", "klient-1234")
    assert en == to
    assert en != annen


def test_vinduet_aapner_naar_kvelden_foer_er_talt():
    """Klokka 16:00 er borte. Kvelden kan stemmes fra kvelden før ble talt, til den selv telles."""
    assert stemmer.er_aapen(KONF, DATO, _naa(0, 5))
    assert stemmer.er_aapen(KONF, DATO, _naa(10))
    assert stemmer.er_aapen(KONF, DATO, _naa(15, 59))
    assert stemmer.er_aapen(KONF, DATO, _naa(18, 29))
    assert not stemmer.er_aapen(KONF, DATO, _naa(18, 30))
    assert not stemmer.er_aapen(KONF, DATO, _naa(23, 59))


def test_neste_kveld_kan_stemmes_mens_kvelden_er_talt():
    i_morgen = date(2027, 3, 22)
    assert not stemmer.er_aapen(KONF, i_morgen, _naa(17))
    assert stemmer.er_aapen(KONF, i_morgen, _naa(19))


def test_stemme_for_vinduet_har_aapnet_avvises():
    with pytest.raises(stemmer.StemmeFeil) as feil:
        stemmer.stem(MinneLager(), KONF, date(2027, 3, 23), "middag", "a", "klient-1234",
                     "nonce-1234", ["a", "b"], naa=_naa(10))
    assert feil.value.status == 409


def test_stemme_etter_tellingen_avvises():
    with pytest.raises(stemmer.StemmeFeil) as feil:
        stemmer.stem(MinneLager(), KONF, DATO, "middag", "a", "klient-1234", "nonce-1234",
                     ["a", "b"], naa=_naa(19))
    assert feil.value.status == 409
    assert "talt" in str(feil.value)


def test_en_stemme_per_klient():
    lager = MinneLager()
    foerste = stemmer.stem(lager, KONF, DATO, "middag", "a", "klient-1234", "nonce-1234",
                           ["a", "b"], naa=_naa(17))
    assert foerste["ok"] and not foerste["gjentatt"]
    samme = stemmer.stem(lager, KONF, DATO, "middag", "a", "klient-1234", "nonce-9999",
                         ["a", "b"], naa=_naa(17))
    assert samme["gjentatt"]
    with pytest.raises(stemmer.StemmeFeil):
        stemmer.stem(lager, KONF, DATO, "middag", "b", "klient-1234", "nonce-1234",
                     ["a", "b"], naa=_naa(17))


def test_ukjent_alternativ_avvises():
    with pytest.raises(stemmer.StemmeFeil):
        stemmer.stem(MinneLager(), KONF, DATO, "middag", "finnes-ikke", "klient-1234",
                     "nonce-1234", ["a", "b"], naa=_naa(17))


def test_telling_og_retning():
    lager = MinneLager()
    stemmer.stem(lager, KONF, DATO, "middag", "a", "klient-1111", "nonce-1111", ["a", "b", "c"], naa=_naa(17))
    stemmer.stem(lager, KONF, DATO, "middag", "b", "klient-2222", "nonce-2222", ["a", "b", "c"], naa=_naa(17))
    stemmer.stem(lager, KONF, DATO, "middag", "c", "klient-3333", "nonce-3333", ["a", "b", "c"], naa=_naa(17))
    resultat = stemmer.telling(lager, DATO, "middag", ALTERNATIVER)
    assert resultat["antall"] == 3
    assert resultat["retninger"]["husets"] == pytest.approx(2 / 3, abs=1e-6)
    assert resultat["vinner_retning"] == "husets"


def test_skjult_til_halv_sju():
    assert not stemmer.er_talt(KONF, DATO, _naa(18, 29))
    assert stemmer.er_talt(KONF, DATO, _naa(18, 30))
