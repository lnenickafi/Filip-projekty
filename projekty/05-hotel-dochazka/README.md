# 05 — Hotel docházka

**Stav:** probíhá · **Založeno:** 2026-12-13

Streamlit appka pro hotel: nahraje se měsíční excelový export záznamů z čipovacího systému (log odemykání dveří) a appka z něj udělá Excel s docházkou po zaměstnancích a dnech — příchod, odchod, mezilehlá pípnutí, součet hodin. Stejný stack a princip jako [01 — Hotel reporter](../01-hotel-reporter/README.md).

**Pozor:** export je *log odemykání jedněch dveří*, ne píchačka. Příchod/odchod se nerozlišuje, proto je výstup jen **orientační** (příchod = první pípnutí dne, odchod = poslední, hodiny = mezi nimi včetně pauz mimo hotel). Ve stejném logu jsou i hosté, kteří si dveře odemykají po zavření recepce.

## Aktuální stav (2026-12-13)

- Hotovo: vzhled ve stylu webu hotelu (bílá, zlatý akcent, růžový panel; `kod/styl.css`), nastavení „Konec pracovního dne“ s časem ve tvaru 4:00 po půlhodinách. Dřív: úprava — jediné pípnutí večer = odchod, tlačítka na listy v Souhrnu, barevné tlačítko zpět.
- Hotovo (základ): skript `kod/zpracovani.py` a appka `kod/app.py` — **napsané a spuštěné** na dvou skutečných exportech (výstupní Excel vznikl a jde otevřít, appka naběhne bez chyby). Přes nahrání souboru v prohlížeči zatím **neotestováno** a nenasazeno.
- Teď: větev `pokus/hotel-dochazka`; Filip ji nasadí na Streamlit a zkontroluje na skutečných datech.
- Zbývá: kontrola na Streamlitu, případné úpravy, sloučení do `main`; smyšlená demo data a screenshoty do portfolia (jako u 01).
- Blokuje: nic

## Jak to funguje

1. Nahrání jednoho nebo více `.xls` (záznamy se spojí, duplicity odpadnou).
2. Hosté (čísla pokojů, `#…` kódy rezervací, `***`, systémové účty) se předem odškrtnou podle vzoru jména; seznam zaměstnanců se tedy generuje z nahraného souboru a jde ručně doladit. Žádná jména nejsou v kódu.
3. Nastavení: hranice dne (výchozí 04:00 — návrat z rautu ve 2:00 se započte k předchozímu dni) a období.
4. Výstupní Excel: **Souhrn** (dnů, hodin, u každého tlačítko na jeho list), **list na každého zaměstnance** (den po dni), **Pípnutí** (všechny záznamy) a **Ke kontrole** (jedno pípnutí, 3+ pípnutí, po půlnoci, velmi dlouhý den, „nezpracováno“). Jediné pípnutí dne od 19:00 (nebo po půlnoci) se bere jako **odchod** a v poznámce je „zjistit čas příchodu“; dřívější jediné pípnutí je příchod.

## Spuštění lokálně

```
pip install -r kod/requirements.txt
streamlit run kod/app.py
```

Skutečné exporty obsahují osobní údaje zaměstnanců a hostů — patří do `vystupy/exporty/` (ignorováno gitem), nikdy do repa.
