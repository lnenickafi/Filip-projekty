"""Zpracování exportu z přístupového systému (odemykání dveří) na přehled docházky.

Export je LOG ODEMYKÁNÍ jedněch dveří, ne píchačka: nerozlišuje příchod
a odchod. Z logu proto vychází jen odhad — první pípnutí dne bereme jako
příchod, poslední jako odchod, ostatní jsou mezilehlá.

Bez Streamlitu, aby šlo logiku spustit a otestovat i samostatně.
"""

import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import openpyxl
import xlrd
import xlsxwriter

# Přesné názvy sloupců exportu (bez ohledu na velikost písmen a okolní mezery).
SLOUPCE = {
    "dvere": "Name",
    "osoba": "Username",
    "typ": "Record Type",
    "stav": "Status",
    "cas": "Date",
}
POVINNE = ("osoba", "stav", "cas")

STAV_OK = "úspěšné"
HRANICE_DNE_VYCHOZI = 4          # pípnutí před 04:00 patří k předchozímu pracovnímu dni
ODCHOD_OD_HODINY = 19            # jediné pípnutí dne od 19:00 (nebo po půlnoci) bereme jako odchod
DLOUHY_DEN_HODIN = 16            # delší den se dává ke kontrole
DNY = ["pondělí", "úterý", "středa", "čtvrtek", "pátek", "sobota", "neděle"]

# Hosté si po zavření recepce odemykají stejné dveře — poznají se podle jména.
_HOST_VZORY = (
    re.compile(r"^\d{1,4}(\s.*)?$"),   # číslo pokoje: „402“, „402 druha karta“
    re.compile(r"^#"),                 # kód rezervace: „#2026… Jméno“
    re.compile(r"\*"),                 # zástupný kód: „1111***“
)
_SYSTEMOVA = ("technology",)           # „Hotel Technology“ apod.


class ChybaExportu(Exception):
    """Export nejde zpracovat — zpráva je určená uživateli."""


@dataclass
class Pipnuti:
    osoba: str
    cas: datetime
    typ: str
    stav: str
    dvere: str

    @property
    def uspesne(self) -> bool:
        return self.stav.strip().lower() == STAV_OK


@dataclass
class Den:
    """Jeden pracovní den jednoho zaměstnance."""
    osoba: str
    den: date                        # pracovní den (po posunu o hranici dne)
    pipnuti: list = field(default_factory=list)   # seřazená, jen úspěšná

    @property
    def jedine_je_odchod(self) -> bool:
        """Jediné pípnutí dne pozdě večer (od 19:00, nebo po půlnoci) je spíš odchod."""
        if len(self.pipnuti) != 1:
            return False
        cas = self.pipnuti[0].cas
        return cas.date() > self.den or cas.hour >= ODCHOD_OD_HODINY

    @property
    def prichod(self):
        if self.jedine_je_odchod:
            return None
        return self.pipnuti[0].cas

    @property
    def odchod(self):
        if self.jedine_je_odchod:
            return self.pipnuti[0].cas
        return self.pipnuti[-1].cas if len(self.pipnuti) > 1 else None

    @property
    def mezilehla(self) -> list:
        return self.pipnuti[1:-1]

    @property
    def doba(self):
        if self.prichod and self.odchod:
            return self.odchod - self.prichod
        return None


# ---------- čtení ----------

def _bunka_na_datum(hodnota, datemode=0) -> datetime:
    if isinstance(hodnota, datetime):
        return hodnota
    if isinstance(hodnota, (int, float)):
        return xlrd.xldate.xldate_as_datetime(hodnota, datemode)
    text = str(hodnota).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    raise ChybaExportu(f"Nerozpoznané datum „{text}“ — čekám např. 2026-12-13 09:34:27.")


def nacti_radky(obsah: bytes, nazev: str) -> list:
    """Vrátí řádky prvního listu jako seznam seznamů (a datemode pro .xls)."""
    if nazev.lower().endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(obsah), read_only=True, data_only=True)
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)], 0
    try:
        # Export má drobně poškozenou vnitřní strukturu; Excel ji toleruje.
        wb = xlrd.open_workbook(file_contents=obsah, ignore_workbook_corruption=True)
    except Exception as e:
        raise ChybaExportu(f"Soubor „{nazev}“ se nepodařilo přečíst jako Excel ({e}).")
    s = wb.sheet_by_index(0)
    return [s.row_values(r) for r in range(s.nrows)], wb.datemode


def nacti_zaznamy(obsah: bytes, nazev: str) -> list:
    radky, datemode = nacti_radky(obsah, nazev)
    if not radky:
        raise ChybaExportu(f"Soubor „{nazev}“ je prázdný.")
    hlavicka = [str(c).strip().lower() for c in radky[0]]
    pozice = {}
    for klic, jmeno in SLOUPCE.items():
        if jmeno.lower() in hlavicka:
            pozice[klic] = hlavicka.index(jmeno.lower())
    chybi = [SLOUPCE[k] for k in POVINNE if k not in pozice]
    if chybi:
        raise ChybaExportu(
            f"V souboru „{nazev}“ chybí sloupce: {', '.join(chybi)}. "
            "Je to export záznamů z přístupového systému?")

    def hodnota(radek, klic):
        i = pozice.get(klic)
        return str(radek[i]).strip() if i is not None and i < len(radek) else ""

    vysledek = []
    for radek in radky[1:]:
        osoba = hodnota(radek, "osoba")
        if not osoba or radek[pozice["cas"]] in ("", None):
            continue
        vysledek.append(Pipnuti(
            osoba=osoba,
            cas=_bunka_na_datum(radek[pozice["cas"]], datemode),
            typ=hodnota(radek, "typ"),
            stav=hodnota(radek, "stav"),
            dvere=hodnota(radek, "dvere"),
        ))
    return vysledek


def spoj_exporty(seznamy: list) -> list:
    """Sloučí záznamy z více exportů, odstraní duplicity, seřadí vzestupně."""
    videno, vysledek = set(), []
    for z in (z for s in seznamy for z in s):
        klic = (z.osoba, z.cas, z.dvere)
        if klic not in videno:
            videno.add(klic)
            vysledek.append(z)
    return sorted(vysledek, key=lambda z: (z.cas, z.osoba))


# ---------- kdo je zaměstnanec ----------

def vypada_jako_host(osoba: str) -> bool:
    o = osoba.strip()
    if any(v.search(o) for v in _HOST_VZORY):
        return True
    return any(s in o.lower() for s in _SYSTEMOVA)


@dataclass
class Osoba:
    jmeno: str
    pipnuti: int
    dnu: int
    host: bool            # podle jména vypadá jako host / systémový účet


def prehled_osob(zaznamy: list) -> list:
    pocet, dny = defaultdict(int), defaultdict(set)
    for z in zaznamy:
        pocet[z.osoba] += 1
        dny[z.osoba].add(z.cas.date())
    osoby = [Osoba(j, pocet[j], len(dny[j]), vypada_jako_host(j)) for j in pocet]
    # nejdřív předvybraní zaměstnanci podle abecedy, pak vyřazení
    return sorted(osoby, key=lambda o: (o.host, o.jmeno.lower()))


# ---------- výpočet docházky ----------

def pracovni_den(cas: datetime, hranice: int) -> date:
    return (cas - timedelta(hours=hranice)).date()


@dataclass
class Dochazka:
    dny: list                        # list[Den], seřazené osoba, den
    zaznamy: list                    # všechna vybraná pípnutí (i neúspěšná)
    neuspesna: list
    hranice: int
    od: date
    do: date

    @property
    def osoby(self) -> list:
        return sorted({d.osoba for d in self.dny}, key=str.lower)

    def dny_osoby(self, osoba: str) -> list:
        return [d for d in self.dny if d.osoba == osoba]


def sestav_dochazku(zaznamy: list, zamestnanci: set, hranice: int, od: date, do: date) -> Dochazka:
    vybrane = [z for z in zaznamy if z.osoba in zamestnanci
               and od <= pracovni_den(z.cas, hranice) <= do]
    neuspesna = [z for z in vybrane if not z.uspesne]
    skupiny = defaultdict(list)
    for z in vybrane:
        if z.uspesne:
            skupiny[(z.osoba, pracovni_den(z.cas, hranice))].append(z)
    dny = [Den(o, d, sorted(p, key=lambda z: z.cas))
           for (o, d), p in sorted(skupiny.items(), key=lambda x: (x[0][0].lower(), x[0][1]))]
    return Dochazka(dny, vybrane, neuspesna, hranice, od, do)


def rozsah_dnu(zaznamy: list, hranice: int):
    if not zaznamy:
        raise ChybaExportu("V exportu nejsou žádné záznamy.")
    dny = [pracovni_den(z.cas, hranice) for z in zaznamy]
    return min(dny), max(dny)


# ---------- kontroly ----------

def sestav_kontroly(d: Dochazka) -> list:
    """Vrátí [(druh, osoba, datum, detail)]."""
    k = []
    for den in d.dny:
        if len(den.pipnuti) == 1:
            if den.jedine_je_odchod:
                detail = (f"Jen {den.odchod:%H:%M}, bráno jako odchod — zjistit čas příchodu "
                          "(hodiny nejdou spočítat).")
            else:
                detail = f"Jen {den.prichod:%H:%M}, bráno jako příchod — zjistit čas odchodu (hodiny nejdou spočítat)."
            k.append(("Jedno pípnutí", den.osoba, den.den, detail))
        if len(den.pipnuti) >= 3:
            k.append(("Více pípnutí", den.osoba, den.den,
                      f"{len(den.pipnuti)} pípnutí: " + cas_seznam(den.pipnuti)))
        presunute = [z for z in den.pipnuti if z.cas.date() != den.den]
        if presunute:
            k.append(("Po půlnoci", den.osoba, den.den,
                      "Pípnutí po půlnoci započtené k tomuto dni: " + cas_seznam(presunute, den.den)))
        if den.doba and den.doba > timedelta(hours=DLOUHY_DEN_HODIN):
            k.append(("Dlouhý den", den.osoba, den.den,
                      f"{formatuj_dobu(den.doba)} mezi prvním a posledním pípnutím."))
    for z in d.neuspesna:
        k.append(("Nezpracováno", z.osoba, z.cas.date(),
                  f"{z.cas:%H:%M:%S}, stav „{z.stav}“ — do docházky nezapočteno."))
    return sorted(k, key=lambda x: (x[0], x[1].lower(), x[2]))


# ---------- formátování ----------

def cas_text(cas: datetime, den: date = None) -> str:
    """HH:MM; pípnutí na jiné kalendářní datum než pracovní den dostane (+1)."""
    t = f"{cas:%H:%M}"
    if den is not None and cas.date() > den:
        t += " (+1)"
    return t


def cas_seznam(pipnuti: list, den: date = None) -> str:
    return ", ".join(cas_text(z.cas, den or z.cas.date()) for z in pipnuti)


def formatuj_dobu(td: timedelta) -> str:
    minuty = round(td.total_seconds() / 60)
    return f"{minuty // 60}:{minuty % 60:02d}"


def nazev_souboru(od: date, do: date) -> str:
    if (od.year, od.month) == (do.year, do.month):
        return f"dochazka_{od:%Y-%m}.xlsx"
    return f"dochazka_{od:%Y-%m-%d}_{do:%Y-%m-%d}.xlsx"


# ---------- Excel ----------

_NEPLATNE = re.compile(r"[\[\]:*?/\\]")


def _nazvy_listu(osoby: list, rezervovane: set) -> dict:
    """Jedinečné názvy listů (max. 31 znaků, bez zakázaných znaků)."""
    pouzite = {n.lower() for n in rezervovane}
    vysledek = {}
    for o in osoby:
        zaklad = _NEPLATNE.sub("", o).strip("' ")[:31] or "osoba"
        nazev, i = zaklad, 2
        while nazev.lower() in pouzite:
            pripona = f" {i}"
            nazev = zaklad[:31 - len(pripona)] + pripona
            i += 1
        pouzite.add(nazev.lower())
        vysledek[o] = nazev
    return vysledek


def _zlomek_dne(td: timedelta) -> float:
    return td.total_seconds() / 86400


def vytvor_xlsx(d: Dochazka) -> bytes:
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    hlavicka = wb.add_format({"bold": True, "bg_color": "#D9E1F2", "border": 1, "text_wrap": True, "valign": "top"})
    bunka = wb.add_format({"border": 1, "valign": "top"})
    cislo = wb.add_format({"border": 1, "num_format": "0.0", "valign": "top"})
    datum = wb.add_format({"border": 1, "num_format": "dd.mm.yyyy", "align": "left", "valign": "top"})
    hodiny = wb.add_format({"border": 1, "num_format": "[h]:mm", "valign": "top"})
    tucne = wb.add_format({"bold": True})
    soucet_h = wb.add_format({"bold": True, "border": 1, "num_format": "[h]:mm"})
    soucet_t = wb.add_format({"bold": True, "border": 1})
    poznamka = wb.add_format({"italic": True, "font_color": "#555555"})
    tlacitko = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#2F6FBF",
                              "border": 1, "align": "center", "valign": "vcenter", "underline": 0})

    rezervovane = {"Souhrn", "Pípnutí", "Ke kontrole"}
    listy = _nazvy_listu(d.osoby, rezervovane)

    # --- Souhrn ---
    ws = wb.add_worksheet("Souhrn")
    ws.write(0, 0, f"Docházka {d.od:%d.%m.%Y} – {d.do:%d.%m.%Y}", tucne)
    ws.write(1, 0, "Orientační přehled z logu odemykání dveří: příchod = první pípnutí dne, "
                   "odchod = poslední. Hodiny = od prvního do posledního pípnutí, "
                   "včetně případných pauz mimo hotel. Není to odpracovaná doba.", poznamka)
    h = ["Zaměstnanec", "Dnů v práci", "Hodin celkem", "Průměr hodin / den",
         "Dnů s jedním pípnutím (bez hodin)", "Počet pípnutí", "List zaměstnance"]
    for c, t in enumerate(h):
        ws.write(3, c, t, hlavicka)
    r = 4
    for o in d.osoby:
        dny = d.dny_osoby(o)
        s_hodinami = [x for x in dny if x.doba]
        celkem = sum((x.doba for x in s_hodinami), timedelta())
        ws.write_url(r, 0, f"internal:'{listy[o]}'!A1", bunka, o)
        ws.write_number(r, 1, len(dny), bunka)
        ws.write_number(r, 2, _zlomek_dne(celkem), hodiny)
        ws.write_number(r, 3, _zlomek_dne(celkem / len(s_hodinami)) if s_hodinami else 0, hodiny)
        ws.write_number(r, 4, len(dny) - len(s_hodinami), bunka)
        ws.write_number(r, 5, sum(len(x.pipnuti) for x in dny), bunka)
        ws.write_url(r, 6, f"internal:'{listy[o]}'!A1", tlacitko, "Otevřít →")
        r += 1
    ws.set_column(0, 0, 28)
    ws.set_column(1, 5, 16)
    ws.set_column(6, 6, 18)
    ws.set_row(3, 45)
    ws.freeze_panes(4, 1)

    # --- list na zaměstnance ---
    for o in d.osoby:
        ws = wb.add_worksheet(listy[o])
        ws.write(0, 0, o, tucne)
        ws.write_url(0, 6, "internal:'Souhrn'!A1", tlacitko, "← Souhrn")
        h = ["Datum", "Den", "Příchod", "Odchod", "Mezilehlá pípnutí", "Počet pípnutí", "Hodin", "Poznámka"]
        for c, t in enumerate(h):
            ws.write(2, c, t, hlavicka)
        r = 3
        for x in d.dny_osoby(o):
            ws.write_datetime(r, 0, datetime.combine(x.den, datetime.min.time()), datum)
            ws.write(r, 1, DNY[x.den.weekday()], bunka)
            ws.write(r, 2, cas_text(x.prichod, x.den) if x.prichod else "—", bunka)
            ws.write(r, 3, cas_text(x.odchod, x.den) if x.odchod else "—", bunka)
            ws.write(r, 4, cas_seznam(x.mezilehla, x.den), bunka)
            ws.write_number(r, 5, len(x.pipnuti), bunka)
            if x.doba is not None:
                ws.write_number(r, 6, _zlomek_dne(x.doba), hodiny)
            else:
                ws.write(r, 6, "", bunka)
            pozn = []
            if len(x.pipnuti) == 1:
                pozn.append("jedno pípnutí – zjistit čas příchodu" if x.jedine_je_odchod
                            else "jedno pípnutí – zjistit čas odchodu")
            if any(z.cas.date() > x.den for z in x.pipnuti):
                pozn.append("po půlnoci")
            ws.write(r, 7, ", ".join(pozn), bunka)
            r += 1
        if r > 3:
            ws.write(r, 0, "Celkem", soucet_t)
            for c in range(1, 8):
                ws.write_blank(r, c, None, soucet_t)
            ws.write_formula(r, 5, f"=SUM(F4:F{r})", soucet_t,
                             sum(len(x.pipnuti) for x in d.dny_osoby(o)))
            ws.write_formula(r, 6, f"=SUM(G4:G{r})", soucet_h,
                             _zlomek_dne(sum((x.doba for x in d.dny_osoby(o) if x.doba), timedelta())))
        ws.set_column(0, 0, 12)
        ws.set_column(1, 1, 11)
        ws.set_column(2, 3, 10)
        ws.set_column(4, 4, 38)
        ws.set_column(5, 6, 10)
        ws.set_column(7, 7, 24)
        ws.freeze_panes(3, 0)
        ws.autofilter(2, 0, max(r - 1, 3), 7)

    # --- Pípnutí ---
    ws = wb.add_worksheet("Pípnutí")
    h = ["Zaměstnanec", "Datum", "Čas", "Pracovní den", "Typ", "Stav", "Dveře"]
    for c, t in enumerate(h):
        ws.write(0, c, t, hlavicka)
    r = 1
    for z in sorted(d.zaznamy, key=lambda z: (z.osoba.lower(), z.cas)):
        ws.write(r, 0, z.osoba, bunka)
        ws.write_datetime(r, 1, datetime.combine(z.cas.date(), datetime.min.time()), datum)
        ws.write(r, 2, f"{z.cas:%H:%M:%S}", bunka)
        ws.write_datetime(r, 3, datetime.combine(pracovni_den(z.cas, d.hranice), datetime.min.time()), datum)
        ws.write(r, 4, z.typ, bunka)
        ws.write(r, 5, z.stav, bunka)
        ws.write(r, 6, z.dvere, bunka)
        r += 1
    ws.set_column(0, 0, 28)
    ws.set_column(1, 3, 13)
    ws.set_column(4, 6, 26)
    ws.freeze_panes(1, 0)
    ws.autofilter(0, 0, max(r - 1, 1), 6)

    # --- Ke kontrole ---
    ws = wb.add_worksheet("Ke kontrole")
    h = ["Druh", "Zaměstnanec", "Datum", "Detail"]
    for c, t in enumerate(h):
        ws.write(0, c, t, hlavicka)
    r = 1
    for druh, osoba, den, detail in sestav_kontroly(d):
        ws.write(r, 0, druh, bunka)
        ws.write(r, 1, osoba, bunka)
        ws.write_datetime(r, 2, datetime.combine(den, datetime.min.time()), datum)
        ws.write(r, 3, detail, bunka)
        r += 1
    ws.set_column(0, 0, 16)
    ws.set_column(1, 1, 28)
    ws.set_column(2, 2, 13)
    ws.set_column(3, 3, 80)
    ws.freeze_panes(1, 0)
    ws.autofilter(0, 0, max(r - 1, 1), 3)

    wb.close()
    return buf.getvalue()
