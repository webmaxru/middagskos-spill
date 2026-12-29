"""E-post: påmelding med samtykke, dobbel bekreftelse, og påminnelse hver kveld i sesongen.

Alt går gjennom den delte ACS-tjenesten i samme ressursgruppe. Vi oppretter ingenting selv, og
avsenderen er den verifiserte adressen som alt finnes. Innholdet er underlagt samme regel som
siden: ingen leverandør- eller deploymentnavn, ingen intern maskinvare, bare det gjesten skal se.

Lenkene utledes av adressen og en hemmelighet i stedet for å lagres: da virker avmelding for alltid,
uten å måtte huske et token, og en lekket tabell inneholder ingen lenker som kan brukes.

Adressen i lenkene er API-et, ikke nettsiden: nettsiden er en Static Web App med bare filene sine,
så /bekreft finnes ikke der. Se konfig.api_rot.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
import urllib.error
import urllib.request
import uuid
from base64 import urlsafe_b64encode
from datetime import date, datetime, timedelta

from . import bruk, dager as dager_modul, konfig as konfig_modul, stemmer, vrier

logger = logging.getLogger(__name__)

TABELL = "paameldinger"
TOKEN = "token"
STATUS_VENTER = "venter"
STATUS_BEKREFTET = "bekreftet"
STATUS_AVMELDT = "avmeldt"
SAMTYKKE_VERSJON = "2026-12-samtykke-2"
SAMTYKKE_TEKST = (
    "Jeg vil ha ett brev fra middagskos hver kveld i påskeuka 2027, når kveldens vri og resultat er "
    "klart: hva vrien ble, hvordan det gikk, og en lenke til siden så jeg ser det selv. I samme brev "
    "står det at stemmevinduet for neste kveld er åpent. Jeg kan melde meg av når som helst med én "
    "lenke, og adressen brukes ikke til noe annet."
)
VENTER_MINUTTER = 10
PER_IP_PER_TIME = 5
SESONG_START = date(2027, 3, 21)
SESONG_SLUTT = date(2027, 3, 29)

_ADRESSE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def normaliser(adresse: str) -> str:
    return (adresse or "").strip().lower()


def _nokkel(adresse: str) -> str:
    return hashlib.sha256(normaliser(adresse).encode("utf-8")).hexdigest()


def token(konf, adresse: str) -> str:
    """En lenke som aldri utløper, utledet av adressen. Samme adresse gir samme token."""
    raa = hmac.new((konf.epost_hemmelighet or "").encode("utf-8"),
                   normaliser(adresse).encode("utf-8"), hashlib.sha256).digest()
    return urlsafe_b64encode(raa).decode("ascii").rstrip("=")[:43]


def _token_noekkel(token_verdi: str) -> str:
    """Nøkkelen raden ble skrevet med. Mellomrom rundt tokenet tåles: en lenke som er kopiert fra en
    e-post kan ha det med seg, og et token har aldri mellomrom selv."""
    return hashlib.sha256((token_verdi or "").strip().encode("utf-8")).hexdigest()


def _ip_noekkel(konf, ip: str) -> str:
    raa = hmac.new((konf.epost_hemmelighet or "").encode("utf-8"), (ip or "").encode("utf-8"),
                   hashlib.sha256).digest()
    return urlsafe_b64encode(raa).decode("ascii").rstrip("=")[:22]


def lenke(konf, sti: str, adresse: str) -> str:
    """Lenken går til API-et som svarer på ruten, ikke til nettsiden.

    Nettsiden er en Static Web App med bare filene sine: /bekreft finnes ikke der, og en lenke dit
    gir 404-siden. Ruten ligger i funksjonsappen, under /api, og adressen dit er konf.api_rot.
    """
    return f"{konf.api_rot}/{sti}?t={token(konf, adresse)}"


def _token_til_azure() -> str:
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential().get_token("https://communication.azure.com/.default").token


def _sendinger(lager, dato: date, innen_timer: int | None = None) -> int:
    """Hvor mange e-post er sendt i dag, eller innen de siste timene."""
    if innen_timer is None:
        return bruk.oppsummer(lager, dato)["per_type"].get("epost", {}).get("kall", 0)
    naa = konfig_modul.naa()
    antall = 0
    for rad in lager.skann(bruk.TABELL, dato.isoformat()):
        if rad.get("type") != "epost":
            continue
        kl = str(rad.get("kl") or "")
        if kl[:2].isdigit() and naa.hour - int(kl[:2]) < innen_timer:
            antall += 1
    return antall


def send(lager, konf, til: str, emne: str, tekst: str, dato: date | None = None) -> dict:
    """Sender én e-post gjennom den delte ACS-tjenesten. Hver sending telles i bruk-tabellen."""
    if not konf.kan_sende_epost:
        return {"ok": False, "grunn": "E-post er ikke satt opp."}
    dato = dato or konfig_modul.naa().date()
    if _sendinger(lager, dato) >= konf.epost_maks_dag:
        return {"ok": False, "grunn": "Dagens tak for e-post er nådd."}
    if _sendinger(lager, dato, innen_timer=1) >= konf.epost_maks_time:
        return {"ok": False, "grunn": "Timens tak for e-post er nådd."}

    kropp = {
        "senderAddress": konf.epost_avsender,
        "content": {"subject": emne, "plainText": tekst},
        "recipients": {"to": [{"address": normaliser(til)}]},
    }
    start = time.monotonic()
    foresporsel = urllib.request.Request(
        f"{konf.epost_endepunkt}/emails:send?api-version=2023-03-31",
        data=json.dumps(kropp).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + _token_til_azure(),
                 "Operation-Id": str(uuid.uuid4())},
        method="POST",
    )
    try:
        with urllib.request.urlopen(foresporsel, timeout=10) as svar:
            svar.read()
    except (urllib.error.URLError, TimeoutError, OSError) as feil:
        bruk.registrer(lager, dato, "epost", ok=False,
                       varighet_ms=int((time.monotonic() - start) * 1000), feil=type(feil).__name__)
        logger.warning("Kunne ikke sende e-post", exc_info=True)
        return {"ok": False, "grunn": "Sendingen feilet."}
    bruk.registrer(lager, dato, "epost", ok=True, varighet_ms=int((time.monotonic() - start) * 1000))
    return {"ok": True}


def _sist_sendt(lager, adresse: str) -> datetime | None:
    rad = lager.hent(TABELL, "epost", _nokkel(adresse))
    if not rad or not rad.get("sist_sendt"):
        return None
    try:
        return datetime.fromisoformat(str(rad["sist_sendt"]))
    except ValueError:
        return None


def _for_mange_fra_ip(lager, konf, ip: str, naa: datetime) -> bool:
    if not ip:
        return False
    grense = naa - timedelta(hours=1)
    antall = 0
    for rad in lager.skann(TABELL, "ip:" + _ip_noekkel(konf, ip)):
        try:
            if datetime.fromisoformat(str(rad.get("naa"))) > grense:
                antall += 1
        except (TypeError, ValueError):
            continue
    return antall >= PER_IP_PER_TIME


def meld_pa(lager, konf, adresse: str, samtykke: bool, ip: str = "",
            naa: datetime | None = None) -> dict:
    """Melder på en adresse. Krever uttrykkelig samtykke, og sender én bekreftelse."""
    if not konf.kan_sende_epost:
        return {"ok": False, "grunn": "Påmeldingen er ikke åpen ennå."}
    naa = naa or konfig_modul.naa()
    adresse = normaliser(adresse)
    if not _ADRESSE.match(adresse):
        return {"ok": False, "grunn": "Det ser ikke ut som en e-postadresse."}
    if samtykke is not True:
        return {"ok": False, "grunn": "Vi trenger samtykket ditt for å sende deg noe."}
    if _for_mange_fra_ip(lager, konf, ip, naa):
        return {"ok": False, "grunn": "For mange påmeldinger fra samme sted. Prøv om en time."}

    noekkel = _nokkel(adresse)
    rad = lager.hent(TABELL, "epost", noekkel) or {}
    if rad.get("status") == STATUS_BEKREFTET:
        return {"ok": True, "allerede": True}
    sist = _sist_sendt(lager, adresse)
    if sist and (naa.replace(tzinfo=None) - sist.replace(tzinfo=None)) < timedelta(minutes=VENTER_MINUTTER):
        return {"ok": True, "allerede": True, "grunn": "Vi har nettopp sendt deg en bekreftelse."}

    lager.sett(TABELL, "epost", noekkel, {
        "adresse": adresse,
        "status": STATUS_VENTER,
        "samtykke_tid": naa.isoformat(timespec="seconds"),
        "samtykke_versjon": SAMTYKKE_VERSJON,
        "sist_sendt": naa.isoformat(timespec="seconds"),
    })
    lager.sett(TABELL, TOKEN, _token_noekkel(token(konf, adresse)), {"epost": noekkel})
    if ip:
        lager.sett(TABELL, "ip:" + _ip_noekkel(konf, ip),
                   f"{naa.isoformat(timespec='seconds')}-{uuid.uuid4().hex[:6]}",
                   {"naa": naa.isoformat(timespec="seconds")})

    sendt = send(lager, konf, adresse, "Bekreft påmeldingen til middagskos",
                 _bekreftelsestekst(konf, adresse), naa.date())
    if not sendt.get("ok"):
        return {"ok": False, "grunn": "Vi fikk ikke sendt bekreftelsen. Prøv igjen om litt."}
    return {"ok": True}


def _bekreftelsestekst(konf, adresse: str) -> str:
    return (
        "Hei!\n\n"
        "Du har bedt om ett brev fra middagskos hver kveld i påskeuka 2027, når kveldens vri og "
        "resultat er klart.\n\n"
        "Trykk her for å bekrefte at det er du:\n"
        f"{lenke(konf, 'bekreft', adresse)}\n\n"
        "Du samtykket til dette:\n"
        f"«{SAMTYKKE_TEKST}»\n\n"
        "Vil du heller ikke høre fra oss, trykk her:\n"
        f"{lenke(konf, 'avmeld', adresse)}\n\n"
        "Vi sender ingenting før du har bekreftet, og ingenting etter påske.\n"
    )


def bekreft(lager, konf, token_verdi: str) -> dict:
    rad = lager.hent(TABELL, TOKEN, _token_noekkel(token_verdi))
    if not rad:
        return {"ok": False, "grunn": "Lenken kjenner vi ikke igjen."}
    noekkel = rad.get("epost")
    gjeldende = lager.hent(TABELL, "epost", noekkel) or {}
    if gjeldende.get("status") == STATUS_AVMELDT:
        return {"ok": False, "grunn": "Adressen er meldt av. Du hører ikke mer fra oss."}
    lager.sett(TABELL, "epost", noekkel, {**gjeldende, "status": STATUS_BEKREFTET,
                                          "bekreftet": konfig_modul.naa().isoformat(timespec="seconds")})
    return {"ok": True}


def avmeld(lager, konf, token_verdi: str) -> dict:
    rad = lager.hent(TABELL, TOKEN, _token_noekkel(token_verdi))
    if not rad:
        return {"ok": False, "grunn": "Lenken kjenner vi ikke igjen."}
    noekkel = rad.get("epost")
    gjeldende = lager.hent(TABELL, "epost", noekkel) or {}
    lager.sett(TABELL, "epost", noekkel, {**gjeldende, "status": STATUS_AVMELDT,
                                          "avmeldt": konfig_modul.naa().isoformat(timespec="seconds")})
    return {"ok": True}


def _i_sesongen(dato: date) -> bool:
    return SESONG_START <= dato <= SESONG_SLUTT


def _vri_tekst(lager, dato: date) -> list[str]:
    """Vrien som ble valgt for denne kvelden, slik den ble lagret da den slo inn."""
    try:
        valgt = lager.hent(vrier.TABELL, dato.isoformat(), vrier.VALGT)
    except Exception:  # lagring skal aldri stoppe et brev
        valgt = None
    if not valgt or not valgt.get("id"):
        return []
    vri = next((v for v in vrier.alle() if v.get("id") == valgt["id"]), None)
    if not vri:
        return []
    return [f"Vrien som slo inn: {vri.get('tittel', '')}", str(vri.get("fortelling") or "").strip(), ""]


def _resultat(lager, konf, dato: date, innhold: dict) -> list[str]:
    """Det som faktisk ble talt: flest stemmer per valg, med tallet. Ingen tall uten stemmer bak."""
    linjer: list[str] = []
    for beslutning in innhold.get("beslutninger") or []:
        alternativer = beslutning.get("alternativer") or []
        telling = stemmer.telling(lager, dato, beslutning["id"], alternativer, konf)
        antall = telling.get("fordeling_antall") or {}
        tittel = beslutning.get("tittel") or beslutning["id"]
        if not telling.get("antall"):
            linjer.append(f"{tittel}: ingen stemmer kom inn.")
            continue
        topp = max(antall.values())
        vinnere = [a.get("tekst", a["id"]) for a in alternativer if antall.get(a["id"], 0) == topp]
        if len(vinnere) == 1:
            linjer.append(f"{tittel}: «{vinnere[0]}» fikk flest stemmer, {topp} av {telling['antall']}.")
        else:
            linjer.append(f"{tittel}: «" + "» og «".join(vinnere) + "» fikk like mange stemmer, "
                          f"{topp} av {telling['antall']}.")
    return linjer


def _neste_setning(konf, dato: date) -> str:
    """Neste kveld i serien, med når vinduet for den står åpent. Datoene kommer fra sesongfilen."""
    for rad in dager_modul.alle():
        if rad["dato"] > dato.isoformat():
            neste = date.fromisoformat(rad["dato"])
            return (f"Stemmevinduet for {rad['dag'].lower()} {neste.day}. mars er åpent nå, "
                    f"og står åpent til klokka {konf.stemmer_telles}, når den kvelden telles.")
    return "Det var den siste kvelden i serien. Takk for at du var med."


def kveldens_tekst(konf, dato: date, lager=None) -> str:
    """Brevet om kvelden: vrien, resultatet, lenken til siden, og at neste vindu er åpent.

    Brevet går ut etter tellingen, så det kan si hva som skjedde i stedet for å be folk stemme.
    Uten lager blir det brevet uten tall: ingen resultatlinjer, aldri oppdiktede.
    """
    dag = dager_modul.dagens(dato)
    linjer = [f"Kvelden i middagskos: {dag.navn} {dato.day}. mars 2027.", ""]
    if lager is not None:
        linjer += _vri_tekst(lager, dato)
        linjer.append(f"Resultatet, talt klokka {konf.stemmer_telles}:")
        linjer += _resultat(lager, konf, dato, dag.innhold)
        linjer.append("")
    linjer.append(f"Se kvelden slik den ble: {konf.nettsted}/?dato={dato.isoformat()}")
    linjer.append("")
    linjer.append(_neste_setning(konf, dato))
    return "\n".join(linjer)


def paminnelse(lager, konf, dato: date, naa: datetime | None = None) -> dict:
    """Sender brevet om kvelden til alle som har bekreftet. Idempotent per dag.

    Brevet sier hva vrien ble og hvordan det gikk, så det kan ikke gå ut før stemmene er talt.
    """
    naa = naa or konfig_modul.naa()
    if not konf.kan_sende_epost:
        return {"ok": False, "grunn": "E-post er ikke satt opp."}
    if not _i_sesongen(dato):
        return {"ok": True, "sendt": 0, "grunn": "Utenfor sesongen."}
    if naa < konfig_modul.klokke(dato, konf.stemmer_telles):
        return {"ok": False, "grunn": "Kvelden er ikke talt ennå. Brevet går ut etter tellingen "
                                      f"klokka {konf.stemmer_telles}."}
    if lager.hent(TABELL, f"utsendt:{dato.isoformat()}", "dag"):
        return {"ok": True, "sendt": 0, "allerede": True}

    mottakere = [rad for rad in lager.skann(TABELL, "epost")
                 if rad.get("status") == STATUS_BEKREFTET and rad.get("adresse")]
    sendt = 0
    for rad in mottakere:
        adresse = rad["adresse"]
        tekst = kveldens_tekst(konf, dato, lager) + "\n\n" + \
            f"Vil du slutte å få denne? Trykk her:\n{lenke(konf, 'avmeld', adresse)}\n"
        if send(lager, konf, adresse, f"Kveldens vri og resultat: {dager_modul.dagens(dato).navn}",
                tekst, dato).get("ok"):
            sendt += 1
        else:
            break
    lager.sett(TABELL, f"utsendt:{dato.isoformat()}", "dag",
               {"antall": sendt, "naa": naa.isoformat(timespec="seconds")})
    return {"ok": True, "sendt": sendt}
