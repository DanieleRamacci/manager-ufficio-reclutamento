"""File Excel del monitoraggio compilati dal software, pronti da inviare (richiesta dell'utente del 2026-12-11).

Partono da ciò che risulta nel monitoraggio del mese, dopo le scelte fatte a mano: gli atti esclusi non ci sono, e nemmeno
quelli che nel file della segreteria (la fonte di riferimento) hanno la data di un altro mese. I nominativi sono quelli di
Selezioni Online (estrazione «Punteggi», altrimenti l'ultima verifica dei punteggi): il file della segreteria serve solo a
confrontarli. Una riga a cui manca qualcosa resta con i dati che ci sono, in arancione, con un commento che dice cosa manca.
I nominativi stanno solo nel file: mai nei log.
"""
import copy
import io
import itertools
import json
import re
from datetime import date

import openpyxl
from openpyxl.comments import Comment
from openpyxl.styles import Border, Font, PatternFill, Side

from . import (atti, comunicazioni, estrazione_sol, excel_mese, mensile, punteggi, revisione, scorrimenti_compilato,
               verifica_file)
from .normalizza import protocollo as norm_protocollo

ARANCIONE = "FFD59E"
BLOCCHI = ("DDEBF7", "E2EFDA")  # azzurro e verde chiari, a blocchi alterni per bando (richiesta del 2026-12-11)
TIPOLOGIE_EXCEL = {"subentro": "Subentro", "scorrimento": "Scorrimento", "cessazione": "Scorrimento per cessazione del vincitore dopo i 6 mesi"}
_ROMANI = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}
_LIVELLO = re.compile(r"\b(VIII|VII|VI|IV|V|III|II|I)\s*(?:°\s*)?livello|livello\s+(VIII|VII|VI|IV|V|III|II|I)\b", re.I)


def _data_it(iso: str | None) -> str:
    return "/".join(reversed(iso[:10].split("-"))) if iso else ""


def _data(iso: str | None):
    """La data come data di Excel (si ordina e si filtra), non come testo."""
    return date.fromisoformat(iso[:10]) if iso else None


def _commento(testi: list[str]) -> Comment:
    c = Comment("\n".join(f"• {t}" for t in dict.fromkeys(testi)), "Monitoraggio")
    c.width, c.height = 420, min(60 + 18 * len(testi), 320)
    return c


def _ordine_graduatoria(v: dict) -> tuple:
    """In ordine di graduatoria come su Selezioni Online; chi non ha la posizione dopo, per punteggio."""
    posizione = verifica_file.punteggio_numero(v.get("posizione"))
    return (posizione is None, posizione or 0, -(verifica_file.punteggio_numero(v.get("punteggio")) or 0))


def _per_bando(candidati: list[dict]) -> list[dict]:
    """I candidati raggruppati per codice del bando (nell'ordine in cui compare), ognuno in ordine di graduatoria."""
    codici = list(dict.fromkeys(v["codice_bando"] for v in candidati))
    return [v for c in codici for v in sorted((x for x in candidati if x["codice_bando"] == c), key=_ordine_graduatoria)]


def _colora(ws, blocchi: list, colonne: int, segnala: dict, gialle: dict | None = None, prima: int = 3, separa: bool = True) -> None:
    """`blocchi[i]`: il blocco della riga `prima + i` (None: riga da non colorare, es. un totale). Blocchi alterni azzurro/verde,
    così le graduatorie o gli scorrimenti si contano a colpo d'occhio; con `separa` una linea sopra ogni blocco nuovo.
    `segnala[riga]`: le colonne da mettere in arancione (dati mancanti); `gialle[riga]`: quelle in giallo."""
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
    for colori, colore in ((gialle or {}, punteggi.GIALLO_EXCEL), (segnala, ARANCIONE)):
        for r, cols in colori.items():
            for c in cols:
                ws.cell(r, c).fill = PatternFill("solid", fgColor=colore)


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


def _salva(wb, con_note: bool) -> bytes:
    """Il file da consegnare ad altri uffici non ha note (richiesta dell'utente del 2026-12-11): restano solo nella versione con le note."""
    if not con_note:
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

def _foglio(wb, gruppo: str, profilo: str | None):
    """Il foglio del gruppo di concorsi; tra più fogli dello stesso gruppo quello del livello (CTER 6/7) o del primo tecnologo (PT)."""
    fogli = [ws for ws in wb.worksheets if verifica_file.gruppo_di_foglio(ws.title) == gruppo and gruppo != verifica_file.ALTRO]
    testo = (profilo or "").lower()
    if gruppo in ("DT", "RIC") and fogli:
        primo = "primo" in testo or re.search(r"\bII\s*livello", profilo or "", re.I)
        scelti = [ws for ws in fogli if ws.title.upper().startswith(("PT", "PR"))] if primo else [ws for ws in fogli if not ws.title.upper().startswith(("PT", "PR"))]
        fogli = scelti or fogli
    m = _LIVELLO.search(profilo or "")
    livello = _ROMANI.get((m.group(1) or m.group(2)).upper()) if m else None
    if livello:
        fogli = [ws for ws in fogli if re.search(rf"\b{livello}\b", ws.title)] or fogli
    if fogli:
        return fogli[0]
    nome = gruppo if gruppo != verifica_file.ALTRO else "ALTRI PROFILI"
    if nome in wb.sheetnames:
        return wb[nome]
    nuovo = wb.copy_worksheet(wb.worksheets[0])
    nuovo.title = nome
    nuovo.cell(1, 1, f"SCORRIMENTI – {nome}")
    return nuovo


COLONNE_NECESSARIE = (5, 7, 8, 9)  # nominativo, provvedimento di reclutamento, tipologia, data: in arancione se vuote


def _scrivi_foglio(ws, righe: list[tuple[list, list[str] | None, list[str] | None]]) -> None:
    """Le righe del foglio a blocchi per bando, ognuno seguito dal suo totale (richiesta dell'utente del 2026-12-11: il totale
    per bando, non quello complessivo). Nelle righe con un problema la prima cella e le celle vuote necessarie sono in arancione."""
    colonne = ws.max_column
    riga_totale = next((r for r in range(3, ws.max_row + 1) if "TOTALE" in str(ws.cell(r, 1).value or "").upper()), None)
    stile_dato = [_stile(ws.cell(3, c)) for c in range(1, colonne + 1)]
    stile_totale = [_stile(ws.cell(riga_totale or 3, c)) for c in range(1, colonne + 1)]
    for intervallo in [x for x in ws.merged_cells.ranges if x.min_row >= 3]:
        ws.unmerge_cells(str(intervallo))
    if ws.max_row >= 3:
        ws.delete_rows(3, ws.max_row - 2)
    righe = sorted(righe, key=lambda x: str(x[0][0] or ""))  # stabile: lo stesso bando tutto insieme
    r, blocchi, segnala = 3, [], {}
    for indice, (bando, gruppo) in enumerate(itertools.groupby(righe, key=lambda x: x[0][0])):
        gruppo = list(gruppo)
        for valori, nota, commento in gruppo:
            for c in range(1, colonne + 1):
                cella = ws.cell(r, c, valori[c - 1] if c <= len(valori) else None)
                _applica(stile_dato[c - 1], cella)
                if isinstance(cella.value, date):
                    cella.number_format = "DD/MM/YYYY"
            if nota:
                segnala[r] = [1, *(c for c in COLONNE_NECESSARIE if c <= len(valori) and valori[c - 1] in (None, ""))]
            if nota or commento:  # il commento senza arancione: differenze che non mancano di niente (vale il nome di SOL)
                ws.cell(r, 1).comment = _commento([*(nota or []), *(commento or [])])
            blocchi.append(indice)
            r += 1
        for c in range(1, colonne + 1):
            _applica(stile_totale[c - 1], ws.cell(r, c))
            ws.cell(r, c).font = Font(bold=True)
        ws.cell(r, 1, f"TOTALE {bando}")
        ws.cell(r, 2, sum(v[1] or 0 for v, _, _ in gruppo))
        blocchi.append(None)
        r += 1
    ws.auto_filter.ref = f"A2:{openpyxl.utils.get_column_letter(colonne)}{max(r - 1, 2)}"
    _colora(ws, blocchi, colonne, segnala, separa=False)


def _riepilogo_scorrimenti(wb, per_foglio: dict, titolo: str) -> None:
    """Per foglio (gruppo di profili) e per tipologia: quanti scorrimenti (atti) e quante persone."""
    righe, tot = [], [0, 0, 0, 0, 0]
    for ws in wb.worksheets:
        lista = per_foglio.get(ws.title, [])
        atti = {(v[0], v[6]): v[7] for v, _, _ in lista}
        conta = [sum(1 for t in atti.values() if t == "Scorrimento"), sum(1 for t in atti.values() if t == "Subentro"),
                 sum(1 for t in atti.values() if t not in ("Scorrimento", "Subentro")), len(atti), len(lista)]
        righe.append([ws.title, *conta])
        tot = [a + b for a, b in zip(tot, conta)]
    righe.append(["Totale", *tot])
    _riepilogo(wb, titolo, [(["Foglio", "Scorrimenti", "Subentri", "Altra tipologia", "Totale atti", "Persone"], righe)])


def _file_colleghi(conn, mese: str) -> list[dict] | None:
    """Le righe del file scorrimenti compilato dai colleghi, se caricato: danno struttura richiedente, protocollo della richiesta e DG."""
    trovato = scorrimenti_compilato.contenuto_file(conn, mese)
    if not trovato:
        return None
    try:
        return scorrimenti_compilato.leggi_file(trovato[1])["voci"]
    except scorrimenti_compilato.FileNonValido:
        return None


def _nomi_sol_punteggi(s, prot: str) -> list[dict]:
    """Di riserva, dall'ultima verifica dei punteggi su Selezioni Online: chi ha l'esito S con questo protocollo di assunzione."""
    dati = punteggi._candidati.get(s["id"]) if s is not None else None
    return [{"nominativo": f"{(c.get('cognome') or '').upper()} {(c.get('nome') or '').upper()}".strip()}
            for c in (dati or {}).get("candidati", []) if norm_protocollo(c.get("numero_protocollo_assunzione_idoneo") or "") == prot]


def excel_scorrimenti(conn, m: dict, con_note: bool = False) -> bytes:
    righe, fuori = _righe_del_mese(conn, m)
    dal, al = mensile.periodo_dati(m)
    wb = openpyxl.load_workbook(io.BytesIO(excel_mese.excel_scorrimenti()))
    pb = verifica_file.profili_per_bando(conn)
    estratte = estrazione_sol.tutte(conn, m["mese"])
    sol = estrazione_sol.scorrimenti_sol(estratte) if estratte else {}
    seg_persone = verifica_file.persone_segreteria(conn, "scorrimento") or {}
    colleghi = _file_colleghi(conn, m["mese"])
    per_foglio: dict = {}
    usati_sol: set[str] = set()

    for r in sorted((r for r in righe if r["atto"] == "scorrimento"), key=lambda r: (r.get("codice") or "", r.get("data") or "", r.get("protocollo") or "")):
        s = _scheda(conn, r)
        profilo = _extra(s).get("profilo")
        ws = _foglio(wb, verifica_file.gruppo_della_riga(r, pb), profilo)
        prot = str(r.get("protocollo") or "")
        prot_tutti = scorrimenti_compilato._protocolli_riga(r)
        seg = [p for pr in prot_tutti for p in seg_persone.get((r.get("numero_bando"), pr), [])]
        nomi = [p for pr in prot_tutti for p in sol.get(pr, []) if not p.get("numero_bando") or p["numero_bando"] == r.get("numero_bando")]
        usati_sol |= prot_tutti
        origine_nomi = "estrazione"
        if not nomi:
            nomi = [p for pr in prot_tutti for p in _nomi_sol_punteggi(s, pr)]
            origine_nomi = "verifica dei punteggi" if nomi else None
        tipo = scorrimenti_compilato._tipologia_attesa(r, seg or None)
        comuni, minori = _mancanze_fonti(r), []
        if "tipologia da completare nel file" in (r.get("note") or []):
            comuni.append("tipologia da completare nel file della segreteria: indicata quella ricavata dal titolo del documento")
        if not prot:
            comuni.append("manca il protocollo del provvedimento di reclutamento")
        if not r.get("data"):
            comuni.append("manca la data dello scorrimento")
        if not nomi:
            comuni.append("nominativi non disponibili da Selezioni Online (nessun candidato con esito S e questo protocollo: "
                          "caricare l'estrazione «Punteggi» o aggiornare SOL)"
                          + (f"; nel file della segreteria risultano {len(seg)} persone" if seg else ""))
        elif seg:
            esito = verifica_file.confronta_persone(nomi, seg, "su Selezioni Online", "nel file della segreteria")
            comuni += esito["gravi"]
            minori = esito["minori"]  # nomi scritti diversi: vale quello di SOL, basta un commento
        else:
            comuni.append("nel file della segreteria non ci sono i nominativi di questo scorrimento")
        if origine_nomi == "verifica dei punteggi":
            minori.append("nominativi dall'ultima verifica dei punteggi su Selezioni Online (estrazione «Punteggi» non caricata o senza questo protocollo)")
        blocco = [v for v in colleghi or [] if v.get("numero_bando") == r.get("numero_bando") and prot_tutti & set(v.get("protocolli") or [])]
        rec = f"{prot} del {_data_it(r.get('data'))}" if prot else None
        persone = nomi or [{"nominativo": None}] * max(len(seg), 1)
        for n, p in enumerate(persone):
            chiave = verifica_file.nome_chiave(p["nominativo"]) if p["nominativo"] else None
            dal_file = next((v for v in blocco if chiave and chiave in {verifica_file.nome_chiave(x) for x in v.get("nominativi") or []}), blocco[0] if blocco else {})
            struttura, richiesta, dg = (dal_file.get(k) or None for k in ("struttura", "prot_richiesta", "dg"))
            nota = list(comuni)  # struttura, richiesta e DG non si compilano (scelta dell'utente): vuote non sono un problema
            valori = [r.get("codice") or r.get("numero_bando"), 1, struttura, richiesta, p["nominativo"], dg, rec, TIPOLOGIE_EXCEL.get(tipo, tipo), _data(r.get("data"))]
            per_foglio.setdefault(ws.title, []).append((valori, nota or None, minori if n == 0 else None))

    # assunti da scorrimento su SOL nel periodo che nel monitoraggio non ci sono (e non sono stati esclusi)
    for prot, lista in sorted(sol.items()):
        if prot in usati_sol or prot in fuori:
            continue
        lista = [p for p in lista if dal <= (p.get("data") or "") <= al]
        if not lista:
            continue
        numero = lista[0].get("numero_bando")
        ws = _foglio(wb, verifica_file.gruppo_della_riga({"numero_bando": numero}, pb), None)
        for p in lista:
            per_foglio.setdefault(ws.title, []).append((
                [p.get("codice_bando") or numero, 1, None, None, p["nominativo"], None, f"{prot} del {_data_it(p.get('data'))}", None, _data(p.get("data"))],
                ["su Selezioni Online risulta assunto da scorrimento con questo protocollo, ma l'atto non è nel monitoraggio del mese: verificare",
                 "tipologia da indicare"], None))

    for titolo, lista in per_foglio.items():
        _scrivi_foglio(wb[titolo], lista)
    _riepilogo_scorrimenti(wb, per_foglio, f"RIEPILOGO SCORRIMENTI – {excel_mese.MESI[int(m['mese_dati'][5:7]) - 1]} {m['mese_dati'][:4]}")
    return _salva(wb, con_note)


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


def excel_graduatorie(conn, m: dict, mobilita_numeri: set[str], con_note: bool = False) -> bytes:
    righe, fuori = _righe_del_mese(conn, m)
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
        fogli["Mobilità pubblicate" if mobilita(r) else "Bandi pubblicati"].append((valori, False, nota or None, None))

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
            for n, v in enumerate(ordinati):
                fogli[foglio].append(([v["colonne"].get(h) for h in punteggi.INTESTAZIONI_EXCEL], False, (nota or None) if n == 0 else None, b))
            continue
        da_verifica = punteggi.righe_excel_scheda(s) if s is not None else []
        if da_verifica:
            nota.append("candidati dall'ultima verifica dei punteggi su Selezioni Online (estrazione «Punteggi» non caricata o senza questa graduatoria)")
            for n, (valori, giallo) in enumerate(da_verifica):
                fogli[foglio].append((valori, giallo, nota if n == 0 else None, b))
            continue
        nota.append("candidati non disponibili da Selezioni Online: caricare l'estrazione «Punteggi» o eseguire la verifica dei punteggi")
        fogli[foglio].append((_riga_vuota_graduatoria(r, s), False, nota, b))

    # graduatorie dell'estrazione nel periodo che nel monitoraggio non ci sono (e non sono state escluse)
    for k, g in gruppi.items():
        if k in usati or g["protocollo"] in fuori or (g["data"] and not dal <= g["data"] <= al):
            continue
        foglio = "Graduatorie mobilità" if g["numero_bando"] in mobilita_numeri else "Graduatorie pubblicate"
        b = next(blocco)
        gruppo_di[b] = verifica_file.gruppo_di_profilo(g.get("profilo"))
        for n, v in enumerate(_per_bando(g["candidati"])):
            fogli[foglio].append(([v["colonne"].get(h) for h in punteggi.INTESTAZIONI_EXCEL], False,
                                  ["graduatoria dell'estrazione di Selezioni Online che non è nel monitoraggio del mese: verificare"] if n == 0 else None, b))

    wb = openpyxl.load_workbook(excel_mese.MODELLI / excel_mese.MODELLO_GRADUATORIE)
    i_cognome = punteggi.INTESTAZIONI_EXCEL.index("Cognome") + 1
    i_prot = punteggi.INTESTAZIONI_EXCEL.index("Numero Protocollo Graduatoria") + 1
    for nome, lista in fogli.items():
        bandi = nome in ("Bandi pubblicati", "Mobilità pubblicate")
        intestazioni = excel_mese.INTESTAZIONI_BANDI if bandi else punteggi.INTESTAZIONI_EXCEL
        excel_mese._compila(wb[nome], intestazioni, [(v, False) for v, _, _, _ in lista])
        ws = wb[nome]
        segnala, gialle, blocchi = {}, {}, []
        for i, (valori, giallo, nota, b) in enumerate(lista, 3):
            blocchi.append(b)
            if giallo:  # candidato con esito ma senza protocollo della graduatoria
                gialle[i] = [i_prot]
            if nota:
                vuote = [c for c, v in enumerate(valori, 1) if v in (None, "")] if bandi else ([i_cognome] if valori[i_cognome - 1] in (None, "") else [])
                segnala[i] = [1, *vuote]
                ws.cell(i, 1).comment = _commento(nota)
        _colora(ws, blocchi, len(intestazioni), segnala, gialle)

    # riepilogo in testa al file
    def graduatorie_di(foglio):
        return {b for _, _, _, b in fogli[foglio] if b is not None}

    def candidati_di(foglio):
        return sum(1 for v, _, _, _ in fogli[foglio] if v[i_cognome - 1] not in (None, ""))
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
    return _salva(wb, con_note)
