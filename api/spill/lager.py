"""Lagring: tabeller i spillets egen lagringskonto, eller minne i tester."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime

logger = logging.getLogger(__name__)

# Azure Table storage tar bare skalarer. Strukturerte verdier lagres som JSON, så provenansen kan
# ligge i samme rad som resten: modellens svar per spørsmål er et objekt, ikke et tall.
_SKALARER = (str, int, float, bool, bytes, datetime, type(None))


def til_tabell(verdi):
    """Gjør en verdi lagringsbar i en tabellrad."""
    if isinstance(verdi, _SKALARER):
        return verdi
    return json.dumps(verdi, ensure_ascii=False, sort_keys=True)


def fra_tabell(verdi):
    """Les tilbake en verdi som ble lagret med til_tabell."""
    if isinstance(verdi, str) and verdi[:1] in ("{", "["):
        try:
            return json.loads(verdi)
        except ValueError:
            return verdi
    return verdi


class Lager:
    def sikre(self, tabell: str) -> None:
        """Sørger for at tabellen finnes. Lageret som ikke trenger det gjør ingenting."""
        return None

    def hent(self, tabell: str, pk: str, rk: str) -> dict | None:
        raise NotImplementedError

    def sett(self, tabell: str, pk: str, rk: str, data: dict) -> None:
        raise NotImplementedError

    def skann(self, tabell: str, pk: str, med_nokler: bool = False) -> list[dict]:
        raise NotImplementedError

    def slett(self, tabell: str, pk: str, rk: str) -> None:
        raise NotImplementedError


class MinneLager(Lager):
    def __init__(self) -> None:
        self._data: dict[tuple[str, str, str], dict] = {}
        self._laas = threading.Lock()

    def hent(self, tabell: str, pk: str, rk: str) -> dict | None:
        with self._laas:
            verdi = self._data.get((tabell, pk, rk))
            return dict(verdi) if verdi else None

    def sett(self, tabell: str, pk: str, rk: str, data: dict) -> None:
        with self._laas:
            self._data[(tabell, pk, rk)] = dict(data)

    def skann(self, tabell: str, pk: str, med_nokler: bool = False) -> list[dict]:
        with self._laas:
            rader = []
            for (t, p, rk), v in self._data.items():
                if t == tabell and p == pk:
                    rad = dict(v)
                    if med_nokler:
                        rad["_rk"] = rk
                    rader.append(rad)
            return rader

    def slett(self, tabell: str, pk: str, rk: str) -> None:
        with self._laas:
            self._data.pop((tabell, pk, rk), None)


class TabellLager(Lager):
    """Azure Table storage med administrert identitet. Ingen delt nøkkel.

    En tabell lages først når en skriving møter en tabell som ikke finnes. Det er lagt her og ikke i
    hver modul med vilje: epost.py skrev til «paameldinger» uten å kalle sikre, malen deklarerte
    ikke tabellen, og en påmelding med gyldig adresse svarte 500 med tom kropp. Ligger sikringen i
    skrivingen, kan ingen modul glemme den.

    Hverken en lesing eller en skriving ber tjenesten om lov til å opprette en tabell som alt
    finnes. Det gjorde de en kort stund 29. desember, og da svarte prøvedagen 500 for hver gjest:
    hvert svar gikk gjennom create_table_if_not_exists først, identiteten fikk ikke opprette
    tabeller, og en kald dag døde i den første provenansskrivingen mens en talt dag døde i
    lesingen av stemmene. Malen deklarerer alle tabellene, så i et ferdig miljø trengs
    opprettingen aldri.
    """

    def __init__(self, konto: str) -> None:
        self.konto = konto
        self._klienter: dict[str, object] = {}
        self._laas = threading.Lock()
        self._sikret: set[str] = set()

    def sikre(self, tabell: str) -> None:
        """Lager tabellen hvis den ikke finnes, én gang per prosess.

        Kalles bare når en skriving har fått vite at tabellen mangler. En tabell som alt finnes
        skal ikke spørres om på nytt, og en lesing skal aldri opprette noe.
        """
        with self._laas:
            if tabell in self._sikret:
                return
        try:
            self._klient(tabell).create_table_if_not_exists()
        except Exception:
            # Tabellen merkes ikke som sikret: et senere kall prøver igjen i stedet for å arve feilen.
            logger.warning("Tabellen «%s» finnes ikke og ble ikke opprettet", tabell, exc_info=True)
            raise
        with self._laas:
            self._sikret.add(tabell)

    def _klient(self, tabell: str):
        from azure.data.tables import TableClient
        from azure.identity import DefaultAzureCredential

        with self._laas:
            if tabell not in self._klienter:
                self._klienter[tabell] = TableClient(
                    endpoint=f"https://{self.konto}.table.core.windows.net",
                    table_name=tabell,
                    credential=DefaultAzureCredential(),
                )
            return self._klienter[tabell]

    def hent(self, tabell: str, pk: str, rk: str) -> dict | None:
        from azure.core.exceptions import ResourceNotFoundError

        # Ingen oppretting her: en tabell som ikke finnes leses som «ingen rad», og en lesing skal
        # ikke opprette noe. Skrivingen som følger etter en slik lesing lager tabellen selv.
        try:
            entitet = self._klient(tabell).get_entity(partition_key=pk, row_key=rk)
        except ResourceNotFoundError:
            return None
        return {k: fra_tabell(v) for k, v in entitet.items()
                if k not in ("PartitionKey", "RowKey", "Timestamp", "etag")}

    def sett(self, tabell: str, pk: str, rk: str, data: dict) -> None:
        """Skriver en rad. Tabellen lages bare hvis den ikke finnes, aldri ellers."""
        from azure.core.exceptions import HttpResponseError, ResourceNotFoundError

        entitet = {navn: til_tabell(verdi) for navn, verdi in data.items()}
        entitet["PartitionKey"] = pk
        entitet["RowKey"] = rk
        try:
            self._klient(tabell).upsert_entity(entitet)
        except ResourceNotFoundError:
            # Tabellen finnes ikke ennå: da, og bare da, lages den, og skrivingen prøves én gang til.
            self.sikre(tabell)
            self._klient(tabell).upsert_entity(entitet)
        except HttpResponseError as feil:
            if getattr(feil, "status_code", None) != 404:
                raise
            self.sikre(tabell)
            self._klient(tabell).upsert_entity(entitet)

    def skann(self, tabell: str, pk: str, med_nokler: bool = False) -> list[dict]:
        """Radene i én partisjon. En tabell som ikke finnes har ingen rader, og lages ikke her."""
        from azure.core.exceptions import HttpResponseError, ResourceNotFoundError

        spoersmaal = f"PartitionKey eq '{pk}'"
        rader = []
        try:
            # query_entities er lat: feilen kommer først når den leses, så listen lages her.
            entiteter = list(self._klient(tabell).query_entities(spoersmaal))
        except ResourceNotFoundError:
            return []  # tabellen finnes ikke, og da finnes det ingen rader i den
        except HttpResponseError as feil:
            if getattr(feil, "status_code", None) == 404:
                return []
            raise
        for entitet in entiteter:
            rad = {k: fra_tabell(v) for k, v in entitet.items()
                   if k not in ("PartitionKey", "RowKey", "Timestamp", "etag")}
            if med_nokler:
                rad["_rk"] = entitet.get("RowKey")
            rader.append(rad)
        return rader

    def slett(self, tabell: str, pk: str, rk: str) -> None:
        """Sletter en rad. En rad som ikke finnes er ikke en feil, saa sletting kan kjoeres om igjen."""
        from azure.core.exceptions import ResourceNotFoundError

        try:
            self._klient(tabell).delete_entity(partition_key=pk, row_key=rk)
        except ResourceNotFoundError:
            return


_lager: Lager | None = None


def lag_lager(konfig) -> Lager:
    global _lager
    if _lager is None:
        _lager = TabellLager(konfig.lagringskonto) if konfig.lagringskonto else MinneLager()
    return _lager
