"""Excel del monitoraggio dai modelli in monitoraggio/modelli (spec 006)."""
import copy
import io
import json
import re
from pathlib import Path

import openpyxl
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import config, profili, punteggi
from .normalizza import data_iso

MODELLI = Path(__file__).resolve().parent / "modelli"
MODELLO_SCORRIMENTI = "MODELLO-scorrimenti-mese-anno.xlsx"
MODELLO_GRADUATORIE = "MODELLO-Graduatorie-e-bandi-pubblicati-mese-anno.xlsx"
NOTA_TIPOLOGIA = ("Indicare il tipo: scorrimento per disponibilità di risorse, scorrimento successivo a una rinuncia (subentro) "
                  "oppure scorrimento per cessazione del vincitore dopo i 6 mesi")
INTESTAZIONI_BANDI = ["Codice bando", "Sede di lavoro", "Struttura di riferimento", "N. Posti", "Profilo/Livello",
                      "Protocollo", "Data pubblicazione"]
TIPOLOGIE_MOBILITA = {"mobilita", "comando"}
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
        "novembre", "dicembre"]


def etichetta_file(mese: str) -> str:
    """'2026-05' -> 'maggio-26'."""
    anno, numero = mese.split("-")
    return f"{MESI[int(numero) - 1]}-{anno[2:]}"


def nome_scorrimenti(mese: str) -> str:
    return f"MODELLO-scorrimenti-{etichetta_file(mese)}.xlsx"


def nome_graduatorie(mese: str) -> str:
    return f"MODELLO-Graduatorie-e-bandi-pubblicati-{etichetta_file(mese)}.xlsx"


def _copia_stile(da, a) -> None:
    a.font, a.fill, a.border = copy.copy(da.font), copy.copy(da.fill), copy.copy(da.border)
    a.alignment, a.number_format = copy.copy(da.alignment), da.number_format


def _salva(wb) -> bytes:
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


NOTA_DATA_SCORRIMENTO = ("Data dello scorrimento: la data del provvedimento di reclutamento (assunzione idoneo), "
                         "nel formato GG/MM/AAAA")
COLONNE_AGGIUNTE = (("TIPOLOGIA", NOTA_TIPOLOGIA, 28), ("DATA SCORRIMENTO", NOTA_DATA_SCORRIMENTO, 18))  # richiesta del 2026-12-11


# Un foglio per profilo e livello, chiamati tutti «SIGLA livello» (richiesta dell'utente del 2026-12-14: niente CTER 7,
# che non esiste; COLL.AMM, primi ricercatori, TEC 3 e RIC 3 come nel file dei colleghi). Un profilo che non ha il suo foglio
# ne ha uno nuovo, mai quello di un altro livello.
FOGLI_SCORRIMENTI = ("CTER 6", "COLL.AMM 7", "FUNZ 5", "OTP 8", "OP.AMM 8", "DT 1", "PT 2", "TEC 3", "DR 1", "PR 2", "RIC 3")
_SIGLE = {"Collaboratore tecnico enti di ricerca": "CTER", "Collaboratore di amministrazione": "COLL.AMM",
          "Funzionario di amministrazione": "FUNZ", "Operatore tecnico": "OTP", "Operatore di amministrazione": "OP.AMM"}
_RICERCA = {"Ricercatore": ("DR", "PR", "RIC"), "Tecnologo": ("DT", "PT", "TEC")}  # livelli I, II, III
_ROMANI = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9}
_LIVELLO = re.compile(r"\b(IX|VIII|VII|VI|IV|V|III|II|I|\d)\s*(?:°\s*)?livello|livello\s+(IX|VIII|VII|VI|IV|V|III|II|I|\d)\b", re.I)
# dal codice del bando, quando Selezioni Online non dà il profilo: «367.464 TEC DSU», «367.585 PR STIIMA», «367.434 CA»
_DAL_CODICE = (("DR", "DR 1"), ("PR", "PR 2"), ("RIC", "RIC 3"), ("DT", "DT 1"), ("PT", "PT 2"), ("TEC", "TEC 3"), ("CTER", "CTER"),
               ("CA", "COLL.AMM"), ("FA", "FUNZ"), ("OTP", "OTP"), ("OA", "OP.AMM"))


def livello(profilo: str | None) -> int | None:
    m = _LIVELLO.search(profilo or "")
    if not m:
        return None
    v = (m.group(1) or m.group(2)).upper()
    return int(v) if v.isdigit() else _ROMANI[v]


def foglio_scorrimenti(profilo: str | None, codice: str | None = None) -> str | None:
    """Il foglio di un profilo di Selezioni Online («Primo Ricercatore II livello» -> «PR 2»); senza profilo dal codice del bando."""
    famiglia = profili.famiglia(profilo)
    if famiglia:
        liv = livello(profilo)
        if famiglia in _RICERCA:
            t = (profilo or "").lower()
            if liv is None:
                liv = 1 if "dirigente" in t else 2 if re.search(r"\bprimo\b|^\s*i\s+(?:tecnologo|ricercatore)", t) else 3
            sigla = _RICERCA[famiglia][liv - 1] if 1 <= liv <= 3 else _RICERCA[famiglia][2]
            return f"{sigla} {liv}"
        sigla = _SIGLE.get(famiglia) or re.sub(r"[\[\]:*?/\\]", " ", famiglia).upper()[:26].strip()
        return f"{sigla} {liv}" if liv else sigla
    parole = re.findall(r"[A-Z]+", re.sub(r"^\s*\d+[.,]\d+", "", (codice or "").upper()))
    return next((nome for sigla, nome in _DAL_CODICE if sigla in parole[:2]), None)


def ordine_foglio(nome: str) -> tuple:
    """L'ordine dei fogli: quelli del modello come sono, gli altri dopo il foglio della stessa sigla."""
    sigla = nome.split(" ")[0]
    base = [f.split(" ")[0] for f in FOGLI_SCORRIMENTI]
    return (base.index(sigla) if sigla in base else len(base), nome not in FOGLI_SCORRIMENTI, nome)


def nuovo_foglio_scorrimenti(wb, nome: str):
    """Un foglio vuoto come gli altri, al suo posto nell'ordine."""
    ws = wb.copy_worksheet(wb.worksheets[0])
    ws.title = nome[:31]
    ws.cell(1, 1, f"SCORRIMENTI – {nome}")
    for riga in range(3, ws.max_row + 1):
        for cella in ws[riga]:
            if not str(cella.value or "").upper().startswith("TOTALE"):
                cella.value = None
    ws.freeze_panes, ws.auto_filter.ref = wb.worksheets[0].freeze_panes, wb.worksheets[0].auto_filter.ref
    wb._sheets.sort(key=lambda x: ordine_foglio(x.title))
    return ws


def excel_scorrimenti() -> bytes:
    """Il modello con le colonne TIPOLOGIA (testo libero con una nota, senza menu a tendina: Principio I) e DATA SCORRIMENTO."""
    wb = openpyxl.load_workbook(MODELLI / MODELLO_SCORRIMENTI)
    base = wb.worksheets[0]
    for nome in FOGLI_SCORRIMENTI:
        ws = wb.copy_worksheet(base)
        ws.title, ws.freeze_panes, ws.auto_filter.ref = f"_{nome}", base.freeze_panes, base.auto_filter.ref
        ws.cell(1, 1, f"SCORRIMENTI – {nome}")
    for vecchio in [ws for ws in wb.worksheets if not ws.title.startswith("_")]:
        wb.remove(vecchio)
    for ws in wb.worksheets:
        ws.title = ws.title[1:]
    for ws in wb.worksheets:
        ultima = ws.max_column
        ws.unmerge_cells(f"A1:{get_column_letter(ultima)}1")
        for nuova, (testo, spiegazione, larghezza) in enumerate(COLONNE_AGGIUNTE, ultima + 1):
            lettera = get_column_letter(nuova)
            for riga in range(1, ws.max_row + 1):
                _copia_stile(ws.cell(riga, ultima), ws.cell(riga, nuova))
                if testo.startswith("DATA") and riga > 2:
                    ws.cell(riga, nuova).number_format = "DD/MM/YYYY"
            intestazione = ws.cell(2, nuova, testo)
            nota = Comment(spiegazione, "Monitoraggio")
            nota.width, nota.height = 300, 120
            intestazione.comment = nota
            ws.column_dimensions[lettera].width = larghezza
        lettera = get_column_letter(ultima + len(COLONNE_AGGIUNTE))
        ws.merge_cells(f"A1:{lettera}1")
        if ws.auto_filter.ref:
            inizio, fine = ws.auto_filter.ref.split(":")
            ws.auto_filter.ref = f"{inizio}:{lettera}{fine.lstrip('ABCDEFGHIJKLMNOPQRSTUVWXYZ')}"
    return _salva(wb)


def excel_graduatorie_vuoto() -> bytes:
    """Il modello con tutte le intestazioni, da compilare a mano: stesse colonne del file con i dati."""
    wb = openpyxl.load_workbook(MODELLI / MODELLO_GRADUATORIE)
    for foglio, intestazioni in (("Bandi pubblicati", INTESTAZIONI_BANDI), ("Mobilità pubblicate", INTESTAZIONI_BANDI),
                                 ("Graduatorie pubblicate", punteggi.INTESTAZIONI_EXCEL), ("Graduatorie mobilità", punteggi.INTESTAZIONI_EXCEL)):
        _compila(wb[foglio], intestazioni, [])
    return _salva(wb)


def _compila(ws, intestazioni: list[str], righe: list[tuple[list, bool]]) -> None:
    """Riempie un foglio del modello: titolo in riga 1, intestazioni in riga 2, dati dalla 3."""
    stile_intestazione, stile_dato = ws.cell(2, 1), ws.cell(3, 1)
    colonne = len(intestazioni)
    for intervallo in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(intervallo))
    _titolo = ws.cell(1, 1)
    for colonna in range(2, colonne + 1):
        _copia_stile(_titolo, ws.cell(1, colonna))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=colonne)
    for colonna, testo in enumerate(intestazioni, 1):
        cella = ws.cell(2, colonna, testo)
        _copia_stile(stile_intestazione, cella)
        cella.font = Font(bold=True)
        lettera = get_column_letter(colonna)
        ws.column_dimensions[lettera].width = max(ws.column_dimensions[lettera].width or 0, min(len(testo) + 6, 26))
    giallo = PatternFill("solid", fgColor=punteggi.GIALLO_EXCEL)
    for indice, (valori, evidenzia) in enumerate(righe, 3):
        for colonna, valore in enumerate(valori, 1):
            cella = ws.cell(indice, colonna, valore)
            _copia_stile(stile_dato, cella)
            if evidenzia:
                cella.fill = giallo
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:{get_column_letter(colonne)}{max(2 + len(righe), 3)}"
    if not righe:  # da compilare a mano: la griglia del modello si estende a tutte le colonne
        for riga in range(3, ws.max_row + 1):
            for colonna in range(1, colonne + 1):
                _copia_stile(stile_dato, ws.cell(riga, colonna))
        ws.auto_filter.ref = f"A2:{get_column_letter(colonne)}{ws.max_row}"


def _bandi(conn, dal: str, al: str) -> list:
    return [s for s in conn.execute("SELECT * FROM scheda WHERE fonte = 'sol' AND presente = 1 AND data_pubblicazione BETWEEN ? AND ? "
                                    "ORDER BY data_pubblicazione, codice_originale", (dal, al)) if config.nel_monitoraggio(s["tipologia"])]


def graduatorie_periodo(conn, dal: str, al: str) -> list:
    return [s for s in punteggi.schede_periodo(conn, dal, al) if config.nel_monitoraggio(s["tipologia"])]


def _riga_bando(s) -> tuple[list, bool]:
    extra = json.loads(s["dati_extra"]) if s["dati_extra"] else {}
    data = data_iso(s["data_pubblicazione"])
    return ([s["codice_originale"], extra.get("sede"), extra.get("struttura_destinataria"), extra.get("numero_posti"),
             extra.get("profilo"), s["protocollo_originale"], "/".join(reversed(data.split("-"))) if data else ""], False)


def _righe_graduatoria(s) -> list[tuple[list, bool]]:
    righe = punteggi.righe_excel_scheda(s)
    if righe:
        return righe
    extra = json.loads(s["dati_extra"]) if s["dati_extra"] else {}
    vuota = [s["codice_originale"], extra.get("sede"), extra.get("struttura_destinataria"), extra.get("numero_posti"),
             extra.get("profilo")] + [None] * (len(punteggi.INTESTAZIONI_EXCEL) - 5)
    vuota[punteggi.INTESTAZIONI_EXCEL.index("Note")] = "Elenco non caricato: eseguire la verifica dei punteggi"
    return [(vuota, False)]


def graduatorie_senza_elenco(conn, dal: str, al: str) -> int:
    return sum(1 for s in graduatorie_periodo(conn, dal, al) if not punteggi.righe_excel_scheda(s))


def excel_graduatorie(conn, dal: str, al: str) -> bytes:
    """Il modello compilato con i bandi e le graduatorie del periodo."""
    wb = openpyxl.load_workbook(MODELLI / MODELLO_GRADUATORIE)
    bandi = _bandi(conn, dal, al)
    graduatorie = graduatorie_periodo(conn, dal, al)
    mobilita = lambda s: s["tipologia"] in TIPOLOGIE_MOBILITA  # noqa: E731
    _compila(wb["Bandi pubblicati"], INTESTAZIONI_BANDI, [_riga_bando(s) for s in bandi if not mobilita(s)])
    _compila(wb["Mobilità pubblicate"], INTESTAZIONI_BANDI, [_riga_bando(s) for s in bandi if mobilita(s)])
    _compila(wb["Graduatorie pubblicate"], punteggi.INTESTAZIONI_EXCEL,
             [r for s in graduatorie if not mobilita(s) for r in _righe_graduatoria(s)])
    _compila(wb["Graduatorie mobilità"], punteggi.INTESTAZIONI_EXCEL,
             [r for s in graduatorie if mobilita(s) for r in _righe_graduatoria(s)])
    return _salva(wb)


def excel_graduatorie_da_estrazione(conn, dal: str, al: str, concorsi: list, mobilita_righe: list) -> bytes:
    """Spec 011: il file graduatorie con i nominativi dell'estrazione di Selezioni Online, già ordinati per gruppo e punteggio."""
    wb = openpyxl.load_workbook(MODELLI / MODELLO_GRADUATORIE)
    bandi = _bandi(conn, dal, al)
    mobilita = lambda s: s["tipologia"] in TIPOLOGIE_MOBILITA  # noqa: E731
    _compila(wb["Bandi pubblicati"], INTESTAZIONI_BANDI, [_riga_bando(s) for s in bandi if not mobilita(s)])
    _compila(wb["Mobilità pubblicate"], INTESTAZIONI_BANDI, [_riga_bando(s) for s in bandi if mobilita(s)])
    _compila(wb["Graduatorie pubblicate"], punteggi.INTESTAZIONI_EXCEL, concorsi)
    _compila(wb["Graduatorie mobilità"], punteggi.INTESTAZIONI_EXCEL, mobilita_righe)
    return _salva(wb)

