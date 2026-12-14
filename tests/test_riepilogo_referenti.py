"""Riepilogo via email dei bandi da aggiornare a ogni referente dell'ufficio (richiesta dell'utente del 2026-12-14)."""
import json
from datetime import datetime, timezone

import pytest

from monitoraggio import atti, avvisi_scorrimenti, posta, riepilogo_referenti as rr

ORA = datetime(2026, 12, 14, 7, 15, tzinfo=timezone.utc)


def _mese(db, mese="2026-12"):
    db.execute("INSERT OR IGNORE INTO monitoraggio_mese (mese, mese_dati, creato_il, stato) VALUES (?, '2026-11', '2026-12-01', 'aperto')", (mese,))


def _difformita(db, codice, rilevata, atto="scorrimento", rilievi=("manca su Selezioni Online",), stato="aperta", mese="2026-12"):
    db.execute("INSERT INTO difformita (mese, numero_bando, codice, titolo_bando, atto, data, protocollo, rilievi_iniziali, rilievi_attuali, stato, "
               "prima_rilevata_il) VALUES (?, ?, ?, 'Bando di prova', ?, '2026-11-20', '0515375', '[]', ?, ?, ?)",
               (mese, codice[:7], codice, atto, json.dumps(list(rilievi)), stato, rilevata))


@pytest.fixture
def ambiente(db, monkeypatch):
    inviati = []
    monkeypatch.setattr(atti, "fonti_in_attesa", lambda conn: [])
    monkeypatch.setattr(posta, "configurata", lambda: True)
    monkeypatch.setattr(rr.difformita, "_rdp_per_bando", lambda conn: ({"367.500 CTER": [{"email": "anna@cnr.it"}, {"email": "esterno@altro.it"}],
                                                                       "367.501 CTER": [{"email": "anna@cnr.it"}]}, {}))

    def invia(destinatari, oggetto, corpo, **k):
        inviati.append({"a": destinatari, "oggetto": oggetto, "corpo": corpo, "modo": k.get("modo")})
        return k.get("modo") == "prova"
    monkeypatch.setattr(posta, "invia", invia)
    avvisi_scorrimenti.salva({"interni": "anna@cnr.it"}, "admin")
    _mese(db)
    return inviati


def test_niente_se_non_attivo(ambiente):
    assert rr.esegui(ORA)[0] == "avviso" and ambiente == []


def test_riepilogo_di_3_giorni_solo_agli_interni(ambiente, db):
    _difformita(db, "367.500 CTER", "2026-12-12T09:00:00Z")  # nei 3 giorni precedenti
    _difformita(db, "367.501 CTER", "2026-12-01T09:00:00Z", atto="graduatoria")  # aperta da prima
    _difformita(db, "367.501 CTER", "2026-12-13T09:00:00Z", stato="corretta")  # corretta: non si manda
    rr.salva({"tre_giorni": True}, "admin")
    esito, dettaglio = rr.esegui(ORA)
    assert esito == "ok" and "riepilogo di 3 giorni: 1 email in prova" == dettaglio
    e = ambiente[0]
    assert e["a"] == ["anna@cnr.it"] and e["modo"] == "prova"  # l'esterno no
    assert e["oggetto"].startswith("Monitoraggio bandi: riepilogo dei 3 giorni precedenti")
    assert "Bando 367.500 CTER" in e["corpo"] and "Scorrimento del 20/11/2026, prot. 0515375" in e["corpo"] and "manca su Selezioni Online" in e["corpo"]
    assert "ANCORA DA AGGIORNARE" in e["corpo"] and "Graduatoria del 20/11/2026" in e["corpo"]
    # il giorno dopo il riepilogo di 3 giorni non riparte
    rr.salva({"giornaliero": True, "reale": True}, "admin")
    assert rr.da_inviare(datetime(2026, 12, 15, 7, 15, tzinfo=timezone.utc), rr.stato_impostazioni()) == "giornaliero"
    assert rr.da_inviare(datetime(2026, 12, 17, 7, 15, tzinfo=timezone.utc), rr.stato_impostazioni()) == "tre_giorni"


def test_giornaliero_solo_le_novita(ambiente, db):
    rr.salva({"giornaliero": True, "reale": True}, "admin")
    _difformita(db, "367.501 CTER", "2026-12-01T09:00:00Z")  # vecchia: il giornaliero non la ripete
    assert rr.esegui(ORA)[1] == "riepilogo giornaliero: 0 email"
    _difformita(db, "367.500 CTER", "2026-12-13T10:00:00Z")
    rr.esegui(ORA)
    e = ambiente[0]
    assert e["modo"] == "diretto" and "novità del 13/12/2026" in e["oggetto"] and "367.500" in e["corpo"] and "367.501" not in e["corpo"]
    assert rr.stato()["invii"][0]["esito"] == "inviato"
