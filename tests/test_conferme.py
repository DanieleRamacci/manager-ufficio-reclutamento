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
    # chi non è RdP del bando non annulla; un altro RdP dello stesso bando sì, e resta scritto chi (richiesta del 2026-12-14)
    with pytest.raises(PermissionError):
        conferme.annulla(db, mese, {"altro@cnr.it"}, {"file": "scorrimenti", "chiave": chiave})
    conferme.annulla(db, mese, {"bruno.verdi@cnr.it"}, {"file": "scorrimenti", "chiave": chiave})
    x = next(x for _, x in _righe_scorrimenti(conferme.vista(db, mese, {"anna.rossi@cnr.it"})) if x["chiave"] == chiave)
    assert x["conferma"] is None and x["annullata"]["nome"] == "Anna Rossi" and x["annullata"]["da"] == "Bruno Verdi"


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


def test_rdp_conferma_la_graduatoria_bandi_solo_stato(db, mese):
    """Decisioni del 2026-12-14: l'RdP conferma ogni graduatoria dei suoi bandi; graduatorie e bandi hanno lo stato
    (allineato o anomalie); i bandi pubblicati non si confermano."""
    v = conferme.vista(db, mese, {"anna.rossi@cnr.it"})
    f = next(x for x in v["file"]["graduatorie"]["fogli"] if x["nome"] == "Graduatorie pubblicate")
    x = next(x for x in f["meta"] if x and x["prima"])
    assert x["puo"] and x["n_anomalie"] >= 1  # nel file della segreteria c'è solo il vincitore
    assert any("Verdi Inventato" in t for t in x["anomalie"])  # il suo bando: vede il dettaglio
    assert v["conteggi_conferme"]["graduatorie"] >= 1 and v["conteggi_conferme"]["graduatorie_allineate"] == 0
    conferme.conferma(db, mese, {"anna.rossi@cnr.it"}, {"file": "graduatorie", "chiave": x["chiave"]})
    v = conferme.vista(db, mese, None)
    y = next(y for f in v["file"]["graduatorie"]["fogli"] if f["nome"] == "Graduatorie pubblicate" for y in f["meta"] if y and y["prima"])
    assert y["conferma"]["nome"] == "Anna Rossi" and y["conferma"]["esito"] == "confermata"
    bandi = [y for f in v["file"]["graduatorie"]["fogli"] if f["nome"] in conferme.FOGLI_BANDI for y in (f["meta"] or []) if y]
    assert all(not y["puo"] for y in bandi)
    # chi non è RdP del bando vede quante anomalie ci sono, non il dettaglio (può avere nominativi)
    altro = conferme.vista(db, mese, {"altro@cnr.it"})
    z = next(z for f in altro["file"]["graduatorie"]["fogli"] if f["nome"] == "Graduatorie pubblicate" for z in f["meta"] if z and z["prima"])
    assert z["n_anomalie"] == x["n_anomalie"] and z["anomalie"] == [] and not z["puo"]


def test_scorrimento_confermato_come_subentro_e_manca_qualcosa(db, mese):
    """L'RdP dice se è scorrimento o subentro (oltre al file della segreteria) e può segnalare che manca qualcosa."""
    righe = _righe_scorrimenti(conferme.vista(db, mese, {"anna.rossi@cnr.it"}))
    sub = next(x for _, x in righe if x["tipologia_file"] == "subentro")  # 488100 è un subentro nel file della segreteria
    scorr = next(x for _, x in righe if x["tipologia_file"] == "scorrimento")
    with pytest.raises(ValueError):
        conferme.conferma(db, mese, {"anna.rossi@cnr.it"}, {"file": "scorrimenti", "chiave": scorr["chiave"], "tipologia": "altro"})
    conferme.conferma(db, mese, {"anna.rossi@cnr.it"}, {"file": "scorrimenti", "chiave": scorr["chiave"], "tipologia": "subentro"})
    conferme.conferma(db, mese, {"anna.rossi@cnr.it"}, {"file": "scorrimenti", "chiave": sub["chiave"], "tipologia": "subentro"})
    with pytest.raises(ValueError):  # senza nota no
        conferme.conferma(db, mese, {"bruno.verdi@cnr.it"}, {"file": "scorrimenti", "chiave": "m|367.601 FA ISTC", "esito": "manca"})
    conferme.conferma(db, mese, {"bruno.verdi@cnr.it"}, {"file": "scorrimenti", "chiave": "m|367.601 FA ISTC", "esito": "manca",
                                                         "nota": "manca lo scorrimento prot. 499999 del 28/11"})
    v = conferme.vista(db, mese, None)
    per = {x["chiave"]: x["conferma"] for _, x in _righe_scorrimenti(v)}
    assert per[scorr["chiave"]]["tipologia"] == "subentro" and per[scorr["chiave"]]["tipologia_diversa"] is True
    assert per[sub["chiave"]]["tipologia_diversa"] is False
    assert [(x["numero_bando"], x["nome"]) for x in v["mancanti"]] == [("367.601", "Bruno Verdi")]
    # una riga segnalata: esito «manca» con la nota
    conferme.conferma(db, mese, {"anna.rossi@cnr.it"}, {"file": "scorrimenti", "chiave": scorr["chiave"], "esito": "manca", "nota": "data sbagliata"})
    c = next(x["conferma"] for _, x in _righe_scorrimenti(conferme.vista(db, mese, None)) if x["chiave"] == scorr["chiave"])
    assert c["esito"] == "manca" and c["nota"] == "data sbagliata"
    assert conferme.vista(db, mese, {"anna.rossi@cnr.it"})["conteggi_conferme"]["segnalate"] == 1
    # annulla la segnalazione del bando: un RdP del bando (anche non chi l'ha fatta), non altri
    id_ = conferme.vista(db, mese, None)["mancanti"][0]["id"]
    with pytest.raises(PermissionError):
        conferme.annulla(db, mese, {"altro@cnr.it"}, {"id": id_})
    conferme.annulla(db, mese, {"anna.rossi@cnr.it"}, {"id": id_})
    assert conferme.vista(db, mese, None)["mancanti"] == []


def test_rdp_di_un_altra_tematica_dello_stesso_bando_non_conferma(db, mese):
    """Come il 367.500 a novembre 2026: un bando con più tematiche (schede SOL con codici diversi) ha RdP diversi per tematica.
    L'RdP di un'altra tematica vede le righe in grigio (non sono sue) e non può confermarle."""
    from tests.test_collegamento import salva, scheda
    salva(db, "sol", [scheda("sol", "s2", "367.601 FA ALTRA", "367.601", data="2026-05-20")])
    s2 = db.execute("SELECT id FROM scheda WHERE fonte = 'sol' AND codice_originale = '367.601 FA ALTRA'").fetchone()["id"]
    db.execute("INSERT INTO referente (scheda_id, chiave, nome, cognome, email, attivo, prima_rilevazione, ultima_rilevazione) "
               "VALUES (?, 'c', 'Carla', 'Bianchi', 'carla.bianchi@cnr.it', 1, '2026-12-01', '2026-12-01')", (s2,))
    righe = _righe_scorrimenti(conferme.vista(db, mese, {"carla.bianchi@cnr.it"}))
    assert righe and all(not x["mia"] and not x["puo"] and "Carla Bianchi" not in x["rdp"] for _, x in righe)
    assert all(r[4] == "•••" for r, _ in righe)
    with pytest.raises(PermissionError):
        conferme.conferma(db, mese, {"carla.bianchi@cnr.it"}, {"file": "scorrimenti", "chiave": righe[0][1]["chiave"], "tipologia": "scorrimento"})
    # gli RdP della tematica giusta continuano a confermare
    assert all(x["puo"] for _, x in _righe_scorrimenti(conferme.vista(db, mese, {"anna.rossi@cnr.it"})))
    # anche «manca un atto» va per codice completo: Carla non segnala per la tematica di Anna, Anna sì e la vede solo lei
    with pytest.raises(PermissionError):
        conferme.conferma(db, mese, {"carla.bianchi@cnr.it"}, {"file": "scorrimenti", "chiave": "m|367.601 FA ISTC", "nota": "x", "esito": "manca"})
    conferme.conferma(db, mese, {"anna.rossi@cnr.it"}, {"file": "scorrimenti", "chiave": "m|367.601 FA ISTC", "nota": "manca il 499999", "esito": "manca"})
    assert conferme.vista(db, mese, {"carla.bianchi@cnr.it"})["mancanti"] == []
    assert conferme.vista(db, mese, {"carla.bianchi@cnr.it"})["miei_codici"] == ["367.601 FA ALTRA"]
    assert [x["codice"] for x in conferme.vista(db, mese, {"anna.rossi@cnr.it"})["mancanti"]] == ["367.601 FA ISTC"]
