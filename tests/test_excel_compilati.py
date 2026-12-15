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


def _senza_evidenziazioni(wb):
    """Il file è pronto da inviare: solo i blocchi azzurro/verde, nessuna nota (richiesta del 2026-12-14)."""
    for ws in wb.worksheets:
        for riga in ws.iter_rows(min_row=3):
            for cella in riga:
                assert cella.comment is None
                assert str(cella.fill.fgColor.rgb)[-6:] not in ("FFD59E", "FFF3C4")  # niente arancione né giallo


def test_scorrimenti_compilato(db):
    m = _monitoraggio(db)
    # scartato a mano dal monitoraggio: non va nel file
    esclusioni.escludi(db, m["mese"], {"numero_bando": "367.601", "codice": "367.601 FA ISTC", "atto": "scorrimento", "protocollo": "488200",
                                       "data": "2026-11-20", "motivo": "cambio_data"}, "admin")
    # i provvedimenti su URP: quello del 488100 già letto (la struttura di assegnazione), quello del 488300 non ancora
    u = scheda("urp", "u1", "367.601 FA ISTC", "367.601", documenti=[
        dict(doc("p1", "scorrimento", "488100", "2026-11-12"), url="http://urp/p1.pdf"),
        dict(doc("p3", "scorrimento", "488300", "2026-11-25"), url="http://urp/p3.pdf")])
    salva(db, "urp", [u])
    db.execute("INSERT INTO struttura_provvedimento (url, letto_il, esito, assegnazioni) VALUES (?, '2026-12-14', 'letto', ?)",
               ("http://urp/p1.pdf", json.dumps([{"parole": ["inventato", "la", "nome", "sig", "ra"],
                                                    "struttura": "Istituto di Scienze e Tecnologie della Cognizione (ISTC) - sede di Roma"}])))
    da_leggere = []
    wb = openpyxl.load_workbook(io.BytesIO(excel_compilati.excel_scorrimenti(db, m, da_leggere.extend)))
    assert da_leggere == ["http://urp/p3.pdf"]  # la pagina li fa leggere in un thread
    ws = wb["FUNZ 5"]
    righe = [[c.value for c in r] for r in ws.iter_rows(min_row=3) if r[0].value and "TOTALE" not in str(r[0].value)]
    # i nominativi vengono dal file della segreteria, anche quando su Selezioni Online non ci sono ancora (488300)
    assert [(r[4], r[6], r[7]) for r in righe] == [("Nome Inventato", "488100 del 12/11/2026", "Subentro"), ("Nome Inventato", "488300 del 25/11/2026", "Scorrimento")]
    assert not any("488200" in str(r[6]) for r in righe)
    # struttura dal provvedimento su URP, sempre «Nome (SIGLA) - sede di Città»; richiesta e DG vuoti (decisioni del 2026-12-14)
    assert [r[2] for r in righe] == ["Istituto di Scienze e Tecnologie della Cognizione (ISTC) - sede di Roma", None]
    assert all(r[3] is None and r[5] is None for r in righe)
    assert ws["I2"].value == "DATA SCORRIMENTO" and [r[8].date().isoformat() for r in righe] == ["2026-11-12", "2026-11-25"]
    # il file generato si rilegge con la data, per la verifica
    from monitoraggio import scorrimenti_compilato
    voci = scorrimenti_compilato.leggi(excel_compilati.excel_scorrimenti(db, m))
    assert {v["data"] for v in voci} == {"2026-11-12", "2026-11-25"}
    _senza_evidenziazioni(wb)
    # quello che non torna è nei controlli da guardare nel monitoraggio
    controlli = {c["protocollo"]: c["problemi"] for c in excel_compilati.scorrimenti_del_mese(db, m)[1]}
    assert "488100" not in controlli and any("ha il protocollo di assunzione 488100: anomalia da verificare" in p for p in controlli["488300"])
    assert any("ancora da leggere" in p for p in controlli["488300"])
    # dopo ogni blocco dello stesso bando il suo totale, niente totale complessivo
    totali = [(ws.cell(i, 1).value, ws.cell(i, 2).value) for i in range(3, ws.max_row + 1) if "TOTALE" in str(ws.cell(i, 1).value)]
    assert totali == [("TOTALE 367.601 FA ISTC", 2)]
    assert wb.sheetnames[0] == "Riepilogo"
    riep = {r[0]: r[1:] for r in wb["Riepilogo"].iter_rows(min_row=3, values_only=True) if r[0]}
    assert riep["FUNZ 5"] == (1, 1, 0, 2, 2) and riep["Totale"] == (1, 1, 0, 2, 2)
    # un foglio per profilo e livello (richiesta del 2026-12-14); quelli senza scorrimenti hanno solo le intestazioni
    assert wb.sheetnames[1:] == ["CTER 6", "COLL.AMM 7", "FUNZ 5", "OTP 8", "OP.AMM 8", "DT 1", "PT 2", "TEC 3", "DR 1", "PR 2", "RIC 3"]
    assert wb["RIC 3"].max_row == 2 and not any("TOTALE" in str(c.value) for r in wb["RIC 3"].iter_rows() for c in r)


def test_scorrimenti_persona_solo_su_sol_e_atto_annullato(db):
    """Come a novembre 2026: su SOL una persona in più con il protocollo dello scorrimento (non va nel file) e un atto annullato su URP."""
    m = _monitoraggio(db)
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _candidato("367.601 FA ISTC", PROFILO, "Nome", "80", "1", protocollo="0470001", data="05/11/2026", esito="V"),
        _assunto("Nome", "0488100", "12/11/2026"), _assunto("Altro", "0488100", "12/11/2026")])), "admin")
    salva(db, "urp", [scheda("urp", "u1", "367.601 FA ISTC", "367.601", data="2026-05-20", documenti=[
        {**doc("a1", "scorrimento", "488300", "2026-11-25"), "titolo": "Scorrimento graduatoria [ANNULLATO]"}])])
    per_foglio, controlli = excel_compilati.scorrimenti_del_mese(db, m)
    nomi = [(v[4], v[6]) for v in per_foglio["FUNZ 5"]]
    assert ("Altro Inventato", "488100 del 12/11/2026") not in nomi and not any("488300" in str(v[6]) for v in per_foglio["FUNZ 5"])
    per_prot = {c["protocollo"]: c["problemi"] for c in controlli}
    assert any("Altro Inventato" in p and "su Selezioni Online" in p for p in per_prot["488100"])
    assert per_prot["488300"] == ["atto annullato su URP: non è nel file"]


def test_foglio_del_profilo_creato_se_manca():
    from monitoraggio import excel_mese
    assert [excel_mese.foglio_scorrimenti(p) for p in ("Primo Ricercatore II livello", "Tecnologo III livello", "I Tecnologo II livello",
                                                       "Collaboratore di Amministrazione VII livello", "Collaboratore tecnico enti di ricerca IV livello")] \
        == ["PR 2", "TEC 3", "PT 2", "COLL.AMM 7", "CTER 4"]
    assert excel_mese.foglio_scorrimenti(None, "367.464 TEC DSU") == "TEC 3" and excel_mese.foglio_scorrimenti(None, "367.585 PR STIIMA") == "PR 2"
    wb = openpyxl.load_workbook(io.BytesIO(excel_mese.excel_scorrimenti()))
    ws = excel_mese.nuovo_foglio_scorrimenti(wb, "CTER 4")  # nessun ripiego su CTER 6: un foglio nuovo, accanto
    assert ws["A1"].value == "SCORRIMENTI – CTER 4" and wb.sheetnames[:2] == ["CTER 6", "CTER 4"] and ws["I2"].value == "DATA SCORRIMENTO"


def test_graduatorie_compilato(db):
    m = _monitoraggio(db)
    wb = openpyxl.load_workbook(io.BytesIO(excel_compilati.excel_graduatorie(db, m, set())))
    ws = wb["Graduatorie pubblicate"]
    intest = [c.value for c in ws[2]]
    righe = [r for r in ws.iter_rows(min_row=3) if r[0].value]
    cognomi = [r[intest.index("Cognome")].value for r in righe]
    assert cognomi == ["Nome", "Nome", "Verdi"]  # i candidati dell'estrazione SOL, in ordine di graduatoria (1°, 2°, 3°)
    assert [r[intest.index("Graduatoria")].value for r in righe] == ["1", "2", "3"]
    # nel file della segreteria c'è solo il vincitore: il file resta pulito, chi manca è nei controlli
    _senza_evidenziazioni(wb)
    controlli = excel_compilati.graduatorie_del_mese(db, m, set())[2]
    assert any("Verdi Inventato" in p for c in controlli for p in c["problemi"])
    assert [c.value for c in wb["Bandi pubblicati"][3]][:1] == [None]  # il bando è di maggio: non è un bando del mese
    assert wb.sheetnames[0] == "Riepilogo" and wb.active.title == "Riepilogo"
    riep = {r[0]: r[1:3] for r in wb["Riepilogo"].iter_rows(min_row=3, values_only=True) if r[0]}
    assert riep["Graduatorie pubblicate"] == (1, 3) and riep["Bandi pubblicati"][0] == 0
    # una graduatoria = un blocco dello stesso colore
    assert len({ws.cell(r, 2).fill.fgColor.rgb for r in range(3, 6)}) == 1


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
        _senza_evidenziazioni(wb)


def test_bando_pubblicato_con_protocollo_dal_monitoraggio(db):
    """La scheda SOL non ha il protocollo del bando: lo prende dal monitoraggio (file della segreteria, URP)."""
    s = scheda("sol", "b1", "367.700 RIC", "367.700", data="2026-11-10")
    s["dati_extra"] = json.dumps({"profilo": "Ricercatore III livello", "sede": "Roma", "struttura_destinataria": "IIT", "numero_posti": 2})
    salva(db, "sol", [s])
    collegamento.collega(db)
    _carica_segreteria(db, [_riga_bando("367.700", "0480001", "10/11/2026")], [], [])
    m = mensile.leggi(db, mensile.crea(db, "2026-12", None, "capo.ufficio")["mese"])
    ws = openpyxl.load_workbook(io.BytesIO(excel_compilati.excel_graduatorie(db, m, set())))["Bandi pubblicati"]
    assert [c.value for c in ws[3]][:7] == ["367.700 RIC", "Roma", "IIT", 2, "Ricercatore III livello", "480001", "10/11/2026"]


def test_blocchi_colorati():
    """Righe dello stesso blocco con lo stesso colore, il blocco dopo con l'altro."""
    wb = openpyxl.Workbook()
    ws = wb.active
    for _ in range(7):
        ws.append(["x", 1])
    excel_compilati._colora(ws, [0, 0, 1, None, 2], 2)
    colori = [ws.cell(r, 2).fill.fgColor.rgb[-6:] for r in range(3, 8)]
    a, b = excel_compilati.BLOCCHI
    assert colori[:3] == [a, a, b] and colori[4] == a
    assert ws.cell(5, 1).fill.fgColor.rgb[-6:] == ws.cell(5, 2).fill.fgColor.rgb[-6:] == b
    assert ws.cell(5, 1).border.top.style == "medium" and ws.cell(4, 1).border.top.style is None


def test_file_del_mese_come_tabelle(db):
    """Riepilogo e revisione (richiesta del 2026-12-14): i numeri del mese e i due file come si scaricano, in tabelle."""
    m = _monitoraggio(db)
    v = excel_compilati.file_del_mese(db, m, set())
    c = v["conteggi"]
    assert (c["scorrimenti"], c["persone_scorrimenti"], c["subentri"], c["persone_subentri"]) == (3, 3, 1, 1)
    assert c["graduatorie"] == 1 and c["candidati"] >= 1
    fogli = {f["nome"]: f for f in v["file"]["scorrimenti"]["fogli"]}
    assert list(fogli)[0] == "Riepilogo" and "FUNZ 5" in fogli
    funz = fogli["FUNZ 5"]
    assert funz["intestazioni"][:2] == ["BANDO SU CUI SCORRERE", "N. POSIZIONI"] and funz["persone"] == 3
    assert any(str(r[0]).startswith("TOTALE") for r in funz["righe"])
    assert all("/" in r[8] for r in funz["righe"] if not str(r[0]).startswith("TOTALE"))  # date come 12/11/2026
    assert "Graduatorie pubblicate" in {f["nome"] for f in v["file"]["graduatorie"]["fogli"]}


def test_scorrimenti_protocollo_dell_ultimo_scorrimento_su_chi_era_gia_assunto(db):
    """Come il 367.461 a novembre 2026: su SOL l'RdP ha messo il protocollo dell'ultimo scorrimento anche su chi era stato assunto
    con uno precedente; il controllo lo dice, invece di «su Selezioni Online ma non nel file della segreteria»."""
    s = scheda("sol", "s1", "367.601 FA ISTC", "367.601", data="2026-05-20", documenti=[
        doc("g", "graduatoria", "470001", "2026-11-05"), doc("x1", "scorrimento", "488100", "2026-11-12"), doc("x2", "scorrimento", "488200", "2026-11-20")])
    s["dati_extra"] = json.dumps({"profilo": PROFILO, "sede": "Roma", "struttura_destinataria": "ISTC", "numero_posti": 1})
    salva(db, "sol", [s])
    collegamento.collega(db)
    prima = _riga_scorr("367.601 FA ISTC", 488100, datetime(2026, 11, 12), "Scorrimento")
    prima[4] = "Primo Inventato"
    _carica_segreteria(db, [_riga_bando("367.601", "0201000", "20/05/2026")], [_riga_grad("367.601 FA ISTC", "0470001", datetime(2026, 11, 5))],
                       [prima, _riga_scorr("367.601 FA ISTC", 488200, datetime(2026, 11, 20), "Scorrimento")])
    # il provvedimento su URP del 488200, già letto: c'è solo Nome Inventato
    salva(db, "urp", [scheda("urp", "u1", "367.601 FA ISTC", "367.601", documenti=[dict(doc("p2", "scorrimento", "488200", "2026-11-20"), url="http://urp/p2.pdf")])])
    db.execute("INSERT INTO struttura_provvedimento (url, letto_il, esito, assegnazioni) VALUES (?, '2026-12-14', 'letto', ?)",
               ("http://urp/p2.pdf", json.dumps([{"parole": ["inventato", "nome", "sig"], "struttura": "ISTC"}])))
    m = mensile.crea(db, "2026-12", None, "capo.ufficio")
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _assunto("Primo", "0488200", "20/11/2026"), _assunto("Nome", "0488200", "20/11/2026")])), "admin")
    _, controlli = excel_compilati.scorrimenti_del_mese(db, mensile.leggi(db, m["mese"]))
    problemi = {c["protocollo"]: c["problemi"] for c in controlli}.get("488200", [])
    assert any("Primo Inventato" in p and "altro scorrimento" in p and "488100" in p and "nel provvedimento su URP non c'è" in p
               and "anomalia da verificare" in p for p in problemi), problemi
    assert not any("ma non nel file della segreteria" in p for p in problemi), problemi


def test_scorrimenti_assunto_ancora_idoneo_su_sol(db):
    """Come il 367.562 a novembre 2026: assunto con lo scorrimento nel file della segreteria, su SOL ancora «I Idoneo» senza
    protocollo di assunzione: il controllo dice cosa va segnato su SOL."""
    m = _monitoraggio(db)
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _candidato("367.601 FA ISTC", PROFILO, "Nome", "80", "1", protocollo="0470001", data="05/11/2026", esito="I"),
        _candidato("367.601 FA ISTC", PROFILO, "Verdi", "75", "3", protocollo="0470001", data="05/11/2026")])), "admin")
    _, controlli = excel_compilati.scorrimenti_del_mese(db, m)
    problemi = {c["protocollo"]: c["problemi"] for c in controlli}["488200"]
    assert any("Nome Inventato" in p and "ancora «I Idoneo»" in p and "prot. 488200 del 20/11/2026" in p and "anomalia da verificare" in p
               for p in problemi), problemi
    assert not any("ma non su Selezioni Online" in p for p in problemi), problemi


def test_scorrimenti_difformita_per_persona_senza_nomi(db):
    """I problemi per persona degli scorrimenti entrano nelle difformità del bando, che il referente vede subito e che vanno
    nelle email: senza nominativi (Principio II). Corretto su SOL, il rilievo si chiude."""
    from monitoraggio import difformita
    m = _monitoraggio(db)
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _candidato("367.601 FA ISTC", PROFILO, "Nome", "80", "1", protocollo="0470001", data="05/11/2026", esito="I")])), "admin")
    difformita.sincronizza(db, m["mese"])
    voci = {r["protocollo"]: json.loads(r["rilievi_attuali"]) for r in db.execute("SELECT * FROM difformita WHERE atto = 'scorrimento'")}
    testi = voci.get("488200", [])
    assert any(t.startswith("punteggi su Selezioni Online: 1 persona assunta") and "senza esito S" in t and "anomalia da verificare" in t
               for t in testi), voci
    assert not any("Inventato" in t for v in voci.values() for t in v)
    # l'RdP corregge su SOL: esito S con il protocollo di ciascuno scorrimento
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _assunto("Nome", "0488200", "20/11/2026")])), "admin")
    difformita.sincronizza(db, m["mese"])
    r = db.execute("SELECT * FROM difformita WHERE protocollo = '488200' AND atto = 'scorrimento'").fetchone()
    assert not any(t.startswith("punteggi su Selezioni Online") and "senza esito S" in t for t in json.loads(r["rilievi_attuali"]))


def test_graduatoria_fuori_estrazione_dice_perche(db):
    """Una graduatoria del monitoraggio che non è nell'estrazione «Punteggi»: il controllo dice se l'estrazione è vecchia
    (non ha il bando) o se su SOL il protocollo della graduatoria è diverso (anomalia da verificare)."""
    m = _monitoraggio(db)
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _candidato("367.999 FA ALTRO", PROFILO, "Altro", "80", "1", protocollo="0470555", data="05/11/2026", esito="V")])), "admin")
    problemi = {c["protocollo"]: c["problemi"] for c in excel_compilati.graduatorie_del_mese(db, m, set())[2]}["470001"]
    assert any("non ha questo bando" in p and "va ricaricata aggiornata" in p for p in problemi), problemi
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _candidato("367.601 FA ISTC", PROFILO, "Nome", "80", "1", protocollo="0470999", data="05/11/2026", esito="V")])), "admin")
    problemi = {c["protocollo"]: c["problemi"] for c in excel_compilati.graduatorie_del_mese(db, m, set())[2]}["470001"]
    assert any("protocollo di graduatoria 470999" in p and "anomalia da verificare" in p for p in problemi), problemi


def test_segreteria_vede_le_anomalie_e_l_ufficio_lo_stato(ambiente, db):  # noqa: F811
    """La segreteria vede le anomalie del confronto delle fonti; nel riepilogo graduatorie e bandi hanno lo stato, senza conferma."""
    from monitoraggio import conferme
    conferme.svuota_cache()
    m = _monitoraggio(db)
    admin = ambiente()
    v = admin.get(f"/api/monitoraggi/{m['mese']}/file-compilati").get_json()
    g = [x for f in v["file"]["graduatorie"]["fogli"] for x in (f.get("meta") or []) if x and x["prima"]]
    assert g and all(not x["puo"] and "n_anomalie" in x for x in g)
    assert admin.post(f"/api/monitoraggi/{m['mese']}/file-compilati/conferma", json={"file": "graduatorie", "chiave": g[0]["chiave"]}).status_code in (404, 405)
    r = admin.get(f"/api/segreteria/controlli/{m['mese']}")
    assert r.status_code == 200 and "no-store" in r.headers["Cache-Control"]
    c = r.get_json()["controlli"]
    assert set(c) == {"scorrimenti", "graduatorie"} and any("Verdi Inventato" in p for x in c["graduatorie"] for p in x["problemi"])


def test_contatori_contano_i_rilievi_aperti_del_registro(db):
    """Il pallino della scheda conta le righe con rilievi aperti, compresi quelli che stanno solo nel registro
    (per esempio i problemi per persona degli scorrimenti): prima la colonna li mostrava e il contatore no."""
    from monitoraggio import comunicazioni, difformita
    m = _monitoraggio(db)
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _candidato("367.601 FA ISTC", PROFILO, "Nome", "80", "1", protocollo="0470001", data="05/11/2026", esito="I")])), "admin")
    difformita.sincronizza(db, m["mese"])
    righe = comunicazioni.righe_mese(db, m)
    difformita.registro_per_righe(db, m["mese"], righe)
    r = next(r for r in righe if r["atto"] == "scorrimento" and r.get("protocollo") == "488200")
    assert any(not v["risolto"] for v in r["registro"]["rilievi"]) and r["con_difformita"]
    assert comunicazioni.conteggi(righe)["difformita"] >= 1


def test_graduatoria_da_sol_tutta_la_lista_nel_file(db):
    """Come il 367.517 a novembre 2026: letti da SOL 24 candidati, 7 con il protocollo della graduatoria (quelli dell'atto e del
    file della segreteria), gli altri senza. Nel file ci vanno tutti, in ordine di posizione, senza anomalie (2026-12-15)."""
    from monitoraggio import punteggi
    m = _monitoraggio(db)
    sid = db.execute("SELECT id FROM scheda WHERE fonte = 'sol'").fetchone()["id"]

    def c(cognome, pos, prot, esito=None):
        return {"cognome": cognome, "nome": "Inventato", "totale_punteggio": 80, "graduatoria": pos, "esito": "V" if prot else esito,
                "numero_protocollo_graduatoria": prot, "data_protocollo_graduatoria": "2026-11-05" if prot else None}
    db.execute("INSERT INTO candidati_sol (scheda_id, verificato_il, candidati) VALUES (?, '2099-01-01T10:00', ?)",
               (sid, json.dumps([c("Nome", 1, "0470001"), c("Escluso", 2, None), c("Rinuncia", 4, None, "R"), c("Altro", 3, None)])))
    punteggi.dimentica_candidati()
    fogli, _, controlli = excel_compilati.graduatorie_del_mese(db, m, set())
    problemi = {x["protocollo"]: x["problemi"] for x in controlli}.get("470001", [])
    assert not any("candidati su Selezioni Online e" in p or "senza protocollo" in p or "ma non nel file" in p for p in problemi), problemi
    # nel file tutta la lista di SOL in ordine di posizione: chi non ha protocollo né esito con i campi vuoti, i rinunciatari
    # con «R» (decisione dell'utente del 2026-12-15, che cambia quella del 2026-12-14)
    assert [str(v[6]).upper() for v, _ in fogli["Graduatorie pubblicate"]] == ["NOME", "ESCLUSO", "ALTRO", "RINUNCIA"]
    # se a nessuno è stato messo il protocollo, la graduatoria su SOL è da valorizzare
    db.execute("UPDATE candidati_sol SET candidati = ?", (json.dumps([c("Nome", 1, None), c("Escluso", 2, None)]),))
    punteggi.dimentica_candidati()
    problemi = {x["protocollo"]: x["problemi"] for x in excel_compilati.graduatorie_del_mese(db, m, set())[2]}.get("470001", [])
    assert any("senza protocollo della graduatoria: da valorizzare" in p for p in problemi), problemi
    punteggi.dimentica_candidati()  # la copia in memoria non resta ai test successivi


def test_graduatoria_dall_estrazione_con_tutta_la_lista(db):
    """Anche con l'estrazione «Punteggi» caricata, nel file tutta la lista di SOL in ordine di posizione (2026-12-15)."""
    m = _monitoraggio(db)
    estrazione_sol.salva(db, m["mese"], "Punteggi.xlsx", estrazione_sol.leggi(_file([
        _candidato("367.601 FA ISTC", PROFILO, "Nome", "80", "1", protocollo="0470001", data="05/11/2026", esito="V"),
        _candidato("367.601 FA ISTC", PROFILO, "Rinuncia", "0", "3", protocollo=None, data=None, esito="R"),
        _candidato("367.601 FA ISTC", PROFILO, "Escluso", "40", "2", protocollo=None, data=None, esito=None)])), "admin")
    fogli, _, controlli = excel_compilati.graduatorie_del_mese(db, mensile.leggi(db, m["mese"]), set())
    assert [str(v[6]).upper() for v, _ in fogli["Graduatorie pubblicate"]] == ["NOME", "ESCLUSO", "RINUNCIA"]
    problemi = {x["protocollo"]: x["problemi"] for x in controlli}.get("470001", [])
    assert not any("senza protocollo" in p or "candidati su Selezioni Online e" in p for p in problemi), problemi
