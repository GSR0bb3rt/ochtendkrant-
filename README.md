# Ochtendkrant

Bouwt elke ochtend een EPUB-krantje voor je e-reader en zet hem klaar op een eigen webadres. Geen eigen server nodig.

## Eenmalig instellen (ca. 20 minuten)

1. **GitHub-account** (gratis) op github.com. Maak een nieuwe repository, bijvoorbeeld `ochtendkrant`, en zet hem op *Public* (nodig voor gratis hosting).
2. **Bestanden uploaden.** Pak de zip uit en kies *Add file → Upload files*. Sleep `build.py`, `config.json`, `README.md` en de map `.github` erheen.
   Komt de verborgen map `.github` niet mee? Kies dan *Add file → Create new file*, typ als naam `.github/workflows/krant.yml` en plak de inhoud van dat bestand erin.
3. **Guardian-sleutel.** Vraag een gratis developer key aan op open-platform.theguardian.com/access. Ga in je repository naar *Settings → Secrets and variables → Actions → New repository secret*, naam `GUARDIAN_KEY`, plak de sleutel.
4. **Hosting aanzetten.** *Settings → Pages → Source: GitHub Actions*.
5. **Eerste keer draaien.** Tabblad *Actions → Ochtendkrant → Run workflow*. Na een minuut staat je krantje op `https://JOUWNAAM.github.io/ochtendkrant/`.

Daarna draait het elke dag vanzelf. De taak staat op 05:30 UTC (06:30 in de zomer, 05:30 in de winter). GitHub start geplande taken soms een kwartier tot een half uur later.

## Op je Xteink X4 Pro

- **OPDS (aanrader):** zoek in het menu van de reader naar OPDS en voer `https://JOUWNAAM.github.io/ochtendkrant/opds.xml` in. De menunaam kan per firmwareversie verschillen. Elke ochtend staat daar het nieuwe krantje, met de datum in de titel.
- **Zonder OPDS:** open op je telefoon de pagina `https://JOUWNAAM.github.io/ochtendkrant/`, download de EPUB en stuur hem met de Xteink-app naar de reader.

De reader haalt zelf op, hij krijgt niets gepusht. Je tikt dus bij je koffie op de nieuwste editie.

## Aanpassen

Alles zit in `config.json`: secties, bronnen, aantal artikelen per bron (`max`) en zoekwoorden. Bij bronnen met `alleen_met_zoekwoord` komen alleen artikelen in het krantje die een zoekwoord bevatten. Nieuwe RSS-bron toevoegen is één blok kopiëren.

## Goed om te weten

- **Betaalmuur:** van Parool, Volkskrant en Economist staan alleen kop en intro in het krantje, met een link. Volledige tekst van The Guardian komt via hun officiële API.
- **Feeds controleren:** de feeds van Parool en Volkskrant (`/voorpagina/rss.xml`) en 3voor12 bestaan. De Economist-feed (`the-world-this-week/rss.xml`) is een gok en kan afwijken. Een bron die faalt breekt het krantje niet. Je ziet het in het hoofdstuk *Storingen* achter in de EPUB en in het logboek bij Actions.
- **Openbaar adres:** het webadres is openbaar, al staat het nergens in een lijst. Deel het niet verder. Lees ook de gebruiksvoorwaarden van de Guardian Open Platform, die gelden voor jouw sleutel.
- **Getest:** de opmaak van de EPUB is offline getest met voorbeeldinhoud. Het ophalen van echte bronnen is nog niet getest.
