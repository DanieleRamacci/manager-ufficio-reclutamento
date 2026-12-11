"""Verifica del file scorrimenti compilato dai colleghi e ricaricato dall'amministratore.

Decisione dell'utente del 2026-11-11: un subentro non è una difformità del monitoraggio; va solo indicato nel file
scorrimenti, e lo si controlla quando il file compilato viene ricaricato.
Spec 011 (scelta dell'utente del 2026-11-18): la verifica parte da ciò che risulta nel monitoraggio e controlla che ci
sia tutto, anche un intero foglio del gruppo di concorsi; confronta i nominativi con il file della segreteria. I
nominativi si leggono e restano nel database del monitoraggio, visibili solo agli amministratori e mai nei log.

I colleghi scrivono le cose a modo loro (nel file di agosto 2026 «subentro» stava nella colonna della struttura e il
bando era «367614» o «367.434 Codice 13 Roma»), quindi il subentro si cerca in tutta la riga e il bando anche senza punto.
Nel file c'è una riga per nominativo: le righe dello stesso bando e degli stessi protocolli formano un solo scorrimento.
"""
import io
import json
import re
from datetime import datetime, timezone

import openpyxl

from . import verifica_file
from .normalizza import codice_sotto, data_iso, norm_space, numero_bando, protocollo

_SUBENTRO = re.compile(r"subentr|rinunci", re.I)
_CESSAZIONE = re.compile(r"cessaz|6\s*mesi|sei\s*mesi", re.I)
_PROTOCOLLO = re.compile(r"(?<![\d/.-])0*(\d{5,7})(?![\d/.-])")


class FileNonValido(ValueError):
    pass


def _testo(valore) -> str:
    return norm_space(str(valore)) if valore is not None else ""


def _numero(valore) -> str | None:
    if isinstance(valore, (int, float)) and 100000 <= int(valore) <= 999999:
        cifre = str(int(valore))
        return f"{cifre[:3]}.{cifre[3:]}"
    testo = _testo(valore)
    m = re.match(r"^(\d{3})(\d{3})\b", testo)
    return numero_bando(testo) or (f"{m[1]}.{m[2]}" if m else None)


def tipo_di(testo: str | None) -> str | None:
    """La tipologia scritta nel file: subentro, cessazione dopo i 6 mesi, scorrimento; None se vuota.
    Regola dell'utente (2026-11-19): uno scorrimento per rinuncia è un subentro («Scorrimento per rinuncia vincitrice»)."""
    if not testo or not testo.strip():
        return None
    return "subentro" if _SUBENTRO.search(testo) else "cessazione" if _CESSAZIONE.search(testo) else "scorrimento"


def _protocolli_testo(valore) -> list[str]:
    """I protocolli scritti in una cella: «461293 DEL 28/10/2026», «prot. n. 426499 del 7 ottobre», «Protocollo 429837/2026»."""
    testo = re.sub(r"(\d{5,7})/(\d{4})\b", r"\1 ", _testo(valore))  # il numero seguito dall'anno è un protocollo
    return sorted({protocollo(p) for p in _PROTOCOLLO.findall(testo)})


def leggi_file(contenuto: bytes) -> dict:
    """Le righe compilate di tutti i fogli e i nomi dei fogli (anche vuoti)."""
    try:
        wb = openpyxl.load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
    except Exception as e:
        raise FileNonValido("Il file non è un Excel leggibile") from e
    voci, fogli = [], []
    for ws in wb.worksheets:
        colonne = None
        for n, valori in enumerate(ws.iter_rows(values_only=True), start=1):
            valori = valori or ()
            if colonne is None:
                testi = [_testo(v).upper() for v in valori]
                if any("BANDO" in t and "SCORRERE" in t for t in testi):
                    colonne = {t: i for i, t in enumerate(testi) if t}
                    fogli.append(ws.title)
                continue

            def prendi(nome, colonne=colonne, valori=valori):
                return next((valori[i] for t, i in colonne.items() if nome in t and i < len(valori)), None)

            bando = prendi("BANDO")
            if bando in (None, "") or "TOTALE" in _testo(bando).upper():  # anche i subtotali «CODICE 13 ROMA TOTALE»
                continue
            leggibili = [_testo(valori[i]) for t, i in colonne.items() if "NOMINATIV" not in t and i < len(valori)]
            # due provvedimenti: quello del DG (può valere per più sedi) e quello di reclutamento, che identifica lo scorrimento
            dg, rec = (_protocolli_testo(prendi(x)) for x in ("PROVVEDIMENTO DG", "PROVVEDIMENTO RECLUTAMENTO"))
            posizioni = prendi("POSIZION")
            voci.append({"foglio": ws.title, "riga": n, "bando": _testo(bando), "numero_bando": _numero(bando), "sede": codice_sotto(_testo(bando)),
                         "protocolli": sorted(set(dg) | set(rec)), "protocolli_dg": dg, "protocolli_rec": rec,
                         "tipologia": _testo(prendi("TIPOLOGIA")), "subentro": any(_SUBENTRO.search(t) for t in leggibili),
                         "nominativi": verifica_file.dividi_nominativi(prendi("NOMINATIV")),
                         "data": data_iso(prendi("DATA SCORR")) if prendi("DATA SCORR") not in (None, "") else None,
                         "struttura": _testo(prendi("STRUTTURA")), "prot_richiesta": _testo(prendi("RICHIESTA")), "dg": _testo(prendi("PROVVEDIMENTO DG")),
                         "posizioni": int(posizioni) if isinstance(posizioni, (int, float)) or str(posizioni or "").strip().isdigit() else None})
    wb.close()
    if not voci:
        raise FileNonValido("Nel file non c'è nessuna riga compilata sotto «BANDO SU CUI SCORRERE»")
    return {"voci": voci, "fogli": fogli}


def leggi(contenuto: bytes) -> list[dict]:
    return leggi_file(contenuto)["voci"]


def salva(conn, mese: str, nome_file: str | None, voci: list[dict], utente: str | None,
          fogli: list[str] | None = None, contenuto: bytes | None = None) -> None:
    conn.execute("INSERT INTO scorrimenti_compilato (mese, nome_file, caricato_da, caricato_il, voci, fogli, contenuto) VALUES (?, ?, ?, ?, ?, ?, ?) "
                 "ON CONFLICT(mese) DO UPDATE SET nome_file = excluded.nome_file, caricato_da = excluded.caricato_da, "
                 "caricato_il = excluded.caricato_il, voci = excluded.voci, fogli = excluded.fogli, contenuto = excluded.contenuto",
                 (mese, nome_file, utente, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), json.dumps(voci, ensure_ascii=False),
                  json.dumps(fogli) if fogli is not None else None, contenuto))


def caricato(conn, mese: str) -> dict | None:
    r = conn.execute("SELECT mese, nome_file, caricato_da, caricato_il, voci, fogli FROM scorrimenti_compilato WHERE mese = ?", (mese,)).fetchone()
    return {**dict(r), "voci": json.loads(r["voci"]), "fogli": json.loads(r["fogli"]) if r["fogli"] else None} if r else None


def contenuto_file(conn, mese: str) -> tuple[str, bytes] | None:
    r = conn.execute("SELECT nome_file, contenuto FROM scorrimenti_compilato WHERE mese = ?", (mese,)).fetchone()
    return (r["nome_file"], r["contenuto"]) if r and r["contenuto"] else None


def _protocolli_riga(riga: dict) -> set[str]:
    return {str(p) for p in (riga.get("protocollo"), *(c.get("protocollo") for c in (riga.get("fonti") or {}).values())) if p}


def _blocchi(voci: list[dict]) -> list[dict]:
    """Uno scorrimento del file: le righe dello stesso bando, foglio e sede con lo stesso protocollo di reclutamento (una riga per
    nominativo). Il provvedimento del DG può valere per più sedi: una riga che ha solo quello si aggancia allo scorrimento della
    stessa sede con lo stesso DG ed è incompleta (es. ottobre 2026, Firenze riga 31). Righe senza protocolli: un blocco per sede."""
    blocchi: list[dict] = []

    def nuovo(v, base):
        b = {"_base": base, "numero_bando": v.get("numero_bando"), "bando": v["bando"], "foglio": v["foglio"], "rec": set(), "dg": set(),
             "indici": [], "righe": [], "tipologie": [], "nominativi": [], "posizioni": None, "subentro": False, "_righe": [], "date": []}
        blocchi.append(b)
        return b

    def aggiungi(b, i, v):
        b["rec"] |= set(v.get("protocolli_rec") or [])
        b["dg"] |= set(v.get("protocolli_dg") or [])
        b["indici"].append(i)
        b["righe"].append(v["riga"])
        b["_righe"].append(v)
        if v.get("tipologia"):
            b["tipologie"].append(v["tipologia"])
        b["nominativi"] += v.get("nominativi") or []
        if v.get("data") and v["data"] not in b["date"]:
            b["date"].append(v["data"])
        if v.get("posizioni") is not None:
            b["posizioni"] = (b["posizioni"] or 0) + v["posizioni"]
        b["subentro"] = b["subentro"] or bool(v.get("subentro"))

    base_di = lambda v: (v.get("numero_bando") or v["bando"], v["foglio"], v.get("sede"))  # noqa: E731
    rec_di = lambda v: set(v.get("protocolli_rec", v.get("protocolli")) or [])  # noqa: E731  (voci salvate prima della spec 011)
    for i, v in enumerate(voci):  # prima le righe con il protocollo di reclutamento
        rec = rec_di(v)
        if rec:
            b = next((b for b in blocchi if b["_base"] == base_di(v) and b["rec"] & rec), None) or nuovo(v, base_di(v))
            aggiungi(b, i, v)
    for i, v in enumerate(voci):  # poi le altre: con il solo DG si agganciano alla stessa sede, altrimenti fanno blocco da sole
        if rec_di(v):
            continue
        dg = set(v.get("protocolli_dg") or [])
        b = next((b for b in blocchi if b["_base"] == base_di(v) and dg and b["dg"] & dg), None) \
            or next((b for b in blocchi if b["_base"] == base_di(v) and not b["rec"] and b["dg"] == dg), None) or nuovo(v, base_di(v))
        aggiungi(b, i, v)
    for b in blocchi:
        b["protocolli"] = sorted(b["rec"] | b["dg"])
        b["righe"].sort()
        con_tipologia = any(r.get("tipologia") for r in b["_righe"])
        b["incomplete"] = []
        for r in sorted(b["_righe"], key=lambda r: r["riga"]):
            manca_rec = sorted(b["rec"] - set(r.get("protocolli_rec") or []))
            cosa = ([f"il protocollo del provvedimento di reclutamento {', '.join(manca_rec)}"] if manca_rec else []) + \
                   (["la tipologia"] if con_tipologia and not r.get("tipologia") else [])
            if len(b["_righe"]) > 1 and cosa and "protocolli_rec" in r:
                b["incomplete"].append(f"{b['foglio']}, riga {r['riga']}: manca {' e '.join(cosa)}, che le altre righe dello scorrimento hanno")
        for k in ("_righe", "rec", "dg"):
            del b[k]
    return blocchi


def _dove(b: dict) -> str:
    righe = b["righe"]
    return f"{b['foglio']}, riga {righe[0]}" if len(righe) == 1 else f"{b['foglio']}, righe {righe[0]}–{righe[-1]}"


TIPOLOGIE = {"scorrimento": "Scorrimenti", "subentro": "Subentri", "cessazione": "Cessazione dopo i 6 mesi", "non indicata": "Tipologia non indicata"}


def _tipologia_attesa(r: dict, seg: list[dict] | None) -> str:
    """La tipologia che risulta a noi: dal file della segreteria, altrimenti dal subentro atteso."""
    tipi = {verifica_file_tipo(p) for p in seg or [] if verifica_file_tipo(p)}
    if len(tipi) == 1:
        return tipi.pop()
    return "subentro" if r.get("sottotipo") == "subentro" or r.get("subentro_atteso") else "scorrimento"


def confronta(righe: list[dict], voci: list[dict], fogli: list[str] | None = None, persone: dict | None = None,
              profili_bandi: tuple[dict, dict] | None = None, sol: dict | None = None) -> dict:
    """Ogni scorrimento del monitoraggio con il suo blocco del file, e ogni blocco del file senza uno scorrimento.
    `fogli`: i fogli del file (per dire quale gruppo manca); `persone`: i nominativi della segreteria per (bando, protocollo);
    `sol`: gli assunti da scorrimento su Selezioni Online per protocollo (estrazione «Punteggi»), che danno i nomi veri.
    Ogni voce ha `gravi` (mancanze) e `minori` (nomi scritti diversi, foglio, bando scritto male, dati SOL non aggiornati)."""
    blocchi = _blocchi(voci)
    usati: set[int] = set()
    gruppi_file = {verifica_file.gruppo_di_foglio(f) for f in (fogli if fogli is not None else {v["foglio"] for v in voci})}
    atti, mancano_fogli = [], {}
    altrove_file: dict[str, list] = {}  # dove compare ogni persona nel file, per dire «è sotto un altro bando»
    for b in blocchi:
        for n in b["nominativi"]:
            altrove_file.setdefault(verifica_file.nome_chiave(n), []).append(
                ((b["numero_bando"], tuple(b["protocolli"])), f"{b['bando']}" + (f" (prot. {', '.join(b['protocolli'])})" if b["protocolli"] else "")))
    altrove_seg = verifica_file.dove_in_segreteria(persone)
    for r in righe:
        if r["atto"] != "scorrimento":
            continue
        gruppo = verifica_file.gruppo_della_riga(r, profili_bandi) if profili_bandi else None
        prot = _protocolli_riga(r)
        stessi = [i for i, b in enumerate(blocchi) if b["numero_bando"] and b["numero_bando"] == r.get("numero_bando")]
        per_protocollo = [i for i in stessi if prot & set(blocchi[i]["protocolli"])]
        # un blocco senza protocollo vale per un solo scorrimento: quelli in più dello stesso bando risultano mancanti
        senza_protocollo = [i for i in stessi if not blocchi[i]["protocolli"] and i not in usati][:1]
        trovati = per_protocollo or senza_protocollo
        gravi, minori = [], []
        if not trovati:  # bando scritto male nel file («36.434» per «367.434»): vale il protocollo, e lo si segnala
            trovati = [i for i, b in enumerate(blocchi) if i not in usati and prot & set(b["protocolli"])]
            if trovati:
                minori.append(f"nel file il bando è scritto «{blocchi[trovati[0]]['bando']}»")
        seg = [p for pr in prot for p in (persone or {}).get((r.get("numero_bando"), pr), [])] or None
        # protocollo diverso (scelta dell'utente: va bene): stesso bando e stesse persone; vale anche per una parte delle persone
        chiavi_seg = {p["chiave"] for p in seg or []}
        stesse_persone = [i for i in stessi if i not in usati and i not in trovati and blocchi[i]["protocolli"]
                          and chiavi_seg & {verifica_file.nome_chiave(n) for n in blocchi[i]["nominativi"]}]
        if stesse_persone:
            altri = sorted({p for i in stesse_persone for p in blocchi[i]["protocolli"]})
            n_altre = len({verifica_file.nome_chiave(n) for i in stesse_persone for n in blocchi[i]["nominativi"]} & chiavi_seg)
            minori.append(f"protocollo diverso: nel file {', '.join(altri)}, nel monitoraggio {r.get('protocollo')}"
                          + (f" ({n_altre} {'persona' if n_altre == 1 else 'persone'})" if trovati else ""))
            trovati = trovati + stesse_persone
        usati.update(trovati)
        tipologia = "; ".join(dict.fromkeys(t for i in trovati for t in blocchi[i]["tipologie"]))
        subentro_indicato = any(blocchi[i]["subentro"] for i in trovati)
        attesa = _tipologia_attesa(r, seg)
        nel_file = [{"nominativo": n} for i in trovati for n in blocchi[i]["nominativi"]]
        sol_persone = [p for pr in prot for p in (sol or {}).get(pr, [])]
        if not trovati:
            gravi.append("manca nel file scorrimenti")
            if gruppo and gruppo != verifica_file.ALTRO and gruppo not in gruppi_file:
                gravi.append(f"nel file manca il foglio {gruppo}")
                mancano_fogli[gruppo] = mancano_fogli.get(gruppo, 0) + 1
        else:
            if not tipologia:
                gravi.append("tipologia non indicata")
            if not any(blocchi[i]["protocolli"] for i in trovati):
                gravi.append("protocollo del provvedimento non indicato")
            gravi += [x for i in trovati for x in blocchi[i]["incomplete"]]
            if attesa == "subentro" and not subentro_indicato:
                gravi.append("subentro non indicato")
            tipo_file = tipo_di(tipologia)
            if tipo_file and seg and tipo_file != attesa:
                scritto = next((blocchi[i]["tipologie"][0] for i in trovati if blocchi[i]["tipologie"]), tipologia)
                scritto = " ".join(scritto.split())[:60]
                in_segreteria = next((str(p.get("tipologia")).strip() for p in seg if p.get("tipologia")), attesa)
                if tipo_file == "subentro" and attesa == "scorrimento":  # «scorrimento per rinuncia» è un subentro: sbaglia la segreteria
                    gravi.append(f"«{scritto}» nel file scorrimenti è un subentro: nel file della segreteria è indicato «{in_segreteria}», da correggere lì")
                else:
                    gravi.append(f"tipologia «{scritto}» ({tipo_file}) nel file scorrimenti, «{in_segreteria}» ({attesa}) nel file della segreteria")
            date_file = sorted({d for i in trovati for d in blocchi[i]["date"]})
            if date_file and r.get("data") and r["data"] not in date_file:  # colonna DATA SCORRIMENTO (richiesta del 2026-12-11)
                it = lambda d: "/".join(reversed(d.split("-")))  # noqa: E731
                minori.append(f"data dello scorrimento {', '.join(it(d) for d in date_file)} nel file scorrimenti, {it(r['data'])} nel monitoraggio")
            fogli_trovati = {verifica_file.gruppo_di_foglio(blocchi[i]["foglio"]) for i in trovati}
            if gruppo and gruppo != verifica_file.ALTRO and gruppo not in fogli_trovati:
                minori.append(f"nel foglio {', '.join(blocchi[i]['foglio'] for i in trovati)} invece che nel foglio {gruppo}")
            qui = verifica_file.qui_per(r.get("numero_bando"), prot)
            if sol_persone:  # i nomi veri sono su Selezioni Online
                esito = verifica_file.confronta_persone(sol_persone, nel_file, "su Selezioni Online", "nel file scorrimenti", qui=qui)
            else:
                esito = verifica_file.confronta_persone(nel_file, seg, "nel file scorrimenti", "nel file della segreteria",
                                                        altrove_prima=altrove_file, altrove_seconda=altrove_seg, qui=qui)
                if sol is not None and prot:
                    minori.append("su Selezioni Online lo scorrimento non è ancora indicato (esito S con questo protocollo)")
            gravi += esito["gravi"]
            minori += esito["minori"]
            dichiarate = sum(blocchi[i]["posizioni"] or 0 for i in trovati) if any(blocchi[i]["posizioni"] is not None for i in trovati) else None
            if dichiarate is not None and nel_file and dichiarate != len(nel_file):
                minori.append(f"{dichiarate} posizioni dichiarate, {len(nel_file)} nominativi")
        atti.append({"chiave": r.get("chiave"), "codice": r.get("codice"), "numero_bando": r.get("numero_bando"), "protocollo": r.get("protocollo"),
                     "data": r.get("data"), "tipologia_bando": r.get("tipologia"), "gruppo": gruppo, "trovato": bool(trovati),
                     "righe_file": [_dove(blocchi[i]) for i in trovati], "tipologia": tipologia,
                     "tipo": (tipo_di(tipologia) if trovati else None) or (attesa if not trovati else "non indicata"), "tipo_atteso": attesa,
                     "subentro_atteso": attesa == "subentro", "subentro_indicato": subentro_indicato,
                     "nominativi": len(nel_file), "persone_segreteria": len(seg or []), "persone_sol": len(sol_persone),
                     "gravi": gravi, "minori": minori, "problemi": gravi,
                     "rdp": [{k: p.get(k) for k in ("nome", "cognome", "email")} for p in r.get("rdp") or []]})
    solo_file = [{"foglio": b["foglio"], "riga": b["righe"][0], "righe": _dove(b), "bando": b["bando"], "numero_bando": b["numero_bando"],
                  "protocolli": b["protocolli"], "nominativi": len(b["nominativi"]), "tipo": tipo_di("; ".join(b["tipologie"])) or "non indicata"}
                 for i, b in enumerate(blocchi) if i not in usati]
    # per bando: il file indica più scorrimenti o subentri di quelli che risultano dalla segreteria e da URP
    conteggi = []
    for numero in sorted({b["numero_bando"] for b in blocchi if b["numero_bando"]}):
        nel_file_b = [b for b in blocchi if b["numero_bando"] == numero]
        rif = [r for r in righe if r["atto"] == "scorrimento" and r.get("numero_bando") == numero
               and any(((r.get("fonti") or {}).get(f) or {}).get("stato") == "presente" for f in ("segreteria", "urp"))]
        sub_file = sum(1 for b in nel_file_b if tipo_di("; ".join(b["tipologie"])) == "subentro" or b["subentro"])
        sub_rif = sum(1 for a in atti if a["numero_bando"] == numero and a["tipo_atteso"] == "subentro" and a["chiave"] in {x.get("chiave") for x in rif})
        if len(nel_file_b) > len(rif) or sub_file > sub_rif:
            conteggi.append({"numero_bando": numero, "scorrimenti_file": len(nel_file_b), "scorrimenti_rif": len(rif),
                             "subentri_file": sub_file, "subentri_rif": sub_rif})
    return {"atti": atti, "solo_nel_file": solo_file, "fogli": sorted(gruppi_file - {verifica_file.ALTRO}),
            "fogli_mancanti": [{"gruppo": g, "nome": verifica_file.GRUPPI.get(g, g), "scorrimenti": n} for g, n in mancano_fogli.items()],
            "conteggi_bando": conteggi, "con_sol": sol is not None,
            "allineato": not solo_file and not conteggi and all(not a["gravi"] for a in atti)}


def verifica_file_tipo(persona: dict) -> str | None:
    """La tipologia di una persona nel file della segreteria."""
    return tipo_di(str(persona.get("tipologia") or "")) or ({"subentro": "subentro", "ordinario": "scorrimento"}.get(persona.get("sottotipo") or ""))


def per_riga(conn, mese: str, righe: list[dict]) -> None:
    """Aggiunge a ogni scorrimento l'esito del file compilato, se è stato caricato."""
    file = caricato(conn, mese)
    if not file:
        return
    esito = confronta(righe, file["voci"], file["fogli"])
    per_chiave = {(a["chiave"], a["protocollo"], a["data"]): a for a in esito["atti"]}
    for r in righe:
        a = per_chiave.get((r.get("chiave"), r.get("protocollo"), r.get("data"))) if r["atto"] == "scorrimento" else None
        if a:
            r["file_scorrimenti"] = {k: a[k] for k in ("trovato", "tipologia", "subentro_indicato", "righe_file")}
