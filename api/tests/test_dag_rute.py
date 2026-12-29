"""Ruten for dagen, og klokka den kan flyttes på.

`?naa=` bak admin-nøkkelen lar en hel kveld kjøres før sesongen: vrien klokka 18:00, tellingen
klokka 18:30 og kvelden etter, uten å vente på klokka. Uten nøkkelen er svaret 401, så ingen
besøkende kan se vrien før den slår inn.
"""

import json

import azure.functions as func
import pytest

import function_app
from spill.lager import MinneLager

NOKKEL = "test-nokkel"


@pytest.fixture()
def lager(monkeypatch):
    felles = MinneLager()
    monkeypatch.setattr(function_app, "lag_lager", lambda konf: felles)
    return felles


@pytest.fixture()
def nokkel(monkeypatch):
    monkeypatch.setenv("SPILL_ADMIN_NOKKEL", NOKKEL)


def _get(parametre, hoder=None):
    return func.HttpRequest(method="GET", url="http://localhost/api/dag", headers=hoder or {},
                            params=parametre, route_params={}, body=b"")


def _kropp(svar):
    return json.loads(svar.get_body().decode("utf-8"))


def test_naa_uten_nokkel_avvises(nokkel, lager, uten_nett):
    svar = function_app.dag(_get({"dato": "2027-03-21", "naa": "2027-03-21T19:00"}))
    assert svar.status_code == 401


def test_naa_med_nokkel_viser_kvelden_paa_den_klokka(nokkel, lager, uten_nett):
    tidlig = _kropp(function_app.dag(_get({"dato": "2027-03-21", "naa": "2027-03-21T17:00"},
                                          {"x-admin-nokkel": NOKKEL})))
    assert tidlig["vri"] is None and tidlig["vri_status"]["status"] == "venter"

    sent = _kropp(function_app.dag(_get({"dato": "2027-03-21", "naa": "2027-03-21T19:00"},
                                        {"x-admin-nokkel": NOKKEL})))
    assert sent["vri"] is not None, "klokka 19:00 har vrien slått inn"
    assert sent["beslutninger"][0]["stemmer"]["status"] == "talt"
    assert sent["neste"]["apen"] is True, "etter tellingen er det neste kveld som kan stemmes"


def test_ugyldig_naa_gir_400(nokkel, lager, uten_nett):
    svar = function_app.dag(_get({"dato": "2027-03-21", "naa": "i går"},
                                 {"x-admin-nokkel": NOKKEL}))
    assert svar.status_code == 400
