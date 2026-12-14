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
    dati = punteggi._candidati.get(s["id"]) if s is not None else None
    return [{"nominativo": f"{(c.get('cognome') or '').upper()} {(c.get('nome') or '').upper()}".strip()}
            for c in (dati or {}).get("candidati", []) if norm_protocollo(c.get("numero_protocollo_assunzione_idoneo") or "") == prot]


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
    estratte = estrazione_sol.tutte(conn, m["mese"])
    sol = estrazione_sol.scorrimenti_sol(estratte) if estratte else {}
    seg_persone = verifica_file.persone_segreteria(conn, "scorrimento") or {}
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
        seg, doppi = [], []
        for p in (p for pr in prot_tutti for p in seg_persone.get((r.get("numero_bando"), pr), [])):
            (doppi if p["chiave"] in {x["chiave"] for x in seg} else seg).append(p)
        if doppi:
            problemi.append("nel file della segreteria compare più volte: " + ", ".join(p["nominativo"] for p in doppi))
        nomi_sol = [p for pr in prot_tutti for p in sol.get(pr, []) if not p.get("numero_bando") or p["numero_bando"] == r.get("numero_bando")]
        if not nomi_sol:
            nomi_sol = [p for pr in prot_tutti for p in _nomi_sol_punteggi(s, pr)]
        if seg:
            come_su_sol = {verifica_file.nome_chiave(x["nominativo"]): x["nominativo"] for x in nomi_sol}
            persone = [come_su_sol.get(p["chiave"], p["nominativo"]) for p in seg]  # stesse parole: scritto come su SOL (COGNOME NOME)
            if nomi_sol:
                esito = verifica_file.confronta_persone(seg, nomi_sol, "nel file della segreteria", "su Selezioni Online")
                problemi += esito["gravi"] + esito["minori"]
            else:
                problemi.append("su Selezioni Online nessun assunto con questo protocollo (dati SOL da aggiornare)")
        elif nomi_sol:
            persone = [p["nominativo"] for p in nomi_sol]
            problemi.append("nominativi da Selezioni Online: nel file della segreteria non ci sono")
        else:
            persone = [None]
            problemi.append("nominativi non disponibili: né nel file della segreteria né su Selezioni Online")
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
    for prot, lista in sorted(sol.items()):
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
        nota = _mancanze_fonti(r) + (["non risulta su Selezioni Online"] if s is None else [])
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
        if candidati:
            codici = {c["codice_bando"] for c in candidati}
            esclusi = [v for v in estratte if not v["protocollo_graduatoria"] and v["codice_bando"] in codici]  # non entrati in graduatoria
            candidati = _per_bando(candidati)
            # chi non è entrato in graduatoria va in fondo al blocco del suo bando
            ordinati = [v for c in dict.fromkeys(x["codice_bando"] for x in candidati)
                        for v in [*(x for x in candidati if x["codice_bando"] == c), *sorted((x for x in esclusi if x["codice_bando"] == c), key=_ordine_graduatoria)]]
            seg = [p for pr in prot for p in (seg_persone or {}).get((r.get("numero_bando"), pr), [])]
            if seg_persone is not None:
                esito = verifica_file.confronta_persone([{"nominativo": c["nominativo"], "posizione": c["posizione"], "punteggio": c["punteggio"]} for c in candidati],
                                                        seg or None, "su Selezioni Online", "nel file della segreteria", con_punteggi=True)
                nota += esito["gravi"]
                if not seg:
                    nota.append("nel file della segreteria non ci sono i nominativi di questa graduatoria")
            if nota:
                controlli.append(_controllo(r, nota))
            for v in ordinati:
                fogli[foglio].append(([v["colonne"].get(h) for h in punteggi.INTESTAZIONI_EXCEL], b))
            continue
        da_verifica = punteggi.righe_excel_scheda(s) if s is not None else []
        if da_verifica:
            nota.append("candidati dall'ultima verifica dei punteggi su Selezioni Online (estrazione «Punteggi» non caricata o senza questa graduatoria)")
            if any(giallo for _, giallo in da_verifica):
                nota.append("candidati con esito ma senza protocollo della graduatoria su Selezioni Online")
            controlli.append(_controllo(r, nota))
            for valori, _ in da_verifica:
                fogli[foglio].append((valori, b))
            continue
        nota.append("candidati non disponibili da Selezioni Online: caricare l'estrazione «Punteggi» o eseguire la verifica dei punteggi")
        controlli.append(_controllo(r, nota))
        fogli[foglio].append((_riga_vuota_graduatoria(r, s), b))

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
