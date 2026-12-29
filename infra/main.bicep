// middagskos-spillet: egne ressurser med prefikset «spill» i den samme ressursgruppen som
// middagsvelgeren (rg-middagskos).
//
// Prinsipp: spillet eier sin egen lagring og sin egen funksjonsapp, publiserer nettsiden til den
// eksisterende Static Web App-en, og deler bare modellen. Det opprettes ingen e-postressurs, ingen
// Foundry-ressurs, ingen ny modell-deployment, ingen Log Analytics-arbeidsflate og ingen Key Vault
// her. Se docs/ARKITEKTUR.md.

targetScope = 'resourceGroup'

// ---------------------------------------------------------------- parametere

@description('Kort prefiks for ressursnavn (små bokstaver og tall). Skillernavn fra verktøyet.')
@minLength(3)
@maxLength(11)
param prefiks string = 'spill'

@description('Miljø, f.eks. prod eller test. Inngår i navnene.')
@allowed([ 'prod', 'test', 'dev' ])
param miljo string = 'prod'

@description('Region for backend og lagring.')
param lokasjon string = resourceGroup().location

@description('Python-versjon for funksjonsappen.')
@allowed([ '3.11', '3.12', '3.13' ])
param pythonVersjon string = '3.12'

@description('Minne per instans i MB.')
@allowed([ 512, 2048, 4096 ])
param instansMinneMB int = 512

@description('Maks antall on-demand-instanser. Lavt tak er en kostnadsbrems.')
@minValue(1)
@maxValue(100)
param maksInstanser int = 10

@description('Kontaktadresse som sendes i User-Agent mot MET, Entur og SSB.')
param kontakt string = ''

@description('Den delte ACS-tjenesten i samme ressursgruppe. Spillet oppretter ingen egen e-postressurs.')
param epostTjeneste string = 'middagskos-prod-kommunikasjon'

@description('Verifisert avsenderadresse på den delte tjenesten.')
param epostAvsender string = 'middager@epost.middagskos.no'

@description('Når brevet om kvelden går ut. 18:45, etter at stemmene er talt 18:30, fordi brevet sier hva vrien ble og hvordan det gikk.')
param epostPaminnelse string = '18:45'

@description('Når kveldens vri slår inn. Før det sier siden bare når den kommer.')
param vriKlokke string = '18:00'

@description('Adressen spilleren bruker i lenker i e-posten.')
param nettsted string = 'https://middagskos.no'

@description('Adressen API-et svarer på, med /api, slik den står i bekreft- og avmeldingslenkene. Tom = funksjonsappens eget vertsnavn, WEBSITE_HOSTNAME.')
param apiBase string = ''

@description('Eget domene for nettsiden, f.eks. «middagskos.no». Begge domenene under lages når den er satt.')
param egetDomene string = ''

@description('Koble også www.<egetDomene> til nettsiden. Slå av når egetDomene er et underdomene uten www.')
param egetDomeneMedWww bool = true

@description('Eksisterende Static Web App som nettsiden publiseres til. Malen oppretter ingen ny.')
param nettsideNavn string = 'pozitiv-swa'

@description('Navnet på den eksisterende Foundry-kontoen i samme ressursgruppe. Tomt = ingen deling.')
param foundryKontoNavn string = 'proj-middagskos-resource'

@description('Deploymenten av Microsoft-Decision-1.1 som spillet scorer med. Ny deployment opprettes ikke.')
param foundryDeployment string = 'dep-decision-1'

@description('azure bruker Foundry med administrert identitet. mock svarer uten nett (bare for test).')
@allowed([ 'azure', 'mock' ])
param kiLeverandor string = 'mock'

@description('Ekstra tillatte CORS-opphav.')
param ekstraCorsOpphav array = []

param tagger object = {
  prosjekt: 'middagskos-spill'
  miljo: miljo
}

// ---------------------------------------------------------------- navn og roller

var suffiks = uniqueString(subscription().id, resourceGroup().id, prefiks, miljo)
var navnBase = '${prefiks}-${miljo}'
var lagringNavn = take(toLower(replace('${prefiks}${miljo}${suffiks}', '-', '')), 24)
var funksjonNavn = '${navnBase}-api-${take(suffiks, 6)}'
var deployContainer = 'app-pakke'
var innholdContainer = 'innhold'

var rolle = {
  blobDataOwner: 'b7e6dc6d-f1e8-4753-8033-0f276bb0955b'
  tableDataContributor: '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3'
  cognitiveServicesUser: 'a97b65f3-24c7-4388-baec-2e87135dc908'
  // Innebygd «Communication and Email Service Owner», avgrenset til den delte ACS-tjenesten.
  epostEier: '09976791-48a7-449e-bb21-39d1a415f350'
}

// ---------------------------------------------------------------- identitet

resource identitet 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${navnBase}-id'
  location: lokasjon
  tags: tagger
}

// ---------------------------------------------------------------- lagring

resource lagring 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  #disable-next-line BCP334
  name: lagringNavn
  location: lokasjon
  tags: tagger
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    accessTier: 'Hot'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    defaultToOAuthAuthentication: true
    publicNetworkAccess: 'Enabled'
  }
}

resource blobTjeneste 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: lagring
  name: 'default'
  properties: { deleteRetentionPolicy: { enabled: true, days: 7 } }
}

resource deployBeholder 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobTjeneste
  name: deployContainer
}

resource innholdBeholder 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobTjeneste
  name: innholdContainer
}

resource tabellTjeneste 'Microsoft.Storage/storageAccounts/tableServices@2023-05-01' = {
  parent: lagring
  name: 'default'
}

resource tabellStemmer 'Microsoft.Storage/storageAccounts/tableServices/tables@2023-05-01' = {
  parent: tabellTjeneste
  name: 'stemmer'
}

resource tabellProvenans 'Microsoft.Storage/storageAccounts/tableServices/tables@2023-05-01' = {
  parent: tabellTjeneste
  name: 'provenans'
}

resource tabellIdempotens 'Microsoft.Storage/storageAccounts/tableServices/tables@2023-05-01' = {
  parent: tabellTjeneste
  name: 'idempotens'
}

resource tabellDagsstatus 'Microsoft.Storage/storageAccounts/tableServices/tables@2023-05-01' = {
  parent: tabellTjeneste
  name: 'dagsstatus'
}

// Tabellene under ble opprettet av koden ved første skriving, og «paameldinger» ble glemt: en
// påmelding med gyldig adresse svarte 500 fordi tabellen ikke fantes. Koden sikrer dem nå selv,
// men de står her også, så et nytt miljø er ferdig fra start uten å vente på en forespørsel.
// api/tests/test_tabeller.py holder listen lik den koden bruker.
resource tabellBruk 'Microsoft.Storage/storageAccounts/tableServices/tables@2023-05-01' = {
  parent: tabellTjeneste
  name: 'bruk'
}

resource tabellVrier 'Microsoft.Storage/storageAccounts/tableServices/tables@2023-05-01' = {
  parent: tabellTjeneste
  name: 'vrier'
}

resource tabellKontroll 'Microsoft.Storage/storageAccounts/tableServices/tables@2023-05-01' = {
  parent: tabellTjeneste
  name: 'kontroll'
}

resource tabellPaameldinger 'Microsoft.Storage/storageAccounts/tableServices/tables@2023-05-01' = {
  parent: tabellTjeneste
  name: 'paameldinger'
}

// ---------------------------------------------------------------- rolletildelinger

resource rolleBlob 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: lagring
  name: guid(lagring.id, identitet.id, rolle.blobDataOwner)
  properties: {
    principalId: identitet.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', rolle.blobDataOwner)
  }
}

resource rolleTabell 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: lagring
  name: guid(lagring.id, identitet.id, rolle.tableDataContributor)
  properties: {
    principalId: identitet.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', rolle.tableDataContributor)
  }
}

// Spillets egen tildeling på den delte modellen. Den gir bare rett til å kalle Foundry,
// ikke til noe annet i ressursgruppen.
resource foundry 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = if (!empty(foundryKontoNavn)) {
  name: foundryKontoNavn
}

resource rolleModell 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(foundryKontoNavn)) {
  scope: foundry
  name: guid(foundry.id, identitet.id, rolle.cognitiveServicesUser)
  properties: {
    principalId: identitet.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', rolle.cognitiveServicesUser)
  }
}

// Den delte e-posttjenesten. Spillet oppretter ingenting, det får bare lov til å sende.
resource kommunikasjon 'Microsoft.Communication/communicationServices@2023-03-31' existing = if (!empty(epostTjeneste)) {
  name: epostTjeneste
}

resource rolleEpost 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(epostTjeneste)) {
  scope: kommunikasjon
  name: guid(kommunikasjon.id, identitet.id, rolle.epostEier)
  properties: {
    principalId: identitet.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', rolle.epostEier)
  }
}

// ---------------------------------------------------------------- Static Web App

// Abonnementet har flere Static Web Apper paa Free-planen enn taket paa 10 per abonnement, saa en ny
// app kan ikke opprettes her; utrullingen stopper paa InvalidSkuName. Nettsiden publiseres derfor til
// en app som finnes fra for, med deployment-tokenet sitt (AZURE_STATIC_WEB_APPS_API_TOKEN).
// Se docs/DRIFT.md.
resource frontend 'Microsoft.Web/staticSites@2024-04-01' existing = {
  name: nettsideNavn
}

// Eget domene settes først når verktøyet har flyttet til velg.middagskos.no (docs/DRIFT.md).
// Begge domenene nettsiden faktisk svarer på deklareres her, ikke bare det ene. En inkrementell utrulling
// fjerner det den ikke kjenner, så et domene som bare er lagt inn for hånd ville forsvunnet ved neste kjøring.
// www valideres med CNAME, rotdomenet med TXT-posten _dnsauth.
resource domeneWww 'Microsoft.Web/staticSites/customDomains@2024-04-01' = if (!empty(egetDomene) && egetDomeneMedWww) {
  parent: frontend
  name: 'www.${egetDomene}'
  properties: { validationMethod: 'cname-delegation' }
}

resource domeneApex 'Microsoft.Web/staticSites/customDomains@2024-04-01' = if (!empty(egetDomene)) {
  parent: frontend
  name: egetDomene
  properties: { validationMethod: 'dns-txt-token' }
  dependsOn: egetDomeneMedWww ? [ domeneWww ] : [] // SWA tar ett domene om gangen
}

// CORS-opphavene utledes av samme verdi, så de ikke må legges inn for hånd på funksjonsappen.
var domeneOpphav = empty(egetDomene) ? [] : (egetDomeneMedWww ? [ 'https://${egetDomene}', 'https://www.${egetDomene}' ] : [ 'https://${egetDomene}' ])

// ---------------------------------------------------------------- Functions Flex Consumption

resource plan 'Microsoft.Web/serverfarms@2024-04-01' = {
  name: '${navnBase}-plan'
  location: lokasjon
  tags: tagger
  kind: 'functionapp'
  sku: { name: 'FC1', tier: 'FlexConsumption' }
  properties: { reserved: true }
}

// Hele listen av app-innstillinger på funksjonsappen. En utrulling skriver denne listen som hele
// listen, så alt som bare er satt for hånd forsvinner ved neste kjøring: nye innstillinger skal inn
// her. To innstillinger er hemmeligheter og står med vilje ikke her, SPILL_ADMIN_NOKKEL og
// SPILL_EPOST_HEMMELIGHET. De settes av Infrastruktur-arbeidsflyten etter utrullingen, fra
// GitHub-secrets, slik at verdiene aldri havner i utrullingshistorikken. Se docs/DRIFT.md.
var appInnstillinger = [
  { name: 'AzureWebJobsStorage__accountName', value: lagring.name }
  { name: 'AzureWebJobsStorage__credential', value: 'managedidentity' }
  { name: 'AzureWebJobsStorage__clientId', value: identitet.properties.clientId }
  { name: 'AZURE_CLIENT_ID', value: identitet.properties.clientId }
  { name: 'SPILL_LAGRING_KONTO', value: lagring.name }
  { name: 'SPILL_KI_LEVERANDOR', value: kiLeverandor }
  { name: 'SPILL_FOUNDRY_ENDPOINT', value: empty(foundryKontoNavn) ? '' : 'https://${foundryKontoNavn}.services.ai.azure.com' }
  { name: 'SPILL_FOUNDRY_DEPLOYMENT', value: foundryDeployment }
  { name: 'SPILL_KONTAKT', value: kontakt }
  { name: 'SPILL_STEMMER_TELLES', value: '18:30' }
  { name: 'SPILL_VRI_KLOKKE', value: vriKlokke }
  { name: 'SPILL_MAKS_MODELLKALL', value: '400' }
  { name: 'SPILL_EPOST_ENDPOINT', value: empty(epostTjeneste) ? '' : 'https://${kommunikasjon!.properties.hostName}' }
  { name: 'SPILL_EPOST_AVSENDER', value: epostAvsender }
  { name: 'SPILL_EPOST_PAMINNELSE', value: epostPaminnelse }
  { name: 'SPILL_NETTSTED', value: nettsted }
  { name: 'SPILL_API_BASE', value: apiBase }
]

resource funksjon 'Microsoft.Web/sites@2024-04-01' = {
  name: funksjonNavn
  location: lokasjon
  tags: union(tagger, { 'azd-service-name': 'api' })
  kind: 'functionapp,linux'
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identitet.id}': {} }
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${lagring.properties.primaryEndpoints.blob}${deployContainer}'
          authentication: {
            type: 'UserAssignedIdentity'
            userAssignedIdentityResourceId: identitet.id
          }
        }
      }
      scaleAndConcurrency: {
        maximumInstanceCount: maksInstanser
        instanceMemoryMB: instansMinneMB
      }
      runtime: { name: 'python', version: pythonVersjon }
    }
    siteConfig: {
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      cors: {
        allowedOrigins: concat([ 'https://${frontend.properties.defaultHostname}' ], domeneOpphav, ekstraCorsOpphav)
        supportCredentials: false
      }
      appSettings: appInnstillinger
    }
  }
  dependsOn: [
    rolleBlob
    rolleTabell
    deployBeholder
    innholdBeholder
  ]
}

// ---------------------------------------------------------------- utdata

output funksjonsappNavn string = funksjon.name
output apiUrl string = 'https://${funksjon.properties.defaultHostName}/api'
output frontendNavn string = frontend.name
output frontendUrl string = 'https://${frontend.properties.defaultHostname}'
output frontendStandardvert string = frontend.properties.defaultHostname
output lagringskonto string = lagring.name
output identitetClientId string = identitet.properties.clientId
output egenNettadresse string = empty(egetDomene) ? '' : 'https://${egetDomene}'
#disable-next-line outputs-should-not-contain-secrets
output apexValideringstoken string = empty(egetDomene) ? '' : (domeneApex!.properties.?validationToken ?? '')
