# Archivio pronto soccorso

Archivio storico delle persone presenti nei pronto soccorso italiani, costruito per un'inchiesta sulla pressione sui PS.
I dati vengono raccolti dall'API JSON pubblica di [prontosoccorsi.it](https://prontosoccorsi.it/), un osservatorio indipendente che a sua volta legge le fonti regionali e aziendali ufficiali.

**Copertura**: 18 aree, circa 342 presidi. Lo storico orario parte dal 1° ottobre 2026.

| Area | Presidi | Area | Presidi |
|---|---|---|---|
| Lombardia | 123 | Bologna | 16 |
| Veneto | 53 | Friuli Venezia Giulia | 15 |
| Lazio | 50 | Liguria | 13 |
| Palermo e Trapani | 19 | Trento | 11 |
| Toscana centro | 9 | Cosenza | 8 |
| Bolzano | 7 | Romagna | 7 |
| Ferrara | 4 | FBF Napoli e Benevento | 2 |
| Vercelli | 2 | Caserta, Dulbecco (CZ), Valle d'Aosta | 1 ciascuno |

**Mancano** Puglia, gran parte della Campania, Sicilia (oltre Palermo e Trapani), Toscana (oltre l'area centro), Piemonte (oltre Vercelli), Calabria (oltre Cosenza e Dulbecco), Umbria, Sardegna, Molise e Basilicata.
I motivi sono spiegati in [Metodo, fonti e limiti](https://prontosoccorsi.it/info): in diversi casi il dato in tempo reale non è pubblicato.

## Cosa viene raccolto

| Cartella | Contenuto | Frequenza | Fonte API |
|---|---|---|---|
| `data/snapshot/AAAA/MM/AAAA-MM-GG.csv` | Fotografia completa di ogni presidio: in attesa **e in visita** per codice, più campi extra dove la fonte li dà (osservazione, presenti, in attesa di ricovero, media 24h) | ogni 15 min | `/regioni/{area}/presidi` |
| `data/aree/AAAA/MM/AAAA-MM-GG.csv` | Indicatori aggregati per area | ogni 15 min | `/regioni/{area}/presidi` (kpi) |
| `data/grezzo/AAAA/MM/AAAA-MM-GG.csv` | Serie a ~10 minuti: in attesa per codice e totale in visita | ogni 12 ore (ultime 24h) | `/presidi/{slug}/storico?intervallo=24h` |
| `data/orario/AAAA-MM.csv` | Medie orarie (colonna `n` = rilevazioni nell'ora) | recupero una tantum, 90 giorni | `/presidi/{slug}/storico?intervallo=90g` |
| `data/anagrafica/presidi.csv` | Nome, comune, provincia, azienda, coordinate, classificazione (DEA) | ogni 15 min | `/regioni/{area}/presidi` |
| `data/derivati/` | Tasso di affollamento (vedi sotto) | ogni giorno | calcolato da `analisi/affollamento.py` |

L'API conserva il dato grezzo solo per **48 ore**, poi tiene soltanto le medie orarie per 90 giorni. Per questo la serie grezza va scaricata almeno una volta al giorno.

Tutti gli orari `t`, `rilevato_il` e `scaricato_il` sono in UTC. La colonna `ora_locale` è l'ora italiana. I file giornalieri sono divisi per data UTC.
Le righe sono deduplicate su (`id`, `rilevato_il`) o (`id`, `t`): se una fonte resta ferma non si creano duplicati, e il presidio è marcato `stale=1`.

### Colonne principali

- `attesa_<codice>`: persone in attesa con quel codice (rosso, arancione, giallo, verde, bianco)
- `in_visita_<codice>`: persone già in carico (solo negli snapshot)
- `attesa_totale`, `attesa_bassa` (= verde + bianco), `in_visita_totale`
- `stale`: 1 se la fonte non aggiorna più quel presidio; `ha_dati`: 0 se la fonte non pubblica numeri
- una cella vuota significa "non pubblicato dalla fonte", non zero

## Tasso di affollamento

Non esiste un dato pubblico sui posti di trattamento dei pronto soccorso, che servirebbe per l'indice di sovraffollamento "classico" (pazienti presenti / posti). Per questo il tasso misura **quanto ogni presidio è affollato rispetto ai propri picchi abituali**:

- `presenti` = in attesa + in visita
- `capacita_rif` = 95° percentile dei presenti orari nei **primi 60 giorni di dati** del presidio. Per quasi tutti il periodo va dal 1° ottobre al 30 novembre 2026: è il livello che il presidio superava solo nel 5% delle ore.
- `tasso_affollamento` = presenti / capacita_rif × 100. **100** = il PS è al livello dei suoi picchi abituali; **oltre 100** li supera.
- `rapporto_attesa_visita` = persone in attesa per ogni paziente in carico. Non dipende dalla capacità e segnala quando il flusso si inceppa.

Il periodo di riferimento è fisso, quindi i valori già calcolati non cambiano e i mesi si possono confrontare tra loro. Finché un presidio non ha 60 giorni di dati, la capacità è provvisoria (`capacita_provvisoria = 1`). Sotto le due settimane di dati non viene calcolata.

| File in `data/derivati/` | Contenuto |
|---|---|
| `situazione_attuale.csv` | Tasso istantaneo dall'ultima fotografia, ordinato dal più affollato |
| `affollamento_orario/AAAA-MM.csv` | Serie oraria: presenti, capacità, tasso, rapporto attesa/visita |
| `affollamento_giornaliero_presidi.csv` | Tasso medio e massimo per presidio e giorno, ore oltre 100 |
| `affollamento_giornaliero_aree.csv` | Tasso per area e giorno (somma dei presenti / somma delle capacità) e numero medio di presidi oltre 100 |
| `capacita_presidi.csv` | Capacità di riferimento, mediana e periodo per presidio |

Cautele:
- **Bolzano e Romagna non pubblicano chi è in visita**. Per loro `presenti` coincide con chi è in attesa, e `solo_attesa = 1`. Il loro tasso resta confrontabile con se stesso nel tempo, ma non con le altre aree.
- **Nei presidi piccoli** (capacità sotto 10 persone) bastano una o due persone in più per far salire molto il tasso. Per un titolo è più solido guardare le aree, i grandi presidi o la persistenza (ore oltre 100 in un giorno).
- La capacità si basa su autunno 2026. Un tasso alto a gennaio dice che il PS è più pieno del suo autunno, non che è sopra una soglia di sicurezza.

## Automazione

Due GitHub Action salvano i dati direttamente nel repository:

- `snapshot.yml`: ogni 15 minuti
- `storico.yml`: ogni 12 ore, modalità `grezzo`. Si può lanciare a mano da *Actions → Serie storica → Run workflow*, anche in modalità `orario` per riscaricare i 90 giorni.
- `affollamento.yml`: ogni giorno alle 06:10 UTC ricalcola i dati derivati

Il repository è pubblico, quindi i minuti di Actions sono illimitati. Se torna privato bisogna tornare a una fotografia ogni 30 minuti: il piano gratuito include 2.000 minuti al mese e ogni 15 minuti ne servirebbero circa 3.100.

## Uso in locale

Gli script di raccolta usano solo la libreria standard (Python ≥ 3.9):

```bash
python3 scripts/snapshot.py          # fotografia attuale
python3 scripts/storico.py grezzo    # ultime 24 ore a 10 minuti
python3 scripts/storico.py orario    # ultimi 90 giorni, medie orarie
```

Su macOS, con Python installato da python.org, può comparire `CERTIFICATE_VERIFY_FAILED`. In quel caso aggiungi `export SSL_CERT_FILE=/etc/ssl/cert.pem`.

Analisi (richiede `pip install pandas`):

```bash
python3 analisi/affollamento.py      # ricalcola data/derivati
python3 analisi/analisi.py --da 2026-10-01
```

Lo script produce in `analisi/output/`: carico giornaliero per area, profilo per giorno della settimana e ora, classifica dei presidi, composizione per codice e completezza della serie per presidio.

## Avvertenze metodologiche

1. **Non sono tempi di attesa.** I numeri contano le persone presenti, in attesa o in visita, in un dato momento.
2. **Le fonti non sono omogenee.** Ogni regione o azienda pubblica con definizioni, frequenze e campi diversi (per esempio "osservazione" esiste solo per Lazio, Palermo-Trapani, Toscana centro e Trento). I confronti tra aree vanno fatti con cautela. Meglio confrontare ogni presidio con se stesso nel tempo.
3. **Dati di seconda mano.** prontosoccorsi.it normalizza le fonti originali. Per i passaggi decisivi dell'inchiesta conviene verificare sulla fonte primaria: l'elenco è in `https://prontosoccorsi.it/llms.txt`.
4. **Buchi.** Una fonte può andare giù, e le Action possono saltare o ritardare. `analisi/output/copertura.csv` mostra la completezza per presidio.

## Licenze e permessi

- Solo Trento (APSS) pubblica con licenza dichiarata (CC BY 4.0). Le altre fonti non dichiarano una licenza di riuso: i dati vanno citati con attribuzione alla fonte originale e a prontosoccorsi.it.
- L'API è pubblicizzata in `llms.txt` e documentata su `/api/docs`, ma `robots.txt` contiene `Disallow: /api/`. Gli script fanno poche chiamate, distanziate e con uno User-Agent riconoscibile. È comunque consigliabile **contattare il curatore del sito** (vedi [Chi siamo](https://prontosoccorsi.it/chi-siamo)), anche perché ha l'archivio completo dal 1° ottobre 2026.
