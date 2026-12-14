"""La struttura di assegnazione di chi è assunto con uno scorrimento, letta dal provvedimento su URP.

Scelta dell'utente del 2026-12-14: la colonna «STRUTTURA RICHIEDENTE» dei file compilati si riempie dal PDF del
provvedimento di reclutamento, scritta sempre allo stesso modo: «Nome della struttura (SIGLA) - sede di Città».
Il file della segreteria non ha la struttura e Selezioni Online ha solo quella del bando, che con uno scorrimento è spesso
un'altra. Nel dispositivo del provvedimento c'è un punto per persona («2 – La Sig.ra … sarà assunta … presso …»): la
persona si riconosce dalle parole del suo nome nel punto. Se non si riconosce, la cella resta vuota e lo si segnala
nei controlli prima di scaricare.

I nominativi letti dal PDF non si salvano: si salva solo la chiave del nome (verifica_file.nome_chiave), mai nei log.
"""
import io
import json
import logging
import re
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone

from . import verifica_file
from .normalizza import protocollo as norm_protocollo

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS struttura_provvedimento (
    url TEXT PRIMARY KEY,
    letto_il TEXT NOT NULL,
    esito TEXT NOT NULL,
    assegnazioni TEXT NOT NULL DEFAULT '[]'
);
"""

_INTESTAZIONE = re.compile(r"DIREZIONE CENTRALE RISORSE UMANE\s+UFFICIO RECLUTAMENTO DEL PERSONALE", re.I)
_DISPONE = re.compile(r"d\s?i\s?s\s?p\s?o\s?n\s?e\b|\bDISPONE\b|\bdecreta\b", re.I)
_PUNTO = re.compile(r"(?:^|[;.:]\s*|\s)(?:Art\.?\s*[–—-]?\s*\d{1,2}\s*[–—-]?|\d{1,2}\s*[–—-])\s+(?=[A-Za-zÀ-ÿ])")
_PRESSO = re.compile(r"\bpresso\s+(?:dell[’']|della\s+|del\s+)?", re.I)
_CNR = re.compile(r",?\s*(?:del|Del|DEL)\s+(?:Consiglio\s+Nazionale\s+delle\s+Ricerche|CNR)\b,?", re.I)
_ARTICOLO = re.compile(r"^(?:l[’']|la\s+|il\s+|lo\s+|i\s+|gli\s+)", re.I)
_SEDE = re.compile(r"[,(–—-]?\s*\b(?:con\s+)?sede\s+(?:principale\s+|secondaria\s+|legale\s+)?(?:di\s+|a\s+|in\s+)?"
                   r"(?P<citta>[A-ZÀ-Ú][\wÀ-ÿ’']*(?:\s+(?:[A-ZÀ-Ú][\wÀ-ÿ’']*|di|del|sul|sulla|in|a))*?)"
                   r"(?:\s*\((?P<prov>[A-Z]{2})\))?\s*(?=$|[,;.)–—-]|\s+(?:del|con|e)\b)", re.I)
_SIGLA = re.compile(r"\(\s*((?:CNR-)?[A-Za-z][A-Za-z0-9-]{1,11})\s*\)")
_ASSUNTO = re.compile(r"\bassunt[oaie]\b", re.I)
_STACCO = re.compile(r"\s+[–—-]\s+")
# parole che chiudono la frase dell'assegnazione
_FINE = re.compile(r";|(?<![\s“\"«][A-Z])\.\s+(?=[A-Z0-9])|,\s*(?:con\s+(?:decorrenza|contratto|il\s+trattamento)|a\s+decorrere|previo|nel\s+profilo|profilo)\b", re.I)


def assicura_schema(conn) -> None:
    conn.executescript(SCHEMA)


def _pulisci(testo: str) -> str:
    return re.sub(r"\s+", " ", _INTESTAZIONE.sub(" ", testo or "")).strip()


def _capitalizza(testo: str) -> str:
    """«ISTITUTO DI GENETICA MOLECOLARE» -> «Istituto di Genetica Molecolare»; il resto resta com'è scritto."""
    if sum(c.isupper() for c in testo) < 0.7 * max(1, sum(c.isalpha() for c in testo)):
        return testo
    minuscole = {"di", "del", "della", "delle", "dei", "degli", "per", "e", "ed", "la", "il", "lo", "le", "sul", "sulla", "sulle", "in", "a"}
    parole = testo.lower().split(" ")
    return " ".join(p if (i and p in minuscole) else p[:1].upper() + p[1:] for i, p in enumerate(parole))


def struttura(clausola: str) -> str | None:
    """Dalla frase dopo «presso» la struttura scritta sempre allo stesso modo: «Nome (SIGLA) - sede di Città».
    «l’Istituto di Ricerca sulle Acque (IRSA) – sede Bari, del Consiglio Nazionale delle Ricerche»
        -> «Istituto di Ricerca sulle Acque (IRSA) - sede di Bari»
    «l’Unità Controllo di Gestione – DG – Roma, del Consiglio Nazionale delle Ricerche»
        -> «Unità Controllo di Gestione (DG) - sede di Roma»"""
    t = _pulisci(clausola)
    t = re.split(_FINE, t, maxsplit=1)[0]
    t = re.sub(r"^CNR\s*[-–]\s*", "", t)
    citta = None
    m = _SEDE.search(t)
    if m:
        citta = m["citta"].strip() + (f" ({m['prov']})" if m["prov"] else "")
        t = (t[:m.start()] + " " + t[m.end():]).strip()
    t = _CNR.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip(" ,;.–—-")
    t = _ARTICOLO.sub("", t)
    sigla = None
    s = _SIGLA.search(t)
    if s:
        sigla = s[1]
        resto = t[s.end():].strip(" ,–—-")
        t = t[:s.start()].strip(" ,–—-")
        if not citta and resto and re.fullmatch(r"[A-ZÀ-Ú][\wÀ-ÿ’' ]*(?:\s*\([A-Z]{2}\))?", resto):
            citta = resto
        elif resto and not citta:
            t = f"{t} {resto}".strip()
    pezzi = [p.strip(" ,") for p in _STACCO.split(t) if p.strip(" ,")]
    if len(pezzi) > 1:
        # «Ufficio … – DG – Roma», «DCSR - Ufficio Facility Management», «DG - Segreteria Particolare del Presidente»
        sigle = [p for p in pezzi if re.fullmatch(r"[A-Z]{2,6}", p)]
        if not sigla and sigle:
            sigla = sigle[0]
            pezzi = [p for p in pezzi if p != sigla]
        if not citta and len(pezzi) > 1 and re.fullmatch(r"[A-ZÀ-Ú][a-zà-ÿ’']+(?:\s+[A-ZÀ-Ú][a-zà-ÿ’']+)?(?:\s*\([A-Z]{2}\))?", pezzi[-1]):
            citta = pezzi.pop()
        t = " - ".join(pezzi)
    t = _ARTICOLO.sub("", t).strip(" ,–—-")
    if not t and not sigla:
        return None
    nome = _capitalizza(t) if t else sigla
    if nome and nome[0].islower():
        nome = nome[0].upper() + nome[1:]
    testo = f"{nome} ({sigla})" if sigla and t else nome
    return f"{testo} - sede di {_capitalizza(citta)}" if citta else testo


def _parole(testo: str) -> set[str]:
    t = "".join(c for c in unicodedata.normalize("NFKD", testo or "") if not unicodedata.combining(c))
    return set(re.findall(r"[a-z]+", re.sub(r"[^A-Za-z]+", " ", t).lower()))


def assegnazioni(testo: str) -> list[dict]:
    """I punti del dispositivo che assegnano una persona a una struttura: [{"parole": set, "struttura": str}].
    «parole» sono le parole del punto prima di «sarà assunto», dove c'è il nome; servono solo a riconoscere la persona."""
    t = _pulisci(testo)
    dispone = list(_DISPONE.finditer(t))
    corpo = t[dispone[-1].end():] if dispone else t
    inizi = [m.start() for m in _PUNTO.finditer(corpo)]
    punti = [corpo[a:b] for a, b in zip(inizi, inizi[1:] + [len(corpo)])] or [corpo]
    if any(_ASSUNTO.search(p) for p in punti):  # il punto 1 può citare la struttura del bando
        punti = [p for p in punti if _ASSUNTO.search(p)]
    esito = []
    for p in punti:
        m = _PRESSO.search(p)
        if not m:
            continue
        s = struttura(p[m.end():])
        if not s:
            continue
        persona = re.split(r"\bsar[àa]\s+assunt|\b[èe]\s+assunt|\bassunt[oa]\s+presso", p, maxsplit=1)[0]
        esito.append({"parole": sorted(_parole(persona)), "struttura": s})
    return esito


def per_persona(assegnati: list[dict], nominativo: str) -> str | None:
    """La struttura della persona: il punto con tutte le parole del suo nome; se il provvedimento assegna tutti alla
    stessa struttura (o c'è un solo punto) quella. None se non si capisce."""
    chiave = set(verifica_file.nome_chiave(nominativo).split())
    if not assegnati:
        return None
    trovati = {a["struttura"] for a in assegnati if chiave and chiave <= set(a["parole"])}
    if len(trovati) == 1:
        return trovati.pop()
    if not trovati and len({a["struttura"] for a in assegnati}) == 1:
        return assegnati[0]["struttura"]
    return None


def _testo_pdf(dati: bytes) -> str | None:
    try:
        from pdfminer.high_level import extract_text
        return extract_text(io.BytesIO(dati)) or ""
    except Exception:
        return None


def _da_riprovare(r) -> bool:
    """Un PDF non scaricato (rete, sito fermo) si riprova dopo un'ora; uno letto o senza testo no."""
    if r["esito"] != "non_scaricabile":
        return False
    return datetime.now(timezone.utc) - datetime.fromisoformat(r["letto_il"]) > timedelta(hours=1)


def leggi(conn, url: str, scarica=None) -> list[dict] | None:
    """Le assegnazioni del provvedimento all'indirizzo `url`, lette una volta e poi dal database. None se non leggibile."""
    assicura_schema(conn)
    r = conn.execute("SELECT esito, letto_il, assegnazioni FROM struttura_provvedimento WHERE url = ?", (url,)).fetchone()
    if r and not _da_riprovare(r):
        return json.loads(r["assegnazioni"]) if r["esito"] == "letto" else None
    if scarica is None:
        from .accessibilita import _download_pdf as scarica
    dati = scarica(url)
    testo = _testo_pdf(dati) if dati else None
    if testo is None or len(testo.strip()) < 200:
        esito, trovate = ("non_scaricabile" if not dati else "senza_testo"), []
    else:
        esito, trovate = "letto", assegnazioni(testo)
    ora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute("INSERT OR REPLACE INTO struttura_provvedimento (url, letto_il, esito, assegnazioni) VALUES (?, ?, ?, ?)",
                 (url, ora, esito, json.dumps(trovate)))
    conn.commit()
    if esito != "letto":
        log.info("Provvedimento non leggibile per la struttura (%s): %s", esito, url)
        return None
    return trovate


def salvate(conn, url: str) -> tuple[str | None, list[dict] | None]:
    """Come è andata la lettura del provvedimento e le assegnazioni: (None, None) se non è ancora stato letto."""
    assicura_schema(conn)
    r = conn.execute("SELECT esito, assegnazioni FROM struttura_provvedimento WHERE url = ?", (url,)).fetchone()
    if not r:
        return None, None
    return r["esito"], (json.loads(r["assegnazioni"]) if r["esito"] == "letto" else None)


def provvedimenti(conn) -> dict[str, list[str]]:
    """Per protocollo, i PDF su URP dei provvedimenti di scorrimento e delle loro rettifiche."""
    esito: dict[str, list[str]] = {}
    for d in conn.execute("SELECT DISTINCT d.protocollo, d.url FROM documento d JOIN scheda s ON s.id = d.scheda_id "
                          "WHERE s.fonte = 'urp' AND d.presente = 1 AND d.url IS NOT NULL AND d.protocollo IS NOT NULL "
                          "AND d.categoria IN ('scorrimento', 'rettifica') AND lower(COALESCE(d.titolo, '')) NOT LIKE '%annullat%'"):
        esito.setdefault(norm_protocollo(str(d["protocollo"])), []).append(d["url"])
    return esito


def della_persona(conn, urls: list[str], nominativo: str | None) -> tuple[str | None, str | None]:
    """(struttura, problema) di una persona dai provvedimenti del suo atto, letti solo dal database.
    problema è «da_leggere» se un PDF non è ancora stato letto."""
    if not urls:
        return None, "provvedimento non trovato su URP: struttura richiedente vuota"
    tutte, da_leggere_ancora, illeggibili = [], False, False
    for url in urls:
        esito, lista = salvate(conn, url)
        if esito is None:
            da_leggere_ancora = True
        elif lista is None:
            illeggibili = True
        else:
            tutte += lista
    s = per_persona(tutte, nominativo or "") if tutte else None
    if s:
        return s, None
    if da_leggere_ancora:
        return None, "da_leggere"
    if illeggibili and not tutte:
        return None, "provvedimento su URP senza testo leggibile: struttura richiedente vuota"
    return None, "struttura richiedente non riconosciuta nel provvedimento: cella vuota"


_in_corso = threading.Lock()


def leggi_in_background(urls) -> bool:
    """Legge i provvedimenti mancanti in un thread (per la pagina del monitoraggio): False se una lettura è già in corso."""
    urls = list(dict.fromkeys(u for u in urls if u))
    if not urls or not _in_corso.acquire(blocking=False):
        return False

    def lavora():
        from . import db
        conn = db.connetti()
        try:
            for url in urls:
                try:
                    leggi(conn, url)
                except Exception:
                    log.exception("Lettura della struttura dal provvedimento non riuscita")
        finally:
            conn.close()
            _in_corso.release()

    threading.Thread(target=lavora, name="strutture-provvedimenti", daemon=True).start()
    return True


def da_leggere(conn, dal: str) -> list[str]:
    """I PDF dei provvedimenti di scorrimento su URP dal giorno `dal` non ancora letti."""
    assicura_schema(conn)
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT d.url FROM documento d JOIN scheda s ON s.id = d.scheda_id "
        "WHERE s.fonte = 'urp' AND d.categoria = 'scorrimento' AND d.presente = 1 AND d.url IS NOT NULL "
        "AND COALESCE(d.data_protocollo, d.prima_rilevazione) >= ? "
        "AND d.url NOT IN (SELECT url FROM struttura_provvedimento WHERE esito != 'non_scaricabile')", (dal,))]


def aggiorna(conn, dal: str, scarica=None) -> int:
    """Legge i provvedimenti di scorrimento nuovi (dopo la raccolta URP). Ritorna quanti ne ha letti."""
    letti = 0
    for url in da_leggere(conn, dal):
        try:
            leggi(conn, url, scarica)
            letti += 1
        except Exception:
            log.exception("Lettura della struttura dal provvedimento non riuscita")
    return letti


# ------------------------------------------------------------------ elenco delle strutture (spec 014, D6)
# Decisione dell'utente del 2026-12-14: la lista da cui il referente sceglie la sede deve essere completa. Si compone
# dall'elenco ufficiale degli istituti CNR (www.cnr.it: nome e sigla; dalla pagina di ogni istituto la città della sede
# principale e le sedi secondarie) e dalle strutture lette dai provvedimenti (uffici dell'amministrazione centrale, Aree
# della ricerca, Dipartimenti), tutte nella forma «Nome (SIGLA) - sede di Città».

SCHEMA_ELENCO = """
CREATE TABLE IF NOT EXISTS struttura_cnr (
    sigla TEXT NOT NULL,
    nome TEXT NOT NULL,
    citta TEXT NOT NULL DEFAULT '',
    tipo TEXT NOT NULL,
    url TEXT,
    aggiornata_il TEXT NOT NULL,
    PRIMARY KEY (sigla, citta)
);
"""
SITO_CNR = "https://www.cnr.it"
GIORNI_ELENCO = 30


_sessione = None


def _pagina(url: str) -> str | None:
    """Una pagina di www.cnr.it. Il sito usa una chiave Diffie-Hellman corta che Python rifiuta (DH_KEY_TOO_SMALL): solo per
    questo sito si abbassa il livello di sicurezza dei cifrari; il certificato si verifica comunque."""
    global _sessione
    import ssl
    import requests
    from requests.adapters import HTTPAdapter
    from . import config

    class _Adattatore(HTTPAdapter):
        def init_poolmanager(self, *a, **k):
            contesto = ssl.create_default_context()
            contesto.set_ciphers("DEFAULT:@SECLEVEL=1")
            k["ssl_context"] = contesto
            return super().init_poolmanager(*a, **k)
    if _sessione is None:
        _sessione = requests.Session()
        _sessione.mount(SITO_CNR, _Adattatore())
        _sessione.headers["User-Agent"] = config.USER_AGENT
    for tentativo in range(2):
        try:
            time.sleep(0.3 + tentativo * 2)  # gentili con il sito
            r = _sessione.get(url, timeout=30)
            r.raise_for_status()
            return r.text
        except Exception:
            continue
    return None


def leggi_istituti(scarica=None) -> list[dict]:
    """Gli istituti dal sito CNR con la sede principale e le sedi secondarie: [{sigla, nome, citta, tipo, url}]."""
    from bs4 import BeautifulSoup
    scarica = scarica or _pagina
    elenco_html = scarica(f"{SITO_CNR}/it/istituti")
    if not elenco_html:
        return []
    trovati = []
    for a in BeautifulSoup(elenco_html, "html.parser").find_all("a", href=True):
        testo = " ".join(a.get_text(" ", strip=True).split())
        m = re.fullmatch(r"(.+?)\s*\(([A-Za-z][A-Za-z0-9-]{1,11})\)", testo)
        if not m or "/istituto/" not in a["href"]:
            continue
        nome, sigla = m[1].strip(), m[2]
        url = a["href"] if a["href"].startswith("http") else SITO_CNR + a["href"]
        pagina = scarica(url)
        citta, secondarie = "", []
        if pagina:
            p = BeautifulSoup(pagina, "html.parser")
            info = p.find(lambda t: t.name in ("h3", "h2") and t.get_text(strip=True) == "Informazioni")
            blocco = " ".join(info.find_next("p").get_text(" ", strip=True).split()) if info and info.find_next("p") else ""
            mc = re.search(r"\b\d{5}\s+([A-ZÀ-Ú][\wÀ-ÿ'’ .-]*?)\s*(?:\(|Telefono|$)", blocco)
            citta = mc[1].strip() if mc else ""
            titolo = p.find(lambda t: t.name in ("h3", "h2") and t.get_text(strip=True) == "Sedi secondarie")
            if titolo and titolo.find_next("ul"):
                for li in titolo.find_next("ul").find_all("a"):
                    s = re.sub(r"^\s*Sede secondaria\s+(?:di|a)\s+", "", li.get_text(" ", strip=True), flags=re.I).strip()
                    if s:
                        secondarie.append(s)
        trovati.append({"sigla": sigla, "nome": nome, "citta": citta, "tipo": "istituto", "url": url})
        trovati += [{"sigla": sigla, "nome": nome, "citta": s, "tipo": "sede secondaria", "url": url} for s in secondarie]
    return trovati


def aggiorna_elenco_cnr(conn, scarica=None, forza: bool = False) -> int:
    """Aggiorna l'elenco ufficiale una volta al mese (dopo la raccolta URP). Ritorna quante voci ha salvato."""
    conn.executescript(SCHEMA_ELENCO)
    ultimo = conn.execute("SELECT MAX(aggiornata_il) FROM struttura_cnr").fetchone()[0]
    if not forza and ultimo and datetime.now(timezone.utc) - datetime.fromisoformat(ultimo) < timedelta(days=GIORNI_ELENCO):
        return 0
    voci = leggi_istituti(scarica)
    if len({v["sigla"] for v in voci}) < 20:  # pagina cambiata o sito non raggiungibile: si tiene l'elenco che c'è
        log.info("Elenco degli istituti CNR non letto: resta quello salvato")
        return 0
    ora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute("DELETE FROM struttura_cnr")
    conn.executemany("INSERT OR IGNORE INTO struttura_cnr (sigla, nome, citta, tipo, url, aggiornata_il) VALUES (?, ?, ?, ?, ?, ?)",
                     [(v["sigla"], v["nome"], v["citta"], v["tipo"], v["url"], ora) for v in voci])
    return len(voci)


def _forma(nome: str, sigla: str | None, citta: str | None) -> str:
    testo = f"{nome[:1].upper()}{nome[1:]} ({sigla})" if sigla else nome
    return f"{testo} - sede di {citta}" if citta else testo


def elenco(conn) -> list[str]:
    """Tutte le strutture tra cui scegliere, senza doppioni, in ordine alfabetico."""
    conn.executescript(SCHEMA_ELENCO)
    assicura_schema(conn)
    voci = [_forma(r["nome"], r["sigla"], r["citta"]) for r in conn.execute("SELECT * FROM struttura_cnr")]
    for r in conn.execute("SELECT assegnazioni FROM struttura_provvedimento WHERE esito = 'letto'"):
        voci += [a["struttura"] for a in json.loads(r["assegnazioni"] or "[]")]
    unici: dict[str, str] = {}
    for v in voci:
        unici.setdefault(" ".join(v.lower().split()), v)
    return sorted(unici.values(), key=str.lower)
