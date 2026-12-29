from spill import data


def test_vaer_uten_nett_gir_ukjent(monkeypatch):
    def feil(*args, **kwargs):
        raise OSError("ingen nett")

    monkeypatch.setattr(data, "_hent_json", feil)
    monkeypatch.setattr(data, "_buffer", {})
    forhold = data.vaer({"lat": 62.7375, "lon": 7.1591}, type("K", (), {"kontakt": "x", "tidsavbrudd_s": 1})())
    assert forhold.ok is False
    assert forhold.verdi == "Ukjent"
    assert forhold.sett == ""
    assert forhold.som_json()["tjeneste"] == "met"


def test_forhold_som_json():
    forhold = data.Forhold("prisindeks", "ssb", "+9,4 prosent", "siste tolv måneder",
                           "2027-03-21T14:00:00Z", True)
    rad = forhold.som_json()
    assert rad == {"navn": "prisindeks", "verdi": "+9,4 prosent", "enhet": "siste tolv måneder",
                   "tjeneste": "ssb", "sett": "2027-03-21T14:00:00Z", "ok": True}


def test_tjenestene_er_de_dagen_ber_om():
    """Én kilde for hva en kveld henter, så hentingen og innholdet ikke kan gå fra hverandre."""
    assert data.tjenester({"data": {"sted": {"lat": 1, "lon": 2}}}) == ["vaer"]
    assert data.tjenester({"data": {"sted": {"lat": 1, "lon": 2}, "prisindeks": True,
                                    "reise": {"fra": {}, "til": {}}}}) == ["vaer", "prisindeks", "ferje"]
    assert data.tjenester({"data": {}}) == []
