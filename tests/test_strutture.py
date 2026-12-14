"""Struttura di assegnazione letta dai provvedimenti di scorrimento su URP (richiesta dell'utente del 2026-12-14).
I testi riproducono le forme trovate nei PDF di novembre 2026; i nomi sono inventati."""
import pytest

from monitoraggio import strutture


@pytest.mark.parametrize("clausola, attesa", [
    ("l’Istituto di Ricerca sulle Acque (IRSA) – sede Bari, del Consiglio Nazionale delle Ricerche; 4 - La Sig.ra",
     "Istituto di Ricerca sulle Acque (IRSA) - sede di Bari"),
    ("l’Istituto di Ingegneria del Mare (INM) - sede principale di Roma, del Consiglio Nazionale delle Ricerche;",
     "Istituto di Ingegneria del Mare (INM) - sede di Roma"),
    ("l’Unità Controllo di Gestione – DG – Roma, del Consiglio Nazionale delle Ricerche;",
     "Unità Controllo di Gestione (DG) - sede di Roma"),
    ("la DCSR - Ufficio Facility Management del Consiglio Nazionale delle Ricerche - sede di Roma;",
     "Ufficio Facility Management (DCSR) - sede di Roma"),
    ("l’Istituto di Scienza, Tecnologia e Sostenibilità per lo Sviluppo dei Materiali Ceramici (ISSMC) del Consiglio Nazionale "
     "delle Ricerche con sede a Faenza (RA); Art. 3 - Al candidato",
     "Istituto di Scienza, Tecnologia e Sostenibilità per lo Sviluppo dei Materiali Ceramici (ISSMC) - sede di Faenza (RA)"),
    ("l’Istituto di Analisi dei Sistemi ed Informatica “A. Ruberti” (IASI) del Consiglio Nazionale delle Ricerche – sede di Roma;",
     "Istituto di Analisi dei Sistemi ed Informatica “A. Ruberti” (IASI) - sede di Roma"),
    ("l’Istituto di Metodologie Integrate per l’Osservazione della Terra (IMIOT) del Consiglio Nazionale delle Ricerche – Tito (PZ);",
     "Istituto di Metodologie Integrate per l’Osservazione della Terra (IMIOT) - sede di Tito (PZ)"),
    ("l’Area della Ricerca CNR di Napoli, con decorrenza", "Area della Ricerca CNR di Napoli"),
])
def test_struttura_scritta_sempre_allo_stesso_modo(clausola, attesa):
    assert strutture.struttura(clausola) == attesa


DISPOSITIVO = (
    "VISTO il bando 367.900 CTER presso l’Istituto Inventato del Bando (IIB) con sede a Pisa; d i s p o n e "
    "1 – Per le motivazioni indicate in premessa, l’utilizzo della graduatoria di merito del concorso n. 367.900 CTER; "
    "2 – La Sig.ra Rossi Anna, iscritta al 3° posto della graduatoria finale di merito, sarà assunta con contratto di lavoro a "
    "tempo pieno e indeterminato, profilo di Collaboratore Tecnico Enti di Ricerca VI livello professionale, presso l’Istituto di "
    "Ricerca sulle Acque (IRSA) – sede Bari, del Consiglio Nazionale delle Ricerche; DIREZIONE CENTRALE RISORSE UMANE UFFICIO "
    "RECLUTAMENTO DEL PERSONALE 3 – Il Sig. Bianchi Marco Luca, iscritto al 4° posto della graduatoria finale di merito, sarà "
    "assunto con contratto di lavoro a tempo pieno e indeterminato, profilo di Collaboratore Tecnico Enti di Ricerca VI livello "
    "professionale, presso l’Ufficio Patrimonio Edilizio – DG – Roma, del Consiglio Nazionale delle Ricerche; "
    "4 – Ai candidati sopracitati sarà attribuito il trattamento economico previsto dal CCNL.")


def test_una_struttura_per_persona_nei_provvedimenti_con_piu_persone():
    assegnati = strutture.assegnazioni(DISPOSITIVO)
    assert [a["struttura"] for a in assegnati] == ["Istituto di Ricerca sulle Acque (IRSA) - sede di Bari",
                                                   "Ufficio Patrimonio Edilizio (DG) - sede di Roma"]
    assert strutture.per_persona(assegnati, "ROSSI ANNA") == "Istituto di Ricerca sulle Acque (IRSA) - sede di Bari"
    assert strutture.per_persona(assegnati, "Bianchi Marco Luca") == "Ufficio Patrimonio Edilizio (DG) - sede di Roma"
    assert strutture.per_persona(assegnati, "Verdi Paola") is None  # non si capisce: cella vuota e controllo


def test_un_solo_assunto_anche_se_il_nome_e_scritto_diverso():
    testo = DISPOSITIVO.split("3 – Il Sig.")[0]
    assert strutture.per_persona(strutture.assegnazioni(testo), "Rossi Anna Maria") == \
        "Istituto di Ricerca sulle Acque (IRSA) - sede di Bari"


def test_lettura_salvata_senza_nominativi(db):
    pdf = []

    def scarica(url):
        pdf.append(url)
        return None  # non scaricabile

    assert strutture.leggi(db, "http://urp/x.pdf", scarica) is None
    assert strutture.leggi(db, "http://urp/x.pdf", scarica) is None
    assert pdf == ["http://urp/x.pdf"]  # letto una volta sola
    assert strutture.della_persona(db, ["http://urp/x.pdf"], "Rossi Anna")[1].startswith("provvedimento su URP senza testo")
    assert strutture.della_persona(db, ["http://urp/y.pdf"], "Rossi Anna") == (None, "da_leggere")
    assert strutture.della_persona(db, [], "Rossi Anna")[1].startswith("provvedimento non trovato su URP")
