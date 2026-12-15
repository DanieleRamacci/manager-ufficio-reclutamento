"""Database SQLite del monitoraggio (data-model.md)."""
import json
import re
import sqlite3

from . import config
from .normalizza import AGGIUNTA_TIPOLOGIE, ANCORA_SCORRIMENTI, codice_sede, nota_sottotipo

SCHEMA_VERSION = 40

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (
    versione INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bando (
    id INTEGER PRIMARY KEY,
    codice_norm TEXT UNIQUE,
    numero_bando TEXT,
    codice_sotto TEXT,
    codice TEXT,
    tipologia TEXT,
    titolo TEXT,
    profilo TEXT,
    sede TEXT,
    numero_posti INTEGER,
    gruppo_rdp TEXT,
    data_pubblicazione TEXT,
    stato_collegamento TEXT CHECK (stato_collegamento IN
        ('entrambi', 'solo_urp', 'solo_sol', 'fuori_periodo_urp')),
    creato_il TEXT NOT NULL,
    aggiornato_il TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bando_numero ON bando (numero_bando, codice_sotto);

CREATE TABLE IF NOT EXISTS scheda (
    id INTEGER PRIMARY KEY,
    bando_id INTEGER REFERENCES bando (id),
    fonte TEXT NOT NULL CHECK (fonte IN ('urp', 'sol')),
    id_esterno TEXT NOT NULL,
    id_padre TEXT,
    sezione TEXT NOT NULL,
    tipologia TEXT,
    codice_originale TEXT,
    codice_norm TEXT,
    numero_bando TEXT,
    codice_sotto TEXT,
    titolo TEXT,
    protocollo TEXT,
    protocollo_originale TEXT,
    data_pubblicazione TEXT,
    data_pubbl_graduatoria TEXT,
    url TEXT,
    dati_extra TEXT,
    modificata_fonte_il TEXT,
    prima_rilevazione TEXT NOT NULL,
    ultima_rilevazione TEXT NOT NULL,
    presente INTEGER NOT NULL DEFAULT 1,
    UNIQUE (fonte, id_esterno)
);
CREATE INDEX IF NOT EXISTS idx_scheda_bando ON scheda (bando_id);
CREATE INDEX IF NOT EXISTS idx_scheda_numero ON scheda (numero_bando, codice_sotto);
CREATE INDEX IF NOT EXISTS idx_scheda_protocollo ON scheda (protocollo);

CREATE TABLE IF NOT EXISTS documento (
    id INTEGER PRIMARY KEY,
    scheda_id INTEGER NOT NULL REFERENCES scheda (id),
    id_esterno TEXT NOT NULL,
    titolo TEXT,
    categoria TEXT NOT NULL CHECK (categoria IN
        ('bando', 'graduatoria', 'scorrimento', 'rettifica', 'deserto', 'revocato', 'criteri', 'tracce', 'altro')),
    sottotipo TEXT CHECK (sottotipo IN ('subentro', 'ulteriore', 'utilizzo', 'non_specificato')),
    sottotipo_ordinale INTEGER,
    sottotipo_origine TEXT,
    tipo_fonte TEXT,
    protocollo TEXT,
    protocollo_originale TEXT,
    data_protocollo TEXT,
    url TEXT,
    accessibilita TEXT,
    prima_rilevazione TEXT NOT NULL,
    ultima_rilevazione TEXT NOT NULL,
    presente INTEGER NOT NULL DEFAULT 1,
    UNIQUE (scheda_id, id_esterno)
);
CREATE INDEX IF NOT EXISTS idx_documento_protocollo ON documento (protocollo);
CREATE INDEX IF NOT EXISTS idx_documento_categoria ON documento (categoria, data_protocollo);

CREATE TABLE IF NOT EXISTS raccolta (
    id INTEGER PRIMARY KEY,
    fonte TEXT NOT NULL CHECK (fonte IN ('urp', 'sol')),
    modalita TEXT NOT NULL CHECK (modalita IN ('notturna', 'manuale', 'completa')),
    avviata_da TEXT,
    inizio TEXT NOT NULL,
    fine TEXT,
    esito TEXT NOT NULL CHECK (esito IN
        ('in_corso', 'completata', 'completata_con_errori', 'fallita')),
    bandi_trovati INTEGER NOT NULL DEFAULT 0,
    documenti_trovati INTEGER NOT NULL DEFAULT 0,
    nuovi INTEGER NOT NULL DEFAULT 0,
    aggiornati INTEGER NOT NULL DEFAULT 0,
    totale_dichiarato TEXT,
    messaggio TEXT
);
CREATE INDEX IF NOT EXISTS idx_raccolta_fonte ON raccolta (fonte, esito);

CREATE TABLE IF NOT EXISTS raccolta_errore (
    id INTEGER PRIMARY KEY,
    raccolta_id INTEGER NOT NULL REFERENCES raccolta (id),
    riferimento TEXT,
    messaggio TEXT
);
"""

# spec 002: file della segreteria
SCHEMA_2 = """
CREATE TABLE IF NOT EXISTS segreteria_versione (
    id INTEGER PRIMARY KEY,
    caricata_il TEXT NOT NULL,
    utente TEXT,
    nome_file TEXT,
    impronta TEXT,
    esito TEXT NOT NULL CHECK (esito IN ('in_uso', 'precedente', 'rifiutata')),
    rapporto TEXT,
    righe INTEGER NOT NULL DEFAULT 0,
    atti INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS segreteria_atto (
    id INTEGER PRIMARY KEY,
    versione_id INTEGER NOT NULL REFERENCES segreteria_versione (id),
    categoria TEXT NOT NULL CHECK (categoria IN ('bando', 'graduatoria', 'scorrimento')),
    numero_bando TEXT,
    codice_sotto TEXT,
    codice_originale TEXT,
    protocollo TEXT,
    protocollo_originale TEXT,
    data TEXT,
    protocollo_privato TEXT,
    data_privato TEXT,
    sottotipo TEXT CHECK (sottotipo IN ('ordinario', 'subentro', 'misto')),
    persone INTEGER NOT NULL DEFAULT 0,
    tipo_procedura TEXT,
    titolo TEXT,
    in_ambito INTEGER NOT NULL DEFAULT 1,
    bando_id INTEGER REFERENCES bando (id)
);
CREATE INDEX IF NOT EXISTS idx_segr_atto_bando ON segreteria_atto (versione_id, categoria, numero_bando);
CREATE INDEX IF NOT EXISTS idx_segr_atto_prot ON segreteria_atto (versione_id, protocollo);

CREATE TABLE IF NOT EXISTS segreteria_riga (
    id INTEGER PRIMARY KEY,
    versione_id INTEGER NOT NULL REFERENCES segreteria_versione (id),
    foglio TEXT NOT NULL,
    numero_riga INTEGER NOT NULL,
    valori TEXT NOT NULL,
    atto_id INTEGER REFERENCES segreteria_atto (id)
);
CREATE INDEX IF NOT EXISTS idx_segr_riga_atto ON segreteria_riga (atto_id);
"""

# spec 003: referenti RdP (solo nome, cognome, email istituzionale, username)
SCHEMA_3 = """
CREATE TABLE IF NOT EXISTS referente (
    id INTEGER PRIMARY KEY,
    scheda_id INTEGER NOT NULL REFERENCES scheda (id),
    chiave TEXT NOT NULL,
    nome TEXT,
    cognome TEXT,
    email TEXT,
    username TEXT,
    attivo INTEGER NOT NULL DEFAULT 1,
    prima_rilevazione TEXT NOT NULL,
    ultima_rilevazione TEXT NOT NULL,
    UNIQUE (scheda_id, chiave)
);

-- spec 004: verifica dei punteggi delle graduatorie su SOL (solo conteggi, niente dati dei candidati)
CREATE TABLE IF NOT EXISTS punteggi_verifica (
    id INTEGER PRIMARY KEY,
    scheda_id INTEGER NOT NULL REFERENCES scheda (id),
    verificato_il TEXT NOT NULL,
    domande INTEGER,
    con_punteggi INTEGER,
    vincitori INTEGER,
    idonei INTEGER,
    scorrimento INTEGER,
    senza_protocollo INTEGER,
    senza_esito INTEGER,
    protocollo_diverso INTEGER,
    data_diversa INTEGER,
    date_candidati TEXT,
    data_allegato TEXT,
    scorrimenti_sol TEXT,
    non_ammessi INTEGER,
    esito TEXT NOT NULL CHECK (esito IN
        ('completi', 'parziali', 'mancanti', 'protocollo_mancante', 'nessuna_domanda', 'errore')),
    messaggio TEXT
);
CREATE INDEX IF NOT EXISTS idx_punteggi_scheda ON punteggi_verifica (scheda_id, verificato_il);

CREATE TABLE IF NOT EXISTS referenti_aggiornamento (
    id INTEGER PRIMARY KEY,
    utente TEXT,
    inizio TEXT NOT NULL,
    fine TEXT,
    esito TEXT NOT NULL CHECK (esito IN ('in_corso', 'completato', 'fallito')),
    bandi INTEGER NOT NULL DEFAULT 0,
    referenti INTEGER NOT NULL DEFAULT 0,
    messaggio TEXT,
    letti INTEGER,
    totale INTEGER
);
"""


SCHEMA_4 = """
CREATE TABLE IF NOT EXISTS utente (
    username TEXT PRIMARY KEY,
    ruolo TEXT NOT NULL CHECK (ruolo IN ('amministratore', 'supporto', 'dirigente', 'segreteria', 'lettura')),
    email TEXT,
    aggiunto_da TEXT,
    aggiunto_il TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS utente_modifica (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL,
    azione TEXT NOT NULL,
    ruolo TEXT,
    autore TEXT,
    quando TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS monitoraggio_mese (
    mese TEXT PRIMARY KEY,
    mese_dati TEXT NOT NULL,
    link_scorrimenti TEXT,
    link_graduatorie TEXT,
    oggetto TEXT,
    testo TEXT,
    creato_da TEXT,
    creato_il TEXT NOT NULL,
    stato TEXT NOT NULL DEFAULT 'aperto' CHECK (stato IN ('aperto', 'chiuso')),
    chiuso_da TEXT,
    chiuso_il TEXT,
    difformita_aggiornate_il TEXT,
    tipologie TEXT,
    verifica_fonti_il TEXT
);

-- Numero di gestione: identificativo interno e stabile di ogni codice, usato negli ID dei messaggi.
CREATE TABLE IF NOT EXISTS gestione (
    numero INTEGER PRIMARY KEY AUTOINCREMENT,
    chiave TEXT NOT NULL UNIQUE,
    creato_il TEXT NOT NULL
);

-- Registro di ogni messaggio ai referenti: inviato, copiato, segnato a mano o di prova.
CREATE TABLE IF NOT EXISTS comunicazione (
    id TEXT PRIMARY KEY,
    mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese),
    chiave TEXT NOT NULL,
    numero_bando TEXT,
    codice TEXT,
    destinatari TEXT,
    oggetto TEXT,
    corpo TEXT,
    n_difformita INTEGER,
    canale TEXT NOT NULL CHECK (canale IN ('Casella ufficio', 'Copia manuale', 'Client email', 'Segnata a mano', 'Email di prova')),
    stato TEXT NOT NULL CHECK (stato IN ('inviata', 'da confermare', 'prova', 'annullata')),
    data TEXT NOT NULL,
    utente TEXT
);
CREATE INDEX IF NOT EXISTS idx_comunicazione_mese ON comunicazione (mese, chiave, data);

CREATE TABLE IF NOT EXISTS coordinatore (
    email TEXT PRIMARY KEY,
    profili TEXT NOT NULL DEFAULT '[]',
    aggiunto_da TEXT,
    aggiunto_il TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scorrimenti_compilato (
    mese TEXT PRIMARY KEY,
    nome_file TEXT,
    caricato_da TEXT,
    caricato_il TEXT NOT NULL,
    voci TEXT NOT NULL,
    fogli TEXT,
    contenuto BLOB
);

-- spec 011: export «Punteggi» di Selezioni Online caricato per il monitoraggio (dati personali: solo amministratori)
CREATE TABLE IF NOT EXISTS estrazione_graduatorie (
    mese TEXT PRIMARY KEY,
    nome_file TEXT,
    caricato_da TEXT,
    caricato_il TEXT NOT NULL,
    righe TEXT NOT NULL
);

-- spec 011: export «Punteggi» di Selezioni Online delle graduatorie di mobilità (stesso formato, salvato a parte)
CREATE TABLE IF NOT EXISTS estrazione_mobilita (
    mese TEXT PRIMARY KEY,
    nome_file TEXT,
    caricato_da TEXT,
    caricato_il TEXT NOT NULL,
    righe TEXT NOT NULL
);

-- spec 010: protocolli letti dalle email di Titulus in copia (dal programma sul PC); una riga per protocollo
CREATE TABLE IF NOT EXISTS protocollo_email (
    id INTEGER PRIMARY KEY,
    numero TEXT NOT NULL,
    anno TEXT NOT NULL,
    data TEXT NOT NULL,
    segnatura TEXT,
    oggetto TEXT NOT NULL,
    link TEXT,
    ricevute TEXT NOT NULL DEFAULT '[]',
    oggetti_diversi TEXT NOT NULL DEFAULT '[]',
    prima_ricezione TEXT NOT NULL,
    stato TEXT NOT NULL DEFAULT 'da_verificare' CHECK (stato IN ('da_verificare', 'approvato', 'scartato')),
    categoria TEXT,
    sottotipo TEXT,
    numero_bando TEXT,
    codice_sotto TEXT,
    note TEXT,
    deciso_da TEXT,
    deciso_il TEXT,
    UNIQUE (numero, anno)
);

-- spec 010: chiavi personali del programma che manda i protocolli (si salva solo l'impronta)
CREATE TABLE IF NOT EXISTS chiave_programma (
    id INTEGER PRIMARY KEY,
    utente TEXT NOT NULL,
    nome TEXT,
    impronta TEXT NOT NULL UNIQUE,
    creata_il TEXT NOT NULL,
    usata_il TEXT,
    revocata_il TEXT
);

-- spec 010: i PC su cui gira il programma; un PC nuovo resta in attesa finché un amministratore non lo abilita
CREATE TABLE IF NOT EXISTS programma_pc (
    id INTEGER PRIMARY KEY,
    chiave_id INTEGER NOT NULL REFERENCES chiave_programma(id),
    nome_pc TEXT NOT NULL,
    utente_windows TEXT NOT NULL DEFAULT '',
    versione TEXT,
    caselle TEXT NOT NULL DEFAULT '[]',
    stato TEXT NOT NULL DEFAULT 'in_attesa' CHECK (stato IN ('in_attesa', 'abilitato', 'disabilitato')),
    primo_contatto TEXT NOT NULL,
    ultimo_contatto TEXT NOT NULL,
    contatti INTEGER NOT NULL DEFAULT 0,
    email_ricevute INTEGER NOT NULL DEFAULT 0,
    deciso_da TEXT,
    deciso_il TEXT,
    UNIQUE (chiave_id, nome_pc, utente_windows)
);

-- spec 011: richieste di verifica dei file agli RdP di un bando
CREATE TABLE IF NOT EXISTS esito_segnato (
    scheda_id INTEGER PRIMARY KEY REFERENCES scheda (id),
    esito TEXT NOT NULL CHECK (esito IN ('deserto', 'non_deserto')),
    nota TEXT,
    utente TEXT,
    quando TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS richiesta_deserto (
    id INTEGER PRIMARY KEY,
    scheda_id INTEGER NOT NULL REFERENCES scheda (id),
    codice TEXT,
    destinatari TEXT NOT NULL DEFAULT '[]',
    oggetto TEXT,
    esito TEXT NOT NULL CHECK (esito IN ('inviata', 'prova')),
    utente TEXT,
    quando TEXT NOT NULL
);

-- atti tolti a mano da un monitoraggio (richiesta dell'utente del 2026-12-11): cambio di data o altro motivo
CREATE TABLE IF NOT EXISTS atto_escluso (
    id INTEGER PRIMARY KEY,
    mese TEXT NOT NULL,
    numero_bando TEXT NOT NULL DEFAULT '',
    codice TEXT NOT NULL DEFAULT '',
    atto TEXT NOT NULL,
    protocollo TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL DEFAULT '',
    motivo TEXT NOT NULL CHECK (motivo IN ('cambio_data', 'altro')),
    nota TEXT NOT NULL DEFAULT '',
    utente TEXT,
    quando TEXT NOT NULL,
    UNIQUE (mese, numero_bando, codice, atto, protocollo, data)
);

-- errori di lettura del software segnalati a mano (richiesta dell'utente del 2026-12-09, spec 013 US9)
CREATE TABLE IF NOT EXISTS errore_lettura (
    id INTEGER PRIMARY KEY,
    numero_bando TEXT NOT NULL,
    codice TEXT NOT NULL DEFAULT '',
    atto TEXT NOT NULL DEFAULT '',
    protocollo TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL DEFAULT '',
    fonti TEXT NOT NULL DEFAULT '[]',
    cosa TEXT NOT NULL DEFAULT '[]',
    atto_corretto TEXT,
    dati_corretti INTEGER NOT NULL DEFAULT 0,
    url TEXT,
    nota TEXT NOT NULL DEFAULT '',
    letto TEXT NOT NULL DEFAULT '{}',
    utente TEXT,
    origine TEXT NOT NULL DEFAULT 'dashboard',
    quando TEXT NOT NULL,
    stato TEXT NOT NULL DEFAULT 'aperto' CHECK (stato IN ('aperto', 'risolto')),
    risolto_da TEXT,
    risolto_il TEXT
);

CREATE TABLE IF NOT EXISTS richiesta_verifica (
    id INTEGER PRIMARY KEY,
    mese TEXT NOT NULL,
    file TEXT NOT NULL CHECK (file IN ('scorrimenti', 'graduatorie')),
    chiave TEXT NOT NULL,
    destinatari TEXT NOT NULL DEFAULT '[]',
    oggetto TEXT,
    esito TEXT NOT NULL,
    messaggio TEXT,
    utente TEXT,
    quando TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profilo_coordinato (
    profilo TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    dal TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profilo_richiesta (
    id INTEGER PRIMARY KEY,
    profilo TEXT NOT NULL,
    richiedente TEXT NOT NULL,
    titolare TEXT,
    quando TEXT NOT NULL,
    stato TEXT NOT NULL DEFAULT 'aperta',
    gestita_da TEXT,
    gestita_il TEXT
);

CREATE TABLE IF NOT EXISTS segnalazione (
    id INTEGER PRIMARY KEY,
    mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese),
    chiave TEXT NOT NULL,
    atto TEXT NOT NULL,
    protocollo TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL DEFAULT '',
    rilievo TEXT NOT NULL,
    nota TEXT NOT NULL,
    email TEXT NOT NULL,
    quando TEXT NOT NULL,
    stato TEXT NOT NULL DEFAULT 'aperta' CHECK (stato IN ('aperta', 'gestita')),
    tipo TEXT NOT NULL DEFAULT 'falso_positivo',
    fonti TEXT NOT NULL DEFAULT '[]',
    gestita_da TEXT,
    gestita_il TEXT,
    UNIQUE (mese, chiave, atto, protocollo, data, rilievo, email)
);

CREATE TABLE IF NOT EXISTS avviso_scorrimento (
    id INTEGER PRIMARY KEY,
    chiave TEXT NOT NULL,
    bando_id INTEGER,
    protocollo TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL DEFAULT '',
    url_urp TEXT,
    destinatari TEXT NOT NULL DEFAULT '[]',
    cc TEXT NOT NULL DEFAULT '[]',
    esito TEXT NOT NULL CHECK (esito IN ('inviato', 'prova', 'senza_destinatari', 'errore', 'esistente')),
    messaggio TEXT,
    tentativi INTEGER NOT NULL DEFAULT 0,
    rilevato_il TEXT NOT NULL,
    quando TEXT NOT NULL,
    rilievi TEXT NOT NULL DEFAULT '[]',
    UNIQUE (chiave, protocollo, data)
);

CREATE TABLE IF NOT EXISTS avviso_scorrimento_invio (
    id INTEGER PRIMARY KEY,
    avviso_id INTEGER NOT NULL REFERENCES avviso_scorrimento(id),
    quando TEXT NOT NULL,
    evento TEXT NOT NULL CHECK (evento IN ('nuovo', 'difformita')),
    esito TEXT NOT NULL,
    destinatari TEXT NOT NULL DEFAULT '[]',
    cc TEXT NOT NULL DEFAULT '[]',
    rilievi TEXT NOT NULL DEFAULT '[]',
    messaggio TEXT
);

CREATE TABLE IF NOT EXISTS comunicazione_indirizzi (
    mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese),
    chiave TEXT NOT NULL,
    esclusi TEXT NOT NULL DEFAULT '[]',
    cc TEXT NOT NULL DEFAULT '[]',
    coordinatore INTEGER NOT NULL DEFAULT 0,
    modificata_da TEXT,
    modificata_il TEXT,
    PRIMARY KEY (mese, chiave)
);

CREATE TABLE IF NOT EXISTS attivita (
    chiave TEXT PRIMARY KEY,
    orario TEXT,
    attiva INTEGER
);

CREATE TABLE IF NOT EXISTS esecuzione (
    id INTEGER PRIMARY KEY,
    attivita TEXT NOT NULL,
    data TEXT NOT NULL,
    esito TEXT NOT NULL CHECK (esito IN ('ok', 'avviso', 'errore', 'in_corso')),
    durata_s INTEGER,
    dettaglio TEXT
);
CREATE INDEX IF NOT EXISTS idx_esecuzione ON esecuzione (attivita, id);

CREATE TABLE IF NOT EXISTS utente_accesso (
    username TEXT PRIMARY KEY,
    quando TEXT NOT NULL
);

-- Fotografia del mese alla chiusura: non cambia più se cambiano le fonti. Niente dati dei candidati.
CREATE TABLE IF NOT EXISTS monitoraggio_versione (
    mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese),
    versione INTEGER NOT NULL,
    creata_da TEXT,
    creata_il TEXT NOT NULL,
    motivo TEXT,
    PRIMARY KEY (mese, versione)
);

CREATE TABLE IF NOT EXISTS monitoraggio_riga (
    id INTEGER PRIMARY KEY,
    mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese),
    versione INTEGER NOT NULL DEFAULT 1,
    numero_bando TEXT,
    codice TEXT,
    titolo_bando TEXT,
    tipologia TEXT,
    atto TEXT NOT NULL,
    sottotipo TEXT,
    data TEXT,
    protocollo TEXT,
    sol_stato TEXT,
    sol_protocollo TEXT,
    urp_stato TEXT,
    urp_protocollo TEXT,
    segreteria_stato TEXT,
    segreteria_protocollo TEXT,
    rdp TEXT,
    note TEXT,
    difforme INTEGER NOT NULL DEFAULT 0,
    sollecito_stato TEXT,
    sollecito_autore TEXT,
    sollecito_quando TEXT
);
CREATE INDEX IF NOT EXISTS idx_monitoraggio_riga ON monitoraggio_riga (mese, difforme);

CREATE TABLE IF NOT EXISTS monitoraggio_punteggi (
    id INTEGER PRIMARY KEY,
    mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese),
    versione INTEGER NOT NULL DEFAULT 1,
    numero_bando TEXT,
    codice TEXT,
    protocollo TEXT,
    data TEXT,
    domande INTEGER,
    con_punteggi INTEGER,
    vincitori INTEGER,
    idonei INTEGER,
    scorrimento INTEGER,
    senza_protocollo INTEGER,
    esito TEXT,
    verificato_il TEXT,
    difformita TEXT
);
CREATE INDEX IF NOT EXISTS idx_monitoraggio_punteggi ON monitoraggio_punteggi (mese);

CREATE TABLE IF NOT EXISTS monitoraggio_fonte (
    mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese),
    versione INTEGER NOT NULL DEFAULT 1,
    fonte TEXT NOT NULL,
    ultima_raccolta TEXT,
    PRIMARY KEY (mese, versione, fonte)
);

-- Registro delle difformità di ogni mese: restano dopo la correzione. Niente dati dei candidati.
CREATE TABLE IF NOT EXISTS difformita (
    id INTEGER PRIMARY KEY,
    mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese),
    numero_bando TEXT,
    codice TEXT,
    titolo_bando TEXT,
    tipologia TEXT,
    atto TEXT NOT NULL,
    data TEXT,
    protocollo TEXT,
    protocolli TEXT,
    rilievi_iniziali TEXT NOT NULL,
    rilievi_attuali TEXT NOT NULL,
    stato TEXT NOT NULL CHECK (stato IN ('aperta', 'corretta', 'da_controllare')),
    prima_rilevata_il TEXT NOT NULL,
    corretta_il TEXT,
    ultimo_controllo_il TEXT
);
CREATE INDEX IF NOT EXISTS idx_difformita_mese ON difformita (mese, stato);

CREATE TABLE IF NOT EXISTS difformita_evento (
    id INTEGER PRIMARY KEY,
    difformita_id INTEGER NOT NULL REFERENCES difformita(id),
    quando TEXT NOT NULL,
    tipo TEXT NOT NULL,
    origine TEXT,
    utente TEXT,
    dettaglio TEXT
);

CREATE TABLE IF NOT EXISTS monitoraggio_evento (
    id INTEGER PRIMARY KEY,
    mese TEXT NOT NULL,
    azione TEXT NOT NULL CHECK (azione IN ('creato', 'chiuso', 'riaperto')),
    autore TEXT,
    quando TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS impostazione (
    chiave TEXT PRIMARY KEY,
    valore TEXT,
    modificata_da TEXT,
    modificata_il TEXT
);

CREATE TABLE IF NOT EXISTS sollecito (
    mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese),
    numero_bando TEXT NOT NULL,
    stato TEXT NOT NULL CHECK (stato IN ('inviata', 'inviata_a_mano')),
    autore TEXT,
    quando TEXT NOT NULL,
    destinatari TEXT,
    oggetto TEXT,
    PRIMARY KEY (mese, numero_bando)
);

CREATE TABLE IF NOT EXISTS invio_email (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('compilazione', 'sollecito')),
    mese TEXT,
    numero_bando TEXT,
    utente TEXT,
    quando TEXT NOT NULL,
    destinatari TEXT,
    oggetto TEXT,
    esito TEXT NOT NULL CHECK (esito IN ('inviata', 'prova', 'errore')),
    errore TEXT
);
"""


def testo_graduatoria_pubblica(testo: str) -> str:
    """Uniforma le diciture dei rilievi sulla graduatoria pubblica con i soli vincitori."""
    if testo.startswith("la graduatoria") and not testo.startswith("la graduatoria pubblica"):
        testo = "la graduatoria pubblica con i soli vincitori" + testo[len("la graduatoria"):]
    testo = testo.replace("graduatoria pubblica (oscurata)", "graduatoria pubblica con i soli vincitori")
    testo = testo.replace("Graduatoria pubblica (oscurata)", "Graduatoria pubblica con i soli vincitori")
    for vecchio, nuovo in (
            ("protocollo graduatoria non valorizzato su SOL (", "protocollo della graduatoria pubblica con i soli vincitori non valorizzato sui candidati su SOL ("),
            ("data protocollo graduatoria diversa su SOL (", "data del protocollo della graduatoria pubblica con i soli vincitori diversa tra allegato e candidati su SOL ("),
            ("protocollo graduatoria diverso su SOL (", "numero di protocollo della graduatoria pubblica con i soli vincitori diverso tra allegato e candidati su SOL ("),
            ("data graduatoria su SOL senza documento pubblico", "data della graduatoria pubblica con i soli vincitori su SOL senza documento pubblico"),
            ("graduatoria non allegata su SOL", "graduatoria pubblica con i soli vincitori non allegata su SOL")):
        testo = testo.replace(vecchio, nuovo)
    sottotipo = re.fullmatch(r"sottotipo diverso: file (.+), titolo (.+)", testo)
    return nota_sottotipo(*sottotipo.groups()) if sottotipo else testo


def _migra_testi_graduatoria(conn: sqlite3.Connection) -> None:
    def con_tipologie(testo: str) -> str:
        testo = testo.replace("graduatoria pubblica (oscurata)", "graduatoria pubblica con i soli vincitori")
        testo = testo.replace("Graduatoria pubblica (oscurata)", "Graduatoria pubblica con i soli vincitori")
        return testo.replace(ANCORA_SCORRIMENTI, ANCORA_SCORRIMENTI + AGGIUNTA_TIPOLOGIE, 1) if AGGIUNTA_TIPOLOGIE not in testo else testo
    for r in conn.execute("SELECT valore FROM impostazione WHERE chiave = 'email_testo' AND valore IS NOT NULL").fetchall():
        conn.execute("UPDATE impostazione SET valore = ? WHERE chiave = 'email_testo'", (con_tipologie(r["valore"]),))
    for r in conn.execute("SELECT mese, testo FROM monitoraggio_mese WHERE testo IS NOT NULL").fetchall():
        conn.execute("UPDATE monitoraggio_mese SET testo = ? WHERE mese = ?", (con_tipologie(r["testo"]), r["mese"]))
    for r in conn.execute("SELECT id, rilievi_iniziali, rilievi_attuali FROM difformita").fetchall():
        nuovi = [json.dumps([testo_graduatoria_pubblica(t) for t in json.loads(r[c])], ensure_ascii=False) for c in ("rilievi_iniziali", "rilievi_attuali")]
        conn.execute("UPDATE difformita SET rilievi_iniziali = ?, rilievi_attuali = ? WHERE id = ?", (*nuovi, r["id"]))
    for r in conn.execute("SELECT id, note FROM monitoraggio_riga WHERE note IS NOT NULL").fetchall():
        conn.execute("UPDATE monitoraggio_riga SET note = ? WHERE id = ?",
                     (json.dumps([testo_graduatoria_pubblica(t) for t in json.loads(r["note"])], ensure_ascii=False), r["id"]))
    for r in conn.execute("SELECT id, difformita FROM monitoraggio_punteggi WHERE difformita IS NOT NULL").fetchall():
        conn.execute("UPDATE monitoraggio_punteggi SET difformita = ? WHERE id = ?",
                     (json.dumps([testo_graduatoria_pubblica(t) for t in json.loads(r["difformita"])], ensure_ascii=False), r["id"]))
    for r in conn.execute("SELECT id, rilievo FROM segnalazione").fetchall():
        conn.execute("UPDATE segnalazione SET rilievo = ? WHERE id = ?", (testo_graduatoria_pubblica(r["rilievo"]), r["id"]))


def connetti() -> sqlite3.Connection:
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None: le transazioni sono aperte esplicitamente con BEGIN
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def _migra_versioni(conn: sqlite3.Connection) -> None:
    """Versione 10: le fotografie salvate con la 9 diventano la versione 1 del loro mese."""
    if "versione" not in {r[1] for r in conn.execute("PRAGMA table_info(monitoraggio_fonte)")}:
        conn.executescript("""
            BEGIN;
            ALTER TABLE monitoraggio_riga ADD COLUMN versione INTEGER NOT NULL DEFAULT 1;
            ALTER TABLE monitoraggio_punteggi ADD COLUMN versione INTEGER NOT NULL DEFAULT 1;
            CREATE TABLE monitoraggio_fonte_10 (
                mese TEXT NOT NULL REFERENCES monitoraggio_mese(mese), versione INTEGER NOT NULL DEFAULT 1,
                fonte TEXT NOT NULL, ultima_raccolta TEXT, PRIMARY KEY (mese, versione, fonte));
            INSERT INTO monitoraggio_fonte_10 (mese, versione, fonte, ultima_raccolta)
                SELECT mese, 1, fonte, ultima_raccolta FROM monitoraggio_fonte;
            DROP TABLE monitoraggio_fonte;
            ALTER TABLE monitoraggio_fonte_10 RENAME TO monitoraggio_fonte;
            INSERT OR IGNORE INTO monitoraggio_versione (mese, versione, creata_da, creata_il)
                SELECT m.mese, 1, m.chiuso_da, COALESCE(m.chiuso_il, m.creato_il) FROM monitoraggio_mese m
                WHERE EXISTS (SELECT 1 FROM monitoraggio_fonte f WHERE f.mese = m.mese);
            COMMIT;
        """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_riga_versione ON monitoraggio_riga (mese, versione)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_punteggi_versione ON monitoraggio_punteggi (mese, versione)")


def _migra_comunicazioni(conn: sqlite3.Connection) -> None:
    """Versione 12: i solleciti già segnati entrano nel registro delle comunicazioni."""
    for r in conn.execute("SELECT s.* FROM sollecito s WHERE NOT EXISTS (SELECT 1 FROM comunicazione c WHERE c.mese = s.mese "
                          "AND c.chiave = s.numero_bando)").fetchall():
        conn.execute("INSERT OR IGNORE INTO comunicazione (id, mese, chiave, numero_bando, codice, destinatari, oggetto, canale, stato, data, utente) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'inviata', ?, ?)",
                     (f"MIGRATA/{r['mese']}/{r['numero_bando']}", r["mese"], r["numero_bando"], r["numero_bando"].split(" ")[0], r["numero_bando"],
                      json.dumps([x for x in (r["destinatari"] or "").split(", ") if x]), r["oggetto"],
                      "Casella ufficio" if r["stato"] == "inviata" else "Segnata a mano", r["quando"], r["autore"]))


# riepilogo dei bandi da aggiornare ai referenti (richiesta del 2026-12-14, riepilogo_referenti.py)
SCHEMA_RIEPILOGO_REFERENTI = """
CREATE TABLE IF NOT EXISTS riepilogo_referente_invio (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL,
    email TEXT NOT NULL,
    quando TEXT NOT NULL,
    esito TEXT NOT NULL,
    bandi INTEGER NOT NULL DEFAULT 0,
    nuove INTEGER NOT NULL DEFAULT 0,
    messaggio TEXT
);
"""


def inizializza(conn: sqlite3.Connection) -> None:
    """Crea le tabelle mancanti e aggiorna la versione dello schema (le CREATE sono idempotenti)."""
    conn.executescript(SCHEMA)
    conn.executescript(SCHEMA_2)
    conn.executescript(SCHEMA_3)
    conn.executescript(SCHEMA_4)
    from . import anomalie, strutture  # struttura dai provvedimenti di scorrimento; anomalie per la segreteria (2026-12-14)
    conn.executescript(strutture.SCHEMA)
    conn.executescript(anomalie.SCHEMA)
    conn.executescript(SCHEMA_RIEPILOGO_REFERENTI)
    conn.executescript(strutture.SCHEMA_ELENCO)
    from . import conferme  # spec 014: conferme dei referenti riga per riga
    conn.executescript(conferme.SCHEMA)
    conferme.assicura_colonne(conn)
    from . import punteggi  # spec 015: candidati letti da Selezioni Online, salvati per il confronto e i file del mese
    conn.executescript(punteggi.SCHEMA_CANDIDATI)
    sql_utente = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'utente'").fetchone()[0]
    if "'supporto'" not in sql_utente:  # versioni 24, 26 e 2026-12-14: ruoli dirigente, segreteria e supporto; SQLite non cambia un CHECK, si ricrea la tabella
        email = "email" if "email" in {r[1] for r in conn.execute("PRAGMA table_info(utente)")} else "NULL"
        conn.executescript(f"""
            ALTER TABLE utente RENAME TO utente_vecchia;
            CREATE TABLE utente (
                username TEXT PRIMARY KEY,
                ruolo TEXT NOT NULL CHECK (ruolo IN ('amministratore', 'supporto', 'dirigente', 'segreteria', 'lettura')),
                email TEXT,
                aggiunto_da TEXT,
                aggiunto_il TEXT NOT NULL
            );
            INSERT INTO utente (username, ruolo, email, aggiunto_da, aggiunto_il)
                SELECT username, ruolo, {email}, aggiunto_da, aggiunto_il FROM utente_vecchia;
            DROP TABLE utente_vecchia;
        """)
    _migra_categorie_documento(conn)
    if "non_ammessi" not in {r[1] for r in conn.execute("PRAGMA table_info(punteggi_verifica)")}:  # versione 35 (spec 012)
        conn.execute("ALTER TABLE punteggi_verifica ADD COLUMN non_ammessi INTEGER")
    if "coordinatore" not in {r[1] for r in conn.execute("PRAGMA table_info(comunicazione_indirizzi)")}:  # versione 25
        conn.execute("ALTER TABLE comunicazione_indirizzi ADD COLUMN coordinatore INTEGER NOT NULL DEFAULT 0")
    colonne_mese = {r[1] for r in conn.execute("PRAGMA table_info(monitoraggio_mese)")}
    for colonna, tipo in (("stato", "TEXT NOT NULL DEFAULT 'aperto'"), ("chiuso_da", "TEXT"), ("chiuso_il", "TEXT"),  # versione 9
                          ("difformita_aggiornate_il", "TEXT"),  # versione 11
                          ("tipologie", "TEXT"), ("verifica_fonti_il", "TEXT")):  # versione 12
        if colonna not in colonne_mese:
            conn.execute(f"ALTER TABLE monitoraggio_mese ADD COLUMN {colonna} {tipo}")
    colonne_referenti = {r[1] for r in conn.execute("PRAGMA table_info(referenti_aggiornamento)")}
    for colonna in ("letti", "totale"):  # versione 14
        if colonna not in colonne_referenti:
            conn.execute(f"ALTER TABLE referenti_aggiornamento ADD COLUMN {colonna} INTEGER")
    colonne_comunicazione = {r[1] for r in conn.execute("PRAGMA table_info(comunicazione)")}
    for colonna in ("cc", "message_id"):  # versioni 17 e 21
        if colonna not in colonne_comunicazione:
            conn.execute(f"ALTER TABLE comunicazione ADD COLUMN {colonna} TEXT")
    colonne_compilato = {r[1] for r in conn.execute("PRAGMA table_info(scorrimenti_compilato)")}
    for colonna, tipo in (("fogli", "TEXT"), ("contenuto", "BLOB")):  # versione 30
        if colonna not in colonne_compilato:
            conn.execute(f"ALTER TABLE scorrimenti_compilato ADD COLUMN {colonna} {tipo}")
    colonne_mese_30 = {r[1] for r in conn.execute("PRAGMA table_info(monitoraggio_mese)")}
    for colonna in ("revisione_il", "revisione_da", "testo_revisione"):  # versione 30
        if colonna not in colonne_mese_30:
            conn.execute(f"ALTER TABLE monitoraggio_mese ADD COLUMN {colonna} TEXT")
    if "rilievi" not in {r[1] for r in conn.execute("PRAGMA table_info(avviso_scorrimento)")}:  # versione 29
        conn.execute("ALTER TABLE avviso_scorrimento ADD COLUMN rilievi TEXT NOT NULL DEFAULT '[]'")
    colonne_segnalazione = {r[1] for r in conn.execute("PRAGMA table_info(segnalazione)")}
    for colonna, tipo in (("tipo", "TEXT NOT NULL DEFAULT 'falso_positivo'"), ("fonti", "TEXT NOT NULL DEFAULT '[]'")):  # versione 28
        if colonna not in colonne_segnalazione:
            conn.execute(f"ALTER TABLE segnalazione ADD COLUMN {colonna} {tipo}")
    _migra_versioni(conn)
    _migra_comunicazioni(conn)
    riga = conn.execute("SELECT versione FROM schema_version").fetchone()
    if riga is None:
        conn.execute("INSERT INTO schema_version (versione) VALUES (?)", (SCHEMA_VERSION,))
    elif riga["versione"] < SCHEMA_VERSION:
        if riga["versione"] < 5:
            # la tabella della versione 4 conteneva solo prove: si ricrea con i nuovi conteggi
            conn.execute("DROP TABLE IF EXISTS punteggi_verifica")
            conn.executescript(SCHEMA_3)
        colonne = {r[1] for r in conn.execute("PRAGMA table_info(punteggi_verifica)")}
        for colonna, tipo in (("senza_esito", "INTEGER"), ("protocollo_diverso", "INTEGER"),  # versione 6
                              ("data_diversa", "INTEGER"), ("scorrimenti_sol", "TEXT"), ("date_candidati", "TEXT"), ("data_allegato", "TEXT")):
            if colonna not in colonne:
                conn.execute(f"ALTER TABLE punteggi_verifica ADD COLUMN {colonna} {tipo}")
        if "email" not in {r[1] for r in conn.execute("PRAGMA table_info(utente)")}:  # versione 8
            conn.execute("ALTER TABLE utente ADD COLUMN email TEXT")
        for versione, tipi in ((15, ("categorie_protette",)), (16, ("reclutamento_speciale", "comando"))):
            if riga["versione"] < versione:  # tipologie escluse dal monitoraggio mensile
                elenco = ", ".join(f"'{t}'" for t in tipi)
                fuori = (f"FROM difformita WHERE tipologia IN ({elenco}) OR numero_bando IN "
                         f"(SELECT numero_bando FROM bando WHERE tipologia IN ({elenco}))")
                conn.execute(f"DELETE FROM difformita_evento WHERE difformita_id IN (SELECT id {fuori})")
                conn.execute(f"DELETE {fuori}")
        if riga["versione"] < 21:
            _migra_testi_graduatoria(conn)
        if riga["versione"] < 23 and "id_padre" not in {r[1] for r in conn.execute("PRAGMA table_info(scheda)")}:
            conn.execute("ALTER TABLE scheda ADD COLUMN id_padre TEXT")  # il sotto-bando si lega al padre alla prossima raccolta SOL
        if riga["versione"] < 22:  # sedi nel codice di SOL ("- 06 STEMS NA"): valgono da subito, senza attendere la raccolta
            for s in conn.execute("SELECT id, codice_originale FROM scheda WHERE fonte = 'sol' AND codice_sotto IS NULL").fetchall():
                if codice_sede(s["codice_originale"]):
                    conn.execute("UPDATE scheda SET codice_sotto = ? WHERE id = ?", (codice_sede(s["codice_originale"]), s["id"]))
        if riga["versione"] < 24:  # un profilo, un coordinatore: a chi l'aveva scelto per primo
            for c in conn.execute("SELECT email, profili FROM coordinatore ORDER BY aggiunto_il, email").fetchall():
                for profilo in json.loads(c["profili"] or "[]"):
                    conn.execute("INSERT OR IGNORE INTO profilo_coordinato (profilo, email, dal) VALUES (?, ?, datetime('now'))",
                                 (profilo, c["email"]))
        if riga["versione"] < 25:  # le note sul subentro escono dal registro: non tengono più aperta la riga
            for d in conn.execute("SELECT id, rilievi_iniziali, rilievi_attuali FROM difformita").fetchall():
                iniziali, attuali = (json.loads(d[k] or "[]") for k in ("rilievi_iniziali", "rilievi_attuali"))
                restano = [[t for t in lista if not t.startswith("nota per il monitoraggio")] for lista in (iniziali, attuali)]
                if restano == [iniziali, attuali]:
                    continue
                if not restano[0] and not restano[1]:
                    conn.execute("DELETE FROM difformita_evento WHERE difformita_id = ?", (d["id"],))
                    conn.execute("DELETE FROM difformita WHERE id = ?", (d["id"],))
                else:
                    conn.execute("UPDATE difformita SET rilievi_iniziali = ?, rilievi_attuali = ? WHERE id = ?",
                                 (*(json.dumps(x, ensure_ascii=False) for x in restano), d["id"]))
        if riga["versione"] < 26:
            _migra_profili_senza_livello(conn)
        if riga["versione"] < 27:
            _migra_testi_graduatoria(conn)
        if riga["versione"] < 38:
            _riclassifica_scorrimenti(conn)
        if riga["versione"] < 40:
            _riclassifica_graduatorie_sol(conn)
        conn.execute("UPDATE schema_version SET versione = ?", (SCHEMA_VERSION,))


def _migra_categorie_documento(conn) -> None:
    """Versione 34 (spec 012): categorie «deserto» e «revocato». SQLite non cambia un CHECK: si ricrea la tabella
    con gli stessi dati, poi si riclassificano i documenti che passano a (o da) queste categorie."""
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'documento'").fetchone()[0]
    if "'deserto'" in sql:
        return
    from .classifica import classifica
    inizio = SCHEMA.index("CREATE TABLE IF NOT EXISTS documento")
    fine = SCHEMA.index("CREATE TABLE IF NOT EXISTS raccolta")
    conn.execute("ALTER TABLE documento RENAME TO documento_vecchia")
    for indice in ("idx_documento_protocollo", "idx_documento_categoria"):
        conn.execute(f"DROP INDEX IF EXISTS {indice}")
    conn.executescript(SCHEMA[inizio:fine])
    colonne = ", ".join(r[1] for r in conn.execute("PRAGMA table_info(documento_vecchia)"))
    conn.execute(f"INSERT INTO documento ({colonne}) SELECT {colonne} FROM documento_vecchia")
    conn.execute("DROP TABLE documento_vecchia")
    for d in conn.execute("SELECT id, titolo, tipo_fonte, categoria FROM documento").fetchall():
        if d["categoria"] == "bando" and d["tipo_fonte"] is None:  # documento principale della pagina URP
            continue
        cat, _, _ = classifica(d["titolo"], d["tipo_fonte"])
        if cat != d["categoria"] and cat in ("deserto", "revocato"):
            conn.execute("UPDATE documento SET categoria = ?, sottotipo = NULL, sottotipo_ordinale = NULL, sottotipo_origine = NULL "
                         "WHERE id = ?", (cat, d["id"]))


def _riclassifica_scorrimenti(conn) -> None:
    """Versione 38: scorrimenti scritti in altro modo («Graduatoria - utilizzo», «Utiizzo graduatoria», «scrrimento»)
    valgono da subito, senza aspettare la raccolta."""
    from .classifica import classifica
    for d in conn.execute("SELECT id, titolo, tipo_fonte, categoria FROM documento WHERE categoria IN ('graduatoria', 'altro')").fetchall():
        cat, sotto, ordinale = classifica(d["titolo"], d["tipo_fonte"])
        if cat == "scorrimento":
            conn.execute("UPDATE documento SET categoria = 'scorrimento', sottotipo = ?, sottotipo_ordinale = ?, sottotipo_origine = 'titolo' "
                         "WHERE id = ?", (sotto, ordinale, d["id"]))


def _riclassifica_graduatorie_sol(conn) -> None:
    """Versione 40: su Selezioni Online è graduatoria solo l'allegato nella categoria «Graduatoria» del bando di concorso
    (call_classification); gli altri allegati con «graduatoria» nel titolo si riclassificano da subito (2026-12-15)."""
    from .classifica import classifica
    for d in conn.execute("SELECT id, titolo, tipo_fonte FROM documento WHERE categoria = 'graduatoria' AND tipo_fonte IS NOT NULL "
                          "AND tipo_fonte NOT LIKE '%:call_classification'").fetchall():
        cat, sotto, ordinale = classifica(d["titolo"], d["tipo_fonte"])
        if cat != "graduatoria":
            conn.execute("UPDATE documento SET categoria = ?, sottotipo = ?, sottotipo_ordinale = ?, sottotipo_origine = ? WHERE id = ?",
                         (cat, sotto, ordinale, "titolo" if sotto else None, d["id"]))


def _migra_profili_senza_livello(conn) -> None:
    """I profili scelti con il livello di Selezioni Online diventano il profilo senza livello; se due coordinatori avevano
    due livelli dello stesso profilo, lo tiene chi l'aveva scelto per primo."""
    from .profili import famiglia
    righe = conn.execute("SELECT profilo, email, dal FROM profilo_coordinato ORDER BY dal, email").fetchall()
    conn.execute("DELETE FROM profilo_coordinato")
    for r in righe:
        conn.execute("INSERT OR IGNORE INTO profilo_coordinato (profilo, email, dal) VALUES (?, ?, ?)",
                     (famiglia(r["profilo"]) or r["profilo"], r["email"], r["dal"]))
    for r in conn.execute("SELECT id, profilo FROM profilo_richiesta").fetchall():
        conn.execute("UPDATE profilo_richiesta SET profilo = ? WHERE id = ?", (famiglia(r["profilo"]) or r["profilo"], r["id"]))
    titolari = {r["profilo"]: r["email"] for r in conn.execute("SELECT profilo, email FROM profilo_coordinato")}
    for r in conn.execute("SELECT id, profilo, richiedente FROM profilo_richiesta WHERE stato = 'aperta' ORDER BY id").fetchall():
        if titolari.get(r["profilo"]) == r["richiedente"]:  # ora ha già il profilo
            conn.execute("UPDATE profilo_richiesta SET stato = 'accolta', gestita_il = datetime('now') WHERE id = ?", (r["id"],))
