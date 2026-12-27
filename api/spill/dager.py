"""Dagene i serien, lest fra innholdsmappene.

Utenfor sesongen vises dag 1 som prøvedag, slik at siden kan bygges og testes i desember
og januar uten å dikte opp en dato.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

INNHOLD = Path(__file__).parent / "innhold"


@dataclass(frozen=True)
class Dag:
    nr: int
    dato: date
    navn: str
    tittel: str
    innhold: dict
    prove: bool = False


def _les(navn: str) -> dict:
    return json.loads((INNHOLD / navn).read_text(encoding="utf-8"))


def sesong() -> dict:
    return _les("dager.json")


def _dag_fra(rad: dict, prove: bool) -> Dag:
    if rad.get("fil"):
        innhold = _les(rad["fil"])
    else:
        innhold = {
            "nr": rad["nr"],
            "dato": rad["dato"],
            "scene": {"aapning": "", "replikk": "",
                      "fortelling": "Denne kvelden er ikke skrevet ennå."},
            "husstand": {},
            "data": {},
            "beslutninger": [],
        }
    return Dag(nr=int(rad["nr"]), dato=date.fromisoformat(rad["dato"]), navn=rad["dag"],
               tittel=rad["tittel"], innhold=innhold, prove=prove)


def dagens(dato: date) -> Dag:
    liste = sesong()["dager"]
    for rad in liste:
        if rad["dato"] == dato.isoformat():
            return _dag_fra(rad, prove=False)
    return _dag_fra(liste[0], prove=True)


def alle() -> list[dict]:
    return sesong()["dager"]
