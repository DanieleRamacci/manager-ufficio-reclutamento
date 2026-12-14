"""Anomalie segnalate alla segreteria su un bando (richiesta dell'utente del 2026-12-14).

Chi lavora sul monitoraggio (amministratore o supporto monitoraggio) segna che in un bando c'è qualcosa che non va, con
una nota. L'anomalia compare in una tabella che vedono sia chi l'ha segnalata sia la segreteria. Chi la sistema la
segna come risolta, con una risposta. Resta traccia di chi l'ha scritta e chi l'ha chiusa, e quando.
"""
from datetime import datetime, timezone

from .normalizza import numero_bando as norm_numero_bando

SCHEMA = """
CREATE TABLE IF NOT EXISTS anomalia (
    id INTEGER PRIMARY KEY,
    numero_bando TEXT NOT NULL,
    codice TEXT,
    mese TEXT,
    atto TEXT,
    protocollo TEXT,
    nota TEXT NOT NULL,
    creata_da TEXT,
    creata_il TEXT NOT NULL,
    stato TEXT NOT NULL DEFAULT 'aperta' CHECK (stato IN ('aperta', 'risolta')),
    risposta TEXT,
    risolta_da TEXT,
    risolta_il TEXT
);
CREATE INDEX IF NOT EXISTS idx_anomalia_bando ON anomalia (numero_bando, stato);
"""


def _adesso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _testo(valore, massimo: int) -> str | None:
    t = " ".join(str(valore or "").split()) if valore is not None else ""
    return t[:massimo] or None


def crea(conn, dati: dict, autore: str | None) -> int:
    numero = norm_numero_bando(str(dati.get("numero_bando") or dati.get("codice") or ""))
    nota = (str(dati.get("nota") or "")).strip()[:2000]
    if not numero:
        raise ValueError("Indica il bando (es. 367.500)")
    if not nota:
        raise ValueError("Scrivi cosa non va")
    cur = conn.execute("INSERT INTO anomalia (numero_bando, codice, mese, atto, protocollo, nota, creata_da, creata_il) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (numero, _testo(dati.get("codice"), 200), _testo(dati.get("mese"), 7), _testo(dati.get("atto"), 40),
                        _testo(dati.get("protocollo"), 40), nota, autore, _adesso()))
    return cur.lastrowid


def elenco(conn, stato: str | None = None, mese: str | None = None, bandi: set[str] | None = None) -> list[dict]:
    """Le anomalie, le aperte prima e le più recenti in alto. `mese`: quelle del monitoraggio del mese o, se aperte, dei suoi bandi."""
    righe = [dict(r) for r in conn.execute("SELECT * FROM anomalia ORDER BY stato = 'risolta', id DESC")]
    if stato:
        righe = [r for r in righe if r["stato"] == stato]
    if mese:
        righe = [r for r in righe if r["mese"] == mese or (r["stato"] == "aperta" and bandi is not None and r["numero_bando"] in bandi)]
    return righe


def aggiorna(conn, id_anomalia: int, dati: dict, autore: str | None) -> bool:
    """Risolve (con una risposta) o riapre un'anomalia."""
    stato = dati.get("stato")
    if stato == "risolta":
        n = conn.execute("UPDATE anomalia SET stato = 'risolta', risposta = ?, risolta_da = ?, risolta_il = ? WHERE id = ?",
                         ((str(dati.get("risposta") or "")).strip()[:2000] or None, autore, _adesso(), id_anomalia)).rowcount
    elif stato == "aperta":
        n = conn.execute("UPDATE anomalia SET stato = 'aperta', risolta_da = NULL, risolta_il = NULL WHERE id = ?", (id_anomalia,)).rowcount
    else:
        raise ValueError("Stato non valido")
    return bool(n)


def aperte(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM anomalia WHERE stato = 'aperta'").fetchone()[0]
