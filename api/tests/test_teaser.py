"""Teaseren for i morgen: bare det den kveldens eget innhold tillater.

Testene er kontrakter mot innholdet, ikke mot ordlyden: de sier at hvert alternativ teaseren nevner
finnes i den kvelden, at det som ikke kan bli står blant det husreglene faktisk avviser, at hver
tjeneste den peker på er en kvelden henter, og at det ikke står et eneste tall i den. Da kan en ny
kveld legges inn uten at teaseren begynner å love noe som ikke kan skje.
"""

import json
import re
from datetime import date

import pytest

from spill import data as data_modul, dager as dager_modul, husregler, teaser
from test_spraak import nynorske_ord

DAGER = dager_modul.alle()


def _dato(rad: dict) -> date:
    return date.fromisoformat(rad["dato"])


def _innhold(rad: dict) -> dict:
    return dager_modul.dagens(_dato(rad)).innhold


def _nabo(rad: dict) -> dict:
    return DAGER[DAGER.index(rad) + 1]


def _sitater(linje: str) -> list[str]:
    return [del_.split("»")[0] for del_ in linje.split("«")[1:]]


def _teasere():
    return [(rad, teaser.for_dagen(_dato(rad))) for rad in DAGER[:-1]]


def test_hver_kveld_untatt_den_siste_har_en_teaser():
    for rad, t in _teasere():
        assert t is not None
        nabo = _nabo(rad)
        assert t["dato"] == nabo["dato"] and t["nr"] == nabo["nr"]
        assert t["linjer"], "en teaser uten linjer er ingen teaser"


def test_siste_kveld_har_ingen_teaser():
    assert teaser.for_dagen(_dato(DAGER[-1])) is None


def test_alternativene_finnes_i_den_kvelden():
    """Det teaseren sier kan bli, står blant den kveldens egne alternativer."""
    for rad, t in _teasere():
        nabo = _nabo(rad)
        tekster = {a["tekst"] for b in _innhold(nabo)["beslutninger"] for a in b["alternativer"]}
        kan = [linje["tekst"] for linje in t["linjer"] if linje["slag"] == "kan"]
        assert len(kan) == 2, "maten og bordet, ikke mer"
        for linje in kan:
            sitater = _sitater(linje)
            assert len(sitater) == 2, linje
            for sitat in sitater:
                assert sitat in tekster, f"«{sitat}» står ikke i {nabo['dag']}s innhold"


def test_det_som_ikke_kan_bli_kommer_fra_husreglene():
    for rad, t in _teasere():
        nabo = _nabo(rad)
        innhold = _innhold(nabo)
        avviste = []
        for beslutning in innhold["beslutninger"]:
            _, avvist = husregler.vurder(beslutning["alternativer"], innhold.get("husstand") or {})
            avviste.extend(a.tekst for a in avvist)
        ikke = [linje["tekst"] for linje in t["linjer"] if linje["slag"] == "ikke"]
        assert len(ikke) == 1
        assert _sitater(ikke[0])[0] in avviste


def test_avhenger_bare_av_noe_kvelden_faktisk_henter():
    """En vri som venter på prisen kan ikke slå inn på en kveld som ikke henter prisen."""
    ord_til_tjeneste = {ordet: tjeneste for tjeneste, ordet in teaser.TJENESTEORD.items()}
    for rad, t in _teasere():
        nabo = _nabo(rad)
        hentet = set(data_modul.tjenester(_innhold(nabo)))
        assert hentet, f"{nabo['dag']} henter ingen data"
        for ordet in t["avhenger_av"]:
            tjeneste = ord_til_tjeneste.get(ordet)
            if tjeneste:
                assert tjeneste in hentet, f"{nabo['dag']} henter ikke {ordet}"


def test_teaseren_oppgir_bare_tall_som_staar_i_innholdet():
    """Et tall er lov når det står i kveldens eget innhold, som budsjettaket. Aldri ellers.

    En teaser skal ikke regne ut noe: den skal si hva som kan skje, og hvis et tall nevnes, er det
    fordi kvelden selv oppgir det.
    """
    for rad, t in _teasere():
        nabo = _nabo(rad)
        i_innholdet = set(re.findall(r"\d+", json.dumps(_innhold(nabo), ensure_ascii=False)))
        for linje in t["linjer"]:
            for tall in re.findall(r"\d+", linje["tekst"]):
                assert tall in i_innholdet, (nabo["dag"], linje["tekst"])


def test_det_kan_komme_en_vri():
    for _rad, t in _teasere():
        assert [linje for linje in t["linjer"] if linje["slag"] == "vri"], \
            "hver kveld i serien har vrier skrevet for seg"


def test_teaseren_er_bokmaal():
    for rad, t in _teasere():
        for linje in t["linjer"]:
            assert not nynorske_ord(linje["tekst"]), (rad["dag"], linje["tekst"])


def test_teaseren_henger_paa_dagen_i_svaret(konf, uten_nett):
    from datetime import datetime

    from spill import konfig as konfig_modul, tjeneste
    from spill.klient import MockKlient
    from spill.lager import MinneLager

    dag = tjeneste.lag_dagen(date(2027, 3, 21), konf, klient=MockKlient(), lager=MinneLager(),
                             naa=datetime(2027, 3, 21, 19, tzinfo=konfig_modul.TIDSSONE))
    assert dag["neste"]["teaser"]["dato"] == "2027-03-22"
    assert dag["neste"]["teaser"]["linjer"]
