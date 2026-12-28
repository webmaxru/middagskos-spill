"""Admin-panelet: nøkkelen, tallene, og at ingenting lekker uten nøkkel."""

import dataclasses
from datetime import date
from pathlib import Path

from spill import admin, bruk
from spill.lager import MinneLager

DATO = date(2027, 3, 26)
NETT = Path(__file__).resolve().parents[2] / "web"


def _konf(konf, nokkel="riktig-nokkel"):
    return dataclasses.replace(konf, admin_nokkel=nokkel)


def test_uten_nokkel_i_konfig_er_panelet_av(konf):
    uten = dataclasses.replace(konf, admin_nokkel="")
    assert admin.autorisert(uten, "hva-som-helst") is False
    assert admin.autorisert(uten, None) is False


def test_feil_nokkel_avvises(konf):
    med = _konf(konf)
    assert admin.autorisert(med, "feil") is False
    assert admin.autorisert(med, "") is False
    assert admin.autorisert(med, None) is False


def test_riktig_nokkel_slipper_inn(konf):
    med = _konf(konf)
    assert admin.autorisert(med, "riktig-nokkel") is True
    assert admin.autorisert(med, "  riktig-nokkel  ") is True, "mellomrom skal ikke avgjøre"


def test_svar_uten_nokkel_er_401_og_har_ingen_tall(konf):
    kode, kropp = admin.svar(MinneLager(), _konf(konf), DATO, "feil")
    assert kode == 401
    assert set(kropp) == {"feil"}, "ingenting om dagen skal lekke uten nøkkel"


def test_svar_med_nokkel_har_det_panelet_trenger(konf):
    lager = MinneLager()
    bruk.registrer(lager, DATO, "modell", inn_tokens=1200, ut_tokens=300, varighet_ms=900)
    bruk.registrer(lager, DATO, "vaer", varighet_ms=140)
    kode, kropp = admin.svar(lager, _konf(konf), DATO, "riktig-nokkel")

    assert kode == 200
    assert kropp["dato"] == DATO.isoformat()
    assert kropp["bruk"]["per_type"]["modell"]["kall"] == 1
    assert kropp["bruk"]["inn_tokens"] == 1200
    assert kropp["bruk"]["kostnad"]["satt"] is False
    assert "stemmer" in kropp and "middag" in kropp["stemmer"]
    assert "vrier" in kropp


def test_simulerte_stemmer_er_synlige_for_admin(konf):
    med = dataclasses.replace(_konf(konf), simulerte_stemmer="skjul")
    kode, kropp = admin.svar(MinneLager(), med, DATO, "riktig-nokkel")
    assert kode == 200
    for tall in kropp["stemmer"].values():
        assert "simulerte_skjult" in tall, "admin skal se at noe er holdt utenfor"


def test_kostnaden_kommer_med_nar_prisen_er_satt(konf):
    med = dataclasses.replace(_konf(konf), pris_inn_per_1000=0.5, pris_ut_per_1000=1.0)
    lager = MinneLager()
    bruk.registrer(lager, DATO, "modell", inn_tokens=1000, ut_tokens=1000)
    kode, kropp = admin.svar(lager, med, DATO, "riktig-nokkel")
    assert kode == 200
    assert kropp["bruk"]["kostnad"]["satt"] is True
    assert kropp["bruk"]["kostnad"]["belop"] == 1.5


def test_siden_er_lukket_for_soekemotorer_og_spoer_om_noekkel():
    html = (NETT / "admin.html").read_text(encoding="utf-8")
    assert 'name="robots" content="noindex, nofollow"' in html
    assert 'type="password"' in html
    assert "x-admin-nokkel" in html
    assert 'lang="nb"' in html
    assert 'role="status"' in html and 'aria-live="polite"' in html


def test_siden_har_ikke_noekkelen_i_seg():
    html = (NETT / "admin.html").read_text(encoding="utf-8")
    assert "SPILL_ADMIN_NOKKEL" not in html, "nøkkelen skal ligge i Azure, ikke i repoet"
