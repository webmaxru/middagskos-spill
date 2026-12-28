from datetime import date

from spill import dager


def test_ni_dager_i_sesongen():
    alle = dager.alle()
    assert len(alle) == 9
    assert alle[0]["dato"] == "2027-03-21"
    assert alle[-1]["dato"] == "2027-03-29"


def test_datoene_er_riktige_ukedager():
    forventet = {1: "2027-03-21", 2: "2027-03-22", 3: "2027-03-23", 4: "2027-03-24",
                 5: "2027-03-25", 6: "2027-03-26", 7: "2027-03-27", 8: "2027-03-28", 9: "2027-03-29"}
    for rad in dager.alle():
        assert rad["dato"] == forventet[rad["nr"]]
    assert date.fromisoformat("2027-03-21").weekday() == 6  # søndag
    assert date.fromisoformat("2027-03-28").weekday() == 6  # første påskedag


def test_utenfor_sesongen_brukes_provedag():
    dag = dager.dagens(date(2026, 12, 27))
    assert dag.prove is True
    assert dag.nr == 1


def test_dag_uten_innhold_er_ærlig():
    rad = {"nr": 9, "dato": "2027-03-29", "dag": "Andre påskedag", "tittel": "Test", "fil": ""}
    dag = dager._dag_fra(rad, prove=False)
    assert dag.innhold["beslutninger"] == []
    assert "ikke skrevet" in dag.innhold["scene"]["fortelling"]
