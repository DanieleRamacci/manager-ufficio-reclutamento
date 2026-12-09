"""Errori di lettura del software, rettifiche seguite e scorrimenti scritti in altro modo (richiesta del 2026-12-09)."""
import pytest
from flask import Flask

from monitoraggio import atti, collegamento, difformita, errori_lettura, web
from monitoraggio.classifica import classifica
from tests.test_collegamento import doc, salva, scheda


@pytest.mark.parametrize("titolo,attesa", [
    ("Graduatoria - utilizzo", "scorrimento"),
    ("Graduatoria -utilizzo", "scorrimento"),
    ("Graduatoria utilizzo scorrimento", "scorrimento"),
    ("Utiizzo graduatoria", "scorrimento"),
    ("Scrrimento graduatoria", "scorrimento"),
    ("Graduatoria - scorrimento", "scorrimento"),
    ("Rettifica utilizzo graduatoria", "rettifica"),
    ("Graduatoria", "graduatoria"),
    ("Graduatoria utile", "graduatoria"),
    ("Utilizzo dei dati personali", "altro"),
])
def test_scorrimenti_scritti_in_altro_modo(titolo, attesa):
    assert classifica(titolo)[0] == attesa


def _rettifica(db):
    salva(db, "sol", [scheda("sol", "s1", "367.483 RIC", "367.483", documenti=[{**doc("r1", "rettifica", "482467", "2026-11-10"), "titolo": "Graduatoria - errata corrige"}])])
    salva(db, "urp", [scheda("urp", "u1", "367.483 RIC", "367.483", documenti=[])])
    collegamento.collega(db)
    return next(r for r in atti.elenco_atti(db, "2026-11-01", "2026-11-30") if r["atto"] == "rettifica")


def test_rettifica_seguita_con_rilievo(db):
    r = _rettifica(db)
    assert "rettifica" in difformita.ATTI_SEGUITI and r["difforme"]
    assert difformita.rilievi(r) == ["la rettifica della graduatoria (prot. 482467) non risulta tra i dati attualmente disponibili da URP"]


def test_dati_corretti_tolgono_la_difformita_e_vanno_nel_report(db):
    r = _rettifica(db)
    with pytest.raises(ValueError):
        errori_lettura.segnala(db, {"numero_bando": "367.483"}, "admin")  # niente spunte
    with pytest.raises(ValueError):
        errori_lettura.segnala(db, {"numero_bando": "367.483", "cosa": ["altro"], "nota": "RSSMRA80A01H501U"}, "admin")
    errori_lettura.segnala(db, {"numero_bando": r["numero_bando"], "codice": r["codice"], "atto": "rettifica", "protocollo": "482467",
                                "data": r["data"], "cosa": ["non_riconosciuto", "rilievo_sbagliato"], "fonti": ["urp"],
                                "dati_corretti": True, "nota": "su URP è «Graduatoria - errata corrige»"}, "admin")
    r2 = next(x for x in atti.elenco_atti(db, "2026-11-01", "2026-11-30") if x["atto"] == "rettifica")
    assert r2["dati_corretti"]["utente"] == "admin" and not r2["difforme"]
    assert difformita._correzione_accertata("qualunque rilievo", r2)
    testo = errori_lettura.report(db)
    assert "Documento presente ma non riconosciuto" in testo and "errata corrige" in testo
    assert "Letto dal sistema (Selezioni Online" in testo and "prot. 482467" in testo
    voce = errori_lettura.elenco(db)[0]
    assert errori_lettura.imposta_stato(db, voce["id"], True, "admin")
    r3 = next(x for x in atti.elenco_atti(db, "2026-11-01", "2026-11-30") if x["atto"] == "rettifica")
    assert r3["difforme"] and "dati_corretti" not in r3  # risolto: la riga torna com'è
    assert "Nessuna segnalazione" in errori_lettura.report(db)


def test_api_errori_lettura(db):
    app = Flask(__name__)
    app.register_blueprint(web.crea_blueprint(lambda f: f))
    c = app.test_client()
    assert c.post("/api/errori-lettura", json={"numero_bando": "367.480"}).status_code == 400
    r = c.post("/api/errori-lettura", json={"numero_bando": "367.480", "cosa": ["tipo_sbagliato"], "atto_corretto": "scorrimento",
                                            "url": "https://www.urp.cnr.it/x.pdf", "nota": "«Graduatoria - utilizzo»"})
    assert r.status_code == 200
    elenco = c.get("/api/errori-lettura").get_json()
    assert elenco["errori"][0]["atto_corretto"] == "scorrimento" and "tipo_sbagliato" in elenco["cose"]
    report = c.get("/api/errori-lettura/report")
    assert report.status_code == 200 and "Tipo giusto: Scorrimento" in report.get_data(as_text=True)
    id_errore = elenco["errori"][0]["id"]
    assert c.put(f"/api/errori-lettura/{id_errore}", json={"risolto": True}).status_code == 200
    assert c.delete(f"/api/errori-lettura/{id_errore}").status_code == 200
    assert c.delete(f"/api/errori-lettura/{id_errore}").status_code == 404
