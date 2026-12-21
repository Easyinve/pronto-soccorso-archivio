"""Prime analisi sull'archivio. Richiede pandas (pip install pandas).

Uso:  python analisi/analisi.py [--da 2026-10-01] [--a 2026-12-31]

Unisce la serie oraria (data/orario) con la serie grezza (data/grezzo, riportata a medie orarie)
e scrive in analisi/output/:

  carico_giornaliero_aree.csv   persone in attesa (somma dei presidi) per area e giorno: media e massimo orario
  profilo_settimanale_aree.csv  media di persone in attesa per area, giorno della settimana e ora
  classifica_presidi.csv        presidi ordinati per attesa media, con picchi e ore oltre soglia
  codici_aree.csv               composizione per codice di chi è in attesa, per area
  copertura.csv                 ore con dati per presidio: serve a capire dove l'archivio ha buchi

Avvertenze per la lettura:
  - i numeri sono persone presenti in PS (in attesa / in visita), NON tempi di attesa;
  - le fonti regionali non misurano tutte allo stesso modo: confrontare aree diverse con cautela;
  - le ore sono ora locale italiana.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = Path(__file__).resolve().parent / "output"
CODICI = ["rosso", "arancione", "giallo", "verde", "bianco"]
GIORNI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
SOGLIA = 20  # persone in attesa oltre cui un'ora conta come "affollata"


def presidi_senza_visita() -> set[int]:
    """Presidi per cui le fotografie non riportano mai il numero di persone in visita."""
    file = list((DATA / "snapshot").rglob("*.csv"))
    if not file:
        return set()
    s = pd.concat(pd.read_csv(f, usecols=["id", "in_visita_totale"]) for f in file)
    pubblicato = s.groupby("id")["in_visita_totale"].apply(lambda x: x.notna().any())
    return set(pubblicato[~pubblicato].index)


def carica_serie() -> pd.DataFrame:
    parti = []
    orario = list((DATA / "orario").glob("*.csv"))
    if orario:
        parti.append(pd.concat(map(pd.read_csv, orario)))
    grezzo = list((DATA / "grezzo").rglob("*.csv"))
    if grezzo:
        g = pd.concat(map(pd.read_csv, grezzo))
        g["t"] = pd.to_datetime(g["t"], utc=True).dt.floor("h")
        num = ["attesa_totale", "attesa_bassa", "in_visita_totale"] + CODICI
        g = g.groupby(["regione", "id", "slug", "t"], as_index=False)[num].mean()
        g["fonte"] = "grezzo"
        parti.append(g)
    if not parti:
        raise SystemExit("Nessun dato in data/orario o data/grezzo")
    df = pd.concat(parti, ignore_index=True)
    df["t"] = pd.to_datetime(df["t"], utc=True)
    df["fonte"] = df.get("fonte", pd.Series(index=df.index)).fillna("orario")
    # dove esistono entrambe, la serie grezza ricalcolata ha la precedenza
    df = df.sort_values("fonte").drop_duplicates(["id", "t"], keep="first")
    # alcune fonti (Bolzano, Romagna) non pubblicano chi è in visita: la serie storica riporta 0,
    # che va trattato come dato mancante
    df.loc[df["id"].isin(presidi_senza_visita()), "in_visita_totale"] = float("nan")
    df["locale"] = df["t"].dt.tz_convert("Europe/Rome")
    df["giorno"] = df["locale"].dt.date
    df["ora"] = df["locale"].dt.hour
    df["dow"] = df["locale"].dt.dayofweek
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--da")
    ap.add_argument("--a")
    args = ap.parse_args()

    df = carica_serie()
    if args.da:
        df = df[df["locale"] >= pd.Timestamp(args.da, tz="Europe/Rome")]
    if args.a:
        df = df[df["locale"] < pd.Timestamp(args.a, tz="Europe/Rome") + pd.Timedelta(days=1)]
    anag = pd.read_csv(DATA / "anagrafica" / "presidi.csv")
    OUT.mkdir(exist_ok=True)

    # 1. carico giornaliero per area: somma dei presidi per ora, poi media/max nel giorno
    per_ora = df.groupby(["regione", "t", "giorno"], as_index=False).agg(
        attesa=("attesa_totale", "sum"), in_visita=("in_visita_totale", "sum"), presidi=("id", "nunique"))
    giornaliero = per_ora.groupby(["regione", "giorno"]).agg(
        attesa_media=("attesa", "mean"), attesa_max=("attesa", "max"),
        in_visita_media=("in_visita", "mean"), presidi_medi=("presidi", "mean"), ore=("t", "count")).round(1)
    giornaliero.to_csv(OUT / "carico_giornaliero_aree.csv")

    # 2. profilo settimanale (media per presidio, così le aree grandi e piccole sono confrontabili)
    prof = df.groupby(["regione", "dow", "ora"])["attesa_totale"].mean().round(2).reset_index()
    prof["giorno_settimana"] = prof["dow"].map(dict(enumerate(GIORNI)))
    prof.drop(columns="dow").to_csv(OUT / "profilo_settimanale_aree.csv", index=False)

    # 3. classifica presidi
    cl = df.groupby(["regione", "id"]).agg(
        attesa_media=("attesa_totale", "mean"), attesa_p90=("attesa_totale", lambda s: s.quantile(0.9)),
        attesa_max=("attesa_totale", "max"), in_visita_media=("in_visita_totale", "mean"),
        ore_con_dati=("t", "count"),
        ore_oltre_soglia=("attesa_totale", lambda s: int((s > SOGLIA).sum()))).reset_index()
    cl["quota_ore_oltre_soglia"] = (cl["ore_oltre_soglia"] / cl["ore_con_dati"]).round(3)
    cl = cl.merge(anag[["id", "nome_breve", "comune", "provincia", "classificazione"]], on="id", how="left")
    cl = cl.round(1).sort_values("attesa_media", ascending=False)
    cl.to_csv(OUT / "classifica_presidi.csv", index=False)

    # 4. composizione per codice
    cod = df.groupby("regione")[CODICI].sum()
    (cod.div(cod.sum(axis=1), axis=0) * 100).round(1).to_csv(OUT / "codici_aree.csv")

    # 5. copertura
    cop = df.groupby(["regione", "id"]).agg(prima=("t", "min"), ultima=("t", "max"), ore=("t", "count"))
    cop["ore_attese"] = ((cop["ultima"] - cop["prima"]).dt.total_seconds() / 3600 + 1).astype(int)
    cop["completezza"] = (cop["ore"] / cop["ore_attese"]).round(3)
    cop.to_csv(OUT / "copertura.csv")

    print(f"Periodo: {df['locale'].min():%Y-%m-%d %H:%M} → {df['locale'].max():%Y-%m-%d %H:%M}")
    print(f"Presidi: {df['id'].nunique()}, righe orarie: {len(df):,}")
    print("\nPresidi con più persone in attesa in media:")
    print(cl.head(10)[["regione", "nome_breve", "attesa_media", "attesa_p90", "quota_ore_oltre_soglia"]]
          .to_string(index=False))
    print(f"\nFile scritti in {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
