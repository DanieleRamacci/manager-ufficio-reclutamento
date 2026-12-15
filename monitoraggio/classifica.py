"""Classificazione dei documenti in due livelli (research R4).

Livello 1: categoria, da titolo/nome file e tipo SOL. Il tipo SOL distingue la graduatoria
pubblica (``call_classification``) da un allegato generico che può contenere la graduatoria
completa privata. In quest'ultimo caso la sola parola "graduatoria" nel titolo non lo rende
pubblico. Per gli altri documenti le parole nel titolo prevalgono.
Livello 2: sottotipo degli scorrimenti, solo indicativo, ricavato dal titolo.
Le regole sono liste di pattern: per cambiarle basta modificare queste liste.
"""
import re

# Livello 1: in ordine, vince la prima categoria che corrisponde
REGOLE_CATEGORIA = [
    # anche modifica / rimodulazione / riformulazione della graduatoria (indicazione dell'utente, 2026-10-29)
    ("rettifica", [r"rettific", r"errata\s*corrige", r"\b(?:modific|rimodul|riformul)\w*\b.{0,30}graduatori"]),
    # spec 012: revoca del bando (non della nomina di una commissione o di una convocazione)
    ("revocato", [r"^(?!.*\b(?:commission|nomin|convoca|incaric|component|segretari))(?=.*\bbando\b|^\W*(?:provvedimento|decreto)\s+(?:di\s+)?revoca\b).*\brevoc\w*"]),
    # spec 012: concorso deserto / concluso senza esito (non l'esito negativo di una prova)
    ("deserto", [
        r"desert",
        r"^(?!.*\bprov[ae]\b).*esito\s+negativ",
        r"senza\s+(?:vincitor|candidat|graduatori|idone)",
        r"nessun\w*\s+(?:candidat|vincitor|idone)",
    ]),
    ("scorrimento", [
        r"sc\w{0,2}?r+i?ment",  # anche scritto male: «scrrimento», «scorimento» (richiesta dell'utente, 2026-12-09)
        r"subentr",
        r"ut\w{0,3}?z+\w*\b.{0,40}graduatori",  # utilizzo / utlizzo / utilzzo della graduatoria
        r"graduatori\w*\W{0,5}(?:di\s+|per\s+)?ut\w{0,3}?z+",  # «Graduatoria - utilizzo», «Graduatoria utilizzo scorrimento»
        r"assunzion\w*\b.{0,60}idone",
    ]),
    ("graduatoria", [r"graduatori", r"pubblicazion\w*\b.{0,30}\bvincit(?:or|ric)"]),
    ("criteri", [r"\bcriteri(?:di)?\b"]),
    ("tracce", [
        r"\btracc\w+",
        r"^(?!.*\b(?:convoca|avvis|calendari|esit)).*\bprova scritta\b",
        r"^(?!.*\b(?:convoca|avvis|calendari|esit)).*\b(?:prova|prove)\s+teorico[\-\s]?pratic\w*",
        r"^(?!.*\b(?:convoca|avvis|calendari|esit)).*\b(?:prova|prove)\s+oral\w*",
    ]),
]

# Categoria dal tipo di allegato SOL, usata quando il titolo non dice niente
CATEGORIA_TIPO_SOL = {
    "call_deserto": "deserto",
    "call_recruitment_provision": "scorrimento",
    "call_classification": "graduatoria",
    "call_correction_classification": "rettifica",
    "call_errata_corrige": "rettifica",
    "call_it": "bando",
    "call_en": "bando",
    "call_mobility": "bando",
}

# Livello 2: in ordine, vince il primo sottotipo che corrisponde
REGOLE_SOTTOTIPO = [
    ("subentro", [r"subentr", r"rinunci"]),
    ("ulteriore", [
        r"ulterior",
        r"\b(?:second|terz|quart|quint|sest)[oaie]\b",
        r"\d+\s*°\s*scorriment",
        r"nuovo\s+scorriment",
    ]),
    ("utilizzo", [r"ut\w{0,3}?z+\w*\b.{0,40}graduatori", r"graduatori\w*\W{0,5}(?:di\s+|per\s+)?ut\w{0,3}?z+"]),
]

ORDINALI = {"second": 2, "terz": 3, "quart": 4, "quint": 5, "sest": 6}


def _corrisponde(testo: str, patterns: list[str]) -> bool:
    return any(re.search(p, testo, re.I) for p in patterns)


def _ordinale(testo: str) -> int | None:
    m = re.search(r"\b(second|terz|quart|quint|sest)[oaie]\b", testo, re.I)
    if m:
        return ORDINALI[m.group(1).lower()]
    m = re.search(r"(\d+)\s*°\s*scorriment", testo, re.I)
    return int(m.group(1)) if m else None


def _testo(titolo: str | None) -> str:
    # i nomi file usano _ e - al posto degli spazi
    return re.sub(r"[_\s]+", " ", titolo or "").strip()


def categoria(titolo: str | None, tipo_fonte: str | None = None) -> str:
    testo = _testo(titolo)
    tipo = (tipo_fonte or "").split(":")[-1]
    if tipo == "call_deserto":  # spec 012: su SOL il tipo di allegato dice con certezza che il concorso è deserto
        return "deserto"
    for nome, patterns in REGOLE_CATEGORIA:
        # Un documento SOL call_generic con "graduatoria" nel titolo può essere la lista
        # completa privata. La graduatoria pubblica è identificata dal tipo call_classification.
        # Su SOL la graduatoria è solo quella allegata nella categoria «Graduatoria» del bando di concorso (call_classification):
        # un allegato di un altro tipo con «graduatoria» nel titolo non conta (richiesta dell'utente del 2026-12-15, caso 367.536)
        if tipo and tipo != "call_classification" and nome == "graduatoria":
            continue
        if _corrisponde(testo, patterns):
            return nome
    return CATEGORIA_TIPO_SOL.get(tipo, "altro")


def sottotipo(titolo: str | None) -> tuple[str, int | None]:
    testo = _testo(titolo)
    for nome, patterns in REGOLE_SOTTOTIPO:
        if _corrisponde(testo, patterns):
            return nome, (_ordinale(testo) if nome == "ulteriore" else None)
    return "non_specificato", None


def classifica(titolo: str | None, tipo_fonte: str | None = None) -> tuple[str, str | None, int | None]:
    """Ritorna (categoria, sottotipo, ordinale); sottotipo solo per gli scorrimenti."""
    cat = categoria(titolo, tipo_fonte)
    if cat != "scorrimento":
        return cat, None, None
    sotto, ordinale = sottotipo(titolo)
    return cat, sotto, ordinale
