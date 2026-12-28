"""Bokmål i innholdet: testen som holder registeret rent.

Historien skal leses som bokmål, skrevet slik en nordmann faktisk skriver det. Denne testen
leter etter ordformer som bare finnes i nynorsk, og som derfor aldri kan stå i en bokmålstekst.
Ordlista er med vilje kort og håndplukket: bare former som ikke er gyldige bokmålsord, slik at
testen ikke feller vanlige bokmålsord som ligner.
"""

import json
import re
from pathlib import Path

import pytest

INNHOLD = Path(__file__).resolve().parent.parent / "spill" / "innhold"

# Former som bare er nynorsk. Ingen av dem er gyldige bokmålsord, også når de bøyes.
NYNORSK = frozenset({
    # pronomen og determinativ
    "eg", "ho", "dei", "dykk", "kven", "kva", "kvar", "kvarandre", "eit", "eitt", "ein",
    "noko", "nokon", "nokre", "mykje", "sjølv", "sjølve",
    # adverb og konjunksjonar
    "ikkje", "berre", "enno", "allereie", "utan", "innan", "saman", "då", "no",
    "korleis", "kvifor",
    # verbformer
    "kjem", "kome", "komne", "gjekk", "gje", "gjev", "gjeve", "gjere", "gjer",
    "seie", "seier", "vere", "vore", "vart", "verte", "ligg", "låg", "teke", "funne",
    "byrje", "byrja", "byrjar", "køyre", "køyrer", "køyrde", "køyrt",
    "høyrer", "høyrt", "trur", "fortel", "fortelje", "fortalde", "svarar", "spørje",
    # substantiv og former som bare finnes i nynorsk
    "påska", "veka", "veker", "kyrkja", "kjøken", "kjøkenet", "vindauge", "augo",
    "hovud", "kleda", "papira", "pengane", "dagane", "kveldane", "timane", "bilane",
    "gutane", "husa", "orda", "borda", "stolane", "vatn", "vatnet", "straum",
    "straumen", "eigedom", "innbyggar", "oppgjer", "vass", "oppkjøyrsel",
    # adjektiv og adverb som er nynorskformer
    "høgt", "lågt", "dårleg", "vanskeleg", "eigentleg", "tydeleg", "ordentleg",
    "mogleg", "vanleg", "open", "opna", "opnar", "sjuk", "sjuke", "sjukt",
    "sjukehus", "sjukeheim",
})

# Ord som ser like ut, men som er gyldige bokmålsord. Testen skal aldri felle dem.
BOKMAAL = ("ikke", "hun", "de", "noe", "mye", "være", "fra", "bare", "selv", "gjør",
           "sier", "kommer", "ligger", "ble", "vært", "sammen", "uten", "innen",
           "allerede", "ennå", "åpen", "åpnet", "syk", "sykehus", "sykehjem", "vann",
           "strøm", "eiendom", "innbygger", "oppgjør")

ORD = re.compile(r"[a-zæøåò]+")


KODER = {"id", "tema", "retning", "type", "tjeneste", "fil", "dato", "aar", "nr"}


def tekster(node, sti=()):
    """Alle strenger med tekst i, med stien sin. Kodefelt hoppes over: de vises ikke for leseren."""
    if isinstance(node, dict):
        for nokkel, verdi in node.items():
            if nokkel in KODER:
                continue
            yield from tekster(verdi, sti + (nokkel,))
    elif isinstance(node, list):
        for nummer, verdi in enumerate(node):
            yield from tekster(verdi, sti + (nummer,))
    elif isinstance(node, str):
        yield ".".join(str(del_) for del_ in sti), node


def nynorske_ord(tekst):
    return [ord_ for ord_ in ORD.findall(tekst.lower()) if ord_ in NYNORSK]


def test_ordlista_feller_ikke_bokmaal():
    for ord_ in BOKMAAL:
        assert ord_ not in NYNORSK, f"«{ord_}» er gyldig bokmål og kan ikke stå i ordlista"


def test_testen_ser_nynorsk():
    funn = nynorske_ord("Ho kjem ikkje i dag, og dei veit kvifor.")
    assert funn, "testen fanger ikke nynorsk"


def test_innholdet_er_bokmaal():
    feil = []
    for fil in sorted(INNHOLD.rglob("*.json")):
        data = json.loads(fil.read_text(encoding="utf-8"))
        for sti, tekst in tekster(data):
            ord_ = nynorske_ord(tekst)
            if ord_:
                feil.append(f"{fil.relative_to(INNHOLD)}: {sti}: {', '.join(sorted(set(ord_)))}")
    assert not feil, "Nynorsk i innholdet:\n" + "\n".join(feil)
