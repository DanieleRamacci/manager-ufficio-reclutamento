"""Errori di lettura del software segnalati a mano (richiesta dell'utente del 2026-12-09, spec 013 US9).

Quando i dati sulle fonti sono giusti ma il software li ha letti male (documento non riconosciuto, protocollo o data letti
male, sede sbagliata...), l'amministratore lo segna sulla riga dell'atto o come «atto non rilevato». Se indica che i dati
sono corretti, la riga non è più una difformità: niente email ai referenti, e il registro la conta come corretta (la prova
è la verifica a mano). Il report scaricabile serve a correggere il software: titoli, protocolli e link come li ha letti il
sistema, senza dati dei candidati.
"""
import json
from collections import defaultdict
from datetime import datetime, timezone

COSE = {
    "non_riconosciuto": "Documento presente ma non riconosciuto (titolo scritto in modo diverso)",
    "tipo_sbagliato": "Tipo di atto sbagliato (es. uno scorrimento letto come graduatoria)",
    "protocollo": "Numero di protocollo letto male",
    "data": "Data letta male",
    "sede": "Sede o codice del bando letto male o non abbinato",
    "bando": "Documento collegato al bando sbagliato",
    "rilievo_sbagliato": "Difformità segnalata ma i dati sulle fonti sono giusti",
    "altro": "Altro",
}
FONTI = {"sol": "Selezioni Online", "urp": "URP", "segreteria": "file della segreteria", "protocollo": "protocolli in arrivo"}
ATTI = {"bando": "Bando", "graduatoria": "Graduatoria", "scorrimento": "Scorrimento", "rettifica": "Rettifica",
        "deserto": "Concorso deserto", "revocato": "Bando revocato", "altro": "Altro documento"}
NOTA_MAX = 1000


def _adesso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _testo(dati: dict, campo: str, massimo: int = 200) -> str:
    return str(dati.get(campo) or "").strip()[:massimo]


def letto_dal_software(conn, numero_bando: str, protocollo: str = "", url: str = "") -> list[dict]:
    """Come il sistema ha letto i documenti di quell'atto: titolo, tipo, protocollo, data e link, per ogni fonte."""
    righe = conn.execute(
        "SELECT s.fonte, s.codice_originale, d.titolo, d.categoria, d.tipo_fonte, d.protocollo, d.data_protocollo, d.url "
        "FROM documento d JOIN scheda s ON s.id = d.scheda_id WHERE s.numero_bando = ? AND d.presente = 1 "
        "AND ((? <> '' AND d.protocollo = ?) OR (? <> '' AND d.url = ?)) ORDER BY s.fonte, d.data_protocollo",
        (numero_bando, protocollo, protocollo, url, url)).fetchall()
    return [{"fonte": r["fonte"], "codice": r["codice_originale"], "titolo": r["titolo"], "tipo_letto": r["categoria"],
             "tipo_sol": (r["tipo_fonte"] or "").split(":")[-1] or None, "protocollo": r["protocollo"],
             "data": r["data_protocollo"], "url": r["url"]} for r in righe]


def segnala(conn, dati: dict, utente: str | None, origine: str = "dashboard") -> dict:
    numero = _testo(dati, "numero_bando", 40)
    cose = [c for c in COSE if c in (dati.get("cosa") or [])]
    fonti = [f for f in FONTI if f in (dati.get("fonti") or [])]
    nota = _testo(dati, "nota", NOTA_MAX + 1)
    atto_corretto = _testo(dati, "atto_corretto", 20) or None
    url = _testo(dati, "url", 1000) or None
    if not numero:
        raise ValueError("Indica il numero del bando")
    if not cose:
        raise ValueError("Spunta almeno una cosa che il software non ha letto bene")
    if len(nota) > NOTA_MAX:
        raise ValueError(f"La nota può avere al massimo {NOTA_MAX} caratteri")
    if atto_corretto and atto_corretto not in ATTI:
        raise ValueError("Tipo di atto non valido")
    if url and not url.startswith(("https://", "http://")):
        raise ValueError("Il link del documento deve iniziare con https://")
    from .comunicazioni import contiene_dati_candidati  # qui: comunicazioni importa atti, che importa questo modulo
    if contiene_dati_candidati(nota):
        raise ValueError("Il testo sembra contenere un codice fiscale: toglilo e riprova")
    protocollo, data = _testo(dati, "protocollo", 40), _testo(dati, "data", 10)
    letto = letto_dal_software(conn, numero, protocollo, url or "")
    cur = conn.execute(
        "INSERT INTO errore_lettura (numero_bando, codice, atto, protocollo, data, fonti, cosa, atto_corretto, dati_corretti, url, nota, "
        "letto, utente, origine, quando) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (numero, _testo(dati, "codice", 80), _testo(dati, "atto", 20), protocollo, data, json.dumps(fonti), json.dumps(cose),
         atto_corretto, int(bool(dati.get("dati_corretti"))), url, nota, json.dumps(letto, ensure_ascii=False), utente, origine, _adesso()))
    return {"ok": True, "id": cur.lastrowid}


def elenco(conn, stato: str | None = None) -> list[dict]:
    sql, argomenti = "SELECT * FROM errore_lettura", ()
    if stato in ("aperto", "risolto"):
        sql, argomenti = sql + " WHERE stato = ?", (stato,)
    voci = []
    for r in conn.execute(sql + " ORDER BY id DESC", argomenti):
        v = dict(r)
        v.update(fonti=json.loads(v["fonti"]), cosa=json.loads(v["cosa"]), letto=json.loads(v["letto"]), dati_corretti=bool(v["dati_corretti"]))
        voci.append(v)
    return voci


def imposta_stato(conn, id_errore: int, risolto: bool, utente: str | None) -> bool:
    cur = conn.execute("UPDATE errore_lettura SET stato = ?, risolto_da = ?, risolto_il = ? WHERE id = ?",
                       ("risolto", utente, _adesso(), id_errore) if risolto else ("aperto", None, None, id_errore))
    return cur.rowcount > 0


def elimina(conn, id_errore: int) -> bool:
    return conn.execute("DELETE FROM errore_lettura WHERE id = ?", (id_errore,)).rowcount > 0


def chiave_atto(numero_bando, codice, atto, protocollo, data) -> tuple:
    return (str(numero_bando or ""), str(codice or ""), str(atto or ""), str(protocollo or ""), str(data or ""))


def dati_corretti(conn) -> dict[tuple, dict]:
    """Atti segnati «i dati sono giusti, sbaglia il software», ancora aperti: non sono difformità."""
    return {chiave_atto(r["numero_bando"], r["codice"], r["atto"], r["protocollo"], r["data"]):
            {"id": r["id"], "utente": r["utente"], "quando": r["quando"], "cosa": json.loads(r["cosa"]), "nota": r["nota"]}
            for r in conn.execute("SELECT * FROM errore_lettura WHERE stato = 'aperto' AND dati_corretti = 1 AND atto <> ''")}


def report(conn, solo_aperti: bool = True) -> str:
    """Il report per correggere il software (Markdown), raggruppato per tipo di errore."""
    voci = elenco(conn, "aperto" if solo_aperti else None)
    gruppi: dict[str, list] = defaultdict(list)
    for v in voci:
        for c in v["cosa"]:
            gruppi[c].append(v)
    righe = ["# Errori di lettura del software", "",
             f"Generato il {_adesso()[:16].replace('T', ' ')} UTC · {len(voci)} segnalazioni {'aperte' if solo_aperti else 'in tutto'}.",
             "Per ogni caso: cosa ha letto il sistema (titolo, tipo, protocollo, data, link) e cosa dice chi l'ha verificato.", ""]
    for chiave, nome in COSE.items():
        if not gruppi.get(chiave):
            continue
        righe += [f"## {nome} ({len(gruppi[chiave])})", ""]
        for v in gruppi[chiave]:
            rif = " ".join(x for x in (v["codice"] or v["numero_bando"], ATTI.get(v["atto"], v["atto"]),
                                       f"prot. {v['protocollo']}" if v["protocollo"] else "", v["data"]) if x)
            righe.append(f"### #{v['id']} · {rif}")
            if v["fonti"]:
                righe.append(f"- Fonti: {', '.join(FONTI[f] for f in v['fonti'] if f in FONTI)}")
            if v["atto_corretto"]:
                righe.append(f"- Tipo giusto: {ATTI.get(v['atto_corretto'], v['atto_corretto'])}")
            if v["dati_corretti"]:
                righe.append("- I dati sulle fonti sono giusti: la difformità era un errore del software")
            if v["url"]:
                righe.append(f"- Documento: {v['url']}")
            if v["nota"]:
                righe.append(f"- Nota: {v['nota']}")
            for d in v["letto"]:
                righe.append(f"- Letto dal sistema ({FONTI.get(d['fonte'], d['fonte'])}{', ' + d['codice'] if d.get('codice') else ''}): "
                             f"«{d['titolo']}» → tipo {d['tipo_letto']}{' (tipo SOL ' + d['tipo_sol'] + ')' if d.get('tipo_sol') else ''}, "
                             f"prot. {d['protocollo'] or '—'}, data {d['data'] or '—'}, {d['url']}")
            if not v["letto"]:
                righe.append("- Letto dal sistema: nessun documento con questo protocollo o link")
            righe.append(f"- Segnalato da {v['utente'] or '—'} il {v['quando'][:10]} ({v['origine']})")
            righe.append("")
    if not voci:
        righe.append("Nessuna segnalazione.")
    return "\n".join(righe) + "\n"
