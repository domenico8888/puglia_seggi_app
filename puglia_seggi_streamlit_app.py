"""
Streamlit app per visualizzare i seggi per circoscrizione a partire dal file `result.xlsx`
Questo file va posizionato nella stessa cartella di `main.py` (o l'app salva i file caricati
con i nomi `presidente.xlsx` e `circoscrizioni.xlsx` e poi esegue `main.py` per rigenerare `result.xlsx`).

Come usare:
1. Metti `main.py` nella stessa cartella di questo script (la cartella `puglia_seggi`).
2. Installa dipendenze:
   pip install streamlit pandas openpyxl plotly
3. Avvia:
   streamlit run puglia_seggi_streamlit_app.py

Funzionalità principali:
- Permette di caricare i due file Excel di input (o usare quelli già presenti nella cartella).
- Lancia `main.py` per generare `result.xlsx` (mostra al volo eventuali errori di esecuzione).
- Legge `result.xlsx` e costruisce una dashboard interattiva con filtri (Circoscrizione, Lista,
  N.ro Iterazione Assegnazione) e grafici dinamici.
- Permette di scaricare il risultato filtrato come CSV o Excel.
"""

import streamlit as st
import pandas as pd
import subprocess
import sys
import io
import os
import tempfile
import plotly.express as px

st.set_page_config(page_title="Dashboard Seggi - Puglia", layout="wide")

st.title("Dashboard assegnazione seggi — Puglia")
st.markdown(
    "Carica i file `presidente.xlsx` e `circoscrizioni.xlsx` (opzionale se già presenti nella cartella). "
    "L'app eseguirà `main.py` per generare/rigenerare `result.xlsx` e mostrerà la dashboard basata su quel file."
)

# --- UPLOAD SECTION ---
st.sidebar.header("Input e controllo esecuzione")
uploaded_pres = st.sidebar.file_uploader("Carica presidente.xlsx", type=["xlsx"], key="pres")
uploaded_circ = st.sidebar.file_uploader("Carica circoscrizioni.xlsx", type=["xlsx"], key="circ")

use_existing = False
if not uploaded_pres and not uploaded_circ:
    st.sidebar.info("Nessun file caricato: verranno usati i file presenti nella cartella di lavoro (se esistono).")
    use_existing = True

run_main = st.sidebar.button("Esegui main.py e genera result.xlsx")

# percorso file nella cartella corrente
PRES_PATH = "presidente.xlsx"
CIRC_PATH = "circoscrizioni.xlsx"
RESULT_PATH = "result.xlsx"

# salva i file caricati (se ci sono)
if uploaded_pres is not None:
    bytes_data = uploaded_pres.read()
    with open(PRES_PATH, "wb") as f:
        f.write(bytes_data)
    st.sidebar.success(f"File '{PRES_PATH}' salvato.")

if uploaded_circ is not None:
    bytes_data = uploaded_circ.read()
    with open(CIRC_PATH, "wb") as f:
        f.write(bytes_data)
    st.sidebar.success(f"File '{CIRC_PATH}' salvato.")

# se l'utente vuole usare i file esistenti, non fare nulla

# funzione per eseguire main.py
def esegui_main():
    if not os.path.exists("main.py"):
        st.sidebar.error("Non trovo 'main.py' nella cartella corrente. Metti main.py nella stessa cartella dell'app.")
        return False, "main.py non trovato"
    try:
        # esegui lo script main.py nella stessa cartella
        # catturiamo stdout/stderr
        proc = subprocess.run([sys.executable, "main.py"], capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            return False, proc.stderr or proc.stdout
        return True, proc.stdout
    except subprocess.TimeoutExpired:
        return False, "Esecuzione di main.py scaduta (timeout)."
    except Exception as e:
        return False, str(e)

# se l'utente preme il pulsante, esegui
if run_main:
    with st.spinner("Esecuzione di main.py..."):
        ok, out = esegui_main()
        if ok:
            st.sidebar.success("main.py eseguito con successo. result.xlsx generato (se lo script lo crea).")
        else:
            st.sidebar.error("Errore durante l'esecuzione di main.py")
            st.sidebar.text(out)

# se result.xlsx non esiste, avvisa
if not os.path.exists(RESULT_PATH):
    st.warning("Il file 'result.xlsx' non è presente nella cartella. Carica gli input e premi 'Esegui main.py e genera result.xlsx'.")
    st.stop()

# --- LETTURA DEL RESULT ---
try:
    result_df = pd.read_excel(RESULT_PATH)
except Exception as e:
    st.error(f"Errore nella lettura di '{RESULT_PATH}': {e}")
    st.stop()

st.success(f"Caricato '{RESULT_PATH}' con {len(result_df)} righe.")

# --- PULIZIA E NORMALIZZAZIONE DI BASE ---
# assicurarsi delle colonne critiche: Lista, Circoscrizione, Seggi Assegnati, N.ro Iterazione Assegnazione
expected_cols = ["Lista", "Circoscrizione", "Seggi Assegnati"]
missing = [c for c in expected_cols if c not in result_df.columns]
if missing:
    st.error(f"Le seguenti colonne obbligatorie mancano in result.xlsx: {missing}")
    st.write("Colonne trovate:", result_df.columns.tolist())
    st.stop()

# crea colonne di ausilio
if "N.ro Iterazione Assegnazione" not in result_df.columns:
    result_df["N.ro Iterazione Assegnazione"] = 0

# rimuove righe con seggi 0 (opzionale)
# result_df = result_df[result_df["Seggi Assegnati"] > 0]

# --- FILTRI INTERATTIVI ---
st.sidebar.header("Filtri dashboard")
all_circos = sorted(result_df["Circoscrizione"].dropna().unique().tolist())
sel_circos = st.sidebar.multiselect("Circoscrizioni", options=all_circos, default=all_circos)

all_list = sorted(result_df["Lista"].dropna().unique().tolist())
sel_list = st.sidebar.multiselect("Liste", options=all_list, default=all_list)

all_iter = sorted(result_df["N.ro Iterazione Assegnazione"].dropna().unique().tolist())
sel_iter = st.sidebar.multiselect("Iterazioni assegnazione", options=all_iter, default=all_iter)

# applica filtri
df_filtrato = result_df[
    result_df["Circoscrizione"].isin(sel_circos) &
    result_df["Lista"].isin(sel_list) &
    result_df["N.ro Iterazione Assegnazione"].isin(sel_iter)
].copy()

st.markdown(f"### Righe filtrate: {len(df_filtrato)}")

# mostra tabella
with st.expander("Mostra dati filtrati (tabella)"):
    st.dataframe(df_filtrato.reset_index(drop=True))

# --- PIVOT: seggi per circoscrizione x lista ---
if len(df_filtrato) == 0:
    st.info("Nessun dato da mostrare con i filtri selezionati.")
    st.stop()

pivot = df_filtrato.pivot_table(index="Circoscrizione", columns="Lista", values="Seggi Assegnati", aggfunc="sum", fill_value=0)

st.markdown("### Tabella riassuntiva: seggi per circoscrizione")
# mostra come tabella
st.dataframe(pivot)

# --- GRAFICO INTERATTIVO ---
st.markdown("### Grafici interattivi")
col1, col2 = st.columns([2,1])
with col1:
    st.markdown("Grafico a barre: seggi totali per lista (sommati su circoscrizioni selezionate)")
    totali_per_lista = df_filtrato.groupby("Lista")["Seggi Assegnati"].sum().reset_index().sort_values(by="Seggi Assegnati", ascending=False)
    if len(totali_per_lista) > 0:
        fig = px.bar(totali_per_lista, x="Lista", y="Seggi Assegnati", title="Seggi per Lista (selezione)", labels={"Seggi Assegnati":"Seggi"})
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Nessun dato per il grafico.")

with col2:
    st.markdown("Grafico a barre: distribuzione seggi per circoscrizione")
    totali_per_circ = df_filtrato.groupby("Circoscrizione")["Seggi Assegnati"].sum().reset_index().sort_values(by="Seggi Assegnati", ascending=False)
    if len(totali_per_circ) > 0:
        fig2 = px.bar(totali_per_circ, x="Circoscrizione", y="Seggi Assegnati", title="Seggi per Circoscrizione", labels={"Seggi Assegnati":"Seggi"})
        st.plotly_chart(fig2, use_container_width=True)
    else:
        st.info("Nessun dato per il grafico.")

# Grafico a barre stacked per ogni circoscrizione: seggi per lista
st.markdown("Grafico stacked: seggi per lista dentro ogni circoscrizione (selezionate)")
stack_df = df_filtrato.groupby(["Circoscrizione","Lista"])["Seggi Assegnati"].sum().reset_index()
if not stack_df.empty:
    fig3 = px.bar(stack_df, x="Circoscrizione", y="Seggi Assegnati", color="Lista", title="Seggi per Lista per Circoscrizione", labels={"Seggi Assegnati":"Seggi"})
    st.plotly_chart(fig3, use_container_width=True)
else:
    st.info("Nessun dato per il grafico stacked.")

# --- DOWNLOAD DATI ---
st.markdown("---")
st.markdown("### Scarica i dati filtrati")

# CSV
csv_buffer = io.BytesIO()
df_filtrato.to_csv(csv_buffer, index=False)
csv_bytes = csv_buffer.getvalue()

st.download_button(label="Scarica CSV", data=csv_bytes, file_name="result_filtrato.csv", mime="text/csv")

# Excel
excel_buffer = io.BytesIO()
with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
    df_filtrato.to_excel(writer, index=False, sheet_name="filtrato")
    pivot.to_excel(writer, sheet_name="pivot")
excel_bytes = excel_buffer.getvalue()
st.download_button(label="Scarica Excel", data=excel_bytes, file_name="result_filtrato.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

st.markdown("""
---
Note:
- L'app si limita a eseguire `main.py` (se richiesto) per generare `result.xlsx`. Assicurati che `main.py` non richieda input interattivi e che scriva `result.xlsx` nella cartella corrente.
- Se preferisci che l'app incorpori la logica di `main.py` senza eseguirlo come subprocess, posso aiutarti a refactorare il codice per importare le funzioni e richiamarle direttamente dall'interfaccia.
""")
