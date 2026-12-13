from datetime import timedelta
from pathlib import Path

import streamlit as st

from zpracovani import (
    HRANICE_DNE_VYCHOZI, ChybaExportu, formatuj_dobu, nacti_zaznamy,
    nazev_souboru, prehled_osob, rozsah_dnu, sestav_dochazku, sestav_kontroly,
    spoj_exporty, vytvor_xlsx,
)

st.set_page_config(page_title="Docházka z čipů", page_icon="⭐", layout="wide")

# Světlý vzhled s zlatým akcentem bez ohledu na tmavý režim systému. Téma jde nastavit
# jen přes konfiguraci, proto ho nastavíme a jednou překreslíme (soubor .streamlit/config.toml
# by se na sdíleném repu promítl i do jiných appek).
if not st.session_state.get("_tema"):
    for klic, hodnota in {"theme.base": "light", "theme.primaryColor": "#CDA02F",
                          "theme.backgroundColor": "#FFFFFF", "theme.secondaryBackgroundColor": "#F0E7E8",
                          "theme.textColor": "#141414"}.items():
        st._config.set_option(klic, hodnota)
    st.session_state["_tema"] = True
    st.rerun()
st.markdown(f"<style>{(Path(__file__).parent / 'styl.css').read_text(encoding='utf-8')}</style>",
            unsafe_allow_html=True)

st.markdown("""<div class="hero">
<h1>Docházka z čipů</h1>
<p>Z exportu přístupového systému udělá přehled docházky po zaměstnancích a dnech:
příchod, odchod, další pípnutí a součet hodin.</p>
</div>
<ul class="fajfky">
<li><b>Nahrajte export</b> přímo ze systému (<code>.xls</code> tak, jak se stáhne).
Můžete i více souborů najednou — záznamy se spojí a duplicity odstraní.</li>
<li>Export je <b>log odemykání dveří</b>, ne píchačka: <b>příchod</b> je první pípnutí dne,
<b>odchod</b> poslední, ostatní jsou mezilehlá.</li>
<li>Hodiny jsou jen <b>orientační</b> — od prvního do posledního pípnutí,
včetně pauz mimo hotel.</li>
</ul>""", unsafe_allow_html=True)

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
    moznosti = [i / 2 for i in range(0, 17)]          # 0:00 … 8:00 po půlhodinách
    hranice = c1.selectbox(
        "Konec pracovního dne (příjezd z rautu, akce, kdy se končí po půlnoci)",
        moznosti, index=moznosti.index(HRANICE_DNE_VYCHOZI),
        format_func=lambda h: f"{int(h)}:{int(h % 1 * 60):02d}",
        help="Pípnutí před touto hodinou se počítá k předchozímu pracovnímu dni — "
             "návrat z rautu ve 2:00 se započte ke dni, kdy směna začala.")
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
    st.dataframe(souhrn, hide_index=True, width="stretch")

    kontroly = sestav_kontroly(d)
    if kontroly:
        st.info(f"Ke kontrole: {len(kontroly)} upozornění — všechna jsou v listu „Ke kontrole“.")

    nazev = nazev_souboru(od, do)
    st.download_button(
        f"Stáhnout {nazev}", vytvor_xlsx(d), file_name=nazev,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary")

st.caption("Když něco nefunguje, napište Filipovi.")
