import streamlit as st

from zpracovani import (
    HRANICE_DNE_VYCHOZI, ChybaExportu, formatuj_dobu, nacti_zaznamy,
    nazev_souboru, prehled_osob, rozsah_dnu, sestav_dochazku, sestav_kontroly,
    spoj_exporty, vytvor_xlsx,
)
from datetime import timedelta

st.set_page_config(page_title="Docházka z čipů", page_icon="🕒", layout="wide")
st.title("🕒 Docházka z čipů")

st.markdown("""
Nahrajte **export záznamů z přístupového systému** (`.xls` tak, jak se stáhne;
můžete i více souborů najednou — záznamy se spojí a duplicity odstraní).

⚠️ Export je **log odemykání dveří**, ne píchačka. **Příchod** je první pípnutí
dne, **odchod** poslední, ostatní jsou mezilehlá. Hodiny jsou jen **orientační**
(od prvního do posledního pípnutí, včetně pauz mimo hotel).
""")

soubory = st.file_uploader("Export z čipovacího systému", type=["xls", "xlsx"],
                           accept_multiple_files=True)

if soubory:
    try:
        zaznamy = spoj_exporty([nacti_zaznamy(s.getvalue(), s.name) for s in soubory])
    except ChybaExportu as e:
        st.error(f"❌ {e}")
        st.stop()
    if not zaznamy:
        st.error("❌ V nahraných souborech nejsou žádné záznamy.")
        st.stop()

    klic = "-".join(s.file_id for s in soubory)

    st.subheader("1. Kdo je zaměstnanec")
    st.caption(
        "Hosté (čísla pokojů, kódy rezervací, systémové účty) jsou odškrtnutí sami. "
        "Zkontrolujte jména, která appka nepoznala — zaškrtnutí = jde do docházky."
    )
    osoby = prehled_osob(zaznamy)
    tabulka = st.data_editor(
        [{"Zaměstnanec": o.jmeno, "Zahrnout": not o.host,
          "Pípnutí": o.pipnuti, "Dnů": o.dnu,
          "Poznámka": "vypadá jako host / systémový účet" if o.host else ""} for o in osoby],
        column_config={"Zahrnout": st.column_config.CheckboxColumn()},
        disabled=["Zaměstnanec", "Pípnutí", "Dnů", "Poznámka"],
        hide_index=True,
        height=min((len(osoby) + 1) * 35 + 3, 600),
        key=f"osoby-{klic}",
    )
    zamestnanci = {r["Zaměstnanec"] for r in tabulka if r["Zahrnout"]}
    if not zamestnanci:
        st.warning("Není vybraný žádný zaměstnanec.")
        st.stop()

    st.subheader("2. Nastavení")
    c1, c2 = st.columns(2)
    hranice = c1.number_input(
        "Hranice dne (hodina)", min_value=0, max_value=8, value=HRANICE_DNE_VYCHOZI,
        help="Pípnutí před touto hodinou patří k předchozímu pracovnímu dni "
             "(návrat z rautu ve 2:00 se započte ke dni, kdy směna začala).")
    min_den, max_den = rozsah_dnu([z for z in zaznamy if z.osoba in zamestnanci], hranice)
    obdobi = c2.date_input("Období", value=(min_den, max_den), min_value=min_den,
                           max_value=max_den, format="DD.MM.YYYY")
    if not (isinstance(obdobi, tuple) and len(obdobi) == 2):
        st.info("Vyberte začátek i konec období.")
        st.stop()
    od, do = obdobi

    d = sestav_dochazku(zaznamy, zamestnanci, hranice, od, do)
    if not d.dny:
        st.warning("V tomto období nejsou žádné záznamy vybraných zaměstnanců.")
        st.stop()

    st.subheader("3. Náhled")
    souhrn = []
    for o in d.osoby:
        dny = d.dny_osoby(o)
        s_hod = [x for x in dny if x.doba]
        celkem = sum((x.doba for x in s_hod), timedelta())
        souhrn.append({"Zaměstnanec": o, "Dnů v práci": len(dny),
                       "Hodin celkem": formatuj_dobu(celkem),
                       "Dnů s jedním pípnutím": len(dny) - len(s_hod)})
    st.dataframe(souhrn, hide_index=True, use_container_width=True)

    kontroly = sestav_kontroly(d)
    if kontroly:
        st.info(f"Ke kontrole: {len(kontroly)} upozornění — všechna jsou v listu „Ke kontrole“.")

    nazev = nazev_souboru(od, do)
    st.download_button(
        f"📥 Stáhnout {nazev}", vytvor_xlsx(d), file_name=nazev,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary")

st.caption("Když něco nefunguje, napište Filipovi.")
