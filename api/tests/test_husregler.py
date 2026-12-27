from spill import husregler

HUSSTAND = {"allergi": ["skalldyr"], "budsjett_kr": 180, "liker": ["fisk"]}


def test_allergi_avviser():
    godkjente, avviste = husregler.vurder(
        [{"id": "suppe", "tekst": "Fiskesuppe", "allergener": ["skalldyr"]}], HUSSTAND)
    assert godkjente == []
    assert avviste[0].regel == "H01"
    assert "skalldyr" in avviste[0].grunn


def test_budsjett_avviser():
    godkjente, avviste = husregler.vurder(
        [{"id": "dyr", "tekst": "Dyr rett", "pris_kr": 240, "allergener": []}], HUSSTAND)
    assert godkjente == []
    assert avviste[0].regel == "H02"


def test_godkjent_alternativ():
    godkjente, avviste = husregler.vurder(
        [{"id": "gryte", "tekst": "Laksegryte", "pris_kr": 165, "allergener": ["fisk"]}], HUSSTAND)
    assert [a["id"] for a in godkjente] == ["gryte"]
    assert avviste == []


def test_husvekt_ligger_mellom_null_og_en():
    for alternativ in ({"id": "a", "pris_kr": 0}, {"id": "b", "pris_kr": 175},
                       {"id": "c", "smak": ["fisk"], "rester": True}):
        vekt = husregler.husvekt(alternativ, HUSSTAND, {})
        assert 0.0 <= vekt <= 1.0


def test_husvekten_er_versjonert():
    assert husregler.HUSVEKTER_VERSJON
