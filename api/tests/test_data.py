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
