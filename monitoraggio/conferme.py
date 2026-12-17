"""Conferma dei referenti, riga per riga, sui file del monitoraggio (spec 014, decisioni dell'utente del 2026-12-14).

Gli RdP vedono i file che si inviano (gli stessi che si scaricano) come tabelle e confermano le righe dei loro bandi con un
pulsante: accanto alla riga compare chi l'ha confermata e quando. Qualunque RdP del bando può confermare (l'ufficio non sa
chi tra loro ha seguito l'atto). Niente email e niente anomalie: chi non conferma corregge i dati su Selezioni Online.
L'unico dato che il referente corregge qui è la sede di assegnazione degli scorrimenti (viene dal PDF del provvedimento,
non da Selezioni Online): la sede scelta dalla lista o scritta a mano vale nel file scaricato.

Graduatorie e bandi pubblicati hanno lo stato, «allineato» o le anomalie del confronto delle fonti (gli stessi controlli di
«Da controllare prima di scaricare»): per l'ufficio basta questo. L'RdP conferma ogni graduatoria dei suoi bandi (protocollo,
numero e nomi dei candidati) e ogni scorrimento, dicendo se è uno scorrimento o un subentro; oppure segnala che manca
qualcosa, con una nota che vede l'ufficio (decisioni dell'utente del 2026-12-14). I bandi pubblicati non si confermano.

Una conferma vale finché la riga resta la stessa (impronta dei suoi dati); nelle graduatorie una conferma per graduatoria,
sulla sua prima riga. Fuori dai propri bandi il referente vede le righe senza i dati personali.
"""
import hashlib
import json
import re
import time
from datetime import date, datetime, timezone

from . import excel_compilati, mensile, strutture, utenti, verifica_file
from .normalizza import numero_bando as norm_numero_bando
from .normalizza import protocollo as norm_protocollo

SCHEMA = """
CREATE TABLE IF NOT EXISTS conferma_riga (
    id INTEGER PRIMARY KEY,
    mese TEXT NOT NULL,
    file TEXT NOT NULL,
    chiave TEXT NOT NULL,
    impronta TEXT NOT NULL,
    numero_bando TEXT,
    email TEXT NOT NULL,
    nome TEXT,
    quando TEXT NOT NULL,
    sede TEXT,
    sede_origine TEXT,
    annullata_il TEXT
);
CREATE INDEX IF NOT EXISTS idx_conferma_riga ON conferma_riga (mese, file, chiave);
"""
# richiesta del 2026-12-14: l'RdP dice se è scorrimento o subentro e può segnalare che manca qualcosa (con una nota)
COLONNE_AGGIUNTE = (("esito", "TEXT NOT NULL DEFAULT 'confermata'"), ("tipologia", "TEXT"), ("nota", "TEXT"),
                    # richiesta del 2026-12-14: anche un altro RdP dello stesso bando può annullare; resta scritto chi l'ha fatto
                    ("annullata_da", "TEXT"))
ESITI = ("confermata", "manca")
TIPOLOGIE = ("scorrimento", "subentro")


def assicura_colonne(conn) -> None:
    presenti = {r["name"] for r in conn.execute("PRAGMA table_info(conferma_riga)")}
    for nome, tipo in COLONNE_AGGIUNTE:
        if nome not in presenti:
            conn.execute(f"ALTER TABLE conferma_riga ADD COLUMN {nome} {tipo}")
FILE = ("scorrimenti", "graduatorie")
PERSONALI = {"NOMINATIVI SCORRIMENTI", "Username", "Cognome", "Nome", "Data di nascita", "Codice Fiscale", "Email", "Email PEC"}
PUNTEGGI_CANDIDATO = {"Totale Punteggi", "Graduatoria", "Note"}  # con i personali, nascosti al supporto monitoraggio (2026-12-17)
FOGLI_BANDI = ("Bandi pubblicati", "Mobilità pubblicate")
ORIGINI_SEDE = ("pdf", "lista", "mano")
_cache: dict = {}
DURATA_CACHE = 90  # secondi: la vista dei referenti non rigenera i file a ogni pagina


def _adesso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _testo(v) -> str:
    if isinstance(v, (datetime, date)):
        return v.strftime("%d/%m/%Y")
    return "" if v is None else " ".join(str(v).split())


def _impronta(valori) -> str:
    return hashlib.sha1(json.dumps([_testo(v) for v in valori], ensure_ascii=False).encode()).hexdigest()[:16]


def _protocollo_di(testo) -> str:
    t = _testo(testo).split(" ")[0]
    return norm_protocollo(t) if t else ""


def chiave_scorrimento(codice, protocollo_testo, persona) -> str:
    return f"s|{norm_numero_bando(_testo(codice)) or _testo(codice)}|{_protocollo_di(protocollo_testo)}|{verifica_file.nome_chiave(persona)}"


def _indice(intestazioni: list, nome: str) -> int | None:
    return intestazioni.index(nome) if nome in intestazioni else None


def _meta_foglio(nome: str, foglio: dict) -> list[dict | None]:
    """Chiave, impronta e bando di ogni riga del foglio; None per le righe di totale e per il riepilogo."""
    h, righe = foglio["intestazioni"], foglio["righe"]
    if nome == "Riepilogo" or not righe:
        return [None] * len(righe)
    meta: list[dict | None] = []
    if "NOMINATIVI SCORRIMENTI" in h:  # scorrimenti: una conferma per persona
        i_b, i_p, i_r, i_s = (_indice(h, x) for x in ("BANDO SU CUI SCORRERE", "NOMINATIVI SCORRIMENTI", "PROVVEDIMENTO RECLUTAMENTO", "STRUTTURA RICHIEDENTE"))
        for r in righe:
            if _testo(r[0]).upper().startswith("TOTALE") or not _testo(r[i_b]):
                meta.append(None)
                continue
            i_t = _indice(h, "TIPOLOGIA")
            tipologia = _testo(r[i_t]).lower() if i_t is not None else ""
            meta.append({"chiave": chiave_scorrimento(r[i_b], r[i_r], r[i_p]), "numero_bando": norm_numero_bando(_testo(r[i_b])),
                         "impronta": _impronta([v for j, v in enumerate(r) if j != i_s]), "prima": True, "sede": _testo(r[i_s]) or None,
                         "codice": _testo(r[i_b]), "atto": _testo(r[i_r]), "persona": _testo(r[i_p]),
                         "tipologia_file": "subentro" if ("subentro" in tipologia or "rinuncia" in tipologia) else "scorrimento"})
        return meta
    i_b = _indice(h, "Codice bando")
    if i_b is None:
        return [None] * len(righe)
    if nome in FOGLI_BANDI:  # bandi pubblicati: una conferma per riga
        i_p = _indice(h, "Protocollo")
        return [{"chiave": f"b|{_testo(r[i_b])}|{_protocollo_di(r[i_p]) if i_p is not None else ''}", "numero_bando": norm_numero_bando(_testo(r[i_b])),
                 "impronta": _impronta(r), "prima": True, "codice": _testo(r[i_b])} for r in righe]
    i_p = _indice(h, "Numero Protocollo Graduatoria")  # graduatorie: una conferma per graduatoria, sulla prima riga del blocco
    chiavi = [f"g|{norm_numero_bando(_testo(r[i_b])) or _testo(r[i_b])}|{_protocollo_di(r[i_p]) if i_p is not None else ''}" for r in righe]
    blocchi: dict[str, list] = {}
    for c, r in zip(chiavi, righe):
        blocchi.setdefault(c, []).append(r)
    viste = set()
    i_d = _indice(h, "Data Protocollo Graduatoria")
    for c, r in zip(chiavi, righe):
        meta.append({"chiave": c, "numero_bando": norm_numero_bando(_testo(r[i_b])), "impronta": _impronta(blocchi[c]), "prima": c not in viste,
                     "righe_blocco": len(blocchi[c]), "codice": _testo(r[i_b]), "atto": " del ".join(x for x in (
                         _protocollo_di(r[i_p]) if i_p is not None else "", _testo(r[i_d]) if i_d is not None else "") if x)})
        viste.add(c)
    return meta


def valide(conn, mese: str) -> dict[tuple, dict]:
    """L'ultima conferma non annullata per (file, chiave)."""
    esito = {}
    for r in conn.execute("SELECT * FROM conferma_riga WHERE mese = ? AND annullata_il IS NULL ORDER BY id", (mese,)):
        esito[(r["file"], r["chiave"])] = dict(r)
    return esito


def sedi_confermate(conn, mese: str) -> dict[str, dict]:
    """Per chiave della riga di scorrimento, la sede scelta o scritta dal referente: vale nel file scaricato."""
    return {k[1]: c for k, c in valide(conn, mese).items() if k[0] == "scorrimenti" and c["sede"] and c["sede_origine"] in ("lista", "mano")}


def codice_chiave(codice) -> str:
    """Il codice del bando (con la tematica) senza maiuscole, spazi e punteggiatura, per riconoscerlo nei file."""
    return re.sub(r"[^0-9a-z]+", "", _testo(codice).lower())


class Rdp:
    """Gli RdP per codice completo del bando (numero e tematica): un bando con più tematiche (es. 367.500) ha RdP diversi
    per tematica e conferma solo l'RdP della tematica della riga (decisione dell'utente del 2026-12-14: «dipende dal nome
    completo»). Senza codice riconosciuto nessun referente conferma; solo se il bando ha un solo codice su SOL vale quello."""

    def __init__(self, conn):
        self.per_codice: dict[str, list[dict]] = {}
        self.codice: dict[str, str] = {}  # chiave del codice -> codice com'è su SOL
        self.codici: dict[str, set[str]] = {}  # numero del bando -> chiavi dei suoi codici su SOL
        for r in conn.execute("SELECT DISTINCT s.numero_bando, s.codice_originale FROM scheda s WHERE s.fonte = 'sol' AND s.codice_originale IS NOT NULL"):
            self.codici.setdefault(r["numero_bando"], set()).add(codice_chiave(r["codice_originale"]))
        for r in conn.execute("SELECT DISTINCT s.codice_originale, r.nome, r.cognome, lower(trim(r.email)) AS email FROM referente r "
                              "JOIN scheda s ON s.id = r.scheda_id WHERE r.attivo = 1 AND s.fonte = 'sol' AND r.email IS NOT NULL ORDER BY r.cognome"):
            k = codice_chiave(r["codice_originale"])
            self.codice.setdefault(k, _testo(r["codice_originale"]))
            persone = self.per_codice.setdefault(k, [])
            if r["email"] not in {p["email"] for p in persone}:
                persone.append({"nome": f"{r['nome'] or ''} {r['cognome'] or ''}".strip() or r["email"], "email": r["email"]})

    def chiave_di(self, codice, numero_bando) -> str | None:
        k = codice_chiave(codice)
        if k in self.codici.get(numero_bando, set()) or k in self.per_codice:
            return k
        unici = self.codici.get(numero_bando, set())
        if len(unici) == 1:
            return next(iter(unici))
        # lo stesso codice scritto più corto o più lungo (es. senza il titolo della tematica): vale se è uno solo
        simili = [c for c in unici if k and (c.startswith(k) or k.startswith(c))]
        return simili[0] if len(simili) == 1 else None

    def della_riga(self, codice, numero_bando) -> list[dict]:
        k = self.chiave_di(codice, numero_bando)
        return self.per_codice.get(k, []) if k else []

    def miei(self, emails: set[str]) -> dict[str, str]:
        """I codici (chiave -> codice) di cui uno degli indirizzi è RdP."""
        return {k: self.codice[k] for k, persone in self.per_codice.items() if emails & {p["email"] for p in persone}}


def codice_della_mancanza(chiave: str) -> str:
    """«m|codice|quando» -> codice."""
    return chiave[2:].rsplit("|", 1)[0]


def _file_compilati(conn, m: dict, fresco: bool) -> dict:
    chiave = m["mese"]
    salvato = _cache.get(chiave)
    if not fresco and salvato and time.monotonic() - salvato[0] < DURATA_CACHE:
        return json.loads(salvato[1])
    dati = excel_compilati.file_del_mese(conn, m, excel_compilati.numeri_mobilita(conn, m), strutture.leggi_in_background)
    _cache[chiave] = (time.monotonic(), json.dumps(dati, default=str))
    return json.loads(_cache[chiave][1])


def svuota_cache(mese: str | None = None) -> None:
    if mese:
        _cache.pop(mese, None)
    else:
        _cache.clear()


def _anomalie_per_riga(controlli: list[dict]) -> dict[tuple, list[str]]:
    """I controlli di graduatorie e bandi per (numero bando, protocollo) e per numero bando (se ce n'è uno solo)."""
    per: dict[tuple, list[str]] = {}
    per_bando: dict[str, list[list[str]]] = {}
    for c in controlli:
        nb = norm_numero_bando(_testo(c.get("codice"))) or _testo(c.get("codice"))
        per.setdefault((nb, norm_protocollo(_testo(c.get("protocollo")))), []).extend(c["problemi"])
        per_bando.setdefault(nb, []).append(c["problemi"])
    for nb, liste in per_bando.items():
        if len(liste) == 1:
            per[(nb, None)] = liste[0]
    return per


def vista(conn, m: dict, emails: set[str] | None, fresco: bool = False) -> dict:
    """I due file con lo stato delle conferme. `emails` None: vede tutto (ufficio, dirigenti); altrimenti il referente,
    che conferma le righe degli scorrimenti dei bandi di cui è RdP e vede i dati personali solo nei suoi bandi.
    Graduatorie e bandi non si confermano: hanno `anomalie` (vuoto = allineato)."""
    dati = _file_compilati(conn, m, fresco)
    confermate = valide(conn, m["mese"])
    rdp = Rdp(conn)
    miei = None if emails is None else rdp.miei(emails)
    annullate = ultime_annullate(conn, m["mese"])
    conteggi = {"righe": 0, "confermate": 0, "mie": 0, "mie_confermate": 0, "graduatorie": 0, "graduatorie_allineate": 0}
    proprie = emails or set()
    anomalie = _anomalie_per_riga(dati["controlli"]["graduatorie"])
    for tipo in FILE:
        for foglio in dati["file"][tipo]["fogli"]:
            meta = _meta_foglio(foglio["nome"], foglio)
            personali = [j for j, x in enumerate(foglio["intestazioni"]) if x in PERSONALI]
            for j, (riga, x) in enumerate(zip(foglio["righe"], meta)):
                if x is None:
                    continue
                c = confermate.get((tipo, x["chiave"]))
                # una segnalazione («manca qualcosa») vale finché non c'è una conferma; una conferma finché la riga non cambia
                valida = c and (c["esito"] == "manca" or c["impronta"] == x["impronta"])
                x["conferma"] = ({**{k: c[k] for k in ("nome", "quando", "sede", "sede_origine", "esito", "tipologia", "nota")},
                                  "mia": c["email"] in proprie} if valida else None)
                if x["conferma"] and tipo == "scorrimenti" and c["tipologia"]:
                    x["conferma"]["tipologia_diversa"] = c["tipologia"] != x.get("tipologia_file")
                suoi = rdp.della_riga(x.get("codice"), x["numero_bando"])
                x["rdp"] = [p["nome"] for p in suoi]
                x["mia"] = miei is not None and bool(proprie & {p["email"] for p in suoi})
                a = annullate.get((tipo, x["chiave"])) if not x["conferma"] else None
                # l'ultima conferma annullata, e da chi: la vedono gli altri RdP del bando (richiesta del 2026-12-14)
                x["annullata"] = {"nome": a["nome"], "da": a["annullata_da"], "il": a["annullata_il"]} if a else None
                bandi = foglio["nome"] in FOGLI_BANDI
                x["puo"] = x["mia"] and not bandi  # scorrimenti e graduatorie dei suoi bandi; i bandi pubblicati no
                if tipo == "graduatorie":
                    prot = x["chiave"].rsplit("|", 1)[-1]
                    testi = anomalie.get((x["numero_bando"], prot)) or anomalie.get((x["numero_bando"], None)) or []
                    x["n_anomalie"] = len(testi)
                    x["anomalie"] = testi if miei is None or x["mia"] else []  # possono avere nominativi: solo sui propri bandi
                    if x["prima"]:
                        conteggi["graduatorie"] += 1
                        conteggi["graduatorie_allineate"] += not testi
                if x["prima"] and not bandi:
                    conteggi["righe"] += 1
                    conteggi["confermate"] += bool(x["conferma"] and x["conferma"]["esito"] == "confermata")
                    conteggi["segnalate"] = conteggi.get("segnalate", 0) + bool(x["conferma"] and x["conferma"]["esito"] == "manca")
                    conteggi["mie"] += x["puo"]
                    conteggi["mie_confermate"] += bool(x["puo"] and x["conferma"])
                conteggi["mie_da_confermare"] = conteggi.get("mie_da_confermare", 0) + bool(x["prima"] and x["puo"] and not x["conferma"])
                if miei is not None and not x["mia"]:  # fuori dai suoi bandi: niente dati personali
                    x["persona"] = "•••" if x.get("persona") else x.get("persona")
                    if x["conferma"]:
                        x["conferma"]["nota"] = None
                    for k in personali:
                        if riga[k] not in (None, ""):
                            riga[k] = "•••"
            foglio["meta"] = meta
    conteggi.setdefault("segnalate", 0)
    conteggi.setdefault("mie_da_confermare", 0)
    risposta = {"file": dati["file"], "conteggi_conferme": conteggi, "conteggi": dati["conteggi"]}
    if emails is None:
        risposta["controlli"] = dati["controlli"]
    risposta["mancanti"] = mancanti(conn, m["mese"], emails, rdp)
    if miei is not None:
        risposta["miei_codici"] = sorted(miei.values())  # per «manca un atto»: si sceglie il codice completo
    return risposta


def ultime_annullate(conn, mese: str) -> dict[tuple, dict]:
    """Per (file, chiave), l'ultima conferma annullata."""
    return {(r["file"], r["chiave"]): dict(r) for r in conn.execute(
        "SELECT * FROM conferma_riga WHERE mese = ? AND annullata_il IS NOT NULL ORDER BY annullata_il, id", (mese,))}


def mancanti(conn, mese: str, emails: set[str] | None = None, rdp: "Rdp | None" = None) -> list[dict]:
    """Le segnalazioni «manca qualcosa» di un atto intero (uno scorrimento o una graduatoria che nel file non c'è), per codice
    completo del bando. `emails` None: tutte (ufficio); altrimenti quelle dei codici di cui è RdP."""
    rdp = rdp or Rdp(conn)
    esito = []
    for r in conn.execute("SELECT * FROM conferma_riga WHERE mese = ? AND chiave LIKE 'm|%' AND annullata_il IS NULL ORDER BY id", (mese,)):
        codice = codice_della_mancanza(r["chiave"])
        if emails is not None and not emails & {p["email"] for p in rdp.della_riga(codice, r["numero_bando"])}:
            continue
        esito.append({**{k: r[k] for k in ("id", "file", "numero_bando", "nome", "quando", "nota")}, "codice": codice,
                      "mia": bool(emails and r["email"] in emails)})
    return esito


def _riga_della_chiave(conn, m: dict, tipo: str, chiave: str) -> dict | None:
    for foglio in _file_compilati(conn, m, False)["file"][tipo]["fogli"]:
        for x in _meta_foglio(foglio["nome"], foglio):
            if x and x["chiave"] == chiave and x["prima"]:
                return {**x, "bandi": foglio["nome"] in FOGLI_BANDI}
    return None


def nome_di(conn, email: str, utente: str | None = None) -> str:
    r = conn.execute("SELECT nome, cognome FROM referente WHERE lower(trim(email)) = ? AND (nome IS NOT NULL OR cognome IS NOT NULL) LIMIT 1",
                     (email,)).fetchone()
    if r:
        return f"{r['nome'] or ''} {r['cognome'] or ''}".strip()
    return utenti.nome_leggibile(utente or email)


def conferma(conn, m: dict, emails: set[str], dati: dict, utente: str | None = None) -> dict:
    """Conferma una riga (scorrimento: con la tipologia e la sede; graduatoria: tutto il blocco) o segnala che manca qualcosa
    (esito «manca», con una nota; chiave «m|numero bando» se manca del tutto un atto). Solo un RdP del bando, a monitoraggio aperto."""
    if m["stato"] != "aperto":
        raise PermissionError("Il monitoraggio è chiuso: le conferme non si possono più cambiare")
    tipo, chiave = dati.get("file"), str(dati.get("chiave") or "")
    if tipo not in FILE or not chiave:
        raise ValueError("Riga non indicata")
    esito = dati.get("esito") or "confermata"
    if esito not in ESITI:
        raise ValueError("Esito non valido")
    nota = " ".join(str(dati.get("nota") or "").split())[:1000] or None
    if esito == "manca" and not nota:
        raise ValueError("Scrivi che cosa manca o non torna")
    if chiave.startswith("m|"):  # manca del tutto uno scorrimento o una graduatoria: «m|codice completo del bando»
        codice = _testo(chiave[2:])
        x = {"numero_bando": norm_numero_bando(codice) or codice, "codice": codice, "impronta": "", "prima": True}
        chiave, esito = f"m|{codice}|{_adesso()}", "manca"
    else:
        x = _riga_della_chiave(conn, m, tipo, chiave)
    if not x:
        raise LookupError("La riga non c'è più nel file: ricarica la pagina")
    if x.get("bandi"):
        raise PermissionError("I bandi pubblicati non si confermano")
    persone = Rdp(conn).della_riga(x.get("codice"), x["numero_bando"])
    email = next((p["email"] for p in persone if p["email"] in emails), None)
    if not email:
        raise PermissionError("Puoi confermare solo le righe dei bandi (codice e tematica) di cui sei RdP")
    tipologia = None
    if tipo == "scorrimenti" and esito == "confermata" and not chiave.startswith("m|"):
        tipologia = dati.get("tipologia") or x.get("tipologia_file")
        if tipologia not in TIPOLOGIE:
            raise ValueError("Indica se è uno scorrimento o un subentro")
    sede, origine = None, None
    if tipo == "scorrimenti" and esito == "confermata" and not chiave.startswith("m|"):
        origine = dati.get("sede_origine") or "pdf"
        if origine not in ORIGINI_SEDE:
            raise ValueError("Origine della sede non valida")
        sede = " ".join(str(dati.get("sede") or "").split())[:300] if origine != "pdf" else x.get("sede")
        if origine != "pdf" and not sede:
            raise ValueError("Scegli o scrivi la sede di assegnazione")
        if origine == "mano":  # scritta uguale a una della lista: si usa quella della lista
            uguale = next((s for s in strutture.elenco(conn) if s.lower() == sede.lower()), None)
            if uguale:
                sede, origine = uguale, "lista"
    conn.execute("INSERT INTO conferma_riga (mese, file, chiave, impronta, numero_bando, email, nome, quando, sede, sede_origine, esito, tipologia, nota) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (m["mese"], tipo, chiave, x["impronta"], x["numero_bando"], email, nome_di(conn, email, utente), _adesso(), sede, origine,
                  esito, tipologia, nota))
    if origine in ("lista", "mano"):
        svuota_cache(m["mese"])  # la sede cambia il file
    return {"ok": True}


def annulla(conn, m: dict, emails: set[str], dati: dict, utente: str | None = None) -> bool:
    """Annulla una conferma o una segnalazione: la propria o quella di un altro RdP dello stesso bando (resta scritto chi)."""
    if m["stato"] != "aperto":
        raise PermissionError("Il monitoraggio è chiuso")
    if dati.get("id"):  # una segnalazione «manca qualcosa» del bando
        r = conn.execute("SELECT * FROM conferma_riga WHERE id = ? AND mese = ? AND annullata_il IS NULL", (int(dati["id"]), m["mese"])).fetchone()
        c = dict(r) if r else None
    else:
        c = valide(conn, m["mese"]).get((dati.get("file"), str(dati.get("chiave") or "")))
    if not c:
        raise PermissionError("Non c'è niente da annullare")
    if c["email"] in emails:
        email = c["email"]
    else:  # un altro RdP dello stesso codice del bando (numero e tematica)
        if c["chiave"].startswith("m|"):
            codice = codice_della_mancanza(c["chiave"])
        else:
            x = _riga_della_chiave(conn, m, c["file"], c["chiave"])
            codice = x.get("codice") if x else None
        persone = Rdp(conn).della_riga(codice, c["numero_bando"]) if codice else []
        email = next((p["email"] for p in persone if p["email"] in emails), None)
        if not email:
            raise PermissionError("Puoi annullare solo le conferme dei bandi di cui sei RdP")
    conn.execute("UPDATE conferma_riga SET annullata_il = ?, annullata_da = ? WHERE id = ?", (_adesso(), nome_di(conn, email, utente), c["id"]))
    if c["sede_origine"] in ("lista", "mano"):
        svuota_cache(m["mese"])
    return True


def nascondi_candidati(dati: dict) -> dict:
    """La vista dei file per il supporto monitoraggio: nelle graduatorie restano esito, protocolli e date (2026-12-17)."""
    for foglio in dati["file"]["graduatorie"]["fogli"]:
        nascoste = [j for j, h in enumerate(foglio["intestazioni"]) if h in PERSONALI | PUNTEGGI_CANDIDATO]
        if foglio["nome"] in FOGLI_BANDI or "Cognome" not in foglio["intestazioni"]:
            continue
        for riga in foglio["righe"]:
            for j in nascoste:
                if riga[j] not in (None, ""):
                    riga[j] = "•••"
    return dati


def leggi_mese(conn, mese: str) -> dict | None:
    return mensile.leggi(conn, mese) if mensile.mese_valido(mese) else None
