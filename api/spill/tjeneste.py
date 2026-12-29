"""Orkestreringen: fra dagens innhold og dagens data til det siden viser.

Rekkefølgen er fast: hent data, kjør husreglene, scor de gjenstående alternativene med
modellen (eller husvekten), skriv provenansen, og legg på stemmetallet bare hvis det er talt.
Scoringen bufres per dag og alternativ, så alle lesere ser samme svar og modellen kalles én gang.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from . import data as data_modul
from . import dager as dager_modul
from . import bruk, husregler, konfig as konfig_modul, kontroll, provenans, stemmer, teaser, vrier
from .klient import Beslutningsklient, ModellFeil, lag_klient
from .lager import Lager, lag_lager

SPORSMAL: dict[str, dict[str, dict]] = {
    "middag": {
        "bryt_regel": {"type": "noul", "instructions": "Bryter denne retten en uttalt husregel?"},
        "landar": {"type": "score", "instructions": "Hvor godt lander retten ved dette bordet?",
                   "criteria": ["Dårlig", "Ok", "Godt", "Perfekt"]},
        "kven_vernar": {"type": "choice", "instructions": "Hvem verner dette valget?",
                        "criteria": {"gjesten": "Gjesten", "farmor": "Farmor", "ingen": "Ingen"}},
    },
    "plass": {
        "konflikt": {"type": "noul", "instructions": "Sitter de to som ikke snakker sammen ved siden av hverandre?"},
        "spenning": {"type": "score", "instructions": "Hvor spent blir bordet?",
                     "criteria": ["Rolig", "Litt", "Spenstig", "Høyt"]},
        "kven_vernar": {"type": "choice", "instructions": "Hvem verner dette valget?",
                        "criteria": {"gjesten": "Gjesten", "farmor": "Farmor", "ingen": "Ingen"}},
    },
    "replikk": {
        "eskalering": {"type": "score", "instructions": "Hvor mye eskalerer denne replikken?",
                       "criteria": ["Ingenting", "Litt", "Mye", "Alt"]},
        "truverdig": {"type": "noul", "instructions": "Er replikken troverdig for denne personen?"},
        "tema": {"type": "choice", "instructions": "Hvilket tema rører replikken?",
                 "criteria": {"tallerkenen": "Den ekstra tallerkenen", "prisen": "Prisen", "ingenting": "Ingenting"}},
    },
}

STANDARD_SPORSMAL = SPORSMAL["middag"]


def _tilstand(dag: dict, beslutning: dict, alternativ: dict, forhold: dict) -> dict:
    husstand = dag.get("husstand") or {}
    return {
        "valg": alternativ.get("tekst", ""),
        "beslutning": beslutning.get("tittel", ""),
        "husstand": {
            "personer": husstand.get("personer"),
            "allergi": husstand.get("allergi") or [],
            "budsjett_kr": husstand.get("budsjett_kr"),
        },
        "data": {navn: f.verdi for navn, f in forhold.items() if f.ok},
    }


def _scor(lager: Lager, klient: Beslutningsklient, dato: date, innhold: dict, beslutning: dict,
          alternativ: dict, forhold: dict, konf) -> tuple[dict[str, float] | None, str]:
    """Modellens svar per spørsmål, bufret per dag og alternativ. None når modellen ikke svarte."""
    pk = dato.isoformat()
    # Nøkkelen tar med hvilken motor som svarte. Uten det ble svarene fra mocken servert videre etter at
    # leverandøren ble byttet, og kortet sa Foundry mens tallene fortsatt var mock.
    rk = f"score:{konf.ki_leverandor}:{beslutning['id']}:{alternativ['id']}"
    bufret = lager.hent("provenans", pk, rk)
    if bufret and bufret.get("svar"):
        return dict(bufret["svar"]), str(bufret.get("deployment") or "")
    sporsmal = SPORSMAL.get(beslutning.get("type", "middag"), STANDARD_SPORSMAL)
    try:
        svar = klient.vurder(_tilstand(innhold, beslutning, alternativ, forhold), sporsmal)
    except ModellFeil as feil:
        bruk.registrer(lager, dato, "modell", ok=False, feil=str(feil)[:200],
                       modell=konf.foundry_deployment, beslutning=beslutning["id"])
        return None, ""
    bruk.registrer(lager, dato, "modell", ok=True, varighet_ms=int(svar.varighet_s * 1000),
                   inn_tokens=svar.input_tokens, ut_tokens=svar.output_tokens,
                   modell=svar.modell, beslutning=beslutning["id"])
    lager.sett("provenans", pk, rk, {"svar": svar.sannsynligheter, "deployment": svar.modell,
                                     "sett": konfig_modul.naa().isoformat(timespec="seconds")})
    return dict(svar.sannsynligheter), svar.modell


def _datakoblinger(alternativ: dict, forhold: dict) -> list[dict]:
    ut: list[dict] = []
    for kobling in alternativ.get("datakobling") or []:
        forhold_ = forhold.get(kobling.get("tjeneste"))
        if forhold_ and forhold_.ok:
            ut.append(provenans.datakilde(forhold_.tjeneste, forhold_.verdi, forhold_.enhet,
                                          forhold_.sett, kobling.get("effekt", "")))
    return ut


def _merknad(alternativ: dict, forhold: dict) -> str | None:
    mangler = []
    for kobling in alternativ.get("datakobling") or []:
        forhold_ = forhold.get(kobling.get("tjeneste"))
        if not forhold_ or not forhold_.ok:
            mangler.append(kobling.get("tjeneste", ""))
    if mangler:
        return "Ukjent: " + ", ".join(sorted(set(mangler))) + " svarte ikke. Grenen er skrevet på forhånd."
    return None


def _avviste_provenans(avviste, alle_alternativer: list[dict], husstand: dict,
                        beslutning_id: str, dag_dato: str) -> list[dict]:
    """Også det som ble valgt bort skal kunne inspiseres: hvilken regel, og hvilken verdi."""
    ut = []
    for avvist in avviste:
        original = next((o for o in alle_alternativer if o["id"] == avvist.id), {})
        aarsaker: list[dict | None] = []
        if avvist.regel == "H01":
            egne = {a.lower() for a in original.get("allergener") or []}
            husets = {a.lower() for a in husstand.get("allergi") or []}
            for allergen in sorted(egne & husets):
                kilde = data_modul.allergen_kilde(allergen)
                if kilde.ok:
                    aarsaker.append(provenans.datakilde("matvaretabellen", kilde.verdi, "", kilde.sett,
                                                        "retten kan ikke serveres i dette huset", "H01"))
        tekst = avvist.grunn
        if tekst.startswith(avvist.regel + ": "):
            tekst = tekst[len(avvist.regel) + 2:]
        aarsaker.append({"kind": "rule", "rule": avvist.regel, "text": tekst})
        ut.append({"id": avvist.id, "tekst": avvist.tekst, "grunn": avvist.grunn, "regel": avvist.regel,
                   "provenans": provenans.record(f"{dag_dato}-{beslutning_id}", avvist.id, aarsaker)})
    return ut


def _forrige_retning(lager: Lager, dato: date) -> str | None:
    """Hva kvelden før endte med. Stemmevrier henger sammen med den, ikke med tilfeldigheter."""
    status = lager.hent(stemmer.DAGSSTATUS, (dato - timedelta(days=1)).isoformat(), "vinner")
    return (status or {}).get("retning")


def _velg_vri(dato: date, dag, forhold: dict, lager: Lager) -> dict | None:
    try:
        return vrier.velg(dato, dag.nr, forhold=forhold, forrige_retning=_forrige_retning(lager, dato),
                          lager=lager)
    except Exception:  # en vri skal aldri stoppe kvelden
        logging.getLogger(__name__).warning("Kunne ikke velge vri for %s", dato.isoformat(), exc_info=True)
        return None


def _vri_bevis(vri: dict, forhold: dict) -> list[dict]:
    """Den nøyaktige verdien som utløste vrien, når det var en verdi som utløste den."""
    utloser = vri.get("utloser") or {}
    if utloser.get("type") != "data":
        return []
    opplysning = (forhold or {}).get(utloser.get("tjeneste"))
    if opplysning is None or not getattr(opplysning, "ok", False):
        return []
    effekt = ""
    for kobling in (vri.get("virkning") or {}).get("datakobling") or []:
        if kobling.get("tjeneste") == utloser.get("tjeneste"):
            effekt = kobling.get("effekt", "")
    record = provenans.datakilde(utloser["tjeneste"], opplysning.verdi, getattr(opplysning, "enhet", ""),
                                 getattr(opplysning, "sett", ""), effekt)
    return [record] if record else []


def _neste(dag, konf, naa) -> dict | None:
    """Kvelden etter, og om stemmevinduet for den står åpent nå. Siste kveld har ingen neste.

    Etter tellingen klokka 18:30 er det denne kvelden som kan stemmes, så siden må kunne peke på
    den uten at noen regner datoer selv.
    """
    for rad in dager_modul.alle():
        if rad["dato"] > dag.dato.isoformat():
            dato = date.fromisoformat(rad["dato"])
            return {"dato": rad["dato"], "nr": int(rad["nr"]), "navn": rad["dag"],
                    "tittel": rad["tittel"],
                    "apen": stemmer.er_aapen(konf, dato, naa),
                    "aapner_kl": konf.stemmer_telles, "talt_kl": konf.stemmer_telles,
                    # Teaseren leses ut av den kveldens eget innhold, ikke skrevet for hånd.
                    "teaser": teaser.for_dagen(dag.dato)}
    return None


def lag_dagen(dato: date, konf=None, klient: Beslutningsklient | None = None,
              lager: Lager | None = None, naa=None) -> dict:
    konf = konf or konfig_modul.fra_miljo()
    klient = klient or lag_klient(konf)
    lager = lager or lag_lager(konf)
    naa = naa or konfig_modul.naa()
    dag = dager_modul.dagens(dato)
    innhold = dag.innhold
    husstand = innhold.get("husstand") or {}
    forhold = data_modul.hent_forhold(innhold, konf, lager=lager, dato=dato)
    vri = _velg_vri(dato, dag, forhold, lager)
    # Vrien er kveldens vendepunkt, og den slår inn klokka 18:00. Før det sier siden bare når den
    # kommer: en vri som ligger åpen fra morgenen er ikke en vri, den er en opplysning.
    vri_slatt = bool(vri) and naa >= konfig_modul.klokke(dato, konf.vri_klokke)

    # Leverandør og deployment står ikke her: dette er det besøkende kan hente. De samme
    # opplysningene ligger i admin-svaret, der de er beviset på hvilken motor som svarte.
    motor = {"modus": "husregler", "merknad": ""}
    brukt_modell = False
    brukt_husvekt = False

    beslutninger = []
    for beslutning in innhold.get("beslutninger") or []:
        godkjente, avviste = husregler.vurder(beslutning.get("alternativer") or [], husstand)
        talt = stemmer.er_talt(konf, dato, naa)
        telling = stemmer.telling(lager, dato, beslutning["id"], beslutning.get("alternativer") or [], konf) if talt else None
        alternativer = []
        for alternativ in godkjente:
            svar, deployment = _scor(lager, klient, dato, innhold, beslutning, alternativ, forhold, konf)
            aarsaker: list[dict | None] = list(_datakoblinger(alternativ, forhold))
            sporsmal = SPORSMAL.get(beslutning.get("type", "middag"), STANDARD_SPORSMAL)
            if svar:
                brukt_modell = True
                for navn, spm in sporsmal.items():
                    if navn in svar:
                        aarsaker.append(provenans.modellarsak(spm["instructions"], spm["type"], svar[navn],
                                                              deployment or konf.foundry_deployment,
                                                              spm.get("criteria") if isinstance(spm.get("criteria"), list) else None))
                vekt = None
            else:
                brukt_husvekt = True
                vekt = husregler.husvekt(alternativ, husstand,
                                         {"gjest_sein": bool(alternativ.get("reise"))})
                aarsaker.append({"kind": "house", "version": husregler.HUSVEKTER_VERSJON, "weight": vekt})
            if telling and telling["antall"]:
                antall = telling["fordeling_antall"].get(alternativ["id"], 0)
                aarsaker.append(provenans.folkearsak(antall, telling["fordeling"].get(alternativ["id"], 0.0),
                                                     stemmer.dybde(lager, dato, alternativ.get("retning", alternativ["id"]),
                                                                   dager_modul.alle())))
            record = provenans.record(f"{dag.dato.isoformat()}-{beslutning['id']}", alternativ["id"],
                                      aarsaker, _merknad(alternativ, forhold))
            alternativer.append({
                "id": alternativ["id"],
                "tekst": alternativ["tekst"],
                "konsekvens": alternativ.get("konsekvens", ""),
                "retning": alternativ.get("retning", alternativ["id"]),
                "provenans": record,
            })
        beslutninger.append({
            "id": beslutning["id"],
            "tittel": beslutning["tittel"],
            "sporsmal": beslutning.get("sporsmal", ""),
            "alternativer": alternativer,
            "avvist": _avviste_provenans(avviste, beslutning.get("alternativer") or [], husstand,
                                          beslutning["id"], dag.dato.isoformat()),
            "stemmer": {
                "status": ("stengt" if kontroll.stengt(lager, dato)
                           else ("talt" if talt else ("aapen" if stemmer.er_aapen(konf, dato, naa) else "skjult"))),
                # Vinduet åpner når kvelden før er talt, og stenger når denne kvelden telles.
                "aapner_kl": konf.stemmer_telles,
                "aapner": stemmer.vindu(konf, dato)[0].isoformat(timespec="minutes"),
                "talt_kl": konf.stemmer_telles,
                "antall": telling["antall"] if telling else None,
                "fordeling": telling["fordeling"] if telling else None,
                "retninger": telling["retninger"] if telling else None,
            },
        })

    if brukt_modell and brukt_husvekt:
        motor["modus"] = "blandet"
        motor["merknad"] = "Noen valg er scoret av modellen, andre av husvekten. Kortet sier hvilken."
    elif brukt_modell:
        motor["modus"] = "modell"
    else:
        motor["merknad"] = "Modellen svarte ikke. Husvekten avgjorde, og kortet sier det."

    return {
        "dato": dag.dato.isoformat(),
        "partisjon": dato.isoformat(),
        "dag": {"nr": dag.nr, "navn": dag.navn, "tittel": dag.tittel},
        "prove": dag.prove,
        "scene": innhold.get("scene") or {},
        "forhold": [f.som_json() for f in forhold.values()],
        "beslutninger": beslutninger,
        "vri": ({**vrier.som_json(vri), "bevis": _vri_bevis(vri, forhold),
                 "status": "slatt_inn", "klokke": konf.vri_klokke}
                if (vri and vri_slatt) else None),
        "vri_status": {"status": ("ingen" if not vri else ("slatt_inn" if vri_slatt else "venter")),
                       "klokke": konf.vri_klokke},
        # Prøvedagen står utenfor serien: da finnes det ingen «i morgen» å love noe om.
        "neste": None if dag.prove else _neste(dag, konf, naa),
        "motor": motor,
    }
