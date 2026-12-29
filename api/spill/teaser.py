"""I morgen: hva som kan skje, og hva det avhenger av.

Teaseren er ikke skrevet for hånd, og den er ikke diktet. Den leses ut av neste kvelds eget innhold:
to alternativer fra samme valg gir «det kan bli ... eller ...», tjenestene de alternativene selv
peker på gir «det avhenger av ...», rettene husreglene stopper gir «det kan ikke bli ...», og vriene
som er skrevet for den kvelden gir én linje om at det kan komme en vri og hva den i så fall avhenger
av. Da kan teaseren ikke love noe kvelden ikke tillater, og den kan ikke oppgi et tall ingen har
målt: den sier hva som kan skje, aldri hva som vil skje.
"""

from __future__ import annotations

from datetime import date

from . import dager as dager_modul, husregler, vrier

# Tjenestene heter det samme i innholdet som i koden. Det er ordene en leser ser.
TJENESTEORD = {"vaer": "været", "prisindeks": "prisen", "ferje": "ferja"}


def _neste_rad(dato: date) -> dict | None:
    for rad in dager_modul.alle():
        if rad["dato"] > dato.isoformat():
            return rad
    return None


def _sitert(tekst: str) -> str:
    rent = str(tekst).strip()
    if rent.startswith("«") and rent.endswith("»"):
        rent = rent[1:-1]
    return f"«{rent}»"


def _uten_duplikater(ord_: list[str]) -> list[str]:
    ut: list[str] = []
    for ordet in ord_:
        if ordet not in ut:
            ut.append(ordet)
    return ut


def _liste(ord_: list[str]) -> str:
    if len(ord_) == 1:
        return ord_[0]
    return ", ".join(ord_[:-1]) + " og " + ord_[-1]


def _dato_tjenester(innhold: dict) -> list[str]:
    """Tjenestene den kvelden faktisk henter. Uten dem kan ingen vri som venter på dem slå inn."""
    data = innhold.get("data") or {}
    ut: list[str] = []
    if data.get("sted"):
        ut.append("vaer")
    if data.get("prisindeks"):
        ut.append("prisindeks")
    if data.get("reise"):
        ut.append("ferje")
    return ut


def _tjenester(alternativer: list[dict], hentet: list[str]) -> list[str]:
    """Tjenestene alternativene peker på, og som kvelden faktisk henter."""
    ut: list[str] = []
    for alternativ in alternativer:
        for kobling in alternativ.get("datakobling") or []:
            tjeneste = kobling.get("tjeneste")
            if tjeneste in TJENESTEORD and tjeneste in hentet and tjeneste not in ut:
                ut.append(tjeneste)
    return ut


def _par(alternativer: list[dict]) -> list[dict]:
    """To alternativer som peker hver sin vei når det går, ellers de to første."""
    if len(alternativer) < 2:
        return []
    for annet in alternativer[1:]:
        if annet.get("retning") != alternativer[0].get("retning"):
            return [alternativer[0], annet]
    return alternativer[:2]


def _kan(alternativer: list[dict], ogsaa: bool) -> str | None:
    par = _par(alternativer)
    if not par:
        return None
    start = "Det kan også bli " if ogsaa else "Det kan bli "
    return f"{start}{_sitert(par[0]['tekst'])}, eller {_sitert(par[1]['tekst'])}."


def _vri_linje(dagnummer: int, hentet: list[str], avhenger: list[str]) -> tuple[str | None, list[str]]:
    """Kan det komme en vri denne kvelden, og hva avhenger den i så fall av?

    Én linje, ikke en liste av alt som kan utløse den: en teaser som ramser opp fire vilkår er
    ikke en åpning, den er en spesifikasjon. Den mest konkrete utløseren får plassen.
    """
    kandidater = [vri for vri in vrier.alle() if dagnummer in (vri.get("dager") or [])]
    if not kandidater:
        return None, []
    data: list[str] = []
    har_stemme = har_tilfeldig = har_apning = False
    for vri in kandidater:
        utloser = vri.get("utloser") or {}
        type_ = utloser.get("type")
        if type_ == "data":
            # En vri som venter på prisen kan ikke slå inn på en kveld som ikke henter prisen.
            tjeneste = utloser.get("tjeneste")
            navn = TJENESTEORD.get(tjeneste)
            if navn and tjeneste in hentet and navn not in data:
                data.append(navn)
        elif type_ == "stemme":
            har_stemme = True
        elif type_ == "tilfeldig":
            har_tilfeldig = True
        elif type_ == "apning":
            har_apning = True
    if data:
        # Står avhengigheten i linjen over, gjentas den ikke her.
        nye = [ordet for ordet in data if ordet not in avhenger]
        if not nye:
            return "Det kan komme en vri.", data
        return "Det kan komme en vri, og den avhenger av " + _liste(nye) + ".", data
    if har_stemme:
        return "Det kan komme en vri, og den avhenger av hva kvelden i kveld ender med.", []
    if har_tilfeldig:
        return "Det kan komme en vri, uten at noe på forhånd avgjør det.", []
    if har_apning:
        return "Det kan komme en vri, fordi historien krever det.", []
    return None, []


def for_dagen(dato: date) -> dict | None:
    """Teaseren for kvelden etter `dato`, eller None når serien er slutt."""
    rad = _neste_rad(dato)
    if rad is None:
        return None
    innhold = dager_modul.dagens(date.fromisoformat(rad["dato"])).innhold
    husstand = innhold.get("husstand") or {}
    hentet = _dato_tjenester(innhold)

    kan: list[dict] = []
    brukte: list[dict] = []
    ikke: dict | None = None
    for beslutning in innhold.get("beslutninger") or []:
        godkjente, avviste = husregler.vurder(beslutning.get("alternativer") or [], husstand)
        if len(kan) < 2 and len(godkjente) >= 2:
            tekst = _kan(godkjente, ogsaa=bool(kan))
            if tekst:
                kan.append({"slag": "kan", "tekst": tekst})
                brukte.extend(_par(godkjente))
        if ikke is None and avviste:
            avvist = avviste[0]
            grunn = avvist.grunn.split(": ", 1)[-1]
            ikke = {"slag": "ikke", "tekst": f"Det kan ikke bli {_sitert(avvist.tekst)}: {grunn}."}

    tjenester = _tjenester(brukte, hentet)
    avhenger = [TJENESTEORD[tjeneste] for tjeneste in tjenester]
    if avhenger:
        avhenger_linje = {"slag": "avhenger", "tekst": "Det avhenger av " + _liste(avhenger) + "."}
    else:
        avhenger_linje = {"slag": "avhenger", "tekst": "Det avhenger av stemmene."}

    vri_tekst, vri_ord = _vri_linje(int(rad["nr"]), hentet, avhenger)
    linjer = kan + [avhenger_linje] + ([ikke] if ikke else [])
    if vri_tekst:
        linjer.append({"slag": "vri", "tekst": vri_tekst})

    return {
        "dato": rad["dato"],
        "nr": int(rad["nr"]),
        "navn": rad["dag"],
        "tittel": rad["tittel"],
        "linjer": linjer,
        "avhenger_av": _uten_duplikater(avhenger + vri_ord),
    }
