"""Serie storica di ogni presidio, da /regioni/{area}/presidi/{slug}/storico.

L'API conserva il dato grezzo (ogni 10 minuti circa) per 48 ore; oltre restituisce medie orarie
(fino a 90 giorni). Due modalità:

  python scripts/storico.py grezzo    # ultime 24 ore a 10 minuti -> data/grezzo/AAAA/MM/AAAA-MM-GG.csv
  python scripts/storico.py orario    # ultimi 90 giorni, medie orarie -> data/orario/AAAA-MM.csv

`grezzo` va eseguito almeno una volta al giorno (la GitHub Action lo fa ogni 12 ore).
`orario` serve per recuperare il periodo precedente all'avvio dell'archivio (dal 1° ottobre 2026).

Nota: la serie storica contiene solo le persone in attesa per codice e il totale in visita.
Il dettaglio "in visita" per codice è solo nelle fotografie (snapshot.py).
"""
from __future__ import annotations

import sys
from collections import defaultdict

from common import CODICI, DATA, adesso_utc, aree, get_json, log, ora_locale, unisci

COL = (["t", "ora_locale", "regione", "id", "slug"] + ["attesa_totale", "attesa_bassa", "in_visita_totale"]
       + CODICI + ["n", "scaricato_il"])

MODI = {
    "grezzo": {"intervallo": "24h", "cartella": "grezzo"},
    "orario": {"intervallo": "90g", "cartella": "orario"},
}


def main() -> int:
    modo = sys.argv[1] if len(sys.argv) > 1 else "grezzo"
    if modo not in MODI:
        print(__doc__)
        return 2
    cfg = MODI[modo]
    scaricato = adesso_utc()
    per_file = defaultdict(list)
    errori = 0
    for regione in aree():
        presidi = get_json(f"/regioni/{regione}/presidi")["presidi"]
        log(f"{regione}: {len(presidi)} presidi")
        for p in presidi:
            try:
                d = get_json(f"/regioni/{regione}/presidi/{p['slug']}/storico", {"intervallo": cfg["intervallo"]})
            except Exception as e:
                log(f"  {p['slug']}: ERRORE {e}")
                errori += 1
                continue
            for pt in d.get("punti", []):
                r = dict(pt, regione=regione, id=p["id"], slug=p["slug"], scaricato_il=scaricato,
                         ora_locale=ora_locale(pt["t"]))
                t = pt["t"]
                if modo == "grezzo":
                    path = DATA / "grezzo" / t[:4] / t[5:7] / f"{t[:10]}.csv"
                else:
                    path = DATA / "orario" / f"{t[:7]}.csv"
                per_file[path].append(r)

    nuove = 0
    for path, righe in sorted(per_file.items()):
        n = unisci(path, righe, ("id", "t"), COL, ("t", "regione", "id"))
        log(f"{path.relative_to(DATA.parent)}: +{n} righe")
        nuove += n
    log(f"Totale righe nuove: {nuove}. Presidi con errori: {errori}")
    return 0 if per_file else 1


if __name__ == "__main__":
    sys.exit(main())
