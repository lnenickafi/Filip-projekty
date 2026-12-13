# Poznámky — 05 Hotel docházka

## 2026-12-13
- Složka měla být „04“, ale 04 je Fotokniha → projekt dostal číslo 05.
- Export (`Record Type`, `Status`, `Date`, `Username`, `Name`) je log odemykání dveří, ne píchačka: žádný příchod/odchod, jen události. Řazeno od nejnovějšího, datum je text.
- Hosté odemykají stejné dveře po zavření recepce → ve stejném logu. Poznají se podle jména (číslo pokoje, `#…`, `***`). Stav „nezpracováno“ se vyskytuje jen u hostů.
- `�` ve výpisu z `xlrd` byla chyba Windows konzole, soubor má správnou češtinu (`PYTHONIOENCODING=utf-8`).
- Rozhodnutí: seznam zaměstnanců se generuje z nahraného souboru (v repu nejsou jména), hodiny = první → poslední pípnutí (nevíme, jestli se pípá i při odchodu), hranice dne 04:00 kvůli návratům z rautů.
- Práh „dlouhý den“ na 16 h: běžné dny 05:30–21:00 mají 15 h a nejsou podezřelé.
