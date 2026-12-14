"""Conferma dei referenti riga per riga sui file del monitoraggio (spec 014, decisioni dell'utente del 2026-12-14)."""
import io

import openpyxl
import pytest

from monitoraggio import conferme, excel_compilati, strutture
from tests.test_excel_compilati import _monitoraggio


def _rdp(db, email="anna.rossi@cnr.it", nome="Anna", cognome="Rossi"):
    s = db.execute("SELECT id FROM scheda WHERE fonte = 'sol' AND numero_bando = '367.601'").fetchone()["id"]
    db.execute("INSERT INTO referente (scheda_id, chiave, nome, cognome, email, attivo, prima_rilevazione, ultima_rilevazione) "
               "VALUES (?, ?, ?, ?, ?, 1, '2026-12-01', '2026-12-01')", (s, email, nome, cognome, email))


def _righe_scorrimenti(v):
    f = next(x for x in v["file"]["scorrimenti"]["fogli"] if x["nome"] == "FUNZ 5")
    return [(r, x) for r, x in zip(f["righe"], f["meta"]) if x]


@pytest.fixture
def mese(db):
    conferme.svuota_cache()
    m = _monitoraggio(db)
    _rdp(db)
    _rdp(db, "bruno.verdi@cnr.it", "Bruno", "Verdi")
    return m


def test_un_rdp_conferma_e_si_vede_chi(db, mese):
    v = conferme.vista(db, mese, {"anna.rossi@cnr.it"})
    righe = _righe_scorrimenti(v)
    assert len(righe) == 3 and all(x["mia"] and x["conferma"] is None for _, x in righe)
    assert v["conteggi_conferme"]["mie"] >= 3 and "controlli" not in v
    chiave = righe[0][1]["chiave"]
    conferme.conferma(db, mese, {"anna.rossi@cnr.it"}, {"file": "scorrimenti", "chiave": chiave})
    # l'ufficio (e l'altro RdP) vede chi ha confermato
    v = conferme.vista(db, mese, None)
    x = next(x for _, x in _righe_scorrimenti(v) if x["chiave"] == chiave)
    assert x["conferma"]["nome"] == "Anna Rossi" and "Bruno Verdi" in x["rdp"] and "controlli" in v
    assert v["conteggi_conferme"]["confermate"] == 1
    # solo chi ha confermato può annullare
    with pytest.raises(PermissionError):
        conferme.annulla(db, mese, {"bruno.verdi@cnr.it"}, {"file": "scorrimenti", "chiave": chiave})
    conferme.annulla(db, mese, {"anna.rossi@cnr.it"}, {"file": "scorrimenti", "chiave": chiave})
    assert next(x for _, x in _righe_scorrimenti(conferme.vista(db, mese, None)) if x["chiave"] == chiave)["conferma"] is None


def test_chi_non_e_rdp_non_conferma_e_non_vede_i_nomi(db, mese):
    v = conferme.vista(db, mese, {"altro@cnr.it"})
    righe = _righe_scorrimenti(v)
    assert all(not x["mia"] for _, x in righe) and all(r[4] == "•••" for r, _ in righe)
    with pytest.raises(PermissionError):
        conferme.conferma(db, mese, {"altro@cnr.it"}, {"file": "scorrimenti", "chiave": righe[0][1]["chiave"]})


def test_una_conferma_per_graduatoria(db, mese):
    v = conferme.vista(db, mese, {"anna.rossi@cnr.it"})
    f = next(x for x in v["file"]["graduatorie"]["fogli"] if x["nome"] == "Graduatorie pubblicate")
    meta = [x for x in f["meta"] if x]
    assert meta[0]["prima"] and all(not x["prima"] for x in meta[1:]) and len({x["chiave"] for x in meta}) == 1


def test_sede_cambiata_dal_referente_vale_nel_file(db, mese):
    db.executescript(strutture.SCHEMA_ELENCO)
    db.execute("INSERT INTO struttura_cnr (sigla, nome, citta, tipo, aggiornata_il) VALUES ('ISTC', 'Istituto di scienze e tecnologie della cognizione', "
               "'Roma', 'istituto', '2026-12-14')")
    assert "Istituto di scienze e tecnologie della cognizione (ISTC) - sede di Roma" in strutture.elenco(db)
    chiave = _righe_scorrimenti(conferme.vista(db, mese, {"anna.rossi@cnr.it"}))[0][1]["chiave"]
    # scritta a mano come una della lista: vale quella della lista
    conferme.conferma(db, mese, {"anna.rossi@cnr.it"}, {"file": "scorrimenti", "chiave": chiave, "sede_origine": "mano",
                                                        "sede": "istituto di scienze e tecnologie della cognizione (ISTC) - sede di roma"})
    c = conferme.valide(db, mese["mese"])[("scorrimenti", chiave)]
    assert (c["sede"], c["sede_origine"]) == ("Istituto di scienze e tecnologie della cognizione (ISTC) - sede di Roma", "lista")
    ws = openpyxl.load_workbook(io.BytesIO(excel_compilati.excel_scorrimenti(db, mese)))["FUNZ 5"]
    sedi = [ws.cell(i, 3).value for i in range(3, ws.max_row + 1) if ws.cell(i, 5).value]
    assert "Istituto di scienze e tecnologie della cognizione (ISTC) - sede di Roma" in sedi
    # la conferma resta valida: la sede non cambia l'impronta della riga
    conferme.svuota_cache()
    x = next(x for _, x in _righe_scorrimenti(conferme.vista(db, mese, None)) if x["chiave"] == chiave)
    assert x["conferma"]["sede_origine"] == "lista"


def test_mese_chiuso_niente_conferme(db, mese):
    chiave = _righe_scorrimenti(conferme.vista(db, mese, {"anna.rossi@cnr.it"}))[0][1]["chiave"]
    with pytest.raises(PermissionError):
        conferme.conferma(db, {**mese, "stato": "chiuso"}, {"anna.rossi@cnr.it"}, {"file": "scorrimenti", "chiave": chiave})


def test_istituti_dal_sito_cnr(db):
    elenco = '<a href="/it/istituto/052/imem">Istituto dei materiali per l\'elettronica ed il magnetismo (IMEM)</a>'
    pagina = ('<h3>Informazioni</h3><p><i></i> Parco Area delle Scienze 37/A - 43124 Parma (PR) <br> Telefono: 0521</p>'
              '<h3>Sedi secondarie</h3><ul><li><a href="#">Sede secondaria di Genova</a></li><li><a href="#">Torino</a></li></ul>')
    voci = strutture.leggi_istituti(lambda url: elenco if url.endswith("/it/istituti") else pagina)
    assert [(v["sigla"], v["citta"], v["tipo"]) for v in voci] == [("IMEM", "Parma", "istituto"), ("IMEM", "Genova", "sede secondaria"),
                                                                     ("IMEM", "Torino", "sede secondaria")]


def test_graduatorie_e_bandi_non_si_confermano_hanno_lo_stato(db, mese):
    """Decisione dell'utente del 2026-12-14: per graduatorie e bandi basta sapere se sono allineati o ci sono anomalie."""
    v = conferme.vista(db, mese, {"anna.rossi@cnr.it"})
    f = next(x for x in v["file"]["graduatorie"]["fogli"] if x["nome"] == "Graduatorie pubblicate")
    x = next(x for x in f["meta"] if x and x["prima"])
    assert not x["puo"] and x["n_anomalie"] >= 1  # nel file della segreteria c'è solo il vincitore
    assert any("Verdi Inventato" in t for t in x["anomalie"])  # il suo bando: vede il dettaglio
    assert v["conteggi_conferme"]["graduatorie"] >= 1 and v["conteggi_conferme"]["graduatorie_allineate"] == 0
    with pytest.raises(PermissionError):
        conferme.conferma(db, mese, {"anna.rossi@cnr.it"}, {"file": "graduatorie", "chiave": x["chiave"]})
    # chi non è RdP del bando vede quante anomalie ci sono, non il dettaglio (può avere nominativi)
    altro = conferme.vista(db, mese, {"altro@cnr.it"})
    y = next(y for f in altro["file"]["graduatorie"]["fogli"] if f["nome"] == "Graduatorie pubblicate" for y in f["meta"] if y and y["prima"])
    assert y["n_anomalie"] == x["n_anomalie"] and y["anomalie"] == []
