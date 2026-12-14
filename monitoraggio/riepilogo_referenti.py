"""Riepilogo via email a ogni referente dei suoi bandi da aggiornare (richiesta dell'utente del 2026-12-14).

Ogni RdP dell'ufficio (gli esterni no: stesso elenco dell'avviso scorrimenti) riceve un'email semplice con i suoi bandi che
hanno difformità aperte nei monitoraggi in corso, atto per atto (graduatoria, scorrimento, rettifica), con i rilievi: sono
i dati da aggiornare su Selezioni Online. Si attivano a parte:
- **ogni 3 giorni**: «riepilogo dei 3 giorni precedenti», le difformità rilevate in quei giorni più quelle ancora aperte
  da prima;
- **ogni giorno**: solo le difformità nuove del giorno precedente; nel giorno del riepilogo di 3 giorni parte solo quello.
Senza la spunta «invio diretto» le email vanno all'indirizzo di prova. Le email non contengono dati dei candidati: i rilievi
del registro delle difformità non ne hanno.
"""
import json
import logging
from datetime import datetime, timedelta, timezone

from . import atti, avvisi_scorrimenti, config, db, difformita, impostazioni, posta

log = logging.getLogger(__name__)
GIORNALIERO = "riepilogo_referenti_giornaliero"
TRE_GIORNI = "riepilogo_referenti_3giorni"
REALE = "riepilogo_referenti_reale"
ULTIMO_TRE = "riepilogo_referenti_ultimo_3g"
ATTI = {"graduatoria": "Graduatoria", "scorrimento": "Scorrimento", "rettifica": "Rettifica di graduatoria"}



def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _data_it(iso: str | None) -> str:
    try:
        return datetime.strptime((iso or "")[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return iso or ""


def stato_impostazioni() -> dict:
    return {"giornaliero": impostazioni._leggi(GIORNALIERO) == "1", "tre_giorni": impostazioni._leggi(TRE_GIORNI) == "1",
            "reale": impostazioni._leggi(REALE) == "1", "ultimo_tre_giorni": impostazioni._leggi(ULTIMO_TRE)}


def salva(dati: dict, autore: str | None) -> None:
    conn = db.connetti()
    db.inizializza(conn)
    try:
        for campo, chiave in (("giornaliero", GIORNALIERO), ("tre_giorni", TRE_GIORNI), ("reale", REALE)):
            if campo in dati:
                impostazioni._scrivi(conn, chiave, "1" if dati[campo] else "0", autore)
    finally:
        conn.close()


def voci_aperte(conn) -> list[dict]:
    """Le difformità aperte dei monitoraggi in corso, con gli RdP del bando."""
    rdp = difformita._rdp_per_bando(conn)
    voci = []
    for e in conn.execute("SELECT d.* FROM difformita d JOIN monitoraggio_mese m ON m.mese = d.mese "
                          "WHERE d.stato = 'aperta' AND m.stato = 'aperto' ORDER BY d.codice, d.data"):
        e = dict(e)
        persone = rdp[0].get(e["codice"]) or rdp[1].get(e["numero_bando"]) or []
        voci.append({**e, "rilievi": json.loads(e["rilievi_attuali"] or "[]"),
                     "rdp": sorted({(p.get("email") or "").strip().lower() for p in persone if p.get("email")})})
    return voci


def per_referente(voci: list[dict], dal: str, interni: set[str]) -> dict[str, dict]:
    """Per ogni RdP dell'ufficio: le voci nuove (rilevate da `dal`) e quelle ancora aperte da prima."""
    esito: dict[str, dict] = {}
    for v in voci:
        for email in v["rdp"]:
            if email not in interni:
                continue
            gruppo = esito.setdefault(email, {"nuove": [], "precedenti": []})
            gruppo["nuove" if (v["prima_rilevata_il"] or "") >= dal else "precedenti"].append(v)
    return esito


def _blocco(voci: list[dict]) -> str:
    righe = []
    for codice in dict.fromkeys(v["codice"] or v["numero_bando"] for v in voci):
        delle = [v for v in voci if (v["codice"] or v["numero_bando"]) == codice]
        titolo = f" – {delle[0]['titolo_bando']}" if delle[0].get("titolo_bando") else ""
        righe.append(f"Bando {codice}{titolo}")
        for v in delle:
            prot = f", prot. {v['protocollo']}" if v.get("protocollo") else ""
            righe.append(f"  • {ATTI.get(v['atto'], v['atto'])} del {_data_it(v.get('data'))}{prot}")
            righe += [f"      - {r}" for r in v["rilievi"]]
        righe.append("")
    return "\n".join(righe)


def messaggio(tipo: str, dal: datetime, al: datetime, gruppo: dict) -> tuple[str, str]:
    n_bandi = len({v["codice"] or v["numero_bando"] for v in gruppo["nuove"] + gruppo["precedenti"]})
    periodo = (f"dei 3 giorni precedenti (dal {dal.strftime('%d/%m')} al {(al - timedelta(days=1)).strftime('%d/%m/%Y')})"
               if tipo == "tre_giorni" else f"del {(al - timedelta(days=1)).strftime('%d/%m/%Y')}")
    oggetto = (f"Monitoraggio bandi: riepilogo {periodo}" if tipo == "tre_giorni"
               else f"Monitoraggio bandi: bandi da aggiornare, novità {periodo}")
    corpo = ["Gentile collega,", "",
             f"questo è il riepilogo {periodo} dei bandi di cui sei RdP con dati da aggiornare su Selezioni Online "
             f"({n_bandi} bandi). Per ognuno trovi l'atto e cosa non torna.", ""]
    if gruppo["nuove"]:
        corpo += ["DA AGGIORNARE – rilevati nel periodo", "", _blocco(gruppo["nuove"])]
    if gruppo["precedenti"] and tipo == "tre_giorni":
        corpo += ["ANCORA DA AGGIORNARE – segnalati in precedenza", "", _blocco(gruppo["precedenti"])]
    if posta.impostazioni_email()["portale_referenti"]:
        corpo += [f"Puoi vedere tutto nell'area referenti: {config.sito_url()}/referenti/monitoraggi", ""]
    corpo += ["Cordiali saluti,", posta.impostazioni_email()["firma"] or ""]
    return oggetto, "\n".join(corpo).rstrip() + "\n"


def da_inviare(ora: datetime, st: dict) -> str | None:
    """Quale riepilogo parte adesso: «tre_giorni» se sono passati 3 giorni dall'ultimo, altrimenti «giornaliero» se attivo."""
    if st["tre_giorni"]:
        ultimo = datetime.fromisoformat(st["ultimo_tre_giorni"].replace("Z", "+00:00")) if st["ultimo_tre_giorni"] else None
        if ultimo is None or ora - ultimo >= timedelta(days=3, hours=-2):
            return "tre_giorni"
    return "giornaliero" if st["giornaliero"] else None


def esegui(ora: datetime | None = None) -> tuple[str, str]:
    """Ritorna (esito, dettaglio) per lo storico delle attività. Non solleva."""
    ora = ora or datetime.now(timezone.utc)
    conn = db.connetti()
    db.inizializza(conn)
    try:
        st = stato_impostazioni()
        tipo = da_inviare(ora, st)
        if not tipo:
            return "avviso", "Nessun riepilogo attivo: attiva quello giornaliero o quello di 3 giorni nelle impostazioni"
        if atti.fonti_in_attesa(conn):
            return "avviso", "Fonti in aggiornamento: nessun riepilogo"
        if not posta.configurata():
            return "avviso", "Invio email non configurato"
        interni = set(avvisi_scorrimenti.interni())
        if not interni:
            return "avviso", "Nessuna email: l'elenco delle persone dell'ufficio (avviso scorrimenti) è vuoto"
        giorni = 3 if tipo == "tre_giorni" else 1
        al = ora.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        dal = al - timedelta(days=giorni)
        gruppi = per_referente(voci_aperte(conn), _iso(dal), interni)
        modo = "diretto" if st["reale"] else "prova"
        inviati = errori = 0
        for email, gruppo in sorted(gruppi.items()):
            if not gruppo["nuove"] and (tipo == "giornaliero" or not gruppo["precedenti"]):
                continue  # niente di nuovo: il giornaliero non parte
            oggetto, corpo = messaggio(tipo, dal, al, gruppo)
            try:
                esito, testo = ("prova" if posta.invia([email], oggetto, corpo, modo=modo) else "inviato"), None
                inviati += 1
            except posta.PostaErrore as e:
                esito, testo = "errore", str(e)
                errori += 1
            conn.execute("INSERT INTO riepilogo_referente_invio (tipo, email, quando, esito, bandi, nuove, messaggio) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (tipo, email, _iso(ora), esito, len({v["codice"] or v["numero_bando"] for v in gruppo["nuove"] + gruppo["precedenti"]}),
                          len(gruppo["nuove"]), testo))
        if tipo == "tre_giorni":
            impostazioni._scrivi(conn, ULTIMO_TRE, _iso(ora), "attività")
        nome = "riepilogo di 3 giorni" if tipo == "tre_giorni" else "riepilogo giornaliero"
        dettaglio = f"{nome}: {inviati} email" + (" in prova" if modo == "prova" else "") + (f", {errori} non inviate" if errori else "")
        return ("errore" if errori and not inviati else "avviso" if errori else "ok"), dettaglio
    except Exception as e:  # non deve mai bloccare le altre attività
        log.exception("Riepilogo ai referenti non riuscito")
        return "errore", f"Errore imprevisto ({type(e).__name__})"
    finally:
        conn.close()


def stato() -> dict:
    conn = db.connetti()
    db.inizializza(conn)
    try:
        invii = [dict(r) for r in conn.execute("SELECT * FROM riepilogo_referente_invio ORDER BY id DESC LIMIT 50")]
    finally:
        conn.close()
    return {**stato_impostazioni(), "invii": invii}
