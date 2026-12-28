from datetime import date, datetime

import pytest

from spill import konfig as konfig_modul, stemmer, tjeneste
from spill.klient import MockKlient
from spill.lager import MinneLager

DATO = date(2027, 3, 21)


def _naa(time: int, minutt: int = 0):
    return datetime(2027, 3, 21, time, minutt, tzinfo=konfig_modul.TIDSSONE)


@pytest.fixture()
def dag(konf, uten_nett):
    return tjeneste.lag_dagen(DATO, konf, klient=MockKlient(), lager=MinneLager(), naa=_naa(15, 45))


def test_tre_beslutninger(dag):
    assert [b["id"] for b in dag["beslutninger"]] == ["middag", "plass", "replikk"]


def test_hvert_alternativ_har_provenans(dag):
    for beslutning in dag["beslutninger"]:
        assert len(beslutning["alternativer"]) >= 2
        for alternativ in beslutning["alternativer"]:
            record = alternativ["provenans"]
            assert record["decision_id"].startswith("2027-03-21-")
            assert record["option_id"] == alternativ["id"]
            modell = [c for c in record["causes"] if c["kind"] == "model"]
            assert len(modell) == 3
            for aarsak in modell:
                assert aarsak["question"]
                assert 0.0 <= aarsak["probability"] <= 10.0
                assert aarsak["band"] in ("lav", "middels", "høy")


def test_dataarsak_krever_verdi_og_tid(dag):
    for beslutning in dag["beslutninger"]:
        for alternativ in beslutning["alternativer"]:
            for aarsak in alternativ["provenans"]["causes"]:
                if aarsak["kind"] == "data":
                    assert aarsak["value"]
                    assert aarsak["observed_at"]
                    assert aarsak["service"]


def test_husregelen_avviser_skalldyr(dag):
    middag = next(b for b in dag["beslutninger"] if b["id"] == "middag")
    avviste = {a["id"]: a for a in middag["avvist"]}
    assert "fiskesuppe" in avviste
    assert avviste["fiskesuppe"]["regel"] == "H01"
    assert all(a["id"] != "fiskesuppe" for a in middag["alternativer"])


def test_manglende_data_gir_merknad(dag):
    middag = next(b for b in dag["beslutninger"] if b["id"] == "middag")
    gryte = next(a for a in middag["alternativer"] if a["id"] == "laksegryte")
    assert gryte["provenans"]["note"].startswith("Ukjent")


def test_stemmer_er_skjult_for_seksen(dag):
    for beslutning in dag["beslutninger"]:
        assert beslutning["stemmer"]["status"] == "skjult"
        assert beslutning["stemmer"]["antall"] is None


def test_stemmer_er_aapne_klokka_fem(konf, uten_nett):
    dag = tjeneste.lag_dagen(DATO, konf, klient=MockKlient(), lager=MinneLager(), naa=_naa(17))
    assert all(b["stemmer"]["status"] == "aapen" for b in dag["beslutninger"])


def test_talt_dag_har_fordeling(konf, uten_nett):
    lager = MinneLager()
    stemmer.stem(lager, konf, DATO, "middag", "laksegryte", "klient-1111", "nonce-1111",
                 ["laksegryte", "kjottkaker", "rester"], naa=_naa(17))
    dag = tjeneste.lag_dagen(DATO, konf, klient=MockKlient(), lager=lager, naa=_naa(19))
    middag = next(b for b in dag["beslutninger"] if b["id"] == "middag")
    assert middag["stemmer"]["status"] == "talt"
    assert middag["stemmer"]["antall"] == 1
    gryte = next(a for a in middag["alternativer"] if a["id"] == "laksegryte")
    folk = [c for c in gryte["provenans"]["causes"] if c["kind"] == "crowd"]
    assert folk and folk[0]["votes"] == 1


def test_avvist_alternativ_kan_inspiseres(dag):
    middag = next(b for b in dag["beslutninger"] if b["id"] == "middag")
    avvist = next(a for a in middag["avvist"] if a["id"] == "fiskesuppe")
    regler = [c for c in avvist["provenans"]["causes"] if c["kind"] == "rule"]
    assert regler and regler[0]["rule"] == "H01"
    kilder = [c for c in avvist["provenans"]["causes"] if c["kind"] == "data"]
    assert kilder, "allergiregelen skal vise hvilken verdi som felte retten"
    assert kilder[0]["service"] == "matvaretabellen"
    assert kilder[0]["observed_at"]
    assert avvist["provenans"]["credits"]


def test_avklaringstid_er_halv_sju(dag):
    for beslutning in dag["beslutninger"]:
        assert beslutning["stemmer"]["talt_kl"] == "18:30"
        assert beslutning["stemmer"]["aapner_kl"] == "16:00"


def test_motor_er_modell_med_mock(dag):
    assert dag["motor"]["modus"] == "modell"
    # Leverandør og deployment er ikke offentlige: de ligger bare i admin-svaret.
    assert "deployment" not in dag["motor"]
    assert "navn" not in dag["motor"]
    assert "Microsoft-Decision" not in str(dag)


def test_ingen_personopplysninger_i_svaret(dag):
    tekst = str(dag)
    assert "klient-" not in tekst
    assert "@" not in tekst


def test_bytte_av_leverandor_scorer_pa_nytt():
    """Svarene fra mocken skal ikke gjenbrukes når leverandøren byttes.

    Feilen som ble funnet i produksjon: cachenøkkelen så bare på dag og alternativ, så etter at
    SPILL_KI_LEVERANDOR ble satt til azure ble mockens tall servert videre, og provenansen sa mock-1
    mens helsesjekken sa azure.
    """
    from spill.klient import Svar

    class Teller(MockKlient):
        def __init__(self):
            self.kall = 0

        def vurder(self, tilstand, sporsmal):
            self.kall += 1
            return Svar({navn: 0.5 for navn in sporsmal}, "foundry-1")

    lager = MinneLager()
    tjeneste.lag_dagen(DATO, konfig_modul.Konfig(ki_leverandor="mock", lagringskonto=""),
                       klient=MockKlient(), lager=lager)
    ekte = Teller()
    dag = tjeneste.lag_dagen(DATO, konfig_modul.Konfig(ki_leverandor="azure", lagringskonto=""),
                             klient=ekte, lager=lager)
    assert ekte.kall > 0, "mockens svar ble gjenbrukt etter at leverandøren ble byttet"
    modell = [c for b in dag["beslutninger"] for a in b["alternativer"]
              for c in a["provenans"]["causes"] if c["kind"] == "model"]
    assert modell, "kortene skal ha modellarsaker"
    # Hvilken motor som svarte er ikke i det offentlige svaret, saa det sjekkes i lagringen.
    noekler = [rad.get("deployment") for rad in lager.skann("provenans", DATO.isoformat())]
    assert "foundry-1" in noekler, "det nye svaret skal vaere bufret under den nye leverandoeren"
