import pandas as pd
from collections import Counter

def elezione_presidente(presidente_data):
    totale = presidente_data["N.ro Voti"].sum()
    df = presidente_data.copy()
    df["percentuale"] = (df["N.ro Voti"] / totale * 100).round(2)
    return df

def calcola_soglie_lista_ammessa(df: pd.DataFrame, data_presidente) -> pd.DataFrame:
    """
    df: DataFrame con colonne ["Lista", "Circoscrizione", "Presidente", "N.ro Voti"]
    Ritorna: DataFrame con:
        ["Lista", "Presidente", "Coalizione", "Voti Totali", "Percentuale",
         "Soglia Coalizione", "Soglia Lista", "Supera soglia coalizione",
         "Supera soglia lista", "Ammessa"]
    """
    # 1. Determina le coalizioni
    pres_counts = df.groupby("Presidente")["Lista"].nunique()

    def coalizione_label(row):
        return f"Coalizione {row['Presidente']}" if pres_counts[row['Presidente']] > 1 else "Lista singola"

    df = df.copy()
    df["Coalizione"] = df.apply(coalizione_label, axis=1)

    # 2. Aggrega voti di tutte le circoscrizioni per ogni lista
    agg = df.groupby(["Lista", "Presidente", "Coalizione"], as_index=False)["N.ro Voti"].sum()
    agg.rename(columns={"N.ro Voti": "Voti Totali"}, inplace=True)

    # 3. Percentuale sul totale voti
    totale_voti = data_presidente["N.ro Voti"].sum()
    agg["Percentuale"] = (agg["Voti Totali"] / totale_voti * 100).round(2)

    # 4. Soglie
    # soglia macro per coalizione (sempre 8%)
    voti_coalizione = agg.groupby("Coalizione")["Voti Totali"].sum().to_dict()
    agg["Soglia Coalizione"] = 8
    agg["Supera soglia coalizione"] = agg["Coalizione"].apply(
        lambda x: voti_coalizione[x] / totale_voti * 100 >= 8
    )

    # soglia micro per lista
    agg["Soglia Lista"] = agg["Coalizione"].apply(lambda x: 4 if "Coalizione" in x else 8)
    agg["Supera soglia lista"] = agg["Percentuale"] >= agg["Soglia Lista"]

    # 5. Determina se la lista è ammessa
    # - Lista singola: basta superare soglia coalizione
    # - Lista in coalizione: deve superare sia soglia coalizione che soglia lista
    def lista_ammessa(row):
        if "Lista singola" in row["Coalizione"]:
            # Deve superare la soglia lista, cioè 8%
            return row["Supera soglia lista"]
        else:
            # In coalizione: serve coalizione >= 8% e lista >= 4%
            return row["Supera soglia coalizione"] and row["Supera soglia lista"]

    agg["Ammessa"] = agg.apply(lista_ammessa, axis=1)

    return agg

def riparto_seggi_QEC(circoscrizioni: pd.DataFrame, liste_ammesse: list, seggi_per_circoscrizione: dict):
    """
    Ripartisce i seggi per ciascuna circoscrizione solo per le liste passate in liste_ammesse.

    Ritorna un DataFrame con:
    ["Lista", "Circoscrizione", "Voti Validati", "Seggi Assegnati", "Voti Residui"]
    """
    result = []

    # iteriamo su ciascuna circoscrizione
    for circ, seggi_tot in seggi_per_circoscrizione.items():
        # filtra il dataframe per la circoscrizione e le liste ammesse
        df_circ = circoscrizioni[
            (circoscrizioni["Circoscrizione"] == circ) &
            (circoscrizioni["Lista"].isin(liste_ammesse))
            ].copy()

        if df_circ.empty:
            continue

        # totale voti validi per le liste ammesse in quella circoscrizione
        totale_voti = df_circ["N.ro Voti"].sum()

        # calcolo QEC come intero del rapporto
        qec = totale_voti // seggi_tot

        # assegna seggi e calcola voti residui
        df_circ["QEC"]=qec
        df_circ["Seggi Assegnati"] = (df_circ["N.ro Voti"] / qec).astype(int)
        df_circ["Voti Residui"] = df_circ["N.ro Voti"] - (df_circ["Seggi Assegnati"] * qec)

        result.append(df_circ[["Lista", "Circoscrizione", "N.ro Voti", "Seggi Assegnati", "Voti Residui","QEC"]].rename(columns={"N.ro Voti": "Voti Validati"}))

    # concatena tutte le circoscrizioni
    return pd.concat(result, ignore_index=True)

def riparto_seggi_QER(dati: pd.DataFrame, seggi_residui: int):

    """
    Ripartisce i seggi residui con QER e poi li assegna alle circoscrizioni per ciascuna lista.

    dati: DataFrame con colonne ["Lista", "Circoscrizione", "Voti Residui", "Voti Validati", "QEC"]
    seggi_residui: numero totale di seggi residui da distribuire
    """
    # 1. Calcolo del QER
    QER = int(dati["Voti Residui"].sum() / seggi_residui)

    # 2. Somma voti residui e validati per lista
    agg_1 = dati.groupby("Lista", as_index=False)["Voti Residui"].sum()
    agg_2 = dati.groupby("Lista", as_index=False)["Voti Validati"].sum()
    agg = pd.merge(agg_1, agg_2, on="Lista", how="inner")

    # 3. Seggi interi e resti
    agg["Seggi Assegnati"] = (agg["Voti Residui"] // QER).astype(int)
    agg["Resto"] = agg["Voti Residui"] % QER

    # 4. Calcolo seggi mancanti
    seggi_assegnati = agg["Seggi Assegnati"].sum()
    seggi_da_assegnare = seggi_residui - seggi_assegnati

    # 5. Distribuzione dei seggi mancanti ai resti più alti
    if seggi_da_assegnare > 0:
        agg = agg.sort_values(by="Resto", ascending=False)
        agg.iloc[:seggi_da_assegnare, agg.columns.get_loc("Seggi Assegnati")] += 1
        agg = agg.sort_values(by="Lista")

    # 6. Distribuzione dei seggi alle circoscrizioni per ogni lista
    distribuzione = []
    for _, row in agg.iterrows():
        lista = row["Lista"]
        seggi_lista = row["Seggi Assegnati"]

        # filtra dati della lista
        dati_lista = dati[dati["Lista"] == lista].copy()
        dati_lista["Voti residuati circ"] = dati_lista["Voti Validati"] % dati_lista["QEC"]
        dati_lista["Perc residui su QEC"] = (dati_lista["Voti residuati circ"] / dati_lista["QEC"] * 100).round(2)

        # ordina per percentuale residui
        dati_lista = dati_lista.sort_values(by="Perc residui su QEC", ascending=False).reset_index(drop=True)
        dati_lista["Graduatoria"] = dati_lista.index + 1

        # assegna i seggi alle prime circoscrizioni in graduatoria
        dati_lista["Seggi Assegnati Circ"] = 0
        dati_lista.loc[dati_lista["Graduatoria"] <= seggi_lista, "Seggi Assegnati Circ"] = 1

        distribuzione.append(dati_lista[[
            "Lista", "Circoscrizione", "QEC", "Voti residuati circ",
            "Perc residui su QEC", "Graduatoria", "Seggi Assegnati Circ"
        ]])

    distribuzione_df = pd.concat(distribuzione, ignore_index=True)

    return distribuzione_df

def ulteriore_riparto_QR(
    dati, quoziente, liste_partiti, seggi_da_ripartire, graduatoria, storico=None
):
    """
    storico: DataFrame o dict con le assegnazioni già fatte, deve avere almeno
             colonne ["Lista", "Candidato","Circoscrizione","Seggi Assegnati"]
             Se None, si parte da zero.
    """

    # --- 1. Calcolo seggi per lista ---
    dati = dati[dati["Lista"].isin(liste_partiti)].copy()
    dati = dati.groupby("Lista").agg({"N.ro Voti": "sum"}).reset_index()
    dati["Voti Validi diviso QR"] = dati["N.ro Voti"] / quoziente
    dati["Seggi"] = dati["Voti Validi diviso QR"].astype(int)
    dati["Resti"] = dati["N.ro Voti"] - (dati["Seggi"] * quoziente)

    seggi_residui = seggi_da_ripartire - dati["Seggi"].sum()
    if seggi_residui > 0:
        dati = dati.sort_values(by=["Resti", "N.ro Voti"], ascending=[False, False]).reset_index(drop=True)
        idx = 0
        while seggi_residui > 0:
            dati.loc[idx, "Seggi"] += 1
            seggi_residui -= 1
            idx = (idx + 1) % len(dati)
        dati = dati.sort_values(by="Lista").reset_index(drop=True)

    assegnazioni = []

    # --- 2. Assegno candidati ---
    for _, row in dati.iterrows():
        lista = row["Lista"]
        seggi_lista = int(row["Seggi"])
        graduatoria_lista = graduatoria[graduatoria["Lista"] == lista].copy().reset_index(drop=True)
        if seggi_lista == 0 or graduatoria_lista.empty:
            continue

        if storico is not None and not storico.empty:
            storico_lista = storico[storico["Lista"] == lista].copy()
            seggi_per_circ_storico = storico_lista.groupby("Circoscrizione")["Seggi Assegnati"].sum().to_dict()
        else:
            seggi_per_circ_storico = {}

        # mappa posizioni dei candidati per circ
        positions = {}
        for i, circ in enumerate(graduatoria_lista["Circoscrizione"]):
            positions.setdefault(circ, []).append(i)

        # puntatori: offset per ogni circ
        pointers = {}
        for circ, pos_list in positions.items():
            already = int(seggi_per_circ_storico.get(circ, 0))
            pointers[circ] = already % len(pos_list)

        remaining = seggi_lista

        # --- Fase 1: 1 seggio per ogni circ senza seggi ---
        circ_senza = [c for c in positions.keys() if seggi_per_circ_storico.get(c, 0) == 0]
        for circ in graduatoria_lista["Circoscrizione"]:
            if remaining <= 0:
                break
            if circ in circ_senza:
                idx_local = positions[circ][pointers[circ] % len(positions[circ])]
                cand = graduatoria_lista.loc[idx_local].copy()
                cand["Seggi Assegnati"] = 1
                assegnazioni.append(cand)
                pointers[circ] = (pointers[circ] + 1) % len(positions[circ])
                seggi_per_circ_storico[circ] = seggi_per_circ_storico.get(circ, 0) + 1
                circ_senza.remove(circ)
                remaining -= 1

        # --- Fase 2: round-robin sulle circ ---
        circ_list = list(positions.keys())
        circ_idx = 0
        while remaining > 0:
            circ = circ_list[circ_idx % len(circ_list)]
            idx_local = positions[circ][pointers[circ] % len(positions[circ])]
            cand = graduatoria_lista.loc[idx_local].copy()
            cand["Seggi Assegnati"] = 1
            assegnazioni.append(cand)
            pointers[circ] = (pointers[circ] + 1) % len(positions[circ])
            seggi_per_circ_storico[circ] = seggi_per_circ_storico.get(circ, 0) + 1
            remaining -= 1
            circ_idx += 1

    assegnazioni = pd.DataFrame(assegnazioni)

    if assegnazioni.empty:
        riepilogo_circoscrizioni = pd.DataFrame(columns=["Lista", "Circoscrizione", "Graduatoria", "Seggi Assegnati"])
    else:
        riepilogo_circoscrizioni = (
            assegnazioni.groupby(["Lista", "Circoscrizione", "Graduatoria"])
            .agg({"Seggi Assegnati": "sum"})
            .reset_index()
        )

    return dati, assegnazioni, riepilogo_circoscrizioni

def riassumi_tutto(df1,df2):
    # Concateno tutti i DataFrame
    df_concat = pd.concat([df1, df2], ignore_index=True)

    # Raggruppo per Lista e Circoscrizione e sommo i seggi
    df_riepilogo = (
        df_concat.groupby(["Lista", "Circoscrizione"])
        .agg({"Seggi Assegnati": "sum"})
        .reset_index()
    )

    return df_riepilogo

def riparto_opposizione(a,b,d):
    # a = dataframe con colonne ["Presidente", "N.ro Voti"]
    # b = quoziente
    # c = (non usato nella tua bozza, lo lascio come parametro placeholder)
    # d = numero totale di seggi da ripartire

    # --- 1. Calcolo base ---
    a["Coalizione"] = "Coalizione " + a["Presidente"]
    a = a.groupby("Coalizione").agg({"N.ro Voti": "sum"}).reset_index()

    a["N.ro Seggi da ripartire"] = (a["N.ro Voti"] / b).astype(int)
    a["Resti"] = a["N.ro Voti"] - a["N.ro Seggi da ripartire"] * b

    seggi_assegnati = a["N.ro Seggi da ripartire"].sum()
    to_assign = d - seggi_assegnati

    # --- 2. Riparto dei seggi residui ---
    if to_assign > 0:
        # Ordino per Resti decrescenti e Voti decrescenti come tie-break
        a = a.sort_values(by=["Resti", "N.ro Voti"], ascending=[False, False]).reset_index(drop=True)

        idx = 0
        while to_assign > 0:
            a.loc[idx, "N.ro Seggi da ripartire"] += 1
            to_assign -= 1
            idx = (idx + 1) % len(a)

        # Riordino per nome coalizione per leggibilità
        a = a.sort_values(by="Coalizione").reset_index(drop=True)

    return a

def riparto_opposizione_2_1(a, b, d):
    """
    a = dataframe con colonne ["Lista", "Circoscrizione", "N.ro Voti"]
    b = quoziente
    d = numero totale di seggi da ripartire
    Ritorna:
      - DataFrame con seggi assegnati
      - lista che ha ricevuto l'ultimo seggio (ultimo_residuo)
    """

    # --- 1. Calcolo base ---
    a = a.groupby("Lista").agg({"N.ro Voti": "sum"}).reset_index()

    a["N.ro Seggi da ripartire"] = (a["N.ro Voti"] / b).astype(int)
    a["Resti"] = a["N.ro Voti"] - a["N.ro Seggi da ripartire"] * b

    seggi_assegnati = a["N.ro Seggi da ripartire"].sum()
    to_assign = d - seggi_assegnati

    ultimo_residuo = None  # variabile per tenere traccia dell'ultimo seggio assegnato

    # --- 2. Riparto dei seggi residui ---
    if to_assign > 0:
        # Ordino per Resti decrescenti e Voti decrescenti come tie-break
        a = a.sort_values(by=["Resti", "N.ro Voti"], ascending=[False, False]).reset_index(drop=True)
        idx = 0
        while to_assign > 0:
            a.loc[idx, "N.ro Seggi da ripartire"] += 1
            ultimo_residuo = a.loc[idx, "Lista"]  # aggiorno l'ultima lista che riceve il seggio
            to_assign -= 1
            idx = (idx + 1) % len(a)
    else:
        ultimo_residuo = a["Lista"].loc[0]

    return a, ultimo_residuo

def riparto_opposizione_2(a, b, d):
    """
    a = dataframe con colonne ["Lista", "Circoscrizione", "N.ro Voti"]
    b = quoziente
    d = numero totale di seggi da ripartire
    Ritorna:
      - DataFrame con seggi assegnati
      - lista che ha ricevuto l'ultimo seggio (ultimo_residuo)
    """

    # --- 1. Calcolo base ---
    a = a.groupby("Lista").agg({"N.ro Voti": "sum"}).reset_index()

    a["N.ro Seggi da ripartire"] = (a["N.ro Voti"] / b).astype(int)
    a["Resti"] = a["N.ro Voti"] - a["N.ro Seggi da ripartire"] * b

    seggi_assegnati = a["N.ro Seggi da ripartire"].sum()
    to_assign = d - seggi_assegnati

    ultimo_residuo = None  # variabile per tenere traccia dell'ultimo seggio assegnato

    # --- 2. Riparto dei seggi residui ---
    if to_assign > 0:
        # Ordino per Resti decrescenti e Voti decrescenti come tie-break
        a = a.sort_values(by=["Resti", "N.ro Voti"], ascending=[False, False]).reset_index(drop=True)
        idx = 0
        while to_assign > 0:
            a.loc[idx, "N.ro Seggi da ripartire"] += 1
            to_assign -= 1
            idx = (idx + 1) % len(a)

    return a

def assegna_seggi_da_prima_libera_v2(graduatoria: pd.DataFrame,
                                  seggi_da_assegnare: int,
                                  storico: dict,
                                  last_assign: int,
                                  partito: str) -> (pd.DataFrame, str):
    """
    Assegna `seggi_da_assegnare` seguendo l'ordine di graduatoria (colonna "Graduatoria"
    crescente). L'assegnazione parte dalla PRIMA circoscrizione in graduatoria che ha
    ancora 0 seggi nello storico. Se non ce ne sono (tutti > 0), parte dalla prima
    con minimo storico.

    Parametri
    - graduatoria: DataFrame con almeno le colonne ["Circoscrizione", "Graduatoria"].
    - seggi_da_assegnare: int, quanti seggi assegnare ora.
    - storico: dict { "Circ": numero_seggi_gia_assegnati } (manca => 0).
    - last_assign: int, numero iterazione precedente (serve solo per colonna "N.ro Iterazione Assegnazione").
    - partito: str, il nome del partito a cui stiamo assegnando seggi (serve per tracciare l’ultima circoscrizione assegnata).

    Ritorna
    - DataFrame aggiornato con colonne aggiunte:
      ["Seggi Storico", "Seggi Nuovi", "Seggi Totali", "N.ro Iterazione Assegnazione"]
    - ultima circoscrizione a cui è stato assegnato un seggio per il partito
    """

    # preparo la graduatoria ordinata
    grad = graduatoria.copy()
    if "Graduatoria" in grad.columns:
        grad = grad.sort_values("Graduatoria").reset_index(drop=True)
    else:
        grad = grad.reset_index(drop=True)  # assume già in ordine se manca 'Graduatoria'

    # mappa storico (default 0)
    seggi_storico_map = {c: int(storico.get(c, 0)) for c in grad["Circoscrizione"]}
    grad["Seggi Storico"] = grad["Circoscrizione"].map(lambda c: seggi_storico_map.get(c, 0)).astype(int)

    M = len(grad)
    if M == 0 or seggi_da_assegnare <= 0:
        grad["Seggi Nuovi"] = 0
        grad["Seggi Totali"] = grad["Seggi Storico"]
        grad["N.ro Iterazione Assegnazione"] = last_assign + 1
        return grad, None

    # trova la prima con storico == 0
    zero_idx = grad.index[grad["Seggi Storico"] == 0].tolist()
    if zero_idx:
        start_idx = zero_idx[0]
    else:
        # fallback: prima con numero minimo di seggi
        min_val = grad["Seggi Storico"].min()
        start_idx = grad.index[grad["Seggi Storico"] == min_val][0]

    # ciclo di assegnazione: assegno 1 seggio per circ in ordine da start_idx (wrap-around)
    seggi_nuovi = Counter()
    last_circ_assigned = None  # traccia ultima circoscrizione assegnata per il partito
    for i in range(seggi_da_assegnare):
        idx = (start_idx + i) % M
        circ = grad.at[idx, "Circoscrizione"]
        seggi_nuovi[circ] += 1
        last_circ_assigned = circ  # aggiorno ogni volta, alla fine sarà l'ultima

    grad["Seggi Nuovi"] = grad["Circoscrizione"].map(lambda c: seggi_nuovi.get(c, 0)).astype(int)
    grad["Seggi Totali"] = grad["Seggi Storico"] + grad["Seggi Nuovi"]
    grad["N.ro Iterazione Assegnazione"] = last_assign + 1

    return grad, last_circ_assigned, partito


def assegna_seggi_da_prima_libera_v1(graduatoria: pd.DataFrame,
                                  seggi_da_assegnare: int,
                                  storico: dict,
                                  last_assign: int) -> pd.DataFrame:
    """
    Assegna `seggi_da_assegnare` seguendo l'ordine di graduatoria (colonna "Graduatoria"
    crescente). L'assegnazione parte dalla PRIMA circoscrizione in graduatoria che ha
    ancora 0 seggi nello storico. Se non ce ne sono (tutti > 0), parte dalla prima
    con minimo storico.

    Parametri
    - graduatoria: DataFrame con almeno le colonne ["Circ", "Graduatoria"].
                   Se non è ordinato, la funzione lo ordina per "Graduatoria".
    - seggi_da_assegnare: int, quanti seggi assegnare ora.
    - storico: dict { "Circ": numero_seggi_gia_assegnati } (manca => 0).

    Ritorna
    - DataFrame ordinato per "Graduatoria" con colonne aggiunte:
      ["Seggi Storico", "Seggi Nuovi", "Seggi Totali"]
    """
    # preparo la graduatoria ordinata
    grad = graduatoria.copy()
    if "Graduatoria" in grad.columns:
        grad = grad.sort_values("Graduatoria").reset_index(drop=True)
    else:
        grad = grad.reset_index(drop=True)  # assume già in ordine se manca 'Graduatoria'

    # mappa storico (default 0)
    seggi_storico_map = {c: int(storico.get(c, 0)) for c in grad["Circoscrizione"]}
    grad["Seggi Storico"] = grad["Circoscrizione"].map(lambda c: seggi_storico_map.get(c, 0)).astype(int)

    M = len(grad)
    if M == 0 or seggi_da_assegnare <= 0:
        grad["Seggi Nuovi"] = 0
        grad["Seggi Totali"] = grad["Seggi Storico"]
        return grad

    # trova la prima con storico == 0
    zero_idx = grad.index[grad["Seggi Storico"] == 0].tolist()
    if zero_idx:
        start_idx = zero_idx[0]
    else:
        # fallback: prima con numero minimo di seggi
        min_val = grad["Seggi Storico"].min()
        start_idx = grad.index[grad["Seggi Storico"] == min_val][0]

    # ciclo di assegnazione: assegno 1 seggio per circ in ordine da start_idx (wrap-around)
    seggi_nuovi = Counter()
    for i in range(seggi_da_assegnare):
        idx = (start_idx + i) % M
        circ = grad.at[idx, "Circoscrizione"]
        seggi_nuovi[circ] += 1

    grad["Seggi Nuovi"] = grad["Circoscrizione"].map(lambda c: seggi_nuovi.get(c, 0)).astype(int)
    grad["Seggi Totali"] = grad["Seggi Storico"] + grad["Seggi Nuovi"]

    grad["N.ro Iterazione Assegnazione"] = last_assign+1
    return grad


if __name__ == '__main__':
    presidente = pd.read_excel("presidente.xlsx")
    circoscrizioni = pd.read_excel("circoscrizioni.xlsx")
    seggi_per_circoscrizione = {"BA": 8, "BAT": 3, "BRI": 3, "FG": 5, "LE": 6, "TA": 4}

    result_presidente = elezione_presidente(presidente)
    result_circoscrizione = calcola_soglie_lista_ammessa(circoscrizioni, presidente)

    liste_ammesse_al_riparto = list(result_circoscrizione[result_circoscrizione["Ammessa"]==True]["Lista"])
    lista_circoscrizioni = circoscrizioni["Circoscrizione"].unique().tolist()

    riparto_QEC = riparto_seggi_QEC(circoscrizioni, liste_ammesse_al_riparto, seggi_per_circoscrizione)
    riparto_QEC["N.ro Iterazione Assegnazione"]=1

    memoria_storica_assegnazioni = riparto_QEC.copy()
    memoria_storica_assegnazioni["Graduatoria"]=0
    memoria_storica_assegnazioni = memoria_storica_assegnazioni[["Lista", "Circoscrizione","Seggi Assegnati","N.ro Iterazione Assegnazione","Graduatoria"]]

    totale_seggi_assegnati_QEC = riparto_QEC["Seggi Assegnati"].sum()
    # adesso bisogna fare il riparto con Q.E.R. dei seggi rimanenti dai 23 della circoscrizione
    seggi_da_ripartire = 23-totale_seggi_assegnati_QEC

    if seggi_da_ripartire>0:
        riparto_QER = riparto_seggi_QER(riparto_QEC, seggi_da_ripartire)
        graduatoria = riparto_QER.copy()
        graduatoria = graduatoria[["Lista", "Circoscrizione", "Graduatoria"]]
        riparto_QER = riparto_QER.rename(columns={"Seggi Assegnati Circ": "Seggi Assegnati"})
        riparto_QER_copy= riparto_QER.copy()
        riparto_QER_copy["N.ro Iterazione Assegnazione"]=2
        riparto_QER_copy = riparto_QER_copy[["Lista", "Circoscrizione", "Seggi Assegnati", "N.ro Iterazione Assegnazione","Graduatoria"]]

    memoria_storica_assegnazioni = pd.concat([memoria_storica_assegnazioni, riparto_QER_copy], ignore_index=True)

    # ok ora ho completato l'assegnazione dei 23 seggi adesso devo assegnare premio maggioranza
    presidente_ordinato = presidente.sort_values(by="N.ro Voti", ascending=False)
    vincitore = presidente_ordinato.loc[0,"Cognome"]
    liste_della_maggioranza = list(set(circoscrizioni[circoscrizioni["Presidente"]==vincitore]["Lista"]))
    liste_opposizione = list(set(circoscrizioni[circoscrizioni["Presidente"]!=vincitore]["Lista"]))
    seggi_maggioranza_QEC = 0
    seggi_maggioranza_QER = 0
    for lista in liste_della_maggioranza:
        seggio = riparto_QEC[riparto_QEC["Lista"]==lista]["Seggi Assegnati"].sum()
        seggi_maggioranza_QEC = seggi_maggioranza_QEC + seggio
        seggio = riparto_QER[riparto_QER["Lista"] == lista]["Seggi Assegnati"].sum()
        seggi_maggioranza_QER = seggi_maggioranza_QER + seggio
    seggi_maggioranza = seggi_maggioranza_QEC+seggi_maggioranza_QER

    # calcolo il premio di maggioranza
    # 1. Totale voti
    totale_voti = presidente["N.ro Voti"].sum()

    # 2. Calcolo percentuale
    presidente["Percentuale"] = (presidente["N.ro Voti"] / totale_voti) * 100

    # 3. Ordinamento per trovare il primo
    presidente = presidente.sort_values(by="Percentuale", ascending=False).reset_index(drop=True)
    presidente_secondo_classificato = presidente["Cognome"].loc[1]
    # 4. Calcolo premio di maggioranza
    primo = presidente.loc[0, "Percentuale"]
    vincitore = presidente.loc[0, "Cognome"]

    if primo > 40:
        seggi = 29
    elif 35 <= primo <= 40:
        seggi = 28
    else:
        seggi = 27

    ############################# COALIZIONE MAGGIORANZA ###############################################################
    ulteriori_seggi_da_assegnare_maggioranza = seggi-seggi_maggioranza
    quoziente = (circoscrizioni[circoscrizioni["Presidente"]==vincitore]["N.ro Voti"].sum()/ulteriori_seggi_da_assegnare_maggioranza).astype(int)
    liste_per_ulteriore_riparto = list(set(riparto_QEC[riparto_QEC["Lista"].isin(liste_della_maggioranza)]["Lista"]))
    result_ulteriore_riparto_QR_1, result_ulteriore_riparto_QR_2, result_ulteriore_riparto_QR_3  = ulteriore_riparto_QR(circoscrizioni[circoscrizioni["Lista"].isin(liste_della_maggioranza)],
                                                                                                                        quoziente,
                                                                                                                        liste_per_ulteriore_riparto,
                                                                                                                        ulteriori_seggi_da_assegnare_maggioranza,
                                                                                                                        riparto_QER[["Lista","Circoscrizione","Perc residui su QEC","Graduatoria"]],
                                                                                                                        memoria_storica_assegnazioni)

    result_ulteriore_riparto_QR_3["N.ro Iterazione Assegnazione"]=3
    result_ulteriore_riparto_QR_3 = result_ulteriore_riparto_QR_3[["Lista", "Circoscrizione", "Seggi Assegnati", "N.ro Iterazione Assegnazione","Graduatoria"]]
    memoria_storica_assegnazioni = pd.concat([memoria_storica_assegnazioni, result_ulteriore_riparto_QR_3],
                                             ignore_index=True)

    #################################################################################################################

    # a questo punto devo vedere quanti seggi mancano ancora per completare i 50
    seggi_finali_da_assegnare = 50 - riparto_QEC["Seggi Assegnati"].sum() - riparto_QER["Seggi Assegnati"].sum()-result_ulteriore_riparto_QR_3["Seggi Assegnati"].sum()

    ############################### COALIZIONE OPPOSIZIONE #############################################################

    # da liste opposizione devi prendere i cognomi dei presidenti e poi fai la somma dei voti

    nomi_presidenti = list(set(circoscrizioni[circoscrizioni["Lista"].isin(liste_opposizione)]["Presidente"]))

    vincitori = list(set(result_circoscrizione[result_circoscrizione["Ammessa"]==True]["Presidente"]))
    vincitori.remove(vincitore)

    #adesso prendo tutte le liste in cui stanno i vincitori
    liste_opposizione = list(set(circoscrizioni[circoscrizioni["Presidente"].isin(vincitori)]["Lista"]))

    ####### modifica delle 21.06 del 29/9/25 ########################################
    liste_opposizione = [elemento for elemento in liste_opposizione if elemento in liste_ammesse_al_riparto]
    voti = circoscrizioni[circoscrizioni["Lista"].isin(liste_opposizione)]["N.ro Voti"].sum()
    # voti = circoscrizioni[circoscrizioni["Presidente"].isin(vincitori)]["N.ro Voti"].sum()
    ##################################################################


    quoziente = (voti / seggi_finali_da_assegnare).astype(int)
    riparto_seggi_opposizione = riparto_opposizione(circoscrizioni[circoscrizioni["Lista"].isin(liste_opposizione)],
                                                    quoziente,
                                                    seggi_finali_da_assegnare)
    # vedo quindi l'opposizione da quante coalizioni è fatta
    riparto_finale_list = []

    for elemento in vincitori:
        liste_opposizione = list(set(circoscrizioni[circoscrizioni["Presidente"] == elemento]["Lista"]))
        voti = circoscrizioni[circoscrizioni["Lista"].isin(liste_opposizione)]["N.ro Voti"].sum()
        liste_opposizione = list(set(liste_opposizione) & set(liste_ammesse_al_riparto))

        counter = 0
        seggi_da_ripartire_2 = riparto_seggi_opposizione[riparto_seggi_opposizione["Coalizione"].str.contains(elemento, case=False, na=False)].iloc[0]["N.ro Seggi da ripartire"]
        if seggi_da_ripartire_2>0:
            quoziente = int(voti / seggi_da_ripartire_2)
            if elemento==presidente_secondo_classificato:
                seggio_da_eliminare_per_secondo_classificato = True
                df_riparto, ultima_assegnazione = riparto_opposizione_2_1(circoscrizioni[circoscrizioni["Lista"].isin(liste_opposizione)], quoziente, seggi_da_ripartire_2)
            else:
                seggio_da_eliminare_per_secondo_classificato = False
            df_riparto = riparto_opposizione_2(circoscrizioni[circoscrizioni["Lista"].isin(liste_opposizione)],quoziente,seggi_da_ripartire_2)

        riparto_finale_list.append(df_riparto)

    # Unisci tutto in un unico DataFrame
    riparto_finale = pd.concat(riparto_finale_list, ignore_index=True)
    ####################################################################################################################################
    graduatoria_finale = []
    for partito in list(set(riparto_finale["Lista"])):
        storico = memoria_storica_assegnazioni[memoria_storica_assegnazioni["Lista"]==partito]
        storico = storico[storico['N.ro Iterazione Assegnazione'] != 1]
        storico = storico.groupby("Circoscrizione")["Seggi Assegnati"].sum().to_dict()
        ultima_iterazione = max(memoria_storica_assegnazioni["N.ro Iterazione Assegnazione"])
        if partito == ultima_assegnazione:
            graduatoria_finale_df, circoscrizione_da_eliminare, partito_da_eliminare = assegna_seggi_da_prima_libera_v2(graduatoria[graduatoria["Lista"]==partito],
                                                                riparto_finale[riparto_finale["Lista"]==partito]["N.ro Seggi da ripartire"].iloc[0],
                                                                storico,
                                                                ultima_iterazione,
                                                                ultima_assegnazione)
        else:
            graduatoria_finale_df = assegna_seggi_da_prima_libera_v1(
                graduatoria[graduatoria["Lista"] == partito],
                riparto_finale[riparto_finale["Lista"] == partito]["N.ro Seggi da ripartire"].iloc[0],
                storico,
                ultima_iterazione)

        graduatoria_finale.append(graduatoria_finale_df)


    # a questo punto posso riassumere tutti i risultati
    graduatoria_finale = pd.concat(graduatoria_finale, ignore_index=True)
    graduatoria_finale = graduatoria_finale[["Lista","Circoscrizione","Seggi Nuovi","N.ro Iterazione Assegnazione","Graduatoria"]]
    graduatoria_finale.rename(columns={"Seggi Nuovi": "Seggi Assegnati"}, inplace=True)
    memoria_storica_assegnazioni = pd.concat([memoria_storica_assegnazioni, graduatoria_finale], ignore_index=True)

    ####### prima di esportare i risultati devo togliere un seggio all'opposizione per darlo al secondo classificato dei presidenti ########
    mask = (
            (memoria_storica_assegnazioni["Lista"] == partito_da_eliminare) &
            (memoria_storica_assegnazioni["Circoscrizione"] == circoscrizione_da_eliminare) &
            (memoria_storica_assegnazioni["N.ro Iterazione Assegnazione"] ==
             memoria_storica_assegnazioni["N.ro Iterazione Assegnazione"].max())
    )
    idx = memoria_storica_assegnazioni.index[mask][0]  # prendo il primo indice che soddisfa la condizione
    memoria_storica_assegnazioni.loc[idx, "Seggi Assegnati"] -= 1

    #### prima di scrivere il file excel devo attribuire il seggio al secondo classificato ######
    # nuova riga come dizionario
    new_row = {"Lista": partito_da_eliminare, "Circoscrizione": circoscrizione_da_eliminare, "Seggi Assegnati": 1, "N.ro Iterazione Assegnazione": max(memoria_storica_assegnazioni["N.ro Iterazione Assegnazione"])+1, "Graduatoria": "Seggio Assegnato al secondo classificato tra i Presidenti"}
    # trasformo in DataFrame
    new_df = pd.DataFrame([new_row])
    memoria_storica_assegnazioni = pd.concat([memoria_storica_assegnazioni, new_df], ignore_index=True)
    memoria_storica_assegnazioni.to_excel("result.xlsx")
    print('ciao')
