"""Tasso di affollamento dei pronto soccorso. Richiede pandas.

Uso:  python analisi/affollamento.py

DEFINIZIONE
  presenti             = in attesa + in visita (per le fonti che non pubblicano chi è in visita,
                         solo in attesa: colonna solo_attesa = 1)
  capacita_rif         = 95° percentile dei presenti orari del presidio nei suoi primi 60 giorni
                         di dati (periodo di riferimento). È una "capacità osservata": il livello che
                         il presidio supera solo nel 5% delle ore del periodo di riferimento.
  tasso_affollamento   = presenti / capacita_rif × 100
                         100 = il presidio è al livello dei suoi picchi abituali; oltre 100 li supera.
  rapporto_attesa_visita = in attesa / in visita: quante persone aspettano per ogni paziente in carico.
                         Non dipende dalla capacità ed è un segnale di saturazione del flusso.

Il periodo di riferimento è fisso: i valori già calcolati non cambiano quando arrivano dati nuovi,
così si possono confrontare mesi diversi. Finché un presidio non ha 60 giorni di dati la capacità è
provvisoria (capacita_provvisoria = 1) e viene ricalcolata.

Non esiste un dato pubblico sui posti di trattamento dei PS: questo indice misura l'affollamento di
un presidio rispetto a se stesso, non rispetto a uno standard. Confronti tra presidi diversi vanno letti
come "quanto ciascuno è sopra la propria norma".

OUTPUT (in data/derivati/)
  capacita_presidi.csv                 capacità di riferimento e periodo per presidio
  affollamento_orario/AAAA-MM.csv      serie oraria con presenti, tasso e rapporto attesa/visita
  affollamento_giornaliero_aree.csv    tasso per area e giorno (somma presenti / somma capacità)
  affollamento_giornaliero_presidi.csv tasso medio e massimo per presidio e giorno
  situazione_attuale.csv               tasso istantaneo dall'ultima fotografia di ogni presidio
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from analisi import DATA, carica_serie, presidi_senza_visita

OUT = DATA / "derivati"
GIORNI_RIF = 60
ORE_MINIME = 24 * 14  # sotto due settimane di dati la capacità non si calcola
QUANTILE = 0.95


def capacita(df: pd.DataFrame, anag: pd.DataFrame) -> pd.DataFrame:
    righe = []
    for (regione, pid), g in df.groupby(["regione", "id"]):
        inizio = g["t"].min()
        fine_rif = inizio + pd.Timedelta(days=GIORNI_RIF)
        rif = g[g["t"] < fine_rif]["presenti"].dropna()
        provvisoria = g["t"].max() < fine_rif
        cap = rif.quantile(QUANTILE) if len(rif) >= ORE_MINIME else np.nan
        righe.append({
            "regione": regione, "id": pid,
            "riferimento_da": inizio.strftime("%Y-%m-%d"),
            "riferimento_a": min(fine_rif, g["t"].max()).strftime("%Y-%m-%d"),
            "ore_riferimento": len(rif),
            "presenti_mediana_rif": rif.median(),
            "capacita_rif": cap if cap and cap > 0 else np.nan,
            "capacita_provvisoria": int(provvisoria),
            "solo_attesa": int(g["solo_attesa"].iloc[0]),
        })
    c = pd.DataFrame(righe).merge(anag[["id", "nome_breve", "comune", "provincia", "classificazione"]],
                                  on="id", how="left")
    return c.round(2)


def main():
    df = carica_serie()
    anag = pd.read_csv(DATA / "anagrafica" / "presidi.csv")
    senza_visita = presidi_senza_visita()

    df["solo_attesa"] = df["id"].isin(senza_visita).astype(int)
    df["presenti"] = df["attesa_totale"] + df["in_visita_totale"].fillna(0)
    cap = capacita(df, anag)
    df = df.merge(cap[["id", "capacita_rif"]], on="id", how="left")
    df["tasso_affollamento"] = (df["presenti"] / df["capacita_rif"] * 100).round(1)
    df["rapporto_attesa_visita"] = (df["attesa_totale"] / df["in_visita_totale"].replace(0, np.nan)).round(2)

    OUT.mkdir(parents=True, exist_ok=True)
    cap.to_csv(OUT / "capacita_presidi.csv", index=False)

    # serie oraria, un file per mese (i mesi chiusi non cambiano più)
    df["mese"] = df["locale"].dt.strftime("%Y-%m")
    df["ora_locale"] = df["locale"].dt.strftime("%Y-%m-%d %H:%M")
    df["t_utc"] = df["t"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    col = ["t_utc", "ora_locale", "regione", "id", "attesa_totale", "in_visita_totale", "presenti",
           "capacita_rif", "tasso_affollamento", "rapporto_attesa_visita", "solo_attesa"]
    (OUT / "affollamento_orario").mkdir(exist_ok=True)
    for mese, g in df.groupby("mese"):
        g.sort_values(["t_utc", "regione", "id"])[col].round(2).rename(columns={"t_utc": "t"}).to_csv(
            OUT / "affollamento_orario" / f"{mese}.csv", index=False)

    # giornaliero per presidio
    gp = df.groupby(["regione", "id", "giorno"]).agg(
        presenti_medi=("presenti", "mean"), tasso_medio=("tasso_affollamento", "mean"),
        tasso_max=("tasso_affollamento", "max"),
        ore_oltre_100=("tasso_affollamento", lambda s: int((s > 100).sum())),
        ore=("t", "count")).round(1).reset_index()
    gp.to_csv(OUT / "affollamento_giornaliero_presidi.csv", index=False)

    # giornaliero per area: solo presidi con capacità, tasso = somma presenti / somma capacità
    con_cap = df[df["capacita_rif"].notna()]
    per_ora = con_cap.groupby(["regione", "giorno", "t"]).agg(
        presenti=("presenti", "sum"), capacita=("capacita_rif", "sum"), presidi=("id", "nunique"),
        presidi_oltre_100=("tasso_affollamento", lambda s: int((s > 100).sum()))).reset_index()
    per_ora["tasso"] = per_ora["presenti"] / per_ora["capacita"] * 100
    ga = per_ora.groupby(["regione", "giorno"]).agg(
        tasso_medio=("tasso", "mean"), tasso_max=("tasso", "max"), presidi=("presidi", "max"),
        media_presidi_oltre_100=("presidi_oltre_100", "mean"), ore=("t", "count")).round(1).reset_index()
    ga.to_csv(OUT / "affollamento_giornaliero_aree.csv", index=False)

    # situazione attuale dall'ultima fotografia
    file = sorted((DATA / "snapshot").rglob("*.csv"))[-3:]
    if file:
        s = pd.concat(map(pd.read_csv, file)).sort_values("rilevato_il").drop_duplicates("id", keep="last")
        s["presenti"] = s["attesa_totale"] + s["in_visita_totale"].fillna(0)
        s = s.merge(cap[["id", "capacita_rif", "solo_attesa"]], on="id", how="left")
        s["tasso_affollamento"] = (s["presenti"] / s["capacita_rif"] * 100).round(1)
        s["rapporto_attesa_visita"] = (s["attesa_totale"] / s["in_visita_totale"].replace(0, np.nan)).round(2)
        s[["rilevato_il", "ora_locale", "regione", "id", "nome_breve", "provincia", "stale", "attesa_totale",
           "in_visita_totale", "presenti", "capacita_rif", "tasso_affollamento", "rapporto_attesa_visita",
           "solo_attesa"]].sort_values("tasso_affollamento", ascending=False).to_csv(
            OUT / "situazione_attuale.csv", index=False)

    print(f"Presidi con capacità calcolata: {cap['capacita_rif'].notna().sum()} su {len(cap)}")
    ultimi = sorted(ga["giorno"].unique())[-7:]
    sett = ga[ga["giorno"].isin(ultimi)].groupby("regione")["tasso_medio"].mean().sort_values(ascending=False)
    print("\nTasso di affollamento medio per area, ultimi 7 giorni:")
    print(sett.round(1).to_string())


if __name__ == "__main__":
    main()
