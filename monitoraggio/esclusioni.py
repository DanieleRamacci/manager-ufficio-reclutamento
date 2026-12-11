"""Atti tolti a mano da un monitoraggio (richiesta dell'utente del 2026-12-11).

Esempio: un documento caricato con data di novembre, poi ritirato perché sbagliato e registrato nel file della segreteria con
un altro mese, resta nel monitoraggio di novembre finché una fonte lo riporta. L'amministratore lo esclude da quel
monitoraggio indicando il motivo (cambio di data o altro): l'atto resta visibile, segnato come escluso da chi e quando, ma
non conta più (difformità, comunicazioni, verifica dei file, totali) e si può reinserire.
"""
from datetime import datetime, timezone

MOTIVI = {"cambio_data": "Non considerare: cambio di data", "altro": "Non considerare: altro motivo"}
NOTA_MAX = 500


def chiave(r: dict) -> tuple:
    return tuple(str(r.get(k) or "") for k in ("numero_bando", "codice", "atto", "protocollo", "data"))


def del_mese(conn, mese: str) -> dict[tuple, dict]:
    return {chiave(dict(r)): {"id": r["id"], "motivo": r["motivo"], "testo_motivo": MOTIVI[r["motivo"]], "nota": r["nota"],
                              "utente": r["utente"], "quando": r["quando"]}
            for r in conn.execute("SELECT * FROM atto_escluso WHERE mese = ?", (mese,))}


def segna(righe: list[dict], esclusi: dict[tuple, dict]) -> None:
    """Segna le righe escluse: non sono difformità e non si comunicano."""
    for r in righe if esclusi else ():
        e = esclusi.get(chiave(r))
        if e:
            r.update(escluso=e, difforme=False, incompleto=False, protocollo_diverso=False)


def escludi(conn, mese: str, dati: dict, utente: str | None) -> dict:
    from .comunicazioni import contiene_dati_candidati  # qui: comunicazioni importa questo modulo
    motivo = str(dati.get("motivo") or "")
    nota = str(dati.get("nota") or "").strip()
    if motivo not in MOTIVI:
        raise ValueError("Scegli il motivo: cambio di data o altro")
    if motivo == "altro" and not nota:
        raise ValueError("Scrivi il motivo")
    if len(nota) > NOTA_MAX:
        raise ValueError(f"La nota può avere al massimo {NOTA_MAX} caratteri")
    if contiene_dati_candidati(nota):
        raise ValueError("Il testo sembra contenere un codice fiscale: toglilo e riprova")
    if not str(dati.get("atto") or ""):
        raise ValueError("Atto non indicato")
    valori = chiave(dati)
    conn.execute("INSERT INTO atto_escluso (mese, numero_bando, codice, atto, protocollo, data, motivo, nota, utente, quando) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (mese, numero_bando, codice, atto, protocollo, data) DO UPDATE SET "
                 "motivo = excluded.motivo, nota = excluded.nota, utente = excluded.utente, quando = excluded.quando",
                 (mese, *valori, motivo, nota, utente, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
    return {"ok": True}


def reinserisci(conn, mese: str, id_esclusione: int) -> bool:
    return conn.execute("DELETE FROM atto_escluso WHERE mese = ? AND id = ?", (mese, id_esclusione)).rowcount > 0
