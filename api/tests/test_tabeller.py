"""Tabeller: alt koden skriver til skal finnes før det skrives, og malen skal deklarere det.

Feilen som stoppet produksjonen: en påmelding med gyldig adresse og samtykke gikk til lagring, men
tabellen «paameldinger» fantes ikke. epost.py kalte aldri sikre, get_entity svarte «finnes ikke» som
en tom rad, og upsert_entity kastet videre til en 500 med tom kropp. En ugyldig adresse svarte 400,
fordi den returnerer før lagring — derfor så feilen ut som noe annet enn den var.

Testene her kjører lageret mot en falsk tabelltjeneste som, som Azure, nekter å lese og skrive i en
tabell som ikke er opprettet. Da feiler en glemt tabell her, ikke hos en gjest.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path

import azure.functions as func
import pytest
from azure.core.exceptions import ResourceNotFoundError

from spill import bruk, epost as epost_modul, konfig as konfig_modul, kontroll, stemmer, vrier
from spill import lager as lager_modul
from spill.lager import TabellLager

ROT = Path(__file__).resolve().parents[2]
MAL = ROT / "infra" / "main.bicep"

ADRESSE = "gjest@example.no"

# Alle tabellene koden bruker i drift. Legges en ny til i koden, skal den stå her og i infra/main.bicep.
TABELLER = ("stemmer", "idempotens", "dagsstatus", "provenans", "bruk", "vrier", "kontroll",
            "paameldinger")


# ---------------------------------------------------------------- en falsk tabelltjeneste


class FalskTabelltjeneste:
    """Azure Table storage uten Azure: en tabell må opprettes før den kan brukes."""

    def __init__(self) -> None:
        self.tabeller: dict[str, dict[tuple[str, str], dict]] = {}
        self.opprettet: list[str] = []

    def opprett(self, navn: str) -> None:
        if navn not in self.tabeller:
            self.tabeller[navn] = {}
            self.opprettet.append(navn)

    def _tabell(self, navn: str) -> dict[tuple[str, str], dict]:
        if navn not in self.tabeller:
            raise ResourceNotFoundError(f"Tabellen «{navn}» finnes ikke")
        return self.tabeller[navn]

    def hent(self, navn: str, pk: str, rk: str) -> dict | None:
        rad = self._tabell(navn).get((pk, rk))
        return dict(rad) if rad else None

    def sett(self, navn: str, pk: str, rk: str, data: dict) -> None:
        self._tabell(navn)[(pk, rk)] = dict(data)

    def skann(self, navn: str, pk: str) -> list[tuple[str, dict]]:
        return [(rk, dict(rad)) for (p, rk), rad in list(self._tabell(navn).items()) if p == pk]

    def slett(self, navn: str, pk: str, rk: str) -> None:
        self._tabell(navn).pop((pk, rk), None)


class FalskTabellKlient:
    """TableClient slik lageret bruker den, men uten nett, nøkler eller identitet."""

    def __init__(self, tjeneste: FalskTabelltjeneste, navn: str) -> None:
        self._tjeneste = tjeneste
        self._navn = navn

    def create_table_if_not_exists(self) -> bool:
        self._tjeneste.opprett(self._navn)
        return True

    def get_entity(self, partition_key: str, row_key: str) -> dict:
        rad = self._tjeneste.hent(self._navn, partition_key, row_key)
        if rad is None:
            raise ResourceNotFoundError("Raden finnes ikke")
        return {**rad, "PartitionKey": partition_key, "RowKey": row_key}

    def upsert_entity(self, entitet: dict) -> None:
        self._tjeneste.sett(self._navn, entitet["PartitionKey"], entitet["RowKey"], entitet)

    def query_entities(self, spoersmaal: str):
        pk = spoersmaal.split("'")[1]
        return iter([{**rad, "PartitionKey": pk, "RowKey": rk}
                     for rk, rad in self._tjeneste.skann(self._navn, pk)])

    def delete_entity(self, partition_key: str, row_key: str) -> None:
        self._tjeneste.slett(self._navn, partition_key, row_key)


@pytest.fixture()
def falsk(monkeypatch):
    """Et tomt tabellager: ingenting finnes før det er opprettet."""
    import azure.data.tables as tabeller
    import azure.identity as identitet

    tjeneste = FalskTabelltjeneste()

    def lag_klient(*, endpoint, table_name, credential):
        return FalskTabellKlient(tjeneste, table_name)

    monkeypatch.setattr(tabeller, "TableClient", lag_klient)
    monkeypatch.setattr(identitet, "DefaultAzureCredential", lambda *a, **k: object())
    monkeypatch.setattr(lager_modul, "_lager", None)
    return tjeneste


@pytest.fixture()
def oppsett(falsk, monkeypatch):
    """Funksjonsappen mot den tomme tabelltjenesten, med e-postsendingen fanget opp."""
    import function_app

    monkeypatch.setenv("SPILL_EPOST_ENDPOINT", "https://epost.example/")
    monkeypatch.setenv("SPILL_EPOST_AVSENDER", "middager@epost.middagskos.no")
    monkeypatch.setenv("SPILL_EPOST_HEMMELIGHET", "hemmelighet")
    monkeypatch.setenv("SPILL_LAGRING_KONTO", "testkonto")

    lager = TabellLager("testkonto")
    monkeypatch.setattr(function_app, "lag_lager", lambda konf: lager)

    sendt: list[dict] = []

    def falsk_send(lager_, konf, til, emne, tekst, dato=None):
        sendt.append({"til": til, "emne": emne, "tekst": tekst})
        return {"ok": True}

    monkeypatch.setattr(epost_modul, "send", falsk_send)
    return {"lager": lager, "sendt": sendt, "konf": konfig_modul.fra_miljo(),
            "funksjoner": function_app, "falsk": falsk}


def _post(kropp: dict, hoder: dict | None = None) -> func.HttpRequest:
    return func.HttpRequest(method="POST", url="http://localhost/api/paamelding",
                            headers=hoder or {}, params={}, route_params={},
                            body=json.dumps(kropp).encode("utf-8"))


def _get(params: dict) -> func.HttpRequest:
    return func.HttpRequest(method="GET", url="http://localhost/", headers={},
                            params=params, route_params={}, body=b"")


def _noekkel(adresse: str) -> str:
    return hashlib.sha256(epost_modul.normaliser(adresse).encode("utf-8")).hexdigest()


def _tekst(svar: func.HttpResponse) -> str:
    kropp = svar.get_body()
    return kropp.decode("utf-8") if isinstance(kropp, bytes) else str(kropp)


# ---------------------------------------------------------------- lageret selv


def test_en_skriving_oppretter_tabellen_sin(falsk):
    """Hver tabell koden skriver til blir til ved første skriving, uten en mal og uten en kjøring."""
    lager = TabellLager("testkonto")
    for tabell in TABELLER:
        lager.sett(tabell, "pk", "rk", {"verdi": tabell})
        assert lager.hent(tabell, "pk", "rk") == {"verdi": tabell}
        assert lager.skann(tabell, "pk")[0]["verdi"] == tabell
    assert set(falsk.tabeller) == set(TABELLER)


def test_en_tabell_som_ikke_finnes_leses_som_tom(falsk):
    """En lesing svarer tomt i stedet for å kaste, og oppretter ingenting selv."""
    lager = TabellLager("testkonto")
    assert lager.hent("paameldinger", "epost", "nokkel") is None
    assert "paameldinger" not in falsk.tabeller
    assert lager.skann("paameldinger", "epost") == []


def test_en_tabell_som_ikke_kunne_opprettes_proeves_igjen(falsk, monkeypatch):
    """Feilet opprettelsen, skal neste kall prøve på nytt i stedet for å arve feilen."""
    lager = TabellLager("testkonto")
    ekte = falsk.opprett
    kall: list[str] = []

    def feiler_forste_gang(navn: str) -> None:
        kall.append(navn)
        if len(kall) == 1:
            raise PermissionError("nekter")
        ekte(navn)

    monkeypatch.setattr(falsk, "opprett", feiler_forste_gang)
    with pytest.raises(PermissionError):
        lager.sett("bruk", "pk", "rk", {"verdi": 1})
    lager.sett("bruk", "pk", "rk", {"verdi": 1})
    assert lager.hent("bruk", "pk", "rk") == {"verdi": 1}
    assert len(kall) == 2


# ---------------------------------------------------------------- påmeldingen, ende til ende


def test_paamelding_med_gyldig_adresse_og_samtykke(oppsett):
    """Veien som svarte 500: gyldig adresse og samtykke helt fram til bekreftelsen."""
    svar = oppsett["funksjoner"].paamelding(_post({"epost": ADRESSE, "samtykke": True}))

    assert svar.status_code == 200
    assert json.loads(_tekst(svar)) == {"ok": True}
    rader = oppsett["falsk"].tabeller["paameldinger"]
    lagret = [rad for (pk, _rk), rad in rader.items() if pk == "epost"]
    assert lagret and lagret[0]["adresse"] == ADRESSE
    assert lagret[0]["status"] == epost_modul.STATUS_VENTER
    assert len(oppsett["sendt"]) == 1
    assert epost_modul.lenke(oppsett["konf"], "bekreft", ADRESSE) in oppsett["sendt"][0]["tekst"]


def test_ugyldig_adresse_svarer_400_uten_aa_roere_lagringen(oppsett):
    """Adressen avvises før lagring. Det er derfor en ugyldig adresse aldri viste tabellfeilen."""
    svar = oppsett["funksjoner"].paamelding(_post({"epost": "ikke-en-adresse", "samtykke": True}))

    assert svar.status_code == 400
    assert "paameldinger" not in oppsett["falsk"].tabeller
    assert oppsett["sendt"] == []


def test_bekreft_og_avmeld_fra_lenkene(oppsett):
    """Bekreftelseslenken og avmeldingslenken virker på et lager der tabellen nettopp ble til."""
    funksjoner, konf = oppsett["funksjoner"], oppsett["konf"]
    funksjoner.paamelding(_post({"epost": ADRESSE, "samtykke": True}))
    token = epost_modul.token(konf, ADRESSE)

    bekreftet = funksjoner.bekreft(_get({"t": token}))
    assert bekreftet.status_code == 200
    assert "bekreftet" in _tekst(bekreftet).lower()
    assert oppsett["lager"].hent("paameldinger", "epost", _noekkel(ADRESSE))["status"] == \
        epost_modul.STATUS_BEKREFTET

    avmeldt = funksjoner.avmeld(_get({"t": token}))
    assert avmeldt.status_code == 200
    assert oppsett["lager"].hent("paameldinger", "epost", _noekkel(ADRESSE))["status"] == \
        epost_modul.STATUS_AVMELDT


def test_paminnelsen_gaar_bare_til_bekreftede(oppsett):
    """Kveldens påminnelse leser tabellen på nytt: bare bekreftede adresser får noe."""
    funksjoner, konf, lager = oppsett["funksjoner"], oppsett["konf"], oppsett["lager"]
    funksjoner.paamelding(_post({"epost": ADRESSE, "samtykke": True}))
    funksjoner.bekreft(_get({"t": epost_modul.token(konf, ADRESSE)}))
    oppsett["sendt"].clear()

    svar = epost_modul.paminnelse(lager, konf, date(2027, 3, 21),
                                  datetime(2027, 3, 21, 17, 0, tzinfo=konfig_modul.TIDSSONE))

    assert svar == {"ok": True, "sendt": 1}
    assert [mottaker["til"] for mottaker in oppsett["sendt"]] == [ADRESSE]
    assert lager.hent("paameldinger", "utsendt:2027-03-21", "dag")["antall"] == 1


# ---------------------------------------------------------------- malen


def _tabeller_i_malen() -> set[str]:
    tekst = MAL.read_text(encoding="utf-8")
    return set(re.findall(
        r"Microsoft\.Storage/storageAccounts/tableServices/tables@[\d-]+'\s*=\s*\{[^}]*?name:\s*'([^']+)'",
        tekst, re.S))


def _tabeller_i_koden() -> set[str]:
    navn = {bruk.TABELL, vrier.TABELL, kontroll.KONTROLL, epost_modul.TABELL,
            stemmer.STEMMER, stemmer.IDEMPOTENS, stemmer.DAGSSTATUS}
    for fil in (ROT / "api" / "spill").glob("*.py"):
        navn.update(re.findall(r'lager\.(?:sett|skann|hent|slett)\(\s*"([^"]+)"',
                               fil.read_text(encoding="utf-8")))
    return navn


def test_malen_deklarerer_hver_tabell_koden_bruker():
    """Et tomt miljø skal ikke være avhengig av at den første forespørselen lager tabellen."""
    i_koden = _tabeller_i_koden()
    mangler = sorted(i_koden - _tabeller_i_malen())
    assert not mangler, (
        "infra/main.bicep deklarerer ikke " + ", ".join(mangler) + ". Legg dem til som "
        "Microsoft.Storage/storageAccounts/tableServices/tables, så et nytt miljø er ferdig fra start.")


def test_tabellisten_i_denne_testen_er_oppdatert():
    """Listen over tabeller skal følge koden, ellers mister testen over noe av synet."""
    assert _tabeller_i_koden() == set(TABELLER), (
        "En tabell er lagt til eller fjernet i koden: oppdater TABELLER her og infra/main.bicep.")
