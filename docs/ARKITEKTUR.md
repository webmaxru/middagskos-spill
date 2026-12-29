# Arkitektur

Spillet er en egen app med eget prefiks i den samme ressursgruppen som middagsvelgeren.
Det deler modellen, ikke infrastrukturen.

## Dette eier spillet

| Ressurs | Navn (prefiks `spill`) | Merknad |
| --- | --- | --- |
| Lagringskonto | `spillprod<suffiks>` | Blob for innhold og pakke, tabeller for stemmer og provenans |
| Administrert identitet | `spill-prod-id` | Brukes av funksjonsappen, ingen nøkler |
| Funksjonsapp | `spill-prod-api-<suffiks>` | Flex Consumption, Python 3.12, 512 MB, maks 10 instanser |
| Static Web App | `pozitiv-swa` (fra før) | Publiseres med deployment-token; malen oppretter ingen app |
| Tabeller | `stemmer`, `provenans`, `idempotens`, `dagsstatus` | Egne tabeller, ikke verktøyets |

## Dette deles, og dette skal ikke dupliseres

- **Microsoft-Decision-1.1 i Foundry** brukes gjennom den eksisterende deploymenten `dep-decision-1` på
  `proj-middagskos-resource.services.ai.azure.com`. Ingen ny Foundry-ressurs og ingen ny deployment.
  Spillets identitet får rollen Cognitive Services User på den ene Foundry-ressursen, det er spillets
  egen rolletildeling og den gir ikke tilgang til noe annet.
- **E-post dupliseres ikke.** Verktøyet har ACS Email på `epost.middagskos.no` med egen tabell og egen
  rolletildeling. Spillet oppretter ingen ACS-ressurs, ingen avsenderdomene, ingen e-posttabell og ingen
  Communication and Email Service Owner-tildeling. Kveldsvarselet er ikke i denne slicen, og når det kommer
  skal det gå gjennom verktøyets eksisterende avsender med egen samtykkeliste, ikke gjennom en ny ressurs.
- **Ressursgruppen** er `rg-middagskos`. Budsjettvarsel, Log Analytics og Key Vault eies av verktøyet;
  spillet lager ikke flere av dem i denne slicen.

## Motoren

1. **Hele dagen, stemmen.** Vinduet for en kveld åpner når kvelden før er talt, og stenger når kvelden
   selv telles. Det finnes ikke et tidsrom uten en kveld å stemme i. Én stemme per nettleser per
   beslutning, låst med nonce og hash.
2. **15:30, bordet dekkes.** Datahentingen kjører, husreglene filtrerer kandidatene, modellen scorer de
   som er igjen, og provenansen skrives før noen ser alternativene.
3. **18:00, vrien.** Kveldens vri slår inn, og vises med verdien som utløste den. Før det sier siden
   bare når den kommer.
4. **18:30, tellingen.** Fordeling, retning og dybde publiseres, også taperne. Brevet om kvelden går ut,
   og vinduet for neste kveld åpner i samme sekund.
5. **19:00, middagen.** Kapitlet er skrevet på forhånd og betinget på vinneren, modellens bånd og dagens datafakta.

Modellen svarer på typede spørsmål (`noul`, `score`, `choice`) og gir sannsynligheter, ikke prosa.
Kapitlene skrives av et menneske. Modellen velger ikke teksten.

## Husregler og husvekt

Husreglene er harde og kjører før modellen: allergen, budsjett og om gjesten kan komme seg hjem.
Det som står igjen scorers av modellen. Svarer den ikke, eller gir den en flat fordeling, brukes husvekten:
en liten, publisert og versjonert tabell (`api/spill/husregler.py`). Da sier kortet at husvekten avgjorde.

## Fallbacks

Hver tjeneste har en skrevet gren, ikke en feilside. Er MET nede, blir det ikke grilling. Er Entur nede,
kommer ikke gjesten, og den tomme stolen får en mening. Er SSB nede, kuttes kvitteringsscenen eller et
bufret tall brukes med datoen sin. Kortet viser «Ukjent» når verdien mangler, aldri et påfunn.

## Personvern

Modellen kalles bare fra serveren med administrert identitet. Fritekst fra lesere tolkes og kastes,
bare det strukturerte valget beholdes. Stemmer lagres mot en hashet lokal identitet, ikke en person.
Kjøkkenbenken viser årsaker, aldri personopplysninger.
