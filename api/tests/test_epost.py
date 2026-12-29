"""E-post: samtykke, dobbel bekreftelse, avmelding, tak, og påminnelse bare i sesongen."""

import base64
import dataclasses
import re
from datetime import date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from spill import bruk, dager as dager_modul, epost, konfig as konfig_modul, stemmer, vrier
from spill.lager import MinneLager

DATO = date(2027, 3, 26)
ADRESSE = "test@example.no"
API_ROT = "https://api.example/api"


def _konf(konf, **endringer):
    basis = dict(epost_endepunkt="https://epost.example",
                 epost_avsender="middager@epost.middagskos.no",
                 epost_hemmelighet="hemmelig-verdi", epost_paminnelse="18:45",
                 api_rot=API_ROT)
    basis.update(endringer)
    return dataclasses.replace(konf, **basis)


def _lenker(tekst: str) -> list[str]:
    """Alle lenker i en e-posttekst, slik en leser ville trykket på dem."""
    return re.findall(r"https?://\S+", tekst)


def _token_fra(tekst: str, sti: str) -> str:
    for lenke in _lenker(tekst):
        delt = urlsplit(lenke)
        if delt.path.endswith("/" + sti):
            return (parse_qs(delt.query).get("t") or [""])[0]
    raise AssertionError(f"fant ingen lenke til {sti} i teksten")


def _naa(time: int = 12, minutt: int = 0):
    return datetime(2027, 3, 26, time, minutt, tzinfo=konfig_modul.TIDSSONE)


@pytest.fixture()
def sendt(monkeypatch):
    """Fanger sendingene i stedet for å gå på nettet, og teller dem i bruk-tabellen."""
    logg = []

    def falsk_send(lager, konf, til, emne, tekst, dato=None):
        logg.append({"til": til, "emne": emne, "tekst": tekst})
        bruk.registrer(lager, dato or DATO, "epost", ok=True, varighet_ms=5)
        return {"ok": True}

    monkeypatch.setattr(epost, "send", falsk_send)
    return logg


def test_uten_samtykke_sendes_ingenting(konf, sendt):
    svar = epost.meld_pa(MinneLager(), _konf(konf), ADRESSE, samtykke=False)
    assert svar["ok"] is False
    assert sendt == []


def test_samtykke_gir_en_bekreftelse_og_en_rad(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    svar = epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    assert svar["ok"] is True
    assert len(sendt) == 1
    assert "bekreft" in sendt[0]["tekst"]
    rad = lager.hent(epost.TABELL, "epost", epost._nokkel(ADRESSE))
    assert rad["status"] == epost.STATUS_VENTER
    assert rad["samtykke_versjon"] == epost.SAMTYKKE_VERSJON


def test_bekreft_med_lenken_setter_status(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    assert epost.bekreft(lager, med, epost.token(med, ADRESSE))["ok"] is True
    assert lager.hent(epost.TABELL, "epost", epost._nokkel(ADRESSE))["status"] == epost.STATUS_BEKREFTET


def test_avmelding_virker_uten_utlop(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, ADRESSE))
    assert epost.avmeld(lager, med, epost.token(med, ADRESSE))["ok"] is True
    assert lager.hent(epost.TABELL, "epost", epost._nokkel(ADRESSE))["status"] == epost.STATUS_AVMELDT


def test_ny_pamelding_innen_ti_minutter_sender_ikke_igjen(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    andre = epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa(12, 5))
    assert andre["ok"] is True and andre.get("allerede") is True
    assert len(sendt) == 1


def test_for_mange_fra_samme_sted_stoppes(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    for nummer in range(epost.PER_IP_PER_TIME):
        epost.meld_pa(lager, med, f"test{nummer}@example.no", samtykke=True, ip="1.2.3.4", naa=_naa())
    svar = epost.meld_pa(lager, med, "siste@example.no", samtykke=True, ip="1.2.3.4", naa=_naa())
    assert svar["ok"] is False
    assert "samme sted" in svar["grunn"]


def test_paminnelsen_gaar_bare_til_bekreftede_og_bare_en_gang(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, "en@example.no", samtykke=True, naa=_naa())
    epost.meld_pa(lager, med, "to@example.no", samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, "en@example.no"))
    sendt.clear()

    forste = epost.paminnelse(lager, med, DATO, _naa(18, 45))
    assert forste["sendt"] == 1, "bare den bekreftede"
    andre = epost.paminnelse(lager, med, DATO, _naa(19, 15))
    assert andre["sendt"] == 0 and andre.get("allerede") is True


def test_utenfor_sesongen_sendes_ingenting(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, ADRESSE))
    sendt.clear()
    svar = epost.paminnelse(lager, med, date(2027, 4, 5), _naa(18, 45))
    assert svar["sendt"] == 0 and "sesong" in svar["grunn"]


def test_dagstaket_stopper_sending(konf):
    med = _konf(konf, epost_maks_dag=1, epost_maks_time=100)
    lager = MinneLager()
    bruk.registrer(lager, DATO, "epost", ok=True)
    svar = epost.send(lager, med, ADRESSE, "Test", "Tekst", DATO)
    assert svar["ok"] is False and "tak" in svar["grunn"]


def test_lenkene_utledes_av_adressen(konf):
    med = _konf(konf)
    assert epost.token(med, "A@Example.no") == epost.token(med, "a@example.no")
    assert epost.token(med, "a@example.no") != epost.token(med, "b@example.no")
    assert "bekreft?t=" in epost.lenke(med, "bekreft", ADRESSE)


def test_lenken_gar_til_api_ikke_til_nettsiden(konf, sendt):
    """Lenken i en ekte bekreftelse peker på API-ets ruter, ikke på nettsiden.

    29. desember gikk lenken til https://middagskos.no/bekreft, som er Static Web Appens 404-side:
    nettsiden har bare filene sine, og rutene ligger i funksjonsappen under /api.
    """
    med = _konf(konf)
    epost.meld_pa(MinneLager(), med, ADRESSE, samtykke=True, naa=_naa())
    lenker = _lenker(sendt[0]["tekst"])
    assert len(lenker) == 2, "én bekreftelse og én avmelding"
    for lenke in lenker:
        delt = urlsplit(lenke)
        assert delt.netloc == "api.example", lenke
        assert delt.path in ("/api/bekreft", "/api/avmeld"), lenke
        assert delt.query.startswith("t="), lenke
        assert delt.netloc != urlsplit(med.nettsted).netloc, "lenken skal ikke gå til nettsiden"


def test_lenken_peker_aldri_pa_en_sti_nettsiden_ikke_har(konf, sendt):
    """Nettsiden svarer bare på filene sine. En lenke til noe annet der er en 404."""
    med = _konf(konf)
    epost.meld_pa(MinneLager(), med, ADRESSE, samtykke=True, naa=_naa())
    for lenke in _lenker(sendt[0]["tekst"]):
        assert urlsplit(lenke).path.startswith("/api/"), lenke


def test_lenken_fra_paminielsen_gar_ogsa_til_api(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, ADRESSE))
    sendt.clear()
    # Brevet går ut etter tellingen klokka 18:30, så det sier hva som skjedde.
    epost.paminnelse(lager, med, DATO, _naa(18, 45))
    avmeldinger = [lenke for lenke in _lenker(sendt[0]["tekst"])
                   if urlsplit(lenke).path.endswith("/avmeld")]
    assert len(avmeldinger) == 1
    assert urlsplit(avmeldinger[0]).path == "/api/avmeld"


def test_tokenet_har_alltid_43_tegn(konf):
    """Formatet er en del av avtalen med lenker som alt er sendt: 32 byte, 43 tegn, uten «=».

    Et token med en annen lengde kan ikke komme herfra, og da hjelper ingen oppslag.
    """
    verdi = epost.token(_konf(konf), ADRESSE)
    assert len(verdi) == 43
    assert "=" not in verdi
    assert len(base64.urlsafe_b64decode(verdi + "=")) == 32


def test_lenker_som_alt_er_sendt_virker_etter_at_hemmeligheten_byttes(konf, sendt):
    """Oppslaget er en hash av tokenet i lenken, ikke av dagens hemmelighet."""
    forst = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, forst, ADRESSE, samtykke=True, naa=_naa())
    gammel = epost.token(forst, ADRESSE)

    ny = _konf(konf, epost_hemmelighet="ny-hemmelighet")
    assert epost.token(ny, ADRESSE) != gammel, "et nytt token for nye lenker"
    assert epost.bekreft(lager, ny, gammel)["ok"] is True
    assert epost.avmeld(lager, ny, gammel)["ok"] is True


def test_mellomrom_rundt_tokenet_i_lenken_tales(konf, sendt):
    """En lenke som er kopiert eller brutt av et e-postprogram kan ha mellomrom med seg."""
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    token_verdi = epost.token(med, ADRESSE)
    assert epost.bekreft(lager, med, " " + token_verdi + "\n")["ok"] is True


def test_uten_api_adresse_sendes_ingen_lenke(konf, sendt):
    """En bekreftelse med en lenke ingen får brukt er verre enn ingen bekreftelse."""
    med = _konf(konf, api_rot="")
    svar = epost.meld_pa(MinneLager(), med, ADRESSE, samtykke=True, naa=_naa())
    assert svar["ok"] is False and "ikke åpen" in svar["grunn"]
    assert sendt == []


def test_api_adressen_utledes_fra_funksjonsappens_vert(monkeypatch):
    """Uten innstilling er adressen funksjonsappens egen vert, slik Azure oppgir den."""
    monkeypatch.delenv("SPILL_API_BASE", raising=False)
    monkeypatch.setenv("WEBSITE_HOSTNAME", "spill-prod-api-zauwn7.azurewebsites.net")
    assert konfig_modul.fra_miljo().api_rot == \
        "https://spill-prod-api-zauwn7.azurewebsites.net/api"


def test_api_adressen_kan_overstyres_uten_utrulling(monkeypatch):
    monkeypatch.setenv("SPILL_API_BASE", "https://api.middagskos.no/api/")
    assert konfig_modul.fra_miljo().api_rot == "https://api.middagskos.no/api"


def test_uten_api_adresse_er_pameldingen_stengt(monkeypatch):
    monkeypatch.delenv("SPILL_API_BASE", raising=False)
    monkeypatch.delenv("WEBSITE_HOSTNAME", raising=False)
    assert konfig_modul.fra_miljo().api_rot == ""
    assert konfig_modul.fra_miljo().kan_sende_epost is False


def test_ingen_leverandoernavn_i_det_abonnenten_faar(konf):
    med = _konf(konf)
    tekst = epost.kveldens_tekst(med, DATO, MinneLager()) + epost._bekreftelsestekst(med, ADRESSE)
    for ord_ in ("Microsoft-Decision", "dep-decision", "Foundry", "deployment", "leverandor"):
        assert ord_ not in tekst


def test_uten_oppsett_er_pameldingen_stengt(konf, sendt):
    svar = epost.meld_pa(MinneLager(), konf, ADRESSE, samtykke=True)
    assert svar["ok"] is False and "ikke åpen" in svar["grunn"]


def test_brevet_sier_vri_resultat_lenke_og_neste_vindu(konf):
    """Brevet skal svare på det påmeldingen lover: hva vrien ble, hvordan det gikk, og neste vindu."""
    med = _konf(konf)
    lager = MinneLager()
    dag = dager_modul.dagens(DATO)
    middag = next(b for b in dag.innhold["beslutninger"] if b["id"] == "middag")
    gyldige = [a["id"] for a in middag["alternativer"]]
    for nummer in range(3):   # tre stemmer på den første, én på den andre: et flertall, ikke en uavgjort
        stemmer.stem(lager, med, DATO, "middag", gyldige[0], f"klient-{nummer}0000",
                     f"nonce-{nummer}0000", gyldige, naa=_naa(17))
    stemmer.stem(lager, med, DATO, "middag", gyldige[1], "klient-9000000", "nonce-9000000",
                 gyldige, naa=_naa(17))
    vri = next(v for v in vrier.alle() if 6 in (v.get("dager") or []))
    lager.sett(vrier.TABELL, DATO.isoformat(), vrier.VALGT, {"id": vri["id"]})

    brev = epost.kveldens_tekst(med, DATO, lager)
    assert vri["tittel"] in brev, "brevet skal si hvilken vri som slo inn"
    assert "Resultatet, talt klokka 18:30" in brev
    assert "fikk flest stemmer" in brev, "resultatet skal være talt opp, ikke gjettet"
    assert f"{med.nettsted}/?dato={DATO.isoformat()}" in brev, "lenken skal lede til kvelden"
    assert "Stemmevinduet for" in brev and "er åpent nå" in brev


def test_brevet_uten_stemmer_dikter_ikke_opp_et_resultat(konf):
    med = _konf(konf)
    brev = epost.kveldens_tekst(med, DATO, MinneLager())
    assert "ingen stemmer kom inn" in brev
    assert "fikk flest stemmer" not in brev


def test_siste_brev_sier_at_serien_er_slutt(konf):
    med = _konf(konf)
    brev = epost.kveldens_tekst(med, date(2027, 3, 29), MinneLager())
    assert "siste kvelden" in brev
    assert "Stemmevinduet for" not in brev


def test_brevet_gaar_ikke_ut_foer_tellingen(konf, sendt):
    """Brevet sier hva som skjedde, så det kan ikke gå ut før stemmene er talt."""
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, ADRESSE))
    sendt.clear()

    svar = epost.paminnelse(lager, med, DATO, _naa(18, 0))
    assert svar["ok"] is False and "talt" in svar["grunn"]
    assert sendt == []
    assert lager.hent(epost.TABELL, f"utsendt:{DATO.isoformat()}", "dag") is None


def test_samtykket_lover_det_brevet_faktisk_gjor():
    for ord_ in ("vri", "resultat", "lenke", "neste kveld"):
        assert ord_ in epost.SAMTYKKE_TEKST, f"samtykket skal nevne «{ord_}»"


def test_brevet_sier_like_mange_stemmer_naar_det_er_uavgjort(konf):
    med = _konf(konf)
    lager = MinneLager()
    dag = dager_modul.dagens(DATO)
    middag = next(b for b in dag.innhold["beslutninger"] if b["id"] == "middag")
    gyldige = [a["id"] for a in middag["alternativer"]]
    stemmer.stem(lager, med, DATO, "middag", gyldige[0], "klient-1000000", "nonce-1000000",
                 gyldige, naa=_naa(17))
    stemmer.stem(lager, med, DATO, "middag", gyldige[1], "klient-2000000", "nonce-2000000",
                 gyldige, naa=_naa(17))
    brev = epost.kveldens_tekst(med, DATO, lager)
    assert "fikk like mange stemmer" in brev, "en uavgjort kveld skal sies som uavgjort"
