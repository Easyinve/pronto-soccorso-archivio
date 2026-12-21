"""Fotografia della situazione attuale di tutti i pronto soccorso.

Per ogni area chiama /regioni/{area}/presidi e salva:
  - data/snapshot/AAAA/MM/AAAA-MM-GG.csv  una riga per presidio e rilevazione
  - data/aree/AAAA/MM/AAAA-MM-GG.csv      gli indicatori aggregati per area
  - data/anagrafica/presidi.csv           l'anagrafica dei presidi (aggiornata)

Le righe sono deduplicate su (presidio, rilevato_il): un presidio fermo non genera duplicati.
I file giornalieri usano la data UTC della rilevazione.

Uso: python scripts/snapshot.py
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict

from common import CODICI, DATA, adesso_utc, aree, get_json, leggi_csv, log, ora_locale, scrivi_csv, unisci

COL_SNAPSHOT = (
    ["rilevato_il", "ora_locale", "aggiornato_fonte", "scaricato_il", "regione", "id", "slug", "nome_breve",
     "provincia", "stale", "ha_dati"]
    + [f"attesa_{c}" for c in CODICI]
    + [f"in_visita_{c}" for c in CODICI]
    + ["attesa_totale", "attesa_bassa", "in_visita_totale", "attesa_minuti", "osservazione_totale",
       "presenti_totali", "in_attesa_ricovero"]
    + [f"attesa_media_24h_{c}" for c in CODICI]
)

COL_AREE = (
    ["rilevato_il", "ora_locale", "scaricato_il", "regione", "presidi", "con_attesa", "attesa_totale",
     "attesa_bassa", "in_visita_totale", "stale"]
    + [f"attesa_{c}" for c in CODICI]
)

COL_ANAGRAFICA = ["id", "regione", "slug", "nome", "nome_breve", "indirizzo", "comune", "provincia", "azienda",
                  "azienda_codice", "lat", "lng", "area_servizio", "classificazione", "servizi_json",
                  "primo_visto", "ultimo_visto"]


def riga_presidio(p: dict, regione: str, scaricato: str) -> dict:
    r = {k: p.get(k) for k in COL_SNAPSHOT if k in p}
    r.update(regione=regione, scaricato_il=scaricato, ora_locale=ora_locale(p.get("rilevato_il")))
    for c in CODICI:
        r[f"attesa_{c}"] = (p.get("attesa") or {}).get(c)
        r[f"in_visita_{c}"] = (p.get("in_visita") or {}).get(c)
        r[f"attesa_media_24h_{c}"] = (p.get("attesa_media_24h") or {}).get(c)
    return r


def aggiorna_anagrafica(presidi: list[tuple[str, dict]], scaricato: str):
    path = DATA / "anagrafica" / "presidi.csv"
    esistenti = {r["id"]: r for r in leggi_csv(path)}
    for regione, p in presidi:
        vecchia = esistenti.get(str(p["id"]), {})
        servizi = p.get("servizi") or {}
        r = {k: p.get(k) for k in COL_ANAGRAFICA if k in p}
        r.update(
            regione=regione,
            area_servizio=servizi.get("area"),
            classificazione=servizi.get("classificazione"),
            servizi_json=json.dumps(servizi, ensure_ascii=False) if servizi else "",
            primo_visto=vecchia.get("primo_visto") or scaricato,
            ultimo_visto=scaricato,
        )
        esistenti[str(p["id"])] = r
    righe = sorted(esistenti.values(), key=lambda r: (r["regione"], int(r["id"])))
    scrivi_csv(path, righe, COL_ANAGRAFICA)


def main() -> int:
    scaricato = adesso_utc()
    per_giorno = defaultdict(list)
    aree_giorno = defaultdict(list)
    tutti = []
    errori = []
    for regione in aree():
        try:
            d = get_json(f"/regioni/{regione}/presidi")
        except Exception as e:  # una fonte giù non deve bloccare le altre
            log(f"{regione}: ERRORE {e}")
            errori.append(regione)
            continue
        for p in d["presidi"]:
            r = riga_presidio(p, regione, scaricato)
            per_giorno[p["rilevato_il"][:10]].append(r)
            tutti.append((regione, p))
        kpi = d.get("kpi") or {}
        a = {k: kpi.get(k) for k in COL_AREE if k in kpi}
        for c in CODICI:
            a[f"attesa_{c}"] = (kpi.get("per_codice") or {}).get(c)
        a.update(rilevato_il=d.get("rilevato_il"), ora_locale=ora_locale(d.get("rilevato_il")),
                 scaricato_il=scaricato, regione=regione)
        aree_giorno[(d.get("rilevato_il") or scaricato)[:10]].append(a)
        log(f"{regione}: {len(d['presidi'])} presidi, rilevato {d.get('rilevato_il')}")

    nuove = 0
    for giorno, righe in per_giorno.items():
        a, m, _ = giorno.split("-")
        nuove += unisci(DATA / "snapshot" / a / m / f"{giorno}.csv", righe, ("id", "rilevato_il"),
                        COL_SNAPSHOT, ("rilevato_il", "regione", "id"))
    for giorno, righe in aree_giorno.items():
        a, m, _ = giorno.split("-")
        unisci(DATA / "aree" / a / m / f"{giorno}.csv", righe, ("regione", "rilevato_il"),
               COL_AREE, ("rilevato_il", "regione"))
    if tutti:
        aggiorna_anagrafica(tutti, scaricato)
    log(f"Righe nuove: {nuove}. Aree con errori: {errori or 'nessuna'}")
    return 0 if tutti else 1


if __name__ == "__main__":
    sys.exit(main())
