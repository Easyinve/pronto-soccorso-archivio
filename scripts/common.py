"""Funzioni condivise: chiamate all'API di prontosoccorsi.it e scrittura CSV.

Solo libreria standard, così gli script girano su GitHub Actions senza installare nulla.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_URL = "https://prontosoccorsi.it/api/v1"
USER_AGENT = "pronto-soccorso-archivio/1.0 (archivio per inchiesta giornalistica)"
PAUSA = float(os.environ.get("PS_PAUSA", "0.4"))  # secondi tra una chiamata e l'altra
ROMA = ZoneInfo("Europe/Rome")
CODICI = ["rosso", "arancione", "giallo", "verde", "bianco"]

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def log(*args):
    print(*args, file=sys.stderr, flush=True)


def get_json(path: str, params: dict | None = None, tentativi: int = 4):
    url = BASE_URL + path
    if params:
        url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for i in range(tentativi):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                dati = json.load(r)
            time.sleep(PAUSA)
            return dati
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            codice = getattr(e, "code", None)
            if codice in (400, 404, 422):
                raise
            attesa = 2 ** i * 3
            log(f"  errore {e} su {url}, nuovo tentativo tra {attesa}s")
            time.sleep(attesa)
    raise RuntimeError(f"Impossibile scaricare {url}")


def aree() -> list[str]:
    return get_json("/meta")["regioni_disponibili"]


def adesso_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def ora_locale(ts: str | None) -> str:
    if not ts:
        return ""
    return parse_ts(ts).astimezone(ROMA).strftime("%Y-%m-%d %H:%M")


def leggi_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def scrivi_csv(path: Path, righe: list[dict], colonne: list[str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=colonne, extrasaction="ignore")
        w.writeheader()
        for r in righe:
            w.writerow({k: fmt(r.get(k)) for k in colonne})
    tmp.replace(path)


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return v


def unisci(path: Path, nuove: list[dict], chiave: tuple[str, ...], colonne: list[str], ordina: tuple[str, ...]) -> int:
    """Aggiunge righe a un CSV evitando duplicati sulla chiave. Le righe nuove sostituiscono le vecchie.

    Restituisce il numero di chiavi nuove.
    """
    esistenti = {tuple(r[k] for k in chiave): r for r in leggi_csv(path)}
    prima = len(esistenti)
    for r in nuove:
        r = {k: fmt(r.get(k)) for k in colonne}
        esistenti[tuple(str(r[k]) for k in chiave)] = r
    righe = sorted(esistenti.values(), key=lambda r: tuple(str(r[k]) for k in ordina))
    scrivi_csv(path, righe, colonne)
    return len(esistenti) - prima
