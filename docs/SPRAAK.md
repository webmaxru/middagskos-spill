# Språk

Alt som står i innholdet, skal være bokmål, skrevet slik en nordmann faktisk skriver det. Regelen
gjelder scener, replikker, spørsmål, alternativer, konsekvenser, titler og provenans — alt en leser
ser — og den gjelder uten unntak: en kveld skal ikke skifte register midt i.

Nynorsk er ikke en dialektvariant av bokmål. Det er et annet skriftspråk, og en scene som begynner i
bokmål og fortsetter i nynorsk, leses som en feil av alle som har norsk som morsmål.

## Tre gode eksempler fra repoet

- «Bordet er dekket. Noen har satt fram en tallerken for mye.» (`dag-01.json`)
- «Kortet blir avvist to ganger, og køen bak står stille.» (`vrier/okonomi.json`)
- «Hun sier det ikke rett ut, men hun blir stående i døra.» (`vrier/familie.json`)

## Tre dårlige eksempler fra repoet, før omskrivingen

- «Nokon har sett fram ein tallerken for mykje.» — pronomen og adverb fra nynorsk i samme setning.
- «Ho har lagt papira under avisa, men dei stikk fram.» — `ho`, `papira` og `dei` er alle nynorsk.
- «Det er ikkje appelsinar i huset, og det er påske.» — `ikkje` og `appelsinar`.

## Testen

`api/tests/test_spraak.py` leser alle JSON-filene under `api/spill/innhold/` og feiler hvis en
tekst inneholder en nynorskform. Ordlista er håndplukket og kort: bare former som ikke er gyldige
bokmålsord, som `ikkje`, `ho`, `dei`, `kvar`, `kjem`, `vart`, `vatn` og `papira`. Ord som ligner,
men som er bokmål — `ikke`, `hun`, `de`, `noe`, `være`, `fra`, `bare`, `selv` — står ikke i lista,
og testen har en egen test for at de aldri kommer inn der.

Kodefelt som `id`, `tema` og `retning` blir ikke skannet: de er ikke tekst en leser ser.

## Når du legger til innhold

1. Skriv bokmål, og les setningen høyt. Hvis den ikke høres ut som noe en nordmann ville sagt, er
   den ikke ferdig.
2. Kjør `python3 -m pytest -q api/tests/test_spraak.py`.
3. Feiler den, står fil, felt og ord i meldingen. Rett teksten, ikke ordlista — med mindre ordet
   faktisk er gyldig bokmål, og da skal det ha en test i `test_ordlista_feller_ikke_bokmaal`.
