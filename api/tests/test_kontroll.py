"""Kontrollene i bakrommet: nøkkelen, sikringene, og at en bot aldri blir en ekte stemme."""

import dataclasses
from datetime import date, datetime

import pytest

from spill import konfig as konfig_modul, kontroll, stemmer
from spill.lager import MinneLager

DATO = date(2027, 3, 26)
NOKKEL = "riktig-nokkel"


def _konf(konf):
    return dataclasses.replace(konf, admin_nokkel=NOKKEL)


def _naa(time: int, minutt: int = 0):
    return datetime(2027, 3, 26, time, minutt, tzinfo=konfig_modul.TIDSSONE)


def _stem(lager, konf, naa=None):
    return stemmer.stem(lager, konf, DATO, "middag", "graut", "klient-1234", "nonce-1234",
                        ["graut", "sei"], naa=naa or _naa(17))


def test_uten_nokkel_skjer_ingenting(konf):
    lager = MinneLager()
    kode, svar = kontroll.utfor(lager, _konf(konf), DATO, None, {"handling": "nullstill"})
    assert kode == 401
    assert set(svar) == {"feil"}


def test_feil_nokkel_avvises(konf):
    kode, _ = kontroll.utfor(MinneLager(), _konf(konf), DATO, "feil", {"handling": "steng"})
    assert kode == 401


def test_ukjent_handling_gir_400(konf):
    kode, svar = kontroll.utfor(MinneLager(), _konf(konf), DATO, NOKKEL, {"handling": "slett-alt"})
    assert kode == 400


def test_nullstilling_nekter_mens_vinduet_er_aapent(konf):
    med = _konf(konf)
    lager = MinneLager()
    _stem(lager, med)
    svar = kontroll.nullstill(lager, med, DATO, naa=_naa(17))
    assert svar["ok"] is False
    assert "åpent" in svar["grunn"]
    assert lager.skann(stemmer.STEMMER, DATO.isoformat()), "stemmen skal staa"


def test_nullstilling_sletter_og_taaler_aa_kjores_to_ganger(konf):
    med = _konf(konf)
    lager = MinneLager()
    _stem(lager, med)
    foerste = kontroll.nullstill(lager, med, DATO, naa=_naa(19), tving=True)
    assert foerste["ok"] is True
    assert foerste["slettet"]["stemmer"] == 1
    assert lager.skann(stemmer.STEMMER, DATO.isoformat()) == []
    andre = kontroll.nullstill(lager, med, DATO, naa=_naa(19), tving=True)
    assert andre["ok"] is True
    assert andre["slettet"]["stemmer"] == 0, "andre kjoering skal ikke finne noe aa slette"


def test_nullstilling_av_talt_dag_krever_tving(konf):
    med = _konf(konf)
    lager = MinneLager()
    _stem(lager, med)
    nektet = kontroll.nullstill(lager, med, DATO, naa=_naa(19))
    assert nektet["ok"] is False and "talt" in nektet["grunn"]
    tvunget = kontroll.nullstill(lager, med, DATO, naa=_naa(19), tving=True)
    assert tvunget["ok"] is True


def test_botter_skriver_bare_simulerte_stemmer(konf):
    med = _konf(konf)
    lager = MinneLager()
    svar = kontroll.start_botter(lager, med, DATO, 3, klokke="17:00")
    assert svar["ok"] is True and svar["stemmer"] == 9
    rader = lager.skann(stemmer.STEMMER, DATO.isoformat())
    assert rader and all(rad.get("simulert") is True for rad in rader)
    telling = stemmer.telling(lager, DATO, "middag", [{"id": "graut", "retning": "husets"}], med)
    assert telling["antall"] == 0, "simulerte stemmer skal ikke telle for besoekende"


def test_stopp_midt_i_en_runde_stopper_runden(konf):
    from spill import botter

    med = _konf(konf)
    lager = MinneLager()
    kontroll.stopp_botter(lager)
    svar = botter.driv(lager, med, DATO, 5, naa=_naa(17))
    assert svar["stemmer"] == 0
    assert svar["stoppet"] is True


def test_start_etter_stopp_kjoerer_igjen(konf):
    med = _konf(konf)
    lager = MinneLager()
    kontroll.stopp_botter(lager)
    svar = kontroll.start_botter(lager, med, DATO, 2, klokke="17:00")
    assert svar["stemmer"] == 6, "en ny start er et bevisst valg og nullstiller stoppflagget"


def test_stengt_vindu_stopper_stemmen_og_opne_virker_etter_aapningstid(konf):
    med = _konf(konf)
    lager = MinneLager()
    kontroll.steng(lager, DATO, _naa(17))
    with pytest.raises(stemmer.StemmeFeil):
        _stem(lager, med)
    assert kontroll.stengt(lager, DATO) is True

    # Vinduet for 21. mars aapnet 20. mars klokka 18:30. Foer det finnes det ikke noe aa aapne.
    tidlig = kontroll.opne(lager, med, DATO, datetime(2027, 3, 20, 12, 0, tzinfo=konfig_modul.TIDSSONE))
    assert tidlig["ok"] is False
    assert kontroll.stengt(lager, DATO) is True, "kan ikke aapne et vindu som ikke er aapent"

    kontroll.opne(lager, med, DATO, _naa(17))
    assert kontroll.stengt(lager, DATO) is False
    assert _stem(lager, med)


def test_bakrommet_svarer_401_uten_nokkel_og_200_med(konf):
    med = _konf(konf)
    kode, svar = kontroll.utfor(MinneLager(), med, DATO, "feil", {"handling": "steng"})
    assert kode == 401 and set(svar) == {"feil"}
    kode, svar = kontroll.utfor(MinneLager(), med, DATO, NOKKEL, {"handling": "steng"})
    assert kode == 200 and svar["handling"] == "steng"
