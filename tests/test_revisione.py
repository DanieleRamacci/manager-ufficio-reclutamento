"""Riepilogo e revisione del monitoraggio (spec 011): dai file caricati ai totali per gli altri."""
import io

from monitoraggio import avvisi_scorrimenti, posta  # noqa: F401
from tests.test_estrazione_sol import _candidato, _file
from tests.test_mensile import _configura_posta, _mese_con_rdp, ambiente  # noqa: F401  (fixture)


def _carica_estrazione(admin, mese, righe):
    return admin.post(f"/api/monitoraggi/{mese}/estrazione-graduatorie",
                      data={"file": (io.BytesIO(_file(righe)), "Punteggi.xlsx")}, content_type="multipart/form-data")


def test_estrazione_riepilogo_richiesta_e_revisione(ambiente, db, monkeypatch):  # noqa: F811
    inviati = []
    _configura_posta(monkeypatch, inviati, MAIL_PROVA="prova@esempio.it")
    admin, mese, _ = _mese_con_rdp(ambiente, db)
    r = admin.get(f"/api/monitoraggi/{mese}/riepilogo").get_json()
    graduatorie = next(c for c in r["totali"]["categorie"] if c["categoria"] == "Bandi con graduatoria")
    assert (graduatorie["totale"]["attesi"], graduatorie["totale"]["nei_file"]) == (1, 0) and graduatorie["nei_file_da"].startswith("estrazione")
    assert r["file"]["graduatorie"]["caricato"] is None
    # estrazione senza la graduatoria del monitoraggio: risulta mancante, con «Chiedi verifica» agli RdP del bando
    assert _carica_estrazione(admin, mese, [_candidato("367.999 RIC", "Ricercatore III livello", "Neri", "70", "1",
                                                      protocollo="0500001", data="10/04/2026")]).status_code == 200
    r = admin.get(f"/api/monitoraggi/{mese}/riepilogo").get_json()
    mancanti = next(c for c in r["totali"]["categorie"] if c["categoria"] == "Bandi con graduatoria")["mancanti"]
    assert [x["codice"] for x in mancanti] == ["367.479 CTER"]  # quale bando manca, per controllarlo nel monitoraggio
    voci = {v["codice"]: v for v in r["da_verificare"]}
    assert voci["367.479 CTER"]["problemi"][0] == "manca nell'estrazione da Selezioni Online (risulta: URP, Selezioni Online)" and "367.999 RIC" in voci
    anteprima = admin.get(f"/api/monitoraggi/{mese}/verifica-file/graduatorie/richiesta?chiave=367.479 CTER").get_json()
    assert anteprima["destinatari"] == ["rdp@cnr.it"] and "manca nell'estrazione" in anteprima["corpo"] and "nostro errore" in anteprima["corpo"]
    assert admin.post(f"/api/monitoraggi/{mese}/verifica-file/graduatorie/richiesta",
                      json={"chiave": "367.479 CTER", "modo": "prova", "oggetto": anteprima["oggetto"], "corpo": anteprima["corpo"]}).get_json() == {"ok": True, "prova": True}
    assert admin.post(f"/api/monitoraggi/{mese}/verifica-file/graduatorie/richiesta",
                      json={"chiave": "367.479 CTER", "modo": "boh", "oggetto": "x", "corpo": "y"}).status_code == 400
    # destinatari e copie come le comunicazioni del monitoraggio (richiesta del 2026-12-11): stesse scelte salvate per il bando
    assert admin.put(f"/api/monitoraggi/{mese}/comunicazioni/367.479 CTER/indirizzi", json={"esclusi": [], "cc": ["collega@cnr.it"]}).status_code == 200
    anteprima = admin.get(f"/api/monitoraggi/{mese}/verifica-file/graduatorie/richiesta?chiave=367.479 CTER").get_json()
    assert anteprima["cc_aggiunti"] == ["collega@cnr.it"] and anteprima["referenti"][0]["email"] == "rdp@cnr.it"
    chiamate = []
    vera = posta.invia
    monkeypatch.setattr(posta, "invia", lambda *a, **k: chiamate.append((a, k)) or vera(*a, **k))
    admin.post(f"/api/monitoraggi/{mese}/verifica-file/graduatorie/richiesta", json={"chiave": "367.479 CTER", "modo": "prova", "oggetto": "x", "corpo": "y"})
    assert chiamate[-1][0][0] == ["rdp@cnr.it"] and chiamate[-1][1]["cc"] == ["collega@cnr.it"]
    monkeypatch.setattr(posta, "invia", vera)
    assert admin.put(f"/api/monitoraggi/{mese}/comunicazioni/367.479 CTER/indirizzi", json={"esclusi": ["rdp@cnr.it"], "cc": []}).status_code == 200
    r = admin.post(f"/api/monitoraggi/{mese}/verifica-file/graduatorie/richiesta", json={"chiave": "367.479 CTER", "modo": "prova", "oggetto": "x", "corpo": "y"})
    assert r.status_code == 400 and "rimetti almeno un RdP" in r.get_json()["error"]
    assert admin.put(f"/api/monitoraggi/{mese}/comunicazioni/367.479 CTER/indirizzi", json={"esclusi": [], "cc": []}).status_code == 200
    assert inviati[-1]["To"] == "prova@esempio.it"
    r = admin.get(f"/api/monitoraggi/{mese}/riepilogo").get_json()
    assert next(v for v in r["da_verificare"] if v["codice"] == "367.479 CTER")["richiesta"]["esito"] == "prova"
    # con la graduatoria nell'estrazione è allineata e il file graduatorie si scarica
    _carica_estrazione(admin, mese, [_candidato("367.479 CTER", "Collaboratore tecnico enti di ricerca VI livello", "Rossi", "80", "1",
                                                protocollo="0001001", data="12/04/2026")])
    r = admin.get(f"/api/monitoraggi/{mese}/riepilogo").get_json()
    tot = next(c for c in r["totali"]["categorie"] if c["categoria"] == "Bandi con graduatoria")["totale"]
    assert (tot["attesi"], tot["nei_file"], tot["persone_nei_file"]) == (1, 1, 1)  # una graduatoria, una persona nell'estrazione
    assert r["file"]["graduatorie"]["allineato"] is True
    f = admin.get(f"/api/monitoraggi/{mese}/file-mese/graduatorie")
    assert f.status_code == 200 and f.headers["Cache-Control"] == "no-store"
    assert admin.get(f"/api/monitoraggi/{mese}/file-mese/graduatorie/anteprima").get_json()["righe"][0]["Cognome"] == "Rossi"
    assert admin.get(f"/api/monitoraggi/{mese}/file-mese/scorrimenti").status_code == 404
    # revisione: serve qualcuno a cui scrivere; poi email con il link e i totali, senza nominativi
    assert admin.post(f"/api/monitoraggi/{mese}/revisione").status_code == 400
    avvisi_scorrimenti.salva({"interni": "collega@cnr.it"}, "admin")
    admin.put(f"/api/monitoraggi/{mese}/riepilogo/testo", json={"testo": "Testo di prova della revisione."})
    esito = admin.post(f"/api/monitoraggi/{mese}/revisione", json={"modo": "prova"}).get_json()
    assert esito["ok"] and esito["prova"] and esito["destinatari"] == ["collega@cnr.it"] and inviati[-1]["To"] == "prova@esempio.it"
    assert admin.get(f"/api/monitoraggi/{mese}/riepilogo").get_json()["revisione"]["il"] is None  # la prova non la manda in revisione
    assert admin.post(f"/api/monitoraggi/{mese}/revisione", json={"modo": "ufficiale"}).status_code == 400  # ufficiali disattivate
    posta.salva_email({"ufficiali_attive": True}, "test")
    esito = admin.post(f"/api/monitoraggi/{mese}/revisione", json={"modo": "ufficiale"}).get_json()
    assert esito["ok"] and not esito["prova"] and inviati[-1]["To"] == "collega@cnr.it"  # invio vero, anche con le prove attive
    testo = inviati[-1].get_content()
    assert "Testo di prova della revisione." in testo and f"/referenti/monitoraggi/{mese}" in testo and "Bandi con graduatoria: 1 · nei file 1 (1 persona)" in testo
    assert "Rossi" not in testo
    assert admin.get(f"/api/monitoraggi/{mese}/riepilogo").get_json()["revisione"]["il"]
    # in consultazione: i link ai file e i totali, senza l'elenco e senza nominativi
    admin.put(f"/api/monitoraggi/{mese}", json={"link_scorrimenti": "https://onedrive.example/s.xlsx"})
    c = admin.get(f"/api/consulta/monitoraggi/{mese}").get_json()
    assert "file_link" not in c and "onedrive" not in str(c) and c["revisione"]["totali"]["categorie"][1]["totale"]["nei_file"] == 1
    assert "da_verificare" not in c and "Rossi" not in str(c["revisione"])


def test_solo_amministratori(ambiente, db):  # noqa: F811
    admin, mese, _ = _mese_con_rdp(ambiente, db)
    admin.post("/api/utenti", json={"username": "lettore.uno", "ruolo": "lettura"})
    altro = admin.application.test_client()
    for url in (f"/api/monitoraggi/{mese}/riepilogo", f"/api/monitoraggi/{mese}/file-mese/graduatorie",
                f"/api/monitoraggi/{mese}/verifica-file/graduatorie/richiesta?chiave=x"):
        assert altro.get(url).status_code in (302, 401, 403)


def test_segreteria_vede_il_riepilogo_in_sola_lettura(ambiente, db):  # noqa: F811
    """Decisione dell'utente del 2026-12-14: la segreteria vede nella sua pagina cosa manca o non torna nei file del mese."""
    admin, mese, _ = _mese_con_rdp(ambiente, db)
    _carica_estrazione(admin, mese, [_candidato("367.999 RIC", "Ricercatore III livello", "Neri", "70", "1", protocollo="0500001", data="10/04/2026")])
    admin.post("/api/utenti", json={"username": "sara.segreteria", "ruolo": "segreteria"})
    seg = ambiente("sara.segreteria")
    assert [m["mese"] for m in seg.get("/api/segreteria/riepilogo").get_json()["monitoraggi"]] == [mese]
    r = seg.get(f"/api/segreteria/riepilogo/{mese}")
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    d = r.get_json()
    assert {v["codice"] for v in d["graduatorie"]} >= {"367.479 CTER", "367.999 RIC"} and "testo" not in d
    assert next(v for v in d["graduatorie"] if v["codice"] == "367.479 CTER")["stato"] == "manca"
    assert seg.get("/api/segreteria/riepilogo/2099-13").status_code == 404
    # le azioni restano dell'amministratore
    assert seg.get(f"/api/monitoraggi/{mese}/riepilogo").status_code == 403
    assert seg.post(f"/api/monitoraggi/{mese}/revisione", json={"modo": "prova"}).status_code == 403
    assert seg.post(f"/api/monitoraggi/{mese}/verifica-file/graduatorie/richiesta", json={"chiave": "x"}).status_code == 403
    # dirigente e lettura non lo vedono
    admin.post("/api/utenti", json={"username": "dino.dirigente", "ruolo": "dirigente"})
    assert ambiente("dino.dirigente").get(f"/api/segreteria/riepilogo/{mese}").status_code == 403
    assert admin.get(f"/api/segreteria/riepilogo/{mese}").status_code == 200


def test_estrazione_mobilita_a_parte_e_nel_foglio_mobilita(ambiente, db):  # noqa: F811
    import openpyxl
    admin, mese, _ = _mese_con_rdp(ambiente, db)
    _carica_estrazione(admin, mese, [_candidato("367.479 CTER", "Collaboratore tecnico enti di ricerca VI livello", "Concorso", "80", "1",
                                                protocollo="0001001", data="12/04/2026")])
    r = admin.post(f"/api/monitoraggi/{mese}/estrazione-graduatorie?tipo=mobilita",
                   data={"file": (io.BytesIO(_file([_candidato("367.900 MOB", "Tecnologo III livello", "Mobile", "50", "1", protocollo="0009001",
                                                                data="15/04/2026")])), "Punteggi-mobilita.xls"[:-4] + ".xlsx")},
                   content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["caricati"]["mobilita"]["nome_file"] == "Punteggi-mobilita.xlsx"
    assert r.get_json()["caricati"]["concorsi"] is not None  # la prima estrazione resta
    assert admin.post(f"/api/monitoraggi/{mese}/estrazione-graduatorie?tipo=altro").status_code == 400
    # la graduatoria di mobilità non è nel monitoraggio: si segnala, e va nel foglio delle mobilità
    voci = admin.get(f"/api/monitoraggi/{mese}/riepilogo").get_json()["da_verificare"]
    assert any(v["codice"] == "367.900 MOB" for v in voci)
    wb = openpyxl.load_workbook(io.BytesIO(admin.get(f"/api/monitoraggi/{mese}/file-mese/graduatorie").data))
    cognomi = lambda foglio: [c.value for c in wb[foglio]["G"][2:]]  # noqa: E731  (colonna Cognome)
    assert "Mobile" in cognomi("Graduatorie mobilità") and "Mobile" not in cognomi("Graduatorie pubblicate")
    assert "Concorso" in cognomi("Graduatorie pubblicate")


def test_supporto_monitoraggio_lavora_come_amministratore_senza_impostazioni(ambiente, db):  # noqa: F811
    """Richiesta dell'utente del 2026-12-14: il supporto monitoraggio vede e fa tutto sui monitoraggi, segnala anomalie alla
    segreteria (che le vede), ma non gestisce utenti né impostazioni."""
    admin, mese, _ = _mese_con_rdp(ambiente, db)
    assert admin.post("/api/utenti", json={"username": "paolo.supporto", "ruolo": "supporto"}).status_code == 200
    sup = ambiente("paolo.supporto")
    assert sup.get(f"/api/monitoraggi/{mese}/riepilogo").status_code == 200
    r = sup.get(f"/api/monitoraggi/{mese}/file-compilati")
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store" and "conteggi" in r.get_json()
    assert sup.get("/api/punteggi").status_code != 403  # entra (400: mancano i parametri)
    assert sup.get("/api/menu").get_json()["ruolo"] == "supporto"
    # niente utenti e impostazioni
    assert sup.get("/api/utenti").status_code == 403
    assert sup.post("/api/utenti", json={"username": "x.y", "ruolo": "amministratore"}).status_code == 403
    assert sup.get("/api/impostazioni/posta").status_code == 403
    # anomalia segnalata dal supporto, vista e risolta dalla segreteria
    assert sup.post("/api/segreteria/anomalie", json={"numero_bando": "367.479", "mese": mese, "nota": "data sbagliata"}).status_code == 200
    admin.post("/api/utenti", json={"username": "sara.segreteria", "ruolo": "segreteria"})
    seg = ambiente("sara.segreteria")
    lista = seg.get("/api/segreteria/anomalie").get_json()
    assert lista["aperte"] == 1 and lista["anomalie"][0]["creata_da"] == "paolo.supporto"
    assert seg.put(f"/api/segreteria/anomalie/{lista['anomalie'][0]['id']}", json={"stato": "risolta", "risposta": "fatto"}).status_code == 200
    assert sup.get(f"/api/segreteria/anomalie?mese={mese}").get_json()["anomalie"][0]["stato"] == "risolta"
    admin.post("/api/utenti", json={"username": "dino.dirigente", "ruolo": "dirigente"})
    assert ambiente("dino.dirigente").get("/api/segreteria/anomalie").status_code == 403


def test_supporto_monitoraggio_dei_candidati_vede_solo_protocolli_e_date(ambiente, db, monkeypatch):  # noqa: F811
    """Richiesta dell'utente del 2026-12-17: il supporto verifica se protocolli e date di graduatoria e scorrimento ci sono, ma non
    vede i dati dei candidati: né nel pannello, né nelle tabelle dei file, né scaricando i file che li contengono."""
    import json
    from monitoraggio import consulta, punteggi
    admin, mese, _ = _mese_con_rdp(ambiente, db)
    _carica_estrazione(admin, mese, [_candidato("367.479 CTER", "Collaboratore tecnico enti di ricerca VI livello", "Segretissimo", "80", "1",
                                                protocollo="0001001", data="12/04/2026")])
    admin.post("/api/utenti", json={"username": "paolo.supporto", "ruolo": "supporto"})
    sup = ambiente("paolo.supporto")
    sid = db.execute("SELECT id FROM scheda WHERE fonte = 'sol'").fetchone()["id"]
    persona = {"cognome": "Segretissimo", "nome": "Ugo", "codice_fiscale": "SGRGUO80A01H501X", "email": "ugo@privata.it", "email_pec": "ugo@pec.it",
               "username": "ugo.segretissimo", "data_nascita": "1980-01-01", "totale_punteggio": 87.5, "graduatoria": 2, "note": "nota privata",
               "prove": {"1": {"punteggio": 33.25}}, "esito": "S", "numero_protocollo_graduatoria": "0001001", "data_protocollo_graduatoria": "2026-04-12",
               "numero_protocollo_assunzione_idoneo": "0002002", "data_protocollo_assunzione_idoneo": "2026-04-20"}
    db.execute("INSERT OR REPLACE INTO candidati_sol (scheda_id, verificato_il, candidati) VALUES (?, '2026-12-01T10:00', ?)", (sid, json.dumps([persona])))
    db.commit()
    punteggi.dimentica_candidati()
    url = f"/api/punteggi/candidati/{sid}"
    assert admin.get(url).get_json()["candidati"][0]["cognome"] == "Segretissimo"  # l'amministratore vede tutto come prima
    r = sup.get(url)
    d = r.get_json()
    assert r.status_code == 200 and d["solo_protocolli"] is True
    assert d["candidati"] == [{k: persona[k] for k in punteggi.CAMPI_PROTOCOLLI}]
    segreti = ("Segretissimo", "Ugo", "SGRGUO80A01H501X", "privata", "pec.it", "1980", "87.5", "33.25")
    assert not any(x in r.get_data(as_text=True) for x in segreti)
    # le tabelle dei file: restano esito, protocollo e data
    fogli = lambda c: next(f for f in c.get(f"/api/monitoraggi/{mese}/file-compilati").get_json()["file"]["graduatorie"]["fogli"] if f["nome"] == "Graduatorie pubblicate")  # noqa: E731
    cella = lambda f, h: f["righe"][0][f["intestazioni"].index(h)]  # noqa: E731
    f = fogli(sup)
    assert all(cella(f, h) == "•••" for h in ("Cognome", "Totale Punteggi", "Graduatoria"))
    assert cella(f, "Numero Protocollo Graduatoria") and cella(f, "Data Protocollo Graduatoria")
    assert cella(fogli(admin), "Cognome").upper() == "SEGRETISSIMO"
    # i file con i dati dei candidati non si scaricano; gli altri sì
    for percorso in (f"/api/monitoraggi/{mese}/excel/graduatorie-compilato", f"/api/monitoraggi/{mese}/excel/graduatorie-con-dati",
                     f"/api/monitoraggi/{mese}/file-mese/graduatorie", f"/api/monitoraggi/{mese}/file-mese/graduatorie/anteprima", "/api/punteggi/excel?mese=2026-04"):
        assert sup.get(percorso).status_code == 403, percorso
        assert admin.get(percorso).status_code == 200, percorso
    assert sup.get(f"/api/monitoraggi/{mese}/excel/scorrimenti-compilato").status_code == 200
    # la consultazione, con l'accesso a Selezioni Online
    v = consulta.Visitatore("paolo.supporto", tutto=True, candidati=True, solo_protocolli=True)
    monkeypatch.setattr(consulta, "visitatore_sito", lambda _: v)
    r = sup.get(f"/api/consulta/candidati/{sid}")
    assert r.status_code == 200 and not any(x in r.get_data(as_text=True) for x in segreti)
    assert "Segretissimo" not in json.dumps(sup.get(f"/api/consulta/monitoraggi/{mese}/file").get_json()["file"]["graduatorie"])
    punteggi.dimentica_candidati()
