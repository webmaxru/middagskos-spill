# Vrier

En vri er en hendelse som skyver kvelden i en retning og bygger historien videre fra dag til dag. Vrier er
innhold, ikke kode: de ligger som JSON under `api/spill/innhold/vrier/`, én fil per tema, og valideres av
`api/spill/vrier.py` i CI.

## Filene

`api/spill/innhold/vrier/<tema>.json` er en liste med vrier. Temaene er `okonomi`, `arbeid`, `familie`,
`helse`, `vaer`, `samfunn`, `hoytid`, `transport`, `media` og `nabolag`. En fil per tema gjør at flere kan
skrive samtidig uten å røre samme fil.

## Feltene

| Felt | Krav | Betydning |
| --- | --- | --- |
| `id` | starter med `vri-`, unik | `vri-<tema>-<tre siffer>` |
| `tittel` | 5 tegn eller mer | Kort og konkret, det som skjer |
| `tema` | ett av de ti | Styrer hvilken fil den ligger i |
| `alvor` | 1, 2 eller 3 | 1 = liten endring i kvelden, 3 = snur kvelden |
| `dager` | liste, 1–9 | Hvilke dager i serien den kan treffe |
| `utloser` | se under | Hva som gjør at den skjer |
| `virkning` | se under | Hva den gjør med kvelden |
| `fortelling` | 20 tegn eller mer | Én eller to setninger som flettes inn i scenen |
| `provenans` | 10 tegn eller mer | Det kortet sier om hvorfor vrien kom |
| `neste` | liste med id-er | Hvilke vrier den åpner for |

### `utloser`

- `{"type": "tilfeldig", "sannsynlighet": 0.25}` — trekkes én gang per dag, likt for alle besøkende.
- `{"type": "stemme", "retning": "snakk_om_det"}` — skjer fordi kvelden før endte i den retningen.
- `{"type": "data", "tjeneste": "prisindeks"}` — skjer fordi den eksterne kilden sier noe bestemt.
- `{"type": "apning"}` — skjer fordi historien krever det, uten vilkår.

### `virkning`

- `budsjett_endring_kr` (heltall, valgfritt): endrer husstandens budsjett for kvelden. Negativt strammer inn.
- `sporsmal` (valgfritt): spørsmålet kvelden stiller i stedet for eller i tillegg til dagens.
- `alternativer` (valgfritt, 2–4): `id`, `tekst`, `konsekvens` og `retning`. Retningen er en av `husets`,
  `inviter`, `lat_som`, `trekk_seg`, `snakk_om_det`.
- `datakobling` (valgfritt): `tjeneste` (`vaer`, `prisindeks`, `ferje`) og `effekt`. Verdien skrives aldri
  inn i innholdet; den hentes live, og kortet viser den med tidsstempel.

## Det en vri ikke kan gjøre

- **Overstyre husreglene.** Det finnes ingen felt for allergi, budsjettregelen eller reise. En vri kan senke
  budsjettet, men regelen kjøres etterpå og gjelder som før.
- **Skrive inn dataverdier.** Bare tjeneste og effekt. Ellers blir kortet stående med et tall ingen har målt.
- **Innehlde personopplysninger eller ekte navn.** Historien er oppdiktet, i Molde, med vanlige liv.

## Tone

Samme som dag 1: konkret, lavmælt, litt nynorsk i scenen, bokmål i valgene. Ingen forklarer følelsene sine.
Det som ikke sies, er poenget.

## Legge til en vri

1. Skriv den i riktig temafil, med ny `id`.
2. Kjør `python3 -m pytest -q api/tests/test_vrier.py`. Feiler den, står det hvilket felt som er galt.
3. Pek gjerne `neste` mot en vri som finnes, så linjen henger sammen.
