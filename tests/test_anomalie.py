"""Anomalie segnalate alla segreteria su un bando e ruolo «supporto monitoraggio» (richieste dell'utente del 2026-12-14)."""
import pytest

from monitoraggio import anomalie, utenti


def test_anomalia_segnalata_e_risolta(db):
    i = anomalie.crea(db, {"numero_bando": "367500", "codice": "367.500 CTER", "mese": "2026-12", "atto": "scorrimento",
                           "protocollo": "515375", "nota": "manca una persona"}, "supporto.uno")
    a = anomalie.elenco(db)[0]
    assert (a["numero_bando"], a["stato"], a["creata_da"], a["nota"]) == ("367.500", "aperta", "supporto.uno", "manca una persona")
    assert anomalie.aperte(db) == 1
    # nel monitoraggio di un altro mese si vede finché è aperta, se il bando c'è
    assert anomalie.elenco(db, mese="2027-01", bandi={"367.500"}) and not anomalie.elenco(db, mese="2027-01", bandi={"367.501"})
    assert anomalie.aggiorna(db, i, {"stato": "risolta", "risposta": "aggiunta nel file"}, "segreteria.due")
    a = anomalie.elenco(db)[0]
    assert (a["stato"], a["risposta"], a["risolta_da"]) == ("risolta", "aggiunta nel file", "segreteria.due")
    assert anomalie.aperte(db) == 0 and not anomalie.elenco(db, mese="2027-01", bandi={"367.500"})
    with pytest.raises(ValueError):
        anomalie.crea(db, {"numero_bando": "367.500", "nota": " "}, "x")


def test_supporto_monitoraggio(db):
    assert "supporto" in utenti.RUOLI
    utenti.imposta(db, "mario.de.rossi", utenti.SUPPORTO, "admin")  # il CHECK della tabella accetta il nuovo ruolo
    assert utenti.nome_leggibile("mario.de.rossi@cnr.it") == "Mario De Rossi"
    assert utenti.riservato_amministratore("/api/utenti") and utenti.riservato_amministratore("/monitoraggio/impostazioni")
    assert not utenti.riservato_amministratore("/api/monitoraggi/2026-12/comunicazioni/x/invia")
