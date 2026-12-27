// Parametere for produksjon. Ingen hemmeligheter her: spillet bruker bare administrert identitet.
using 'main.bicep'

param prefiks = 'spill'
param miljo = 'prod'
param pythonVersjon = '3.12'
param instansMinneMB = 512
param maksInstanser = 10

// Kontaktadresse i User-Agent mot MET, Entur og SSB.
param kontakt = 'salnikov@gmail.com'

// Tomt til verktøyet har flyttet til velg.middagskos.no og DNS er klart (docs/DRIFT.md).
param egetDomene = ''

// Static Web Appen som nettsiden publiseres til. Malen oppretter ingen ny: abonnementet er over
// Free-taket paa 10 apper per abonnement. Se docs/DRIFT.md.
param nettsideNavn = 'pozitiv-swa'

// Den eksisterende Foundry-kontoen i rg-middagskos, og deploymenten som allerede finnes.
// Spillet oppretter ingen ny ressurs og ingen ny deployment.
param foundryKontoNavn = 'proj-middagskos-resource'
param foundryDeployment = 'dep-decision-1'

// Sett til 'azure' når rolletildelingen på Foundry er på plass. 'mock' svarer uten nett.
param kiLeverandor = 'mock'
