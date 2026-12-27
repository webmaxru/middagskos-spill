from spill import provenans


def test_datakilde_uten_verdi_forsvinner():
    assert provenans.datakilde("met", "Ukjent", "", "2027-03-21T14:00:00Z", "x") is None
    assert provenans.datakilde("met", None, "", "", "x") is None
    assert provenans.datakilde("met", "8 m/s", "", "", "x") is None


def test_datakilde_med_verdi_har_kreditering():
    aarsak = provenans.datakilde("entur", "17:40 innstilt", "", "2027-03-21T15:58:00Z", "gjesten kommer 19:20")
    assert aarsak["kind"] == "data"
    assert aarsak["observed_at"].startswith("2027-03-21")
    assert aarsak["credit"] == provenans.KREDITERING["entur"]


def test_modellarsak_har_sporsmaal_og_band():
    aarsak = provenans.modellarsak("Hvor spent blir bordet?", "score", 3.2, "dep-decision-1",
                                  ["Rolig", "Litt", "Spenstig", "Høyt"])
    assert aarsak["probability"] == 3.2
    assert aarsak["band"] == "høy"
    assert aarsak["scale"] == 4


def test_record_renser_og_samler_kreditering():
    record = provenans.record(
        "2027-03-21-middag", "laksegryte",
        [provenans.datakilde("ssb", "+9,4 prosent", "siste tolv måneder", "2027-03-21T14:00:00Z", "prisen"),
         None,
         provenans.modellarsak("Bryter retten en regel?", "noul", 0.2, "dep-decision-1")],
        "Ukjent: entur svarte ikke.",
    )
    assert len(record["causes"]) == 2
    assert record["credits"] == [provenans.KREDITERING["ssb"]]
    assert record["note"].startswith("Ukjent")


def test_band_grenser():
    assert provenans.band(0.9) == "høy"
    assert provenans.band(0.5) == "middels"
    assert provenans.band(0.1) == "lav"
    assert provenans.band(2, skala=4) == "middels"
