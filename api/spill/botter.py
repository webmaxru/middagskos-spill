"""Botter: driver spillet uten mennesker, for testing og for simulert aktivitet.

En bot stemmer gjennom samme kodevei som et menneske, men med `simulert=True`, så raden er merket i
datasettet og kan skilles fra en ekte stemme i ettertid. Om simulert aktivitet skal telles med i det
besøkende ser, styres av `SPILL_SIMULERTE_STEMMER` (`skjul` eller `tell`) — ikke av en egen kodevei.

En bot stemmer én gang per beslutning, som et menneske, fordi klient-id-en er botens navn.
"""

from __future__ import annotations

import argparse
import hashlib
from datetime import date

from . import dager as dager_modul
from . import konfig as konfig_modul
from . import stemmer
from .lager import Lager, lag_lager


def klient_id(bot: str) -> str:
    return f"bot-{bot}"


def _tall(bot: str, dato: date, beslutning: str) -> int:
    return int(hashlib.sha256(f"{bot}|{dato.isoformat()}|{beslutning}".encode("utf-8")).hexdigest(), 16)


def velg(bot: str, dato: date, beslutning: dict) -> dict:
    """Deterministisk valg, så samme kjøring gir samme resultat og kan gjentas i en test."""
    alternativer = beslutning["alternativer"]
    return alternativer[_tall(bot, dato, beslutning["id"]) % len(alternativer)]


def nonce(bot: str, dato: date, beslutning: str) -> str:
    return hashlib.sha256(f"nonce|{bot}|{dato.isoformat()}|{beslutning}".encode("utf-8")).hexdigest()[:32]


KONTROLL = "kontroll"


def stoppet(lager: Lager) -> bool:
    """Har admin trykket stopp? Da skal en botterunde som kjoerer avslutte pent."""
    try:
        rad = lager.hent(KONTROLL, "botter", "stopp")
    except Exception:
        return False
    return bool(rad and rad.get("stopp"))


def driv(lager: Lager, konf, dato: date, antall: int = 10, naa=None) -> dict:
    """Lar `antall` botter stemme i alle beslutningene for dagen.

    Stopper hvis admin har trykket stopp, og skriver aldri noe som ikke er merket som simulert.
    """
    dag = dager_modul.dagens(dato)
    beslutninger = dag.innhold.get("beslutninger") or []
    oppsummering = {"dato": dato.isoformat(), "botter": antall, "stemmer": 0, "gjentatt": 0, "avvist": 0}
    oppsummering["stoppet"] = False
    for nummer in range(1, antall + 1):
        if stoppet(lager):
            oppsummering["stoppet"] = True
            break
        bot = f"{nummer:04d}"
        for beslutning in beslutninger:
            valg = velg(bot, dato, beslutning)
            try:
                svar = stemmer.stem(lager, konf, dato, beslutning["id"], valg["id"], klient_id(bot),
                                    nonce(bot, dato, beslutning["id"]),
                                    [a["id"] for a in beslutning["alternativer"]],
                                    naa=naa, simulert=True)
            except stemmer.StemmeFeil:
                oppsummering["avvist"] += 1
                continue
            oppsummering["gjentatt" if svar.get("gjentatt") else "stemmer"] += 1
    return oppsummering


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Driv spillet med botter")
    parser.add_argument("--dato", help="YYYY-MM-DD, standard er i dag")
    parser.add_argument("--antall", type=int, default=10, help="antall botter")
    parser.add_argument("--klokke", help="HH:MM, lar deg stemme utenfor vinduet (bare for testing)")
    args = parser.parse_args(argv)

    konf = konfig_modul.fra_miljo()
    dato = date.fromisoformat(args.dato) if args.dato else konfig_modul.naa().date()
    naa = konfig_modul.klokke(dato, args.klokke) if args.klokke else None
    lager = lag_lager(konf)
    resultat = driv(lager, konf, dato, args.antall, naa=naa)

    print(f"Botter for {resultat['dato']}: {resultat['stemmer']} stemmer lagt inn, "
          f"{resultat['gjentatt']} fantes fra før, {resultat['avvist']} avvist.")
    print(f"Simulerte stemmer vises som {'skjult' if konf.simulerte_stemmer == 'skjul' else 'talt'} "
          f"(SPILL_SIMULERTE_STEMMER={konf.simulerte_stemmer}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
