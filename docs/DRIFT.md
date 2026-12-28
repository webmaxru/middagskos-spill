# Drift

## Det bare Maxim kan gjøre, i denne rekkefølgen

1. **Federert legitimasjon for det nye repoet.** App-registreringen `middagskos-github` har i dag en
   legitimasjon for `webmaxru/middagskos`. Legg til en ny, og la den gamle stå:
   Azure Portal, App registrations, `middagskos-github`, Certificates and secrets, Federated credentials,
   Add credential, scenario **GitHub Actions deploying Azure resources**.
   Organization `webmaxru`, repository `middagskos-spill`, entity type **Environment**, environment `produksjon`,
   name `github-middagskos-spill`. Uten denne dør første deploy på innlogging, og det ser ut som kodefeil.
2. **Miljøet `produksjon` i `webmaxru/middagskos-spill`** med de samme navnene som verktøyet bruker:
   secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_STATIC_WEB_APPS_API_TOKEN`;
   variabler `SPILL_RESSURSGRUPPE` (`rg-middagskos`), `SPILL_FUNKSJONSAPP`, `SPILL_API_URL`, `SPILL_NETTSIDE_URL`.
   De tre første hemmelighetene er de samme verdiene som i det gamle miljøet. SWA-tokenet er nytt og hentes
   fra `pozitiv-swa` etter at infrastrukturen er rullet ut: `az staticwebapp secrets list -n pozitiv-swa
   -g rg-middagskos --query properties.apiKey -o tsv`. Steg 2-skriptet gjør det selv.
3. **Actions, General, Workflow permissions:** allow GitHub Actions to create and approve pull requests.
   apply-patch-arbeidsflyten trenger det for å åpne PR-en.
4. **Infrastruktur først.** Kjør `Infrastruktur` med `modus=create`. Vil du se endringene først, kjør
   `what-if` i stedet: den går grønn uten å lage noe, og det står i oppsummeringen hva den gjorde. Det
   oppretter spillets lagring, plan, funksjonsapp og identitet, og rolletildelingen på Foundry, ikke noe
   annet. Det oppretter ingen Static Web App; nettsiden publiseres til den som finnes (se under). Deretter
   fyller du inn `SPILL_FUNKSJONSAPP`, `SPILL_API_URL` og `SPILL_NETTSIDE_URL` fra utdataene, og
   SWA-tokenet fra `pozitiv-swa`.
5. **Første pipeline:** `CI/CD` på main. Den kjører tester, deployer API, deployer nettsiden og sjekker
   `/api/helse` og at nettsiden viser riktig commit. Har den kjørt før infrastrukturen og variablene
   fantes, kjør den på nytt etter steg 4; den stopper på første steg som mangler noe.

Ingen av stegene krever en hemmelighet i repoet, og ingen av dem oppretter e-postressurser.

## Domenet middagskos.no

Spillet skal bo på `middagskos.no`, men domenet er i dag verktøyets. Rekkefølgen som ikke slukker noen av sidene:

1. Verktøyet flyttes til `velg.middagskos.no`: nytt custom domain på verktøyets Static Web App, DNS-post i
   Cloudflare, og først når det svarer, oppdateres verktøyets egne lenker og e-postmaler.
2. Deretter fjernes apex og `www` fra verktøyets Static Web App, og `pozitiv-swa` tar dem.
3. Til slutt settes `egetDomene = 'middagskos.no'` i `infra/main.bicepparam` og infrastrukturen rulles ut på nytt.

Rekkefølgen betyr noe: legges apex på spillet før verktøyet har fått subdomenet, mister verktøyet adressen
sin, og e-postlenkene i mandagsbrevet peker på feil sted. Domenearbeidet gjøres i den andre oppgaven
(`velg.middagskos.no`), ikke her.

## Nettsiden: pozitiv-swa

Abonnementet har flere Static Web Apper på Free-planen enn Microsofts tak på 10 per abonnement
(https://learn.microsoft.com/en-us/azure/static-web-apps/quotas), så en ny app kan ikke opprettes:
utrullingen stopper på `InvalidSkuName`. Malen oppretter derfor ingen Static Web App, og publiserer i
stedet til `pozitiv-swa`, som er flyttet til `rg-middagskos`. Appen beholder navnet og standardadressen
sin; `az staticwebapp show -n pozitiv-swa -g rg-middagskos --query defaultHostname -o tsv` gir den.
Egne domener settes på samme app som før, gjennom `egetDomene` i `infra/main.bicepparam`.

Publiseringen skjer med deployment-tokenet, ikke ved å koble appen til repoet, fordi det er token-veien
som er pålitelig. Tokenet hentes med `az staticwebapp secrets list -n pozitiv-swa -g rg-middagskos
--query properties.apiKey -o tsv` og lagres som hemmeligheten `AZURE_STATIC_WEB_APPS_API_TOKEN`. Skal
spillet en gang ha en egen app, krever det en ledig Free-plass i abonnementet eller Standard-planen.

## Grenser

- Modellen: kall bare fra serveren, med administrert identitet, og med et hardt dagstak i koden.
- Data: én henting per tjeneste per time, bufret, med tjenestenes egne cache-hoder respektert.
- Stemmer: én per nettleser per beslutning, idempotensnøkkel på hver skriving, tellingen låst til 18:30.
- Kostnad: et helt spill koster cent i modelltokens. Det som kan koste penger er feil i en løkke, derfor taket.
