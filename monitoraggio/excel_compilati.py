"""File Excel del monitoraggio compilati dal software, pronti da inviare (richieste dell'utente del 2026-12-11 e del 2026-12-14).

Partono da ciò che risulta nel monitoraggio del mese, dopo le scelte fatte a mano: gli atti esclusi non ci sono, e nemmeno
quelli che nel file della segreteria (la fonte di riferimento) hanno la data di un altro mese o che su URP sono annullati.
Negli scorrimenti i nominativi vengono dal file della segreteria e la struttura richiedente dal provvedimento su URP;
nelle graduatorie i nominativi vengono dall'estrazione di Selezioni Online.
Il file non ha evidenziazioni né note: quello che non torna è nei controlli, che si guardano nel monitoraggio prima di
scaricare. I nominativi stanno solo nel file: mai nei log."""
import copy
import io
import itertools
import json
from datetime import date, datetime

import openpyxl
from openpyxl.styles import Border, Font, PatternFill, Side

from . import (atti, comunicazioni, estrazione_sol, excel_mese, mensile, punteggi, revisione, scorrimenti_compilato, strutture,
               verifica_file)
from .normalizza import protocollo as norm_protocollo

BLOCCHI = ("DDEBF7", "E2EFDA")  # azzurro e verde chiari, a blocchi alterni per bando (richiesta del 2026-12-11)
TIPOLOGIE_EXCEL = {"subentro": "Subentro", "scorrimento": "Scorrimento", "cessazione": "Scorrimento per cessazione del vincitore dopo i 6 mesi"}


def _data_it(iso: str | None) -> str:
    return "/".join(reversed(iso[:10].split("-"))) if iso else ""


def _data(iso: str | None):
    """La data come data di Excel (si ordina e si filtra), non come testo."""
    return date.fromisoformat(iso[:10]) if iso else None


def _ordine_graduatoria(v: dict) -> tuple:
    """In ordine di graduatoria come su Selezioni Online; chi non ha la posizione dopo, per punteggio."""
    posizione = verifica_file.punteggio_numero(v.get("posizione"))
    return (posizione is None, posizione or 0, -(verifica_file.punteggio_numero(v.get("punteggio")) or 0))


def _per_bando(candidati: list[dict]) -> list[dict]:
    """I candidati raggruppati per codice del bando (nell'ordine in cui compare), ognuno in ordine di graduatoria."""
    codici = list(dict.fromkeys(v["codice_bando"] for v in candidati))
    return [v for c in codici for v in sorted((x for x in candidati if x["codice_bando"] == c), key=_ordine_graduatoria)]


def _colora(ws, blocchi: list, colonne: int, prima: int = 3, separa: bool = True) -> None:
    """`blocchi[i]`: il blocco della riga `prima + i` (None: riga da non colorare, es. un totale). Blocchi alterni azzurro/verde,
    così le graduatorie o gli scorrimenti si contano a colpo d'occhio; con `separa` una linea sopra ogni blocco nuovo.
    Nessun'altra evidenziazione: cosa non torna si vede nel monitoraggio, non nel file (richiesta dell'utente del 2026-12-14)."""
    bordo = Side(style="medium", color="7F7F7F")
    for i, b in enumerate(blocchi):
        r = prima + i
        if b is not None:
            colore = PatternFill("solid", fgColor=BLOCCHI[b % 2])
            nuovo = separa and i > 0 and blocchi[i - 1] is not None and blocchi[i - 1] != b
            for c in range(1, colonne + 1):
                cella = ws.cell(r, c)
                cella.fill = colore
                if nuovo:
                    x = cella.border
                    cella.border = Border(left=x.left, right=x.right, bottom=x.bottom, top=bordo)


def _stile(cella) -> tuple:
    return (copy.copy(cella.font), copy.copy(cella.fill), copy.copy(cella.border), copy.copy(cella.alignment), cella.number_format)


def _applica(stile: tuple, cella) -> None:
    cella.font, cella.fill, cella.border, cella.alignment, cella.number_format = (copy.copy(x) if i < 4 else x for i, x in enumerate(stile))


def _riepilogo(wb, titolo: str, tabelle: list[tuple[list[str], list[list]]]) -> None:
    """Il foglio «Riepilogo» in testa al file: una o più tabelle con i numeri del monitoraggio."""
    ws = wb.create_sheet("Riepilogo", 0)
    wb.active = 0
    ws.cell(1, 1, titolo).font = Font(bold=True, size=13)
    r = 3
    grassetto = Font(bold=True)
    intestazione = PatternFill("solid", fgColor="D9D9D9")
    for testa, righe in tabelle:
        for c, h in enumerate(testa, 1):
            cella = ws.cell(r, c, h)
            cella.font, cella.fill = grassetto, intestazione
        for riga in righe:
            r += 1
            for c, v in enumerate(riga, 1):
                cella = ws.cell(r, c, v)
                if str(riga[0]).startswith("Totale"):
                    cella.font = grassetto
        r += 3
    ws.column_dimensions["A"].width = 38
    for lettera in "BCDEFG":
        ws.column_dimensions[lettera].width = 18


def _salva(wb) -> bytes:
    """Il file da inviare non ha note, nemmeno le istruzioni del modello sulle intestazioni (richieste del 2026-12-11 e 14)."""
    for ws in wb.worksheets:
        for riga in ws.iter_rows():
            for cella in riga:
                if cella.comment is not None:
                    cella.comment = None
    return excel_mese._salva(wb)


def _scheda(conn, r: dict):
    if r.get("scheda_sol_id"):
        s = conn.execute("SELECT * FROM scheda WHERE id = ?", (r["scheda_sol_id"],)).fetchone()
        if s is not None:
            return s
    if r.get("bando_id") is None:
        return None
    return conn.execute("SELECT * FROM scheda WHERE fonte = 'sol' AND presente = 1 AND bando_id = ? ORDER BY codice_sotto IS NOT NULL, id",
                        (r["bando_id"],)).fetchone()


def _extra(s) -> dict:
    return json.loads(s["dati_extra"]) if s is not None and s["dati_extra"] else {}


def _righe_del_mese(conn, m: dict) -> tuple[list[dict], set[str]]:
    """Le righe che vanno nei file e i protocolli da non mettere: esclusi a mano o con la data del file della segreteria in un altro mese."""
    tutte = comunicazioni.righe_mese(conn, m, con_esclusi=True)
    fuori = {str(r["protocollo"]) for r in tutte if r.get("protocollo") and (r.get("escluso") or r.get("dubbio_data"))}
    return [r for r in tutte if not r.get("escluso") and not r.get("dubbio_data")], fuori


def _mancanze_fonti(r: dict) -> list[str]:
    testi = []
    if ((r.get("fonti") or {}).get("segreteria") or {}).get("stato") != atti.PRESENTE:
        testi.append("non risulta nel file della segreteria")
    testi += [n for n in r.get("note") or [] if n.startswith("data diversa")]
    return testi


# ------------------------------------------------------------------ scorrimenti

def _foglio(wb, nome: str):
    """Il foglio del profilo e del livello (CTER 6, PR 2, TEC 3, ...): se il modello non lo ha se ne crea uno, mai quello di un
    altro livello (richiesta dell'utente del 2026-12-14)."""
    return wb[nome] if nome in wb.sheetnames else excel_mese.nuovo_foglio_scorrimenti(wb, nome)


def _scrivi_foglio(ws, righe: list[list]) -> None:
    """Le righe del foglio a blocchi per bando, ognuno seguito dal suo totale (richiesta dell'utente del 2026-12-11: il totale
    per bando, non quello complessivo). Niente evidenziazioni né note: il file è pronto da inviare (richiesta del 2026-12-14)."""
    colonne = ws.max_column
    riga_totale = next((r for r in range(3, ws.max_row + 1) if "TOTALE" in str(ws.cell(r, 1).value or "").upper()), None)
    stile_dato = [_stile(ws.cell(3, c)) for c in range(1, colonne + 1)]
    stile_totale = [_stile(ws.cell(riga_totale or 3, c)) for c in range(1, colonne + 1)]
    for intervallo in [x for x in ws.merged_cells.ranges if x.min_row >= 3]:
        ws.unmerge_cells(str(intervallo))
    if ws.max_row >= 3:
        ws.delete_rows(3, ws.max_row - 2)
    righe = sorted(righe, key=lambda v: str(v[0] or ""))  # stabile: lo stesso bando tutto insieme
    r, blocchi = 3, []
    for indice, (bando, gruppo) in enumerate(itertools.groupby(righe, key=lambda v: v[0])):
        gruppo = list(gruppo)
        for valori in gruppo:
            for c in range(1, colonne + 1):
                cella = ws.cell(r, c, valori[c - 1] if c <= len(valori) else None)
                _applica(stile_dato[c - 1], cella)
                if isinstance(cella.value, date):
                    cella.number_format = "DD/MM/YYYY"
            blocchi.append(indice)
            r += 1
        for c in range(1, colonne + 1):
            _applica(stile_totale[c - 1], ws.cell(r, c))
            ws.cell(r, c).font = Font(bold=True)
        ws.cell(r, 1, f"TOTALE {bando}")
        ws.cell(r, 2, sum(v[1] or 0 for v in gruppo))
        blocchi.append(None)
        r += 1
    ws.auto_filter.ref = f"A2:{openpyxl.utils.get_column_letter(colonne)}{max(r - 1, 2)}"
    _colora(ws, blocchi, colonne, separa=False)


def _riepilogo_scorrimenti(wb, per_foglio: dict, titolo: str) -> None:
    """Per foglio (profilo e livello) e per tipologia: quanti scorrimenti (atti) e quante persone."""
    righe, tot = [], [0, 0, 0, 0, 0]
    for ws in wb.worksheets:
        lista = per_foglio.get(ws.title, [])
        atti = {(v[0], v[6]): v[7] for v in lista}
        conta = [sum(1 for t in atti.values() if t == "Scorrimento"), sum(1 for t in atti.values() if t == "Subentro"),
                 sum(1 for t in atti.values() if t not in ("Scorrimento", "Subentro")), len(atti), len(lista)]
        righe.append([ws.title, *conta])
        tot = [a + b for a, b in zip(tot, conta)]
    righe.append(["Totale", *tot])
    _riepilogo(wb, titolo, [(["Foglio", "Scorrimenti", "Subentri", "Altra tipologia", "Totale atti", "Persone"], righe)])


def _nomi_sol_punteggi(s, prot: str) -> list[dict]:
    """Di riserva, dall'ultima verifica dei punteggi su Selezioni Online: chi ha l'esito S con questo protocollo di assunzione."""
    dati = punteggi.candidati(s["id"]) if s is not None else None
    return [{"nominativo": f"{(c.get('cognome') or '').upper()} {(c.get('nome') or '').upper()}".strip()}
            for c in (dati or {}).get("candidati", []) if norm_protocollo(c.get("numero_protocollo_assunzione_idoneo") or "") == prot]


ESITI = {"V": "V Vincitore", "I": "I Idoneo", "S": "S Scorrimento"}
SEGR_NON_SOL = "nel file della segreteria ma non su Selezioni Online"
SOL_NON_SEGR = "su Selezioni Online ma non nel file della segreteria"


def _contesto_persone(conn, m: dict) -> dict:
    estratte = estrazione_sol.tutte(conn, m["mese"])
    return {"conn": conn, "estratte": estratte, "sol": estrazione_sol.scorrimenti_sol(estratte) if estratte else {},
            "seg_persone": verifica_file.persone_segreteria(conn, "scorrimento") or {}, "pdf_di": strutture.provvedimenti(conn)}


def _nomi_urp(ctx: dict, prot_tutti: set[str]) -> list[set[str]] | None:
    """Le parole dei punti del dispositivo dei provvedimenti su URP dell'atto (strutture.py); None se non ci sono o non sono letti."""
    urls = [u for p in prot_tutti for u in ctx["pdf_di"].get(norm_protocollo(p), [])]
    if not urls:
        return None
    punti = []
    for url in urls:
        _, lista = strutture.salvate(ctx["conn"], url)
        if lista is None:
            return None
        punti += [set(a["parole"]) for a in lista]
    return punti


def _in_urp(punti: list[set[str]] | None, nome: str) -> bool | None:
    chiave = set(verifica_file.nome_chiave(nome).split())
    return None if punti is None or not chiave else any(chiave <= x for x in punti)


def _candidati_sol(estratte: list[dict], s, r: dict) -> dict[str, dict]:
    """Per nominativo, quello che risulta su SOL nel bando: esito e protocollo di assunzione (dall'estrazione o dall'ultima verifica)."""
    candidati: dict[str, dict] = {}
    for v in estratte or []:
        if v["numero_bando"] == r.get("numero_bando"):
            candidati[verifica_file.nome_chiave(v["nominativo"])] = {"esito": v.get("esito"), "protocollo": v["protocollo_assunzione"]}
    if not candidati:
        for c in ((punteggi.candidati(s["id"]) or {}).get("candidati", []) if s is not None else []):
            candidati[verifica_file.nome_chiave(f"{c.get('cognome') or ''} {c.get('nome') or ''}")] = {
                "esito": c.get("esito"), "protocollo": norm_protocollo(c.get("numero_protocollo_assunzione_idoneo") or "")}
    return candidati


DA_VERIFICARE = "anomalia da verificare"


def _spiega(nome: str, caso: str, candidati: dict, atto: str, urp: bool | None, altro: str | None = None) -> tuple[str, tuple]:
    """Il messaggio per persona (con il nome, per l'ufficio) e la sua categoria (per la difformità senza nomi).
    Selezioni Online e file della segreteria non coincidono: è un'anomalia da verificare, l'errore può essere dell'una o dell'altro
    (decisione dell'utente del 2026-12-14); si dice che cosa risulta su ciascuna fonte, compreso il provvedimento su URP se letto.
    `urp`: la persona è nel provvedimento su URP (True/False) o non si sa (None)."""
    if caso == SOL_NON_SEGR:
        testo = (f"{nome}: su Selezioni Online ha il protocollo di assunzione di questo scorrimento ({atto}), ma nel file della segreteria "
                 "non è tra gli assunti con questo atto")
        if altro:
            testo += f" (nel file della segreteria è assunto con un altro scorrimento del bando, prot. {altro})"
        testo += {True: "; nel provvedimento su URP invece c'è", False: "; nel provvedimento su URP non c'è", None: ""}[urp]
        return f"{testo}: {DA_VERIFICARE} (Selezioni Online o file della segreteria)", ("sol_in_piu", altro, urp)
    su_urp = {True: "; nel provvedimento su URP c'è", False: "; nel provvedimento su URP però non c'è", None: ""}[urp]
    c = candidati.get(verifica_file.nome_chiave(nome))
    if not candidati:
        return (f"{nome}: assunto con questo scorrimento nel file della segreteria, su Selezioni Online non c'è il suo protocollo di "
                f"assunzione{su_urp}: {DA_VERIFICARE}"), ("senza_protocollo", None, urp)
    if c is None:
        return (f"{nome}: assunto con questo scorrimento nel file della segreteria, ma tra i candidati del bando su Selezioni Online "
                f"non c'è nessuno con questo nome{su_urp}: {DA_VERIFICARE} (nome scritto diverso o bando sbagliato)"), ("non_trovato", None, urp)
    if c["protocollo"]:
        return (f"{nome}: assunto con questo scorrimento nel file della segreteria ({atto}), ma su Selezioni Online ha il protocollo "
                f"di assunzione {c['protocollo']}{su_urp}: {DA_VERIFICARE}"), ("altro_protocollo", None, urp)
    esito = (c["esito"] or "").strip().upper()[:1]
    stato = f"è ancora «{ESITI.get(esito, esito)}»" if esito and esito != "S" else "ha l'esito S" if esito == "S" else "non ha l'esito"
    return (f"{nome}: assunto con questo scorrimento nel file della segreteria ({atto}), ma su Selezioni Online {stato} senza "
            f"protocollo di assunzione{su_urp}: {DA_VERIFICARE} (se l'assunzione c'è, su Selezioni Online va l'esito S con questo protocollo)"), \
        ("senza_protocollo", None, urp)


def _persone_scorrimento(ctx: dict, r: dict, s, prot: str, prot_tutti: set[str]) -> tuple[list, list[dict], list[str], list[tuple]]:
    """Chi va nel file per questo scorrimento (dal file della segreteria, scritto come su SOL) e cosa non torna con SOL, per persona.
    Ritorna (persone, persone della segreteria, problemi con i nomi, categorie dei problemi di SOL per la difformità)."""
    sol, seg_persone = ctx["sol"], ctx["seg_persone"]
    problemi: list[str] = []
    categorie: list[tuple] = []
    seg, doppi = [], []
    for p in (p for pr in prot_tutti for p in seg_persone.get((r.get("numero_bando"), pr), [])):
        (doppi if p["chiave"] in {x["chiave"] for x in seg} else seg).append(p)
    if doppi:
        problemi.append("nel file della segreteria compare più volte: " + ", ".join(p["nominativo"] for p in doppi))
    nomi_sol = [p for pr in prot_tutti for p in sol.get(pr, []) if not p.get("numero_bando") or p["numero_bando"] == r.get("numero_bando")]
    if not nomi_sol:
        nomi_sol = [p for pr in prot_tutti for p in _nomi_sol_punteggi(s, pr)]
    punti = _nomi_urp(ctx, prot_tutti)
    if punti is not None and seg and not any(_in_urp(punti, p["nominativo"]) for p in seg):
        punti = None  # nessuno della segreteria si ritrova nel PDF: i nomi non si leggono bene, il PDF non fa prova
    urp = lambda nome: _in_urp(punti, nome)  # noqa: E731
    # Su SOL l'RdP a volte scrive il protocollo dell'ultimo scorrimento anche sugli assunti con quelli precedenti (367.461,
    # novembre 2026): se la persona è nel file della segreteria con un altro scorrimento dello stesso bando lo si dice.
    altrove = {p["chiave"]: pr for (nb, pr), ps in seg_persone.items() if nb == r.get("numero_bando") and pr not in prot_tutti for p in ps}
    gia_assunti: list[dict] = []
    if seg and nomi_sol:
        qui_seg = {p["chiave"] for p in seg}
        gia_assunti = [x for x in nomi_sol if (k := verifica_file.nome_chiave(x["nominativo"])) not in qui_seg and k in altrove]
        for x in gia_assunti:
            testo, categoria = _spiega(x["nominativo"], SOL_NON_SEGR, {}, _atto_it(r, prot), urp(x["nominativo"]),
                                       altrove[verifica_file.nome_chiave(x["nominativo"])])
            problemi.append(testo)
            categorie.append(categoria)
        nomi_sol = [x for x in nomi_sol if x not in gia_assunti]
    if seg:
        come_su_sol = {verifica_file.nome_chiave(x["nominativo"]): x["nominativo"] for x in nomi_sol}
        persone = [come_su_sol.get(p["chiave"], p["nominativo"]) for p in seg]  # stesse parole: scritto come su SOL (COGNOME NOME)
        candidati = _candidati_sol(ctx["estratte"], s, r)
        atto = _atto_it(r, prot)
        if nomi_sol:
            esito = verifica_file.confronta_persone(seg, nomi_sol, "nel file della segreteria", "su Selezioni Online")
            for g in esito["gravi"]:
                nome, _, caso = g.partition(": ")
                if caso in (SEGR_NON_SOL, SOL_NON_SEGR):
                    testo, categoria = _spiega(nome, caso, candidati, atto, urp(nome), altrove.get(verifica_file.nome_chiave(nome)))
                    problemi.append(testo)
                    categorie.append(categoria)
                else:
                    problemi.append(g)
            problemi += esito["minori"]
        elif not gia_assunti:
            for p in seg:
                testo, categoria = _spiega(p["nominativo"], SEGR_NON_SOL, candidati, atto, urp(p["nominativo"]))
                problemi.append(testo)
                categorie.append(categoria)
    elif nomi_sol:
        persone = [p["nominativo"] for p in nomi_sol]
        problemi.append("nominativi da Selezioni Online: nel file della segreteria non ci sono")
    else:
        persone = [None]
        problemi.append("nominativi non disponibili: né nel file della segreteria né su Selezioni Online")
    return persone, seg, problemi, categorie


def _atto_it(r: dict, prot: str) -> str:
    return f"prot. {prot} del {_data_it(r.get('data'))}" if prot else "questo scorrimento"


def _rilievi_senza_nomi(categorie: list[tuple], atto: str) -> list[str]:
    """Le categorie dei problemi per persona come rilievi della difformità: senza nominativi, perché vanno anche nelle email
    (Principio II); i nomi li vede l'ufficio nei controlli e il referente nei punteggi del suo bando. Sono anomalie da verificare:
    l'errore può essere su Selezioni Online o nel file della segreteria."""
    gruppi: dict[tuple, list[bool | None]] = {}
    for c in categorie:
        gruppi.setdefault(c[:2], []).append(c[2])
    def urp(lista):
        si, no = lista.count(True), lista.count(False)
        if si == len(lista):
            return "; nel provvedimento su URP c'è" if si == 1 else "; nel provvedimento su URP ci sono"
        if no == len(lista):
            return "; nel provvedimento su URP non c'è" if no == 1 else "; nel provvedimento su URP non ci sono"
        return f"; nel provvedimento su URP: {si} sì, {no} no" if si or no else ""
    testi = []
    for (tipo, altro), lista in gruppi.items():
        n = len(lista)
        uno = n == 1
        if tipo == "sol_in_piu":
            testo = (f"{'1 persona ha' if uno else f'{n} persone hanno'} su Selezioni Online il protocollo di assunzione di questo "
                     f"scorrimento ({atto}) ma nel file della segreteria non {'è' if uno else 'sono'} tra gli assunti con questo atto")
            if altro:
                testo += f" ({'è assunta' if uno else 'sono assunte'} con un altro scorrimento del bando, prot. {altro})"
        else:
            chi = "1 persona assunta" if uno else f"{n} persone assunte"
            testo = f"{chi} con questo scorrimento nel file della segreteria " + {
                "senza_protocollo": f"su Selezioni Online {'è' if uno else 'sono'} senza esito S e protocollo di assunzione",
                "altro_protocollo": f"su Selezioni Online {'ha' if uno else 'hanno'} un altro protocollo di assunzione",
                "non_trovato": f"su Selezioni Online non {'si trova' if uno else 'si trovano'} tra i candidati del bando"}[tipo]
        testi.append(f"{PREFISSO_RILIEVO_PERSONE}{testo}{urp(lista)}: {DA_VERIFICARE} (Selezioni Online o file della segreteria)")
    return testi


PREFISSO_RILIEVO_PERSONE = "punteggi su Selezioni Online: "


def rilievi_persone_scorrimenti(conn, mese: str, righe: list[dict]) -> None:
    """Per le difformità del registro (spec 014, richiesta dell'utente del 2026-12-14: il referente deve vedere subito che i
    punteggi segnati su SOL non vanno): aggiunge alle righe degli scorrimenti i rilievi per persona, senza nomi.
    Segna `persone_sol_verificate` quando i dati di SOL per il bando ci sono: allora un rilievo sparito è corretto davvero."""
    m = mensile.leggi(conn, mese)
    scorrimenti = [r for r in righe if r.get("atto") == "scorrimento"]
    if not m or not scorrimenti:
        return
    ctx = _contesto_persone(conn, m)
    for r in scorrimenti:
        s = _scheda(conn, r)
        prot = str(r.get("protocollo") or "")
        _, _, _, categorie = _persone_scorrimento(ctx, r, s, prot, scorrimenti_compilato._protocolli_riga(r))
        r["persone_sol_verificate"] = bool(_candidati_sol(ctx["estratte"], s, r))
        testi = _rilievi_senza_nomi(categorie, _atto_it(r, prot))
        if testi:
            r["note"] = list(dict.fromkeys([*(r.get("note") or []), *testi]))
            r["difforme"] = True


def annullati_urp(conn) -> set[str]:
    """I protocolli degli atti che su URP sono segnati «annullato» nel titolo: non vanno nei file."""
    return {norm_protocollo(str(d["protocollo"])) for d in conn.execute(
        "SELECT d.protocollo FROM documento d JOIN scheda s ON s.id = d.scheda_id "
        "WHERE s.fonte = 'urp' AND d.presente = 1 AND lower(d.titolo) LIKE '%annullat%'") if d["protocollo"]}


def _controllo(r: dict, problemi: list[str]) -> dict:
    return {"codice": r.get("codice") or r.get("numero_bando"), "protocollo": str(r.get("protocollo") or ""), "data": r.get("data"),
            "problemi": list(dict.fromkeys(problemi))}


def scorrimenti_del_mese(conn, m: dict, leggi=None) -> tuple[dict[str, list[list]], list[dict]]:
    """Le righe del file scorrimenti per foglio e i controlli da guardare nel monitoraggio prima di scaricarlo.

    Il file della segreteria fa fede anche per i nominativi (decisione dell'utente del 2026-12-14: a novembre 2026 era giusto in
    tutti i casi in cui Selezioni Online aveva persone in più o in meno): Selezioni Online serve solo per il confronto e per
    scrivere il nome come su SOL quando è la stessa persona. Protocollo della richiesta e provvedimento DG restano vuoti
    (decisione del 2026-12-14); la struttura richiedente è quella di assegnazione letta dal provvedimento su URP (strutture.py,
    decisione del 2026-12-14), vuota e segnalata se non si riconosce. Gli atti annullati su URP non ci sono.
    `leggi(urls)`: chiamata con i provvedimenti non ancora letti (la pagina li fa leggere in un thread)."""
    righe, fuori = _righe_del_mese(conn, m)
    dal, al = mensile.periodo_dati(m)
    ctx = _contesto_persone(conn, m)
    annullati = annullati_urp(conn)
    pdf_di = strutture.provvedimenti(conn)
    from . import conferme  # qui: conferme importa questo modulo
    sedi_referenti = conferme.sedi_confermate(conn, m["mese"])
    non_letti: list[str] = []
    per_foglio: dict[str, list[list]] = {}
    controlli: list[dict] = []
    usati_sol: set[str] = set()

    for r in sorted((r for r in righe if r["atto"] == "scorrimento"), key=lambda r: (r.get("codice") or "", r.get("data") or "", r.get("protocollo") or "")):
        prot = str(r.get("protocollo") or "")
        prot_tutti = scorrimenti_compilato._protocolli_riga(r)
        usati_sol |= prot_tutti
        if {norm_protocollo(p) for p in prot_tutti} & annullati:
            controlli.append(_controllo(r, ["atto annullato su URP: non è nel file"]))
            continue
        s = _scheda(conn, r)
        problemi = _mancanze_fonti(r)
        persone, seg, problemi_persone, _ = _persone_scorrimento(ctx, r, s, prot, prot_tutti)
        problemi += problemi_persone
        tipo = scorrimenti_compilato._tipologia_attesa(r, seg or None)
        if "tipologia da completare nel file" in (r.get("note") or []):
            problemi.append("tipologia da completare nel file della segreteria: indicata quella ricavata dal titolo del documento")
        if not prot:
            problemi.append("manca il protocollo del provvedimento di reclutamento")
        if not r.get("data"):
            problemi.append("manca la data dello scorrimento")
        nome = excel_mese.foglio_scorrimenti(_extra(s).get("profilo"), r.get("codice") or r.get("numero_bando"))
        if not nome:
            nome = "ALTRI PROFILI"
            problemi.append("profilo non riconosciuto: nel foglio «ALTRI PROFILI»")
        rec = f"{prot} del {_data_it(r.get('data'))}" if prot else None
        urls = list(dict.fromkeys(u for pr in prot_tutti for u in pdf_di.get(norm_protocollo(pr), [])))
        for p in persone:
            struttura, problema = strutture.della_persona(conn, urls, p)
            scelta = sedi_referenti.get(conferme.chiave_scorrimento(r.get("codice") or r.get("numero_bando"), rec, p))
            if scelta:  # sede scelta o scritta dal referente (spec 014): vale al posto di quella letta dal PDF
                struttura, problema = scelta["sede"], None
            if problema == "da_leggere":
                non_letti += urls
                problema = "struttura richiedente: provvedimento su URP ancora da leggere, riapri la pagina tra qualche minuto"
            if problema:
                problemi.append(problema)
            per_foglio.setdefault(nome, []).append([r.get("codice") or r.get("numero_bando"), 1, struttura, None, p, None, rec,
                                                    TIPOLOGIE_EXCEL.get(tipo, tipo), _data(r.get("data"))])
        if problemi:
            controlli.append(_controllo(r, problemi))

    # assunti da scorrimento su SOL nel periodo che nel monitoraggio non ci sono: solo un controllo, non vanno nel file
    for prot, lista in sorted(ctx["sol"].items()):
        lista = [p for p in lista if dal <= (p.get("data") or "") <= al]
        if prot in usati_sol or prot in fuori or not lista:
            continue
        controlli.append({"codice": lista[0].get("codice_bando") or lista[0].get("numero_bando"), "protocollo": prot, "data": lista[0].get("data"),
                          "problemi": [f"su Selezioni Online {len(lista)} assunti da scorrimento con questo protocollo, ma l'atto non è nel "
                                       "monitoraggio del mese: non è nel file"]})
    if non_letti and leggi:
        leggi(non_letti)
    return per_foglio, controlli


def excel_scorrimenti(conn, m: dict, leggi=None, dati=None) -> bytes:
    per_foglio, _ = dati or scorrimenti_del_mese(conn, m, leggi)
    wb = openpyxl.load_workbook(io.BytesIO(excel_mese.excel_scorrimenti()))
    for nome in per_foglio:
        _foglio(wb, nome)
    for ws in wb.worksheets:
        if per_foglio.get(ws.title):
            _scrivi_foglio(ws, per_foglio[ws.title])
        else:  # foglio senza scorrimenti: solo le intestazioni, senza la riga «TOTALE UNITÀ» del modello
            for intervallo in [x for x in ws.merged_cells.ranges if x.min_row >= 3]:
                ws.unmerge_cells(str(intervallo))
            ws.delete_rows(3, max(ws.max_row - 2, 1))
    _riepilogo_scorrimenti(wb, per_foglio, f"RIEPILOGO SCORRIMENTI – {excel_mese.MESI[int(m['mese_dati'][5:7]) - 1]} {m['mese_dati'][:4]}")
    return _salva(wb)


# ------------------------------------------------------------------ graduatorie e bandi

def _riga_vuota_graduatoria(r: dict, s) -> list:
    extra = _extra(s)
    v = [None] * len(punteggi.INTESTAZIONI_EXCEL)
    i = punteggi.INTESTAZIONI_EXCEL.index
    v[i("Codice bando")] = (s["codice_originale"] if s is not None else None) or r.get("codice") or r.get("numero_bando")
    v[i("Sede di lavoro")], v[i("Struttura di riferimento")] = extra.get("sede"), extra.get("struttura_destinataria")
    v[i("N. Posti")], v[i("Profilo/Livello")] = extra.get("numero_posti"), extra.get("profilo")
    v[i("Data Protocollo Graduatoria")], v[i("Numero Protocollo Graduatoria")] = _data_it(r.get("data")), r.get("protocollo")
    return v


def data_iso_it(v) -> str:
    """«05/11/2026», una data o un ISO -> «2026-11-05» ("" se non si legge)."""
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    t = str(v or "").strip()
    if len(t) >= 10 and t[2] == "/" and t[5] == "/":
        return f"{t[6:10]}-{t[3:5]}-{t[0:2]}"
    return t[:10] if len(t) >= 10 and t[4] == "-" else ""


def _candidati_verifica(conn, r: dict, s, prot: set[str]) -> tuple[list[list], str]:
    """Le righe del file per i candidati letti da SOL (tutte le sedi del bando) e quando sono stati letti; con più graduatorie
    sulla stessa scheda (rettifiche) restano quelle di questo atto, e chi non ha il protocollo."""
    ids = list(r.get("sedi_ids") or ([s["id"]] if s is not None else []))
    righe, letti = [], []
    for sid in ids:
        sc = s if s is not None and s["id"] == sid else conn.execute("SELECT * FROM scheda WHERE id = ?", (sid,)).fetchone()
        dati = punteggi.candidati(sid, conn) if sc is not None else None
        if not dati:
            continue
        letti.append(dati["verificato_il"])
        righe += [v for v, _ in punteggi.righe_excel_scheda(sc, conn)]
    i = punteggi.INTESTAZIONI_EXCEL.index("Numero Protocollo Graduatoria")
    norm = {norm_protocollo(p) for p in prot}
    proprie = [v for v in righe if not v[i] or norm_protocollo(str(v[i])) in norm]
    if any(v[i] for v in proprie):
        righe = proprie
    return righe, (min(letti) if letti else "")


def _confronto_graduatoria(r: dict, prot: set[str], in_graduatoria: list[dict], seg: list[dict], segreteria_caricata: bool) -> list[str]:
    """Selezioni Online e file della segreteria: nominativi, numero dei candidati in graduatoria, protocollo e data della graduatoria.
    Le differenze sono anomalie da verificare (richiesta dell'utente del 2026-12-14)."""
    nota: list[str] = []
    atto = f"prot. {r.get('protocollo') or '/'.join(sorted(prot))} del {_data_it(r.get('data'))}"
    if not in_graduatoria:
        return ["su Selezioni Online nessun candidato in graduatoria per questo atto: anomalia da verificare"]
    if segreteria_caricata:
        if not seg:
            nota.append("nel file della segreteria non ci sono i nominativi di questa graduatoria: anomalia da verificare")
        else:
            if len(seg) != len(in_graduatoria):
                nota.append(f"in graduatoria {len(in_graduatoria)} candidati su Selezioni Online e {len(seg)} nel file della segreteria: "
                            "anomalia da verificare")
            nota += verifica_file.confronta_persone(in_graduatoria, seg, "su Selezioni Online", "nel file della segreteria", con_punteggi=True)["gravi"]
    norm = {norm_protocollo(p) for p in prot}
    altro_prot = [c for c in in_graduatoria if c.get("protocollo") and c["protocollo"] not in norm]
    senza_prot = [c for c in in_graduatoria if not c.get("protocollo")]
    altra_data = [c for c in in_graduatoria if c.get("data") and r.get("data") and c["data"] != r["data"]]
    if altro_prot:
        nota.append(f"su Selezioni Online {len(altro_prot)} candidati hanno il protocollo della graduatoria "
                    f"{', '.join(sorted({c['protocollo'] for c in altro_prot}))} invece dell'atto ({atto}): anomalia da verificare")
    if senza_prot:
        nota.append(f"su Selezioni Online {len(senza_prot)} candidati in graduatoria senza protocollo della graduatoria: da valorizzare")
    if altra_data:
        nota.append(f"su Selezioni Online {len(altra_data)} candidati hanno la data della graduatoria "
                    f"{', '.join(sorted({_data_it(c['data']) for c in altra_data}))} invece di quella dell'atto ({atto}): anomalia da verificare")
    return nota


def _bando_non_in_segreteria(conn) -> str:
    from . import segreteria  # qui: evita un import circolare
    v = segreteria.versione_in_uso(conn)
    quando = f" (quello in uso è stato caricato il {_data_it(v['caricata_il'][:10])})" if v and v.get("caricata_il") else ""
    return (f"bando pubblicato (su URP o Selezioni Online) che non è nel file della segreteria{quando}: anomalia da verificare, "
            "probabilmente il file della segreteria va aggiornato")


def _graduatoria_fuori_estrazione(conn, m: dict, estratte: list[dict], r: dict, prot: set[str]) -> str:
    """Perché una graduatoria del monitoraggio non è nell'estrazione «Punteggi» caricata (richiesta dell'utente del 2026-12-14:
    il vecchio messaggio non faceva capire se era un errore). Estrazione vecchia, protocollo diverso o mancante su SOL."""
    if not estratte:
        return "estrazione «Punteggi» di Selezioni Online non caricata"
    del_bando = [v for v in estratte if v["numero_bando"] == r.get("numero_bando")]
    if not del_bando:
        caricate = [x["caricato_il"] for x in (estrazione_sol.caricata(conn, m["mese"], t) for t in estrazione_sol.TABELLE) if x and x.get("caricato_il")]
        quando = f" (caricata il {_data_it(max(caricate)[:10])})" if caricate else ""
        return (f"l'estrazione «Punteggi» caricata{quando} non ha questo bando: probabilmente è stata fatta prima della graduatoria, "
                "va ricaricata aggiornata")
    altri = sorted({v["protocollo_graduatoria"] for v in del_bando if v["protocollo_graduatoria"]} - {norm_protocollo(p) for p in prot})
    if altri:
        return (f"nell'estrazione «Punteggi» i candidati del bando hanno il protocollo di graduatoria {', '.join(altri)}, non "
                f"{', '.join(sorted(prot))} come nel monitoraggio: anomalia da verificare (protocollo su Selezioni Online o atto del monitoraggio)")
    return ("nell'estrazione «Punteggi» i candidati del bando non hanno il protocollo della graduatoria: su Selezioni Online va "
            "valorizzato (numero e data del protocollo della graduatoria)")


def graduatorie_del_mese(conn, m: dict, mobilita_numeri: set[str]) -> tuple[dict, dict, list[dict]]:
    """Le righe del file graduatorie e bandi per foglio, il gruppo di profili di ogni graduatoria e i controlli da guardare nel
    monitoraggio prima di scaricarlo (il file non ha evidenziazioni né note: richiesta dell'utente del 2026-12-14)."""
    righe, fuori = _righe_del_mese(conn, m)
    controlli: list[dict] = []
    dal, al = mensile.periodo_dati(m)
    estratte = estrazione_sol.tutte(conn, m["mese"])
    gruppi = estrazione_sol.graduatorie(estratte)
    seg_persone = verifica_file.persone_segreteria(conn, "graduatoria")
    ordine = {g: i for i, g in enumerate([*verifica_file.GRUPPI, verifica_file.ALTRO])}
    pb = verifica_file.profili_per_bando(conn)
    mobilita = lambda r: r.get("tipologia") in revisione.MOBILITA or r.get("numero_bando") in mobilita_numeri  # noqa: E731
    fogli = {"Bandi pubblicati": [], "Mobilità pubblicate": [], "Graduatorie pubblicate": [], "Graduatorie mobilità": []}

    # bandi pubblicati nel mese
    for r in sorted((r for r in righe if r["atto"] == "bando"), key=lambda r: (r.get("data") or "", r.get("codice") or "")):
        s = _scheda(conn, r)
        if s is not None:
            valori, _ = excel_mese._riga_bando(s)
            # la scheda SOL spesso non ha il protocollo del bando: vale quello del monitoraggio (URP, file della segreteria)
            valori[5] = valori[5] or r.get("protocollo")
            valori[6] = valori[6] or _data_it(r.get("data"))
        else:
            valori = [r.get("codice") or r.get("numero_bando"), None, None, None, None, r.get("protocollo"), _data_it(r.get("data"))]
        nota = [_bando_non_in_segreteria(conn) if t == "non risulta nel file della segreteria" else t for t in _mancanze_fonti(r)] \
            + (["non risulta su Selezioni Online"] if s is None else [])
        vuote = [h for h, v in zip(excel_mese.INTESTAZIONI_BANDI, valori) if v in (None, "")]
        if vuote:
            nota.append(f"dati mancanti: {', '.join(vuote)}")
        if nota:
            controlli.append(_controllo(r, nota))
        fogli["Mobilità pubblicate" if mobilita(r) else "Bandi pubblicati"].append((valori, None))

    # graduatorie del mese, con i candidati di Selezioni Online
    usati: set[tuple] = set()
    gruppo_di: dict = {}  # blocco (graduatoria) -> gruppo di profili, per il riepilogo
    blocco = itertools.count()
    elenco = sorted((r for r in righe if r["atto"] == "graduatoria"),
                    key=lambda r: (ordine[verifica_file.gruppo_della_riga(r, pb)], r.get("codice") or "", r.get("data") or ""))
    caricata_il = max([x["caricato_il"] for x in (estrazione_sol.caricata(conn, m["mese"], t) for t in estrazione_sol.TABELLE)
                       if x and x.get("caricato_il")] or [""])
    for r in elenco:
        s = _scheda(conn, r)
        prot = estrazione_sol._protocolli_riga(r)
        chiavi = [k for k in gruppi if k[0] == r.get("numero_bando") and k[1] in prot]
        usati.update(chiavi)
        candidati = [c for k in chiavi for c in gruppi[k]["candidati"]]
        nota = _mancanze_fonti(r)
        foglio = "Graduatorie mobilità" if mobilita(r) else "Graduatorie pubblicate"
        b = next(blocco)
        gruppo_di[b] = verifica_file.gruppo_della_riga(r, pb)
        seg = [p for pr in prot for p in (seg_persone or {}).get((r.get("numero_bando"), pr), [])]
        # I candidati: dalla lettura dei punteggi su Selezioni Online fatta dal software (spec 015, senza scaricare l'export),
        # o dall'estrazione «Punteggi» caricata se ha la graduatoria ed è più recente.
        da_verifica, letti_il = _candidati_verifica(conn, r, s, prot)
        usa_estrazione = bool(candidati) and (not da_verifica or caricata_il >= letti_il)
        if usa_estrazione:
            # Nel file tutta la lista di Selezioni Online dei codici della graduatoria, in ordine di posizione: chi non ha il
            # protocollo o l'esito con i campi vuoti, i rinunciatari con «R» (decisione dell'utente del 2026-12-15, caso 367.517:
            # 24 su SOL, tutti nel file; cambia quella del 2026-12-14). Con l'atto e la segreteria si confronta solo chi ha il
            # protocollo della graduatoria: gli altri non sono un'anomalia.
            codici = {c["codice_bando"] for c in candidati}
            in_graduatoria = [{"nominativo": c["nominativo"], "posizione": c["posizione"], "punteggio": c["punteggio"],
                               "protocollo": c["protocollo_graduatoria"], "data": c["data_graduatoria"]} for c in _per_bando(candidati)]
            ordinati = _per_bando([*candidati, *(v for v in estratte if not v["protocollo_graduatoria"] and v["codice_bando"] in codici)])
            righe_file = [[v["colonne"].get(h) for h in punteggi.INTESTAZIONI_EXCEL] for v in ordinati]
        elif da_verifica:
            i = {h: punteggi.INTESTAZIONI_EXCEL.index(h) for h in ("Cognome", "Nome", "Graduatoria", "Totale Punteggi",
                                                                  "Numero Protocollo Graduatoria", "Data Protocollo Graduatoria")}
            coppie = [(v, {"nominativo": f"{v[i['Cognome']] or ''} {v[i['Nome']] or ''}".strip(), "posizione": v[i["Graduatoria"]],
                           "punteggio": v[i["Totale Punteggi"]], "protocollo": norm_protocollo(str(v[i["Numero Protocollo Graduatoria"]] or "")),
                           "data": data_iso_it(v[i["Data Protocollo Graduatoria"]])})
                      for v in da_verifica]
            # Nel file tutta la lista di SOL, in ordine di posizione (decisione dell'utente del 2026-12-15, come per l'estrazione).
            # Con l'atto e la segreteria si confronta chi ha il protocollo della graduatoria e, con l'avviso «da valorizzare», chi
            # è nel file della segreteria ma su SOL non lo ha; se nessuno lo ha ancora, tutti quelli con la posizione (la
            # graduatoria su SOL va completata).
            in_graduatoria = [c for _, c in coppie if c["posizione"] not in (None, "")]
            if any(c["protocollo"] for c in in_graduatoria):
                nella_segreteria = {verifica_file.nome_chiave(p["nominativo"]) for p in seg}
                in_graduatoria = [c for c in in_graduatoria if c["protocollo"] or verifica_file.nome_chiave(c["nominativo"]) in nella_segreteria]
            righe_file = [v for v, _ in sorted(coppie, key=lambda x: _ordine_graduatoria(x[1]))]
        else:
            nota.append(f"{_graduatoria_fuori_estrazione(conn, m, estratte, r, prot)}; candidati non disponibili: collegarsi a "
                        "Selezioni Online ed eseguire la verifica dei punteggi")
            controlli.append(_controllo(r, nota))
            fogli[foglio].append((_riga_vuota_graduatoria(r, s), b))
            continue
        nota += _confronto_graduatoria(r, prot, in_graduatoria, seg, seg_persone is not None)
        if nota:
            controlli.append(_controllo(r, nota))
        for valori in righe_file:
            fogli[foglio].append((valori, b))

    # graduatorie dell'estrazione nel periodo che nel monitoraggio non ci sono: solo un controllo, non vanno nel file
    for k, g in gruppi.items():
        if k in usati or g["protocollo"] in fuori or (g["data"] and not dal <= g["data"] <= al):
            continue
        controlli.append({"codice": g["candidati"][0]["codice_bando"] if g["candidati"] else g["numero_bando"], "protocollo": g["protocollo"],
                          "data": g["data"], "problemi": ["graduatoria dell'estrazione di Selezioni Online che non è nel monitoraggio del mese: non è nel file"]})
    return fogli, gruppo_di, controlli


def excel_graduatorie(conn, m: dict, mobilita_numeri: set[str], dati=None) -> bytes:
    fogli, gruppo_di, _ = dati or graduatorie_del_mese(conn, m, mobilita_numeri)
    wb = openpyxl.load_workbook(excel_mese.MODELLI / excel_mese.MODELLO_GRADUATORIE)
    i_cognome = punteggi.INTESTAZIONI_EXCEL.index("Cognome") + 1
    for nome, lista in fogli.items():
        bandi = nome in ("Bandi pubblicati", "Mobilità pubblicate")
        intestazioni = excel_mese.INTESTAZIONI_BANDI if bandi else punteggi.INTESTAZIONI_EXCEL
        excel_mese._compila(wb[nome], intestazioni, [(v, False) for v, _ in lista])
        _colora(wb[nome], [b for _, b in lista], len(intestazioni))

    # riepilogo in testa al file
    def graduatorie_di(foglio):
        return {b for _, b in fogli[foglio] if b is not None}

    def candidati_di(foglio):
        return sum(1 for v, _ in fogli[foglio] if v[i_cognome - 1] not in (None, ""))
    voci = [["Bandi pubblicati", len(fogli["Bandi pubblicati"]), ""], ["Mobilità pubblicate", len(fogli["Mobilità pubblicate"]), ""],
            ["Graduatorie pubblicate", len(graduatorie_di("Graduatorie pubblicate")), candidati_di("Graduatorie pubblicate")],
            ["Graduatorie mobilità", len(graduatorie_di("Graduatorie mobilità")), candidati_di("Graduatorie mobilità")]]
    per_gruppo = []
    for g in [*verifica_file.GRUPPI, verifica_file.ALTRO]:
        conc = sum(1 for b in graduatorie_di("Graduatorie pubblicate") if gruppo_di.get(b) == g)
        mob = sum(1 for b in graduatorie_di("Graduatorie mobilità") if gruppo_di.get(b) == g)
        if conc or mob:
            per_gruppo.append([verifica_file.GRUPPI.get(g, "Altri profili"), conc, mob])
    per_gruppo.append(["Totale", sum(x[1] for x in per_gruppo), sum(x[2] for x in per_gruppo)])
    _riepilogo(wb, f"RIEPILOGO GRADUATORIE E BANDI – {excel_mese.MESI[int(m['mese_dati'][5:7]) - 1]} {m['mese_dati'][:4]}",
               [(["Voce", "Numero", "Candidati"], voci), (["Graduatorie per profilo", "Concorsi", "Mobilità"], per_gruppo)])
    return _salva(wb)


# ------------------------------------------------------------------ vista nel riepilogo e revisione

def _valore_vista(v):
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    return v


def tabelle(contenuto: bytes) -> dict:
    """Il file Excel come tabelle da mostrare nella pagina, foglio per foglio, così come si scarica."""
    wb = openpyxl.load_workbook(io.BytesIO(contenuto), data_only=True)
    fogli = []
    for ws in wb.worksheets:
        righe = [[_valore_vista(v) for v in r] for r in ws.iter_rows(values_only=True)]
        righe = [r for r in righe if any(v not in (None, "") for v in r)]
        inizio = next((i for i, r in enumerate(righe) if sum(v not in (None, "") for v in r) >= 2), None)
        if inizio is None:
            fogli.append({"nome": ws.title, "intestazioni": [], "righe": [], "persone": 0})
            continue
        intestazioni, corpo = righe[inizio], righe[inizio + 1:]
        larghezza = max((max((i for i, v in enumerate(r) if v not in (None, "")), default=0) for r in [intestazioni, *corpo]), default=0) + 1
        corpo = [r[:larghezza] for r in corpo]
        persone = sum(1 for r in corpo if not str(r[0] or "").upper().startswith("TOTALE"))
        fogli.append({"nome": ws.title, "intestazioni": [v if v is not None else "" for v in intestazioni[:larghezza]], "righe": corpo, "persone": persone})
    return {"fogli": fogli}


def numeri_mobilita(conn, m: dict) -> set:
    """I bandi che vanno nel foglio delle graduatorie di mobilità: mobilità e comandi del monitoraggio e quelli dell'export di mobilità."""
    mob = estrazione_sol.caricata(conn, m["mese"], "mobilita")
    return ({r.get("numero_bando") for r in comunicazioni.righe_mese(conn, m) if r.get("tipologia") in revisione.MOBILITA}
            | {v["numero_bando"] for v in (mob["righe"] if mob else [])})


def file_del_mese(conn, m: dict, mobilita_numeri: set[str], leggi=None) -> dict:
    """Per la scheda «Riepilogo e revisione» (richiesta dell'utente del 2026-12-14): i numeri del mese, i due file compilati come
    tabelle (gli stessi che si scaricano) e quello che non torna."""
    sc = scorrimenti_del_mese(conn, m, leggi)
    gr = graduatorie_del_mese(conn, m, mobilita_numeri)
    per_foglio, fogli = sc[0], gr[0]
    righe_sc = [r for lista in per_foglio.values() for r in lista]
    subentri = [r for r in righe_sc if str(r[7] or "").lower().startswith("subentr")]
    i_cognome = punteggi.INTESTAZIONI_EXCEL.index("Cognome")

    def graduatorie_di(foglio):
        return {b for _, b in fogli.get(foglio, []) if b is not None}

    def candidati_di(foglio):
        return sum(1 for v, _ in fogli.get(foglio, []) if v[i_cognome] not in (None, ""))
    righe, _ = _righe_del_mese(conn, m)
    annullati = annullati_urp(conn)
    nel_mese = [r for r in righe if norm_protocollo(str(r.get("protocollo") or "")) not in annullati]
    conteggi = {
        "bandi": len(fogli.get("Bandi pubblicati", [])), "mobilita": len(fogli.get("Mobilità pubblicate", [])),
        "graduatorie": len(graduatorie_di("Graduatorie pubblicate")), "candidati": candidati_di("Graduatorie pubblicate"),
        "graduatorie_mobilita": len(graduatorie_di("Graduatorie mobilità")), "candidati_mobilita": candidati_di("Graduatorie mobilità"),
        "scorrimenti": len({(r[0], r[6]) for r in righe_sc}), "persone_scorrimenti": len(righe_sc),
        "subentri": len({(r[0], r[6]) for r in subentri}), "persone_subentri": len(subentri),
        "rettifiche": sum(1 for r in nel_mese if r["atto"] == "rettifica"), "deserti": sum(1 for r in nel_mese if r["atto"] == "deserto"),
        "revocati": sum(1 for r in nel_mese if r["atto"] == "revocato"),
        "da_controllare": len(sc[1]) + len(gr[2]),
    }
    return {"conteggi": conteggi, "controlli": {"scorrimenti": sc[1], "graduatorie": gr[2]},
            "file": {"scorrimenti": {"nome": excel_mese.nome_scorrimenti(m["mese_dati"]), **tabelle(excel_scorrimenti(conn, m, dati=sc))},
                     "graduatorie": {"nome": excel_mese.nome_graduatorie(m["mese_dati"]), **tabelle(excel_graduatorie(conn, m, mobilita_numeri, dati=gr))}}}
