// Parametere for produksjon. Ingen hemmeligheter her: spillet bruker bare administrert identitet.
using 'main.bicep'

param prefiks = 'spill'
param miljo = 'prod'
param pythonVersjon = '3.12'
param instansMinneMB = 512
param maksInstanser = 10

// Kontaktadresse i User-Agent mot MET, Entur og SSB.
param kontakt = 'salnikov@gmail.com'

// Spillet svarer på begge: middagskos.no og www.middagskos.no. Malen eier begge domenene og
// CORS-opphavene, så de ikke legges inn for hånd på funksjonsappen.
param egetDomene = 'middagskos.no'
param egetDomeneMedWww = true

// Static Web Appen som nettsiden publiseres til. Malen oppretter ingen ny: abonnementet er over
// Free-taket paa 10 apper per abonnement. Se docs/DRIFT.md.
param nettsideNavn = 'pozitiv-swa'

// Den eksisterende Foundry-kontoen i rg-middagskos, og deploymenten som allerede finnes.
// Spillet oppretter ingen ny ressurs og ingen ny deployment.
param foundryKontoNavn = 'proj-middagskos-resource'
param foundryDeployment = 'dep-decision-1'

// 'azure' er satt 28.12.2026 og er det som gjelder i produksjon. Står det 'mock' her, ruller neste
// utrulling appen tilbake til mock uten at noen ser det i what-if annet enn som en endring i app-innstillingene.
param kiLeverandor = 'azure'

// E-post: den delte ACS-tjenesten i samme ressursgruppe, ingen egen ressurs.
param epostTjeneste = 'middagskos-prod-kommunikasjon'
param epostAvsender = 'middager@epost.middagskos.no'
// 18:45: brevet sier hva vrien ble og hvordan det gikk, så det går ut etter tellingen klokka 18:30.
param epostPaminnelse = '18:45'
param vriKlokke = '18:00'
param nettsted = 'https://middagskos.no'
