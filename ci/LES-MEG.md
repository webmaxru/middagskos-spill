# Arbeidsflytene

Disse fire filene hører i `.github/workflows/`. De ligger her fordi apply-patch-arbeidsflyten i dette
repoet avviser en patch som rører `.github/workflows/`, og den regelen er der med vilje.

Slik får du dem på plass, i GitHub på nett:

1. Åpne repoet, trykk **Add file**, **Create new file**.
2. Skriv `.github/workflows/pipeline.yml` som filnavn, lim inn innholdet fra `ci/pipeline.yml`, commit til main.
3. Gjenta for `deploy-api.yml`, `deploy-web.yml` og `infrastruktur.yml`.
4. Kjør `Infrastruktur` manuelt. Standard er `create`; velg `what-if` når du vil se endringene først.

Endres en av disse filene i en patch, må den limes inn på nytt i `.github/workflows/`. Det gjelder selv
om patchen er merget, fordi apply-patch-arbeidsflyten ikke rører den mappen.

Navnene på hemmelighetene og variablene står i `docs/DRIFT.md`.
