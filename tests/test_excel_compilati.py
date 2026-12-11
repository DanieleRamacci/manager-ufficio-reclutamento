"""File Excel del monitoraggio compilati dal software (richiesta dell'utente del 2026-12-11)."""
import io
import json
from datetime import datetime

import openpyxl

from monitoraggio import collegamento, esclusioni, estrazione_sol, excel_compilati, mensile
from tests.test_atti import _carica_segreteria, _riga_bando, _riga_grad, _riga_scorr
from tests.test_collegamento import doc, salva, scheda
from tests.test_estrazione_sol import TESTA, _candidato, _file
from tests.test_mensile import ambiente  # noqa: F401  (fixture)

PROFILO = "Funzionario di amministrazione V livello"


def _assunto(cognome, prot, data):
    valori = {"Codice bando": "367.601 FA ISTC", "Profilo/Livello": PROFILO, "Cognome": cognome, "Nome": "Inventato", "Totale Punteggi": "70",
              "Graduatoria": "2", "Esito": "S", "Numero Protocollo Graduatoria": "0470001", "Data Protocollo Graduatoria": "05/11/2026",
              "Numero Protocollo Assunzione Idoneo": prot, "Data Protocollo Assunzione Idoneo": data}
    return [valori.get(h) for h in TESTA]


def _monitoraggio(db):
    s = scheda("sol", "s1", "367.601 FA ISTC", "367.601", data="2026-05-20", documenti=[
        doc("g", "graduatoria", "470001", "2026-11-05"), doc("x1", "scorrimento", "488100", "2026-11-12"),
        doc("x2", "scorrimento", "488200", "2026-11-20"), doc("x3", "scorrimento", "488300", "2026-11-25")])
    s["dati_extra"] = json.dumps({"profilo": PROFILO, "sede": "Roma", "struttura_destinataria": "ISTC", "numero_posti": 1})
    salva(db, "sol", [s])
    collegamento.collega(db)
    _carica_segreteria(db, [_riga_bando("367.601", "0201000", "20/05/2026")],
                       [_riga_grad("367.601 FA ISTC", "0470001", datetime(2026, 11, 5))],
                       [_riga_scorr("367.601 FA ISTC", 488100, datetime(2026, 11, 12), "Subentro"),
                        _riga_scorr("367.601 FA ISTC", 488200, datetime(2026, 11, 20), "Scorrimento"),
                        _riga_scorr("367.601 FA ISTC", 488300, datetime(2026, 11, 25), "Scorrimento")])
    m = mensile.crea(db, "2026-12", None, "capo.ufficio")
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _candidato("367.601 FA ISTC", PROFILO, "Nome", "80", "1", protocollo="0470001", data="05/11/2026", esito="V"),
        _candidato("367.601 FA ISTC", PROFILO, "Verdi", "75", "3", protocollo="0470001", data="05/11/2026"),
        _assunto("Nome", "0488100", "12/11/2026")])), "admin")
    return mensile.leggi(db, m["mese"])


def test_scorrimenti_compilato(db):
    m = _monitoraggio(db)
    # scartato a mano dal monitoraggio: non va nel file
    esclusioni.escludi(db, m["mese"], {"numero_bando": "367.601", "codice": "367.601 FA ISTC", "atto": "scorrimento", "protocollo": "488200",
                                       "data": "2026-11-20", "motivo": "cambio_data"}, "admin")
    wb = openpyxl.load_workbook(io.BytesIO(excel_compilati.excel_scorrimenti(db, m, con_note=True)))
    ws = wb["FUNZ 5"]
    righe = [[c.value for c in r] for r in ws.iter_rows(min_row=3) if r[0].value and "TOTALE" not in str(r[0].value)]
    assert [(r[4], r[6], r[7]) for r in righe] == [("Nome Inventato", "488100 del 12/11/2026", "Subentro"), (None, "488300 del 25/11/2026", "Scorrimento")]
    assert not any("488200" in str(r[6]) for r in righe)
    assert ws["I2"].value == "DATA SCORRIMENTO" and [r[8].date().isoformat() for r in righe] == ["2026-11-12", "2026-11-25"]
    # il file generato si rilegge con la data, per la verifica
    from monitoraggio import scorrimenti_compilato
    voci = scorrimenti_compilato.leggi(excel_compilati.excel_scorrimenti(db, m))
    assert {v["data"] for v in voci} == {"2026-11-12", "2026-11-25"}
    subentro, senza_nomi = (next(r for r in ws.iter_rows(min_row=3) if r[6].value and p in r[6].value) for p in ("488100", "488300"))
    assert subentro[0].fill.fgColor.rgb != "00" + excel_compilati.ARANCIONE and subentro[0].comment is None  # nomi uguali: niente da segnalare
    assert senza_nomi[0].fill.fgColor.rgb.endswith(excel_compilati.ARANCIONE) and "nominativi non disponibili" in senza_nomi[0].comment.text
    assert ws.cell(next(i for i in range(3, ws.max_row + 1) if "TOTALE" in str(ws.cell(i, 1).value)), 2).value == 2


def test_graduatorie_compilato(db):
    m = _monitoraggio(db)
    wb = openpyxl.load_workbook(io.BytesIO(excel_compilati.excel_graduatorie(db, m, set(), con_note=True)))
    ws = wb["Graduatorie pubblicate"]
    intest = [c.value for c in ws[2]]
    righe = [r for r in ws.iter_rows(min_row=3) if r[0].value]
    cognomi = [r[intest.index("Cognome")].value for r in righe]
    assert cognomi == ["Nome", "Nome", "Verdi"]  # i candidati dell'estrazione SOL, in ordine di graduatoria (1°, 2°, 3°)
    assert [r[intest.index("Graduatoria")].value for r in righe] == ["1", "2", "3"]
    # nel file della segreteria c'è solo il vincitore: la graduatoria è in arancione e il commento dice chi manca
    assert righe[0][0].fill.fgColor.rgb.endswith(excel_compilati.ARANCIONE) and "Verdi Inventato" in righe[0][0].comment.text
    assert [c.value for c in wb["Bandi pubblicati"][3]][:1] == [None]  # il bando è di maggio: non è un bando del mese


def test_scaricabili_dalla_pagina(ambiente, db):  # noqa: F811
    m = _monitoraggio(db)
    admin = ambiente()
    for tipo, nome in (("scorrimenti-compilato", "MODELLO-scorrimenti-novembre-26.xlsx"), ("graduatorie-compilato", "MODELLO-Graduatorie-e-bandi-pubblicati-novembre-26.xlsx")):
        r = admin.get(f"/api/monitoraggi/{m['mese']}/excel/{tipo}")
        assert r.status_code == 200 and nome in r.headers["Content-Disposition"] and r.headers["Cache-Control"] == "no-store"


def test_file_da_consegnare_senza_note(db):
    m = _monitoraggio(db)
    for contenuto in (excel_compilati.excel_scorrimenti(db, m), excel_compilati.excel_graduatorie(db, m, set())):
        wb = openpyxl.load_workbook(io.BytesIO(contenuto))
        assert not any(c.comment for ws in wb.worksheets for r in ws.iter_rows() for c in r)
        assert any(c.fill.fgColor.rgb.endswith(excel_compilati.ARANCIONE) for ws in wb.worksheets for r in ws.iter_rows(min_row=3) for c in r[:1])


def test_blocchi_colorati_per_bando():
    """Righe dello stesso bando con lo stesso colore, il bando dopo con l'altro; l'arancione resta."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["titolo"])
    ws.append(["BANDO", "X"])
    for bando in ("A", "A", "B", "C", "C"):
        ws.append([bando, 1])
    ws.cell(6, 1).fill = openpyxl.styles.PatternFill("solid", fgColor=excel_compilati.ARANCIONE)
    excel_compilati._colora_blocchi(ws)
    colori = [ws.cell(r, 2).fill.fgColor.rgb[-6:] for r in range(3, 8)]
    a, b = excel_compilati.BLOCCHI
    assert colori == [a, a, b, a, a]
    assert ws.cell(6, 1).fill.fgColor.rgb.endswith(excel_compilati.ARANCIONE)
    assert ws.cell(5, 1).border.top.style == "medium" and ws.cell(4, 1).border.top.style is None
