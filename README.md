# middagskos

*Bordet er dekt. Nokon har sett fram ein tallerken for mykje.*

Ni familiemiddager i påskeuka 2027, fra palmesøndag 21. mars til andre påskedag 29. mars.
Hver kveld stilles bordet, og tre valg er åpne: hva som serveres, hvem som sitter hvor, og hva som blir sagt.
Alle kan stemme uten konto. Stemmene er skjult til 18:30, da publiseres fordelingen og retningen, og middagen skrives fra den.

Det som gjør dette til noe annet enn en serie: hvert alternativ viser hvorfor det står der.
Hold musa over eller trykk på «Hvorfor?», og kortet åpner seg i tre linjer: dataverdien med tidsstempelet,
modellens spørsmål med sannsynligheten, og stemmetallet så langt. Ingenting er skrevet for hånd i ettertid.

## Det som er bygget nå (første slice)

- Ni dager med datoer og titler i `api/spill/innhold/dager.json`, og dag 1 ferdig skrevet med tre beslutninger.
- Motoren: harde husregler i kode, deretter scoring med Microsoft-Decision-1.1 i Foundry, med en publisert
  husvekt som fallback når modellen ikke svarer.
- Provenansen: hvert alternativ bærer en cause-record med dataverdi og tidsstempel, modellspørsmål og
  sannsynlighet, og stemmetall. Reglene for hva som er lov å vise står i `api/spill/provenans.py`.
- Stemmer: én stemme per nettleser per beslutning, låst med nonce og hash før telling, skjult til 18:30.
- Infrastruktur som eget prefiks (`spill`) i samme ressursgruppe som middagskos-verktøyet, med egen
  lagringskonto, egen funksjonsapp og egen Static Web App. Ingen e-postressurser, ingen ny modell-deployment.
- Nettsiden: `web/`, med scenen, tre beslutningskort og provenanskortet på hover og trykk.
- Teaseren for i morgen, lest ut av den kveldens egne data og vrier: det kan bli dette eller det,
  det kan ikke bli det, og det avhenger av været, prisen eller ferja.

## Kjøre lokalt

```bash
python3 -m pytest -q api/tests          # ingen nett, ingen Azure
```

API-et kan kjøres uten Azure med minnelager og mock-modell:

```bash
cd api && SPILL_KI_LEVERANDOR=mock python3 -m spill.serv   # eller func start med Azure Functions Core Tools
```

## Struktur

```
api/            Azure Functions (Python v2), HTTP-API og timer for forberedelse
api/spill/      motoren: husregler, datahenting, modellklient, provenans, stemmer
api/spill/innhold/  dagene, som data
web/            statisk nettside
infra/          Bicep for prefikset spill i rg-middagskos
ci/             arbeidsflytene, klar til å limes inn i .github/workflows/
docs/           arkitektur og drift
```

Arbeidsflytene ligger i `ci/` fordi apply-patch-actions i dette repoet nekter patcher som rører
`.github/workflows/`. Se `ci/LES-MEG.md`.

## Dokumentene bak

Fem dokumenter fra desember 2026 beskriver formen, og denne koden følger dem:
planen (`middagskos-2027-plan`), beslutningsmotoren (`middagskos-2027-decision-engine`),
tjenestedossieret (`middagskos-2027-api-dossier`), arkiv- og gjenbruksnotatet
(`middagskos-2027-archive-and-reuse`) og kildene (`middagskos-2027-sources`).
De ligger i prosjektarkivet, ikke i dette repoet.

## Grensesnittet mot verktøyet

Verktøyet middagskos (middagsvelgeren) blir liggende i `webmaxru/middagskos` og flytter til
`velg.middagskos.no`. Spillet tar `middagskos.no` når DNS og domenet er flyttet.
Rekkefølgen står i `docs/DRIFT.md`. Inntil da kjører spillet på sin egen azurestaticapps-adresse.
