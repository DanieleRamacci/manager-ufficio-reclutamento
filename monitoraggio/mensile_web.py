"""Pagine e API del monitoraggio mensile e degli utenti (spec 006)."""
import io
import logging
import threading
from pathlib import Path

from flask import Blueprint, jsonify, redirect, request, send_file, send_from_directory, session

from . import esclusioni, excel_compilati, atti, attivita, avvisi_scorrimenti, comunicazioni, protocollo_email, config, db, difformita, estrazione_sol, excel_mese, impostazioni, mensile, portale, posta, profili, punteggi, conferme, referenti, revisione, riepilogo_referenti, scorrimenti_compilato, sol_sessione, strutture, utenti

STATIC = Path(__file__).resolve().parent / "static"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _conn():
    conn = db.connetti()
    db.inizializza(conn)
    return conn


def crea_blueprint_mensile(protezione=lambda f: f, solo_admin=lambda f: f, utente_corrente=lambda: None,
                           intestazioni_sol=sol_sessione.intestazioni) -> Blueprint:
    """`intestazioni_sol()`: header per leggere i punteggi su SOL con l'accesso dell'utente, o vuoto se non è collegato."""
    bp = Blueprint("mensile", __name__)
    ultimo_candidati: dict[str, dict] = {}

    def _dati_mese(conn, m: dict, versione: int | None = None) -> dict:
        dal, al = mensile.periodo_dati(m)
        return {**m, "etichetta": mensile.etichetta(m["mese_dati"]), "etichetta_dati": mensile.etichetta(m["mese_dati"]),
                "dal": dal, "al": al, "link_vista": mensile.link_vista(m),
                "segnalazioni": portale.conteggi(conn, m["mese"]),
                "file_scorrimenti": excel_mese.nome_scorrimenti(m["mese_dati"]), "file_graduatorie": excel_mese.nome_graduatorie(m["mese_dati"]),
                "graduatorie_senza_elenco": excel_mese.graduatorie_senza_elenco(conn, dal, al),
                "email": mensile.email_compilazione(conn, m), "posta": posta.stato(),
                "solleciti": list(mensile.solleciti(conn, m["mese"]).values()), "invii": mensile.invii(conn, m["mese"]),
                "fotografia": mensile.fotografia(conn, m["mese"], versione), "id": mensile.id_monitoraggio(m),
                "titolo": comunicazioni.titolo_mese(m["mese_dati"]), "tipologie": mensile.tipologie_di(m),
                "allineamento": comunicazioni.allineamento(conn, m["mese_dati"]), "fonti_in_attesa": atti.fonti_in_attesa(conn)}

    def _fonti_non_pronte(conn):
        """Risposta 409 se SOL o URP non hanno concluso l'aggiornamento: niente invii, chiusure o verifiche."""
        attesa = atti.fonti_in_attesa(conn)
        return (jsonify({"error": atti.testo_attesa(attesa), "fonti_in_attesa": attesa}), 409) if attesa else None

    def _trova(conn, mese: str):
        return mensile.leggi(conn, mese) if mensile.mese_valido(mese) else None

    # --- pagine
    @bp.get("/monitoraggio/app.css")
    def foglio_stile():
        return send_from_directory(STATIC, "app.css")

    @bp.get("/monitoraggio/app.js")  # solo codice, nessun dato: serve anche all'area referenti
    def script_comune():
        return send_from_directory(STATIC, "app.js")

    @bp.get("/monitoraggio/comunicazioni")
    @protezione
    def pagina_comunicazioni():
        return send_from_directory(STATIC, "comunicazioni.html")

    @bp.get("/monitoraggio/mensili")
    @bp.get("/monitoraggio/mensili/<mese>")
    @protezione
    def pagina_mensili(mese=None):
        return send_from_directory(STATIC, "monitoraggi.html")

    @bp.get("/monitoraggio/impostazioni")
    @protezione
    @solo_admin
    def pagina_impostazioni():
        return send_from_directory(STATIC, "impostazioni.html")

    @bp.get("/api/impostazioni/posta")
    @protezione
    @solo_admin
    def api_impostazioni_posta():
        return jsonify({**posta.stato(), "prova_impostazioni": posta.impostazioni_prova()})

    @bp.put("/api/impostazioni/posta")
    @protezione
    @solo_admin
    def api_impostazioni_posta_salva():
        corpo = request.get_json(silent=True) or {}
        if "attiva" in corpo and not isinstance(corpo["attiva"], bool):
            return jsonify({"error": "Indica se la modalità di prova è attiva"}), 400
        try:
            if "attiva" in corpo:
                posta.salva_prova(corpo["attiva"], corpo.get("indirizzo"), utente_corrente())
            else:
                posta.salva_email(corpo, utente_corrente())
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify({**posta.stato(), "prova_impostazioni": posta.impostazioni_prova()})

    @bp.get("/api/impostazioni/aggiornamenti")
    @protezione
    @solo_admin
    def api_impostazioni_aggiornamenti():
        return jsonify(impostazioni.stato_aggiornamenti())

    @bp.put("/api/impostazioni/aggiornamenti")
    @protezione
    @solo_admin
    def api_impostazioni_aggiornamenti_salva():
        try:
            impostazioni.salva_aggiornamenti(request.get_json(silent=True) or {}, utente_corrente())
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify(impostazioni.stato_aggiornamenti())

    @bp.get("/api/impostazioni/avvisi-scorrimenti")
    @protezione
    @solo_admin
    def api_avvisi_scorrimenti():
        return jsonify(avvisi_scorrimenti.stato())

    @bp.put("/api/impostazioni/avvisi-scorrimenti")
    @protezione
    @solo_admin
    def api_avvisi_scorrimenti_salva():
        try:
            dati = request.get_json(silent=True) or {}
            valori = {k: str(dati.get(k) or "") for k in ("copia", "interni") if k in dati}
            if "reale" in dati:
                valori["reale"] = bool(dati["reale"])
            avvisi_scorrimenti.salva(valori, utente_corrente())
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify(avvisi_scorrimenti.stato())

    @bp.get("/api/impostazioni/riepilogo-referenti")
    @protezione
    @solo_admin
    def api_riepilogo_referenti():
        return jsonify(riepilogo_referenti.stato())

    @bp.put("/api/impostazioni/riepilogo-referenti")
    @protezione
    @solo_admin
    def api_riepilogo_referenti_salva():
        dati = request.get_json(silent=True) or {}
        riepilogo_referenti.salva({k: bool(dati[k]) for k in ("giornaliero", "tre_giorni", "reale") if k in dati}, utente_corrente())
        return jsonify(riepilogo_referenti.stato())

    @bp.get("/api/impostazioni/programma-protocollo")
    @protezione
    @solo_admin
    def api_programma_pc():
        """Spec 010: i PC su cui gira il programma delle email di protocollo e le chiavi."""
        conn = _conn()
        try:
            return jsonify({"pc": protocollo_email.elenco_pc(conn), "chiavi": protocollo_email.chiavi(conn)})
        finally:
            conn.close()

    @bp.put("/api/impostazioni/programma-protocollo/pc/<int:id_pc>")
    @protezione
    @solo_admin
    def api_programma_pc_decidi(id_pc: int):
        conn = _conn()
        try:
            fatto = protocollo_email.decidi_pc(conn, id_pc, bool((request.get_json(silent=True) or {}).get("abilitato")), utente_corrente())
            return (jsonify({"ok": True}), 200) if fatto else (jsonify({"error": "PC non trovato"}), 404)
        finally:
            conn.close()

    @bp.delete("/api/impostazioni/programma-protocollo/chiavi/<int:id_chiave>")
    @protezione
    @solo_admin
    def api_programma_revoca(id_chiave: int):
        conn = _conn()
        try:
            return (jsonify({"ok": True}), 200) if protocollo_email.revoca(conn, id_chiave, None) else (jsonify({"error": "Chiave non trovata"}), 404)
        finally:
            conn.close()

    @bp.get("/monitoraggio/utenti")
    @protezione
    @solo_admin
    def pagina_utenti():
        return redirect("/monitoraggio/impostazioni#utenti")

    # --- utenti
    @bp.get("/api/utenti")
    @protezione
    @solo_admin
    def api_utenti():
        conn = _conn()
        try:
            titolari = profili.titolari(conn)
            return jsonify({"utenti": utenti.elenco(conn), "registro": utenti.registro(conn), "coordinatori": portale.elenco_coordinatori(conn),
                            "profili": [{"profilo": p, "titolare": titolari.get(p)} for p in profili.disponibili(conn)],
                            "richieste_profili": profili.richieste(conn),
                            "link_aree": {"utenti": f"{config.sito_url()}/login", "referenti": f"{config.sito_url()}{portale.PAGINA}",
                                          "referenti_attiva": posta.impostazioni_email()["portale_referenti"]}})
        finally:
            conn.close()

    @bp.post("/api/utenti")
    @protezione
    @solo_admin
    def api_utenti_imposta():
        corpo = request.get_json(silent=True) or {}
        conn = _conn()
        try:
            nome = utenti.imposta(conn, corpo.get("username"), corpo.get("ruolo"), utente_corrente(), corpo.get("email"))
            return jsonify({"ok": True, "username": nome})
        except utenti.UtenteProtetto as e:
            return jsonify({"error": str(e)}), 409
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    @bp.post("/api/utenti/<nome>/vista")
    @protezione
    @solo_admin
    def api_vista_come(nome: str):
        """Anteprima del sito come un utente in lettura: valgono le sue regole, ma nessuna azione viene eseguita."""
        nome = utenti.normalizza(nome)
        if utenti.ruolo(nome) not in (utenti.LETTURA, utenti.DIRIGENTE, utenti.SEGRETERIA):
            return jsonify({"error": "L'anteprima serve per dirigenti, segreteria e utenti in lettura: un amministratore vede quello che vedi tu"}), 400
        conn = _conn()
        try:
            utenti.traccia_anteprima(conn, nome, utente_corrente(), "anteprima")
        finally:
            conn.close()
        session["vista_come"] = nome
        return jsonify({"ok": True})

    @bp.post(utenti.ESCI_ANTEPRIMA)
    @protezione
    def api_vista_esci():
        session.pop("vista_come", None)
        return jsonify({"ok": True})

    @bp.post("/api/area-referenti/anteprima")
    @protezione
    @solo_admin
    def api_anteprima_area():
        """Anteprima dell'area referenti come un RdP o un coordinatore: vede i suoi bandi, non può segnalare né salvare."""
        email = str((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
        conn = _conn()
        try:
            if not email or not portale.puo_entrare(conn, email):
                return jsonify({"error": "Questo indirizzo non risulta tra i referenti attivi né tra i coordinatori"}), 404
            utenti.traccia_anteprima(conn, email, utente_corrente(), "anteprima_area")
            coordinatore = portale.profili_coordinatore(conn, email) is not None
        finally:
            conn.close()
        portale.avvia_anteprima(email)
        return jsonify({"ok": True, "url": f"{portale.PAGINA}/profili" if coordinatore else f"{portale.PAGINA}/stato"})

    @bp.post("/api/profili-coordinati/assegna")
    @protezione
    @solo_admin
    def api_profilo_assegna():
        """L'amministratore decide chi coordina un profilo (anche nessuno)."""
        corpo = request.get_json(silent=True) or {}
        profilo, email = str(corpo.get("profilo") or ""), str(corpo.get("email") or "").strip().lower() or None
        conn = _conn()
        try:
            if profilo not in profili.disponibili(conn):
                return jsonify({"error": "Profilo non valido"}), 400
            if email and portale.profili_coordinatore(conn, email) is None:
                return jsonify({"error": "Questa persona non è tra i coordinatori"}), 400
            profili.assegna(conn, profilo, email)
            utenti.traccia_anteprima(conn, email or profilo, utente_corrente(), "profilo")
            return jsonify({"ok": True})
        finally:
            conn.close()

    @bp.post("/api/profili-coordinati/richieste/<int:richiesta_id>")
    @protezione
    @solo_admin
    def api_profilo_richiesta(richiesta_id: int):
        accolta = bool((request.get_json(silent=True) or {}).get("accolta"))
        conn = _conn()
        try:
            richiesta = profili.chiudi(conn, richiesta_id, accolta, utente_corrente())
        finally:
            conn.close()
        if not richiesta:
            return jsonify({"error": "Richiesta non trovata o già gestita"}), 404
        if accolta:
            profili.avvisa_cessione(richiesta)
        return jsonify({"ok": True})

    @bp.post("/api/coordinatori")
    @protezione
    @solo_admin
    def api_coordinatore_aggiungi():
        conn = _conn()
        try:
            return jsonify({"ok": True, "email": portale.aggiungi_coordinatore(conn, (request.get_json(silent=True) or {}).get("email"), utente_corrente())})
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    @bp.delete("/api/coordinatori/<email>")
    @protezione
    @solo_admin
    def api_coordinatore_togli(email: str):
        conn = _conn()
        try:
            return jsonify({"ok": True}) if portale.togli_coordinatore(conn, email, utente_corrente()) else (jsonify({"error": "Coordinatore non trovato"}), 404)
        finally:
            conn.close()

    @bp.post("/api/coordinatori/<email>/invia-accesso")
    @protezione
    @solo_admin
    def api_coordinatore_invia(email: str):
        if not posta.impostazioni_email()["portale_referenti"]:
            return jsonify({"error": "Attiva prima l'area referenti in Impostazioni, altrimenti il link non funziona"}), 409
        conn = _conn()
        try:
            return jsonify({"ok": True}) if portale.invia_accesso_coordinatore(conn, email, utente_corrente()) else (jsonify({"error": "Coordinatore non trovato"}), 404)
        except posta.PostaErrore as e:
            return jsonify({"error": str(e)}), 502
        finally:
            conn.close()

    @bp.post("/api/utenti/<nome>/invia-accesso")
    @protezione
    @solo_admin
    def api_utenti_invia_accesso(nome: str):
        conn = _conn()
        try:
            email = utenti.invia_accesso(conn, nome, utente_corrente())
            return jsonify({"ok": True, "email": email}) if email else (jsonify({"error": "Utente non trovato"}), 404)
        except posta.PostaErrore as e:
            return jsonify({"error": str(e)}), 502
        finally:
            conn.close()

    @bp.delete("/api/utenti/<nome>")
    @protezione
    @solo_admin
    def api_utenti_togli(nome: str):
        conn = _conn()
        try:
            if not utenti.togli(conn, nome, utente_corrente()):
                return jsonify({"error": "Utente non trovato"}), 404
            return jsonify({"ok": True})
        except utenti.UtenteProtetto as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    # --- monitoraggi
    @bp.get("/api/monitoraggi")
    @protezione
    def api_monitoraggi():
        conn = _conn()
        try:
            voci = []
            for m in mensile.elenco(conn):
                completo = mensile.leggi(conn, m["mese"])
                voci.append({**m, "id": mensile.id_monitoraggio(m), "titolo": comunicazioni.titolo_mese(m["mese_dati"]),
                             "tipologie": mensile.tipologie_di(m), "conteggi": comunicazioni.conteggi(comunicazioni.righe_mese(conn, completo)),
                             "fonti_allineate": sum(f["allineata"] for f in comunicazioni.allineamento(conn, m["mese_dati"]))})
            return jsonify({"monitoraggi": voci, "fonti_in_attesa": atti.fonti_in_attesa(conn)})
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/anteprima")
    @protezione
    @solo_admin
    def api_monitoraggi_anteprima():
        mese = request.args.get("mese")
        if not mensile.mese_valido(mese):
            return jsonify({"error": "Mese non valido"}), 400
        conn = _conn()
        try:
            return jsonify(comunicazioni.anteprima(conn, mese))
        finally:
            conn.close()

    @bp.post("/api/monitoraggi")
    @protezione
    @solo_admin
    def api_monitoraggi_crea():
        corpo = request.get_json(silent=True) or {}
        conn = _conn()
        mese = None
        try:
            riferimento = corpo.get("mese_riferimento")
            if riferimento:
                if not mensile.mese_valido(riferimento):
                    raise ValueError("Mese non valido")
                esistente = conn.execute("SELECT mese FROM monitoraggio_mese WHERE mese_dati = ?", (riferimento,)).fetchone()
                if esistente:
                    return jsonify({"ok": True, "mese": esistente["mese"], "creato": False})
                mese = mensile.mese_successivo(riferimento)
                m = mensile.crea(conn, mese, riferimento, utente_corrente(), corpo.get("tipologie"))
            else:
                mese = mensile.mese_anno_corrente(corpo.get("numero_mese"))
                m = mensile.crea(conn, mese, corpo.get("mese_dati"), utente_corrente())
            difformita.sincronizza(conn, mese, "creazione del monitoraggio", utente_corrente())
            return jsonify({"ok": True, "mese": m["mese"], "creato": True}), 201
        except mensile.MeseEsistente:
            return jsonify({"ok": True, "mese": mese, "creato": False})
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/<mese>")
    @protezione
    def api_monitoraggio(mese: str):
        conn = _conn()
        try:
            m = _trova(conn, mese)
            versione = request.args.get("versione", type=int)
            return jsonify(_dati_mese(conn, m, versione)) if m else (jsonify({"error": "Monitoraggio non trovato"}), 404)
        finally:
            conn.close()

    @bp.put("/api/monitoraggi/<mese>")
    @protezione
    @solo_admin
    def api_monitoraggio_aggiorna(mese: str):
        conn = _conn()
        try:
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            mensile.verifica_aperto(conn, mese)
            corpo = request.get_json(silent=True) or {}
            cambia_periodo = "mese_dati" in corpo and corpo["mese_dati"] != _trova(conn, mese)["mese_dati"]
            m = mensile.aggiorna(conn, mese, corpo)
            if cambia_periodo:
                difformita.reimposta(conn, mese)
                difformita.sincronizza(conn, mese, "cambio del mese dei dati", utente_corrente())
            return jsonify(_dati_mese(conn, m))
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/chiudi")
    @protezione
    @solo_admin
    def api_monitoraggio_chiudi(mese: str):
        conn = _conn()
        try:
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            bloccata = _fonti_non_pronte(conn)
            if bloccata:
                return bloccata
            return jsonify(_dati_mese(conn, mensile.chiudi(conn, mese, utente_corrente())))
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/nuova-versione")
    @protezione
    @solo_admin
    def api_monitoraggio_nuova_versione(mese: str):
        conn = _conn()
        try:
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            bloccata = _fonti_non_pronte(conn)
            if bloccata:
                return bloccata
            motivo = (request.get_json(silent=True) or {}).get("motivo")
            return jsonify(_dati_mese(conn, mensile.nuova_versione(conn, mese, utente_corrente(), motivo)))
        except mensile.MeseAperto as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/riapri")
    @protezione
    @solo_admin
    def api_monitoraggio_riapri(mese: str):
        conn = _conn()
        try:
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            return jsonify(_dati_mese(conn, mensile.riapri(conn, mese, utente_corrente())))
        finally:
            conn.close()

    # --- atti e comunicazioni del mese
    @bp.get("/api/monitoraggi/<mese>/atti")
    @protezione
    def api_monitoraggio_atti(mese: str):
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            righe = comunicazioni.righe_mese(conn, m, con_esclusi=True)  # gli esclusi si vedono, segnati, per reinserirli
            difformita.registro_per_righe(conn, m["mese"], righe)
            return jsonify({"righe": righe, "conteggi": comunicazioni.conteggi(righe), "fonti_in_attesa": atti.fonti_in_attesa(conn)})
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/esclusioni")
    @protezione
    @solo_admin
    def api_escludi_atto(mese: str):
        """Toglie un atto da questo monitoraggio (cambio di data o altro motivo), segnato con chi e quando (richiesta del 2026-12-11)."""
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            mensile.verifica_aperto(conn, mese)
            esclusioni.escludi(conn, mese, request.get_json(silent=True) or {}, utente_corrente())
            difformita.sincronizza(conn, mese, "atto escluso dal monitoraggio", utente_corrente())
            return jsonify({"ok": True})
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.delete("/api/monitoraggi/<mese>/esclusioni/<int:id_esclusione>")
    @protezione
    @solo_admin
    def api_reinserisci_atto(mese: str, id_esclusione: int):
        conn = _conn()
        try:
            mensile.verifica_aperto(conn, mese)
            if not esclusioni.reinserisci(conn, mese, id_esclusione):
                return jsonify({"error": "Esclusione non trovata"}), 404
            difformita.sincronizza(conn, mese, "atto reinserito nel monitoraggio", utente_corrente())
            return jsonify({"ok": True})
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/verifica-fonti")
    @protezione
    @solo_admin
    def api_verifica_fonti(mese: str):
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            conn.execute("UPDATE monitoraggio_mese SET verifica_fonti_il = ? WHERE mese = ?", (mensile._adesso(), mese))
            return jsonify(_dati_mese(conn, mensile.leggi(conn, mese)))
        finally:
            conn.close()

    def _schede_atti(conn, m: dict) -> list[int]:
        return [r["scheda_sol_id"] for r in comunicazioni.righe_mese(conn, m) if r.get("scheda_sol_id")]

    def _stato_candidati(conn, m: dict, **extra) -> dict:
        schede = _schede_atti(conn, m)
        return {"in_corso": punteggi.in_corso(), **punteggi.avanzamento(), "atti": len(schede),
                "con_elenco": sum(1 for s in schede if punteggi.candidati(s) is not None),
                "ultimo": ultimo_candidati.get(m["mese"]), **extra}

    @bp.get("/api/monitoraggi/<mese>/candidati")
    @protezione
    def api_candidati_stato(mese: str):
        conn = _conn()
        try:
            m = _trova(conn, mese)
            return jsonify(_stato_candidati(conn, m)) if m else (jsonify({"error": "Monitoraggio non trovato"}), 404)
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/candidati")
    @protezione
    @solo_admin
    def api_candidati_carica(mese: str):
        """Legge da SOL gli elenchi che mancano per gli atti del mese. Restano solo in memoria (constitution, Principio II)."""
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            dal, al = mensile.periodo_dati(m)
            ids = {*_schede_atti(conn, m), *(s["id"] for s in excel_mese.graduatorie_periodo(conn, dal, al))}
            mancanti = [i for i in ids if punteggi.candidati(i) is None]
            if punteggi.in_corso() or not mancanti:
                return jsonify(_stato_candidati(conn, m))
            intestazioni = intestazioni_sol() or None
            if not intestazioni:
                return jsonify({"error": "Per vedere i candidati collega prima Selezioni Online con Collega-SOL"}), 401
            segnaposti = ", ".join("?" * len(mancanti))
            schede = conn.execute(f"SELECT * FROM scheda WHERE id IN ({segnaposti})", mancanti).fetchall()

            def lavoro():
                c = _conn()
                try:
                    r = punteggi.verifica_schede(c, schede, dal, al, intestazioni)
                    ultimo_candidati[mese] = {k: r.get(k) for k in ("esito", "messaggio", "errore")}
                except punteggi.VerificaInCorso:
                    pass
                except Exception as e:
                    logging.getLogger(__name__).exception("Caricamento dei candidati non riuscito")
                    ultimo_candidati[mese] = {"esito": "fallita", "messaggio": f"Caricamento non riuscito ({type(e).__name__})"}
                finally:
                    c.close()
                difformita.sincronizza_tutti("verifica dei punteggi")
            threading.Thread(target=lavoro, daemon=True, name="candidati-mese").start()
            return jsonify(_stato_candidati(conn, m, avviata=True)), 202
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/<mese>/comunicazioni/<path:codice>/messaggio")
    @protezione
    def api_messaggio(mese: str, codice: str):
        conn = _conn()
        try:
            m = _trova(conn, mese)
            messaggio = comunicazioni.messaggio(conn, m, codice, sollecito=request.args.get("sollecito") == "1") if m else None
            return jsonify({**messaggio, "id_monitoraggio": mensile.id_monitoraggio(m), "chiuso": m["stato"] == "chiuso"}) if messaggio \
                else (jsonify({"error": "Comunicazione non trovata"}), 404)
        finally:
            conn.close()

    @bp.put("/api/monitoraggi/<mese>/comunicazioni/<path:codice>/indirizzi")
    @protezione
    @solo_admin
    def api_messaggio_indirizzi(mese: str, codice: str):
        """Referenti tolti e persone aggiunte in copia per questo messaggio: valgono anche per «Invia tutte»."""
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            mensile.verifica_aperto(conn, mese)
            righe = comunicazioni.righe_mese(conn, m)
            if not any(r["chiave"] == codice for r in righe):
                return jsonify({"error": "Comunicazione non trovata"}), 404
            mensile.salva_indirizzi_messaggio(conn, mese, codice, request.get_json(silent=True) or {}, utente_corrente())
            return jsonify({**comunicazioni.messaggio(conn, m, codice, righe), "id_monitoraggio": mensile.id_monitoraggio(m), "chiuso": False})
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    def _invia_messaggio(conn, m: dict, codice: str, modo: str, oggetto: str | None = None, corpo: str | None = None, conferma: bool = False,
                         righe: list[dict] | None = None, sollecito: bool = False):
        messaggio = comunicazioni.messaggio(conn, m, codice, righe, sollecito=sollecito)
        if not messaggio:
            return {"error": "Comunicazione non trovata"}, 404
        if not messaggio["n_difformita"]:
            return {"error": "Nessuna difformità da comunicare per questo bando"}, 400
        oggetto, testo = (oggetto or messaggio["oggetto"]).strip(), corpo or messaggio["corpo"]
        if comunicazioni.contiene_dati_candidati(oggetto, testo):
            return {"error": "Il testo sembra contenere un codice fiscale: invio bloccato"}, 400
        if not messaggio["destinatari"]:
            return {"error": "Tutti i referenti sono stati tolti da questa email: rimettine almeno uno" if messaggio["referenti"]
                    else "Nessuna email RdP disponibile per questo bando"}, 400
        if sollecito and messaggio["stato"] not in ("inviata", "inviata_a_mano", "da_confermare"):
            return {"error": "Si può sollecitare solo una comunicazione già inviata"}, 400
        if modo == "ufficiale" and messaggio["stato"] in ("inviata", "inviata_a_mano") and not conferma and not sollecito:
            return {"error": "Comunicazione già inviata", "gia_inviata": True}, 409
        try:
            message_id = posta.nuovo_message_id()
            prova = posta.invia(messaggio["destinatari"], oggetto, testo, modo=modo, cc=messaggio["cc_invio"], message_id=message_id,
                                in_risposta_a=messaggio["message_id_precedente"] if sollecito else None)
        except posta.PostaErrore as e:
            mensile.registra_invio(conn, "sollecito", m["mese"], codice, utente_corrente(), messaggio["destinatari"], oggetto, "errore", str(e))
            return {"error": str(e)}, 502
        mensile.registra_invio(conn, "sollecito", m["mese"], codice, utente_corrente(), messaggio["destinatari"], oggetto, "prova" if prova else "inviata")
        id_c = mensile.registra_comunicazione(conn, m["mese"], codice, messaggio["numero_bando"], "Email di prova" if prova else "Casella ufficio",
                                              "prova" if prova else "inviata", utente_corrente(), messaggio["destinatari"],
                                              f"[PROVA] {oggetto}" if prova else oggetto, testo, messaggio["n_difformita"], messaggio["cc"], message_id)
        return {"ok": True, "prova": prova, "id": id_c}, 200

    @bp.post("/api/monitoraggi/<mese>/comunicazioni/<path:codice>/invia")
    @protezione
    @solo_admin
    def api_messaggio_invia(mese: str, codice: str):
        corpo = request.get_json(silent=True) or {}
        modo = corpo.get("modo")
        if modo not in ("prova", "ufficiale"):
            return jsonify({"error": "Indica se è una prova o un invio ufficiale"}), 400
        conn = _conn()
        try:
            bloccata = _fonti_non_pronte(conn)
            if bloccata:
                return bloccata
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            mensile.verifica_aperto(conn, mese)
            esito, codice_http = _invia_messaggio(conn, m, codice, modo, corpo.get("oggetto"), corpo.get("corpo"), bool(corpo.get("conferma")), sollecito=bool(corpo.get("sollecito")))
            return jsonify(esito), codice_http
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/comunicazioni/<path:codice>/traccia")
    @protezione
    @solo_admin
    def api_messaggio_traccia(mese: str, codice: str):
        corpo = request.get_json(silent=True) or {}
        if corpo.get("canale") not in ("Copia manuale", "Client email"):
            return jsonify({"error": "Canale non valido"}), 400
        conn = _conn()
        try:
            m = _trova(conn, mese)
            messaggio = comunicazioni.messaggio(conn, m, codice) if m else None
            if not messaggio:
                return jsonify({"error": "Comunicazione non trovata"}), 404
            mensile.verifica_aperto(conn, mese)
            id_c = mensile.registra_comunicazione(conn, mese, codice, messaggio["numero_bando"], corpo["canale"], "da confermare", utente_corrente(),
                                                  messaggio["destinatari"], corpo.get("oggetto") or messaggio["oggetto"],
                                                  corpo.get("corpo") or messaggio["corpo"], messaggio["n_difformita"], messaggio["cc"])
            return jsonify({"ok": True, "id": id_c})
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/<mese>/segnalazioni")
    @protezione
    def api_segnalazioni(mese: str):
        conn = _conn()
        try:
            return jsonify({"segnalazioni": portale.elenco(conn, mese)}) if _trova(conn, mese) else (jsonify({"error": "Monitoraggio non trovato"}), 404)
        finally:
            conn.close()

    @bp.put("/api/monitoraggi/<mese>/segnalazioni/<int:id_segnalazione>")
    @protezione
    @solo_admin
    def api_segnalazione_gestita(mese: str, id_segnalazione: int):
        conn = _conn()
        try:
            mensile.verifica_aperto(conn, mese)
            if not portale.imposta_gestita(conn, mese, id_segnalazione, bool((request.get_json(silent=True) or {}).get("gestita")), utente_corrente()):
                return jsonify({"error": "Segnalazione non trovata"}), 404
            return jsonify({"ok": True})
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/comunicazioni-invia-tutti")
    @protezione
    @solo_admin
    def api_messaggi_invia_tutti(mese: str):
        conn = _conn()
        try:
            bloccata = _fonti_non_pronte(conn)
            if bloccata:
                return bloccata
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            mensile.verifica_aperto(conn, mese)
            if not posta.impostazioni_email()["ufficiali_attive"]:
                return jsonify({"error": "Le email ufficiali sono disattivate"}), 409
            righe = comunicazioni.righe_mese(conn, m)
            codici = list(dict.fromkeys(r["chiave"] for r in righe if r["con_difformita"] and r["comunicazione"]["stato"] == "da_inviare"))
            inviate, errori = 0, []
            for codice in codici:
                esito, codice_http = _invia_messaggio(conn, m, codice, "ufficiale", righe=righe)
                if codice_http == 200:
                    inviate += 1
                else:
                    errori.append({"codice": codice, "errore": esito.get("error")})
            return jsonify({"ok": not errori, "inviate": inviate, "errori": errori})
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.get("/api/comunicazioni")
    @protezione
    def api_registro_comunicazioni():
        conn = _conn()
        try:
            mese = request.args.get("mese") or None
            return jsonify({"comunicazioni": mensile.registro_comunicazioni(conn, mese), "posta": posta.stato(),
                            "monitoraggi": [{"mese": x["mese"], "id": mensile.id_monitoraggio(x)} for x in mensile.elenco(conn)]})
        finally:
            conn.close()

    # --- attività notturne
    @bp.get("/api/impostazioni/attivita")
    @protezione
    @solo_admin
    def api_attivita():
        solo_problemi = request.args.get("problemi") == "1"
        return jsonify({"attivita": attivita.elenco(), "prossima": attivita.prossima_esecuzione(),
                        "storico": attivita.storico(request.args.get("attivita") or None, solo_problemi),
                        **{k: v for k, v in impostazioni.stato_aggiornamenti().items()
                           if k in ("giorno_completa", "giorni", "avviso_modo", "avviso_indirizzo", "ultimo_completo", "pdf_da_controllare")}})

    @bp.put("/api/impostazioni/attivita/<chiave>")
    @protezione
    @solo_admin
    def api_attivita_salva(chiave: str):
        corpo = request.get_json(silent=True) or {}
        try:
            attivita.salva(chiave, corpo.get("orario"), corpo.get("attiva"))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify({"ok": True, "attivita": attivita.elenco(), "prossima": attivita.prossima_esecuzione()})

    @bp.post("/api/impostazioni/attivita/<chiave>/esegui")
    @protezione
    @solo_admin
    def api_attivita_esegui(chiave: str):
        if chiave not in attivita.ATTIVITA:
            return jsonify({"error": "Attività sconosciuta"}), 404
        token = intestazioni_sol() or None if chiave == "referenti" else None
        if chiave == "referenti" and not token and not referenti.senza_token_ammesso():
            return jsonify({"error": "Per leggere i referenti collega prima Selezioni Online con Collega-SOL: "
                                     "dopo un riavvio del server il collegamento va rifatto"}), 401
        if not attivita.esegui(chiave, utente_corrente() or "manuale", token, "manuale" if chiave in ("sol", "urp") else None):
            return jsonify({"error": "Attività già in corso"}), 409
        return jsonify({"ok": True}), 202

    # --- registro delle difformità
    @bp.get("/api/monitoraggi/<mese>/difformita")
    @protezione
    def api_difformita(mese: str):
        conn = _conn()
        try:
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            return jsonify(difformita.elenco(conn, mese))
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/difformita/verifica")
    @protezione
    @solo_admin
    def api_difformita_verifica(mese: str):
        corpo = request.get_json(silent=True) or {}
        ids = corpo.get("ids")
        if ids is not None and not (isinstance(ids, list) and all(isinstance(i, int) for i in ids)):
            return jsonify({"error": "Difformità non valide"}), 400
        conn = _conn()
        try:
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            bloccata = _fonti_non_pronte(conn)
            if bloccata:
                return bloccata
        finally:
            conn.close()
        if not difformita.avvia_verifica(mese, ids, intestazioni_sol() or None, utente_corrente()):
            return jsonify({"error": "Una verifica è già in corso"}), 409
        return jsonify({"ok": True, "verifica": difformita.stato_verifica()}), 202

    @bp.route("/api/monitoraggi/<mese>/scorrimenti-compilato", methods=["GET", "POST"])
    @protezione
    @solo_admin
    def api_scorrimenti_compilato(mese: str):
        """Il file scorrimenti compilato dai colleghi (spec 011): si confronta con il monitoraggio, anche per persona."""
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            if request.method == "POST":
                file = request.files.get("file")
                if not file or not file.filename.lower().endswith(".xlsx"):
                    return jsonify({"error": "Serve il file Excel .xlsx compilato"}), 400
                contenuto = file.read(15 * 1024 * 1024 + 1)
                if len(contenuto) > 15 * 1024 * 1024:
                    return jsonify({"error": "File troppo grande (massimo 15 MB)"}), 413
                try:
                    letto = scorrimenti_compilato.leggi_file(contenuto)
                except scorrimenti_compilato.FileNonValido as e:
                    return jsonify({"error": str(e)}), 400
                scorrimenti_compilato.salva(conn, mese, file.filename, letto["voci"], utente_corrente(), letto["fogli"], contenuto)
            caricato = scorrimenti_compilato.caricato(conn, mese)
            if not caricato:
                return jsonify({"caricato": None})
            esito = revisione.verifica_scorrimenti(conn, m)
            return jsonify({"caricato": {k: caricato[k] for k in ("nome_file", "caricato_da", "caricato_il")}, **esito})
        finally:
            conn.close()

    # --- spec 011: estrazione delle graduatorie da Selezioni Online, riepilogo e revisione
    def _file_caricato(estensioni: tuple[str, ...], messaggio: str):
        file = request.files.get("file")
        if not file or not file.filename.lower().endswith(estensioni):
            return None, (jsonify({"error": messaggio}), 400)
        contenuto = file.read(15 * 1024 * 1024 + 1)
        if len(contenuto) > 15 * 1024 * 1024:
            return None, (jsonify({"error": "File troppo grande (massimo 15 MB)"}), 413)
        return (file.filename, contenuto), None

    def _numeri_mobilita(conn, m: dict) -> set:
        return excel_compilati.numeri_mobilita(conn, m)

    @bp.route("/api/monitoraggi/<mese>/estrazione-graduatorie", methods=["GET", "POST"])
    @protezione
    @solo_admin
    def api_estrazione_graduatorie(mese: str):
        """L'export «Punteggi» di Selezioni Online: si confronta con le graduatorie del monitoraggio, anche per persona.
        `?tipo=mobilita`: l'export delle graduatorie di mobilità, salvato a parte e confrontato insieme a quello dei concorsi."""
        tipo = request.args.get("tipo") or "concorsi"
        if tipo not in estrazione_sol.TABELLE:
            return jsonify({"error": "Tipo di estrazione non valido"}), 400
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            if request.method == "POST":
                mensile.verifica_aperto(conn, mese)
                letto, errore = _file_caricato((".xls", ".xlsx"), "Serve l'export «Punteggi» di Selezioni Online (.xls o .xlsx)")
                if errore:
                    return errore
                try:
                    righe = estrazione_sol.leggi(letto[1])
                except estrazione_sol.FileNonValido as e:
                    return jsonify({"error": str(e)}), 400
                estrazione_sol.salva(conn, mese, letto[0], righe, utente_corrente(), tipo)
            return jsonify(revisione.verifica_graduatorie(conn, m))
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/<mese>/riepilogo")
    @protezione
    @solo_admin
    def api_riepilogo(mese: str):
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            risposta = jsonify(revisione.riepilogo(conn, mensile.leggi(conn, mese)))
            risposta.headers["Cache-Control"] = "no-store"  # può contenere nominativi
            return risposta
        finally:
            conn.close()

    @bp.put("/api/monitoraggi/<mese>/riepilogo/testo")
    @protezione
    @solo_admin
    def api_riepilogo_testo(mese: str):
        conn = _conn()
        try:
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            revisione.salva_testo(conn, mese, str((request.get_json(silent=True) or {}).get("testo") or ""))
            return jsonify({"ok": True})
        finally:
            conn.close()

    @bp.route("/api/monitoraggi/<mese>/verifica-file/<file>/richiesta", methods=["GET", "POST"])
    @protezione
    @solo_admin
    def api_richiesta_verifica(mese: str, file: str):
        """«Chiedi verifica»: email agli RdP del bando con ciò che non torna nel file e il link per aggiornarlo."""
        if file not in ("scorrimenti", "graduatorie"):
            return jsonify({"error": "File non valido"}), 404
        conn = _conn()
        try:
            m = mensile.leggi(conn, mese) if _trova(conn, mese) else None
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            if request.method == "GET":
                anteprima = revisione.richiesta(conn, m, file, request.args.get("chiave") or "")
                return jsonify(anteprima) if anteprima else (jsonify({"error": "Bando non trovato in questo monitoraggio"}), 404)
            corpo = request.get_json(silent=True) or {}
            try:
                return jsonify(revisione.invia_richiesta(conn, m, file, str(corpo.get("chiave") or ""), str(corpo.get("oggetto") or "").strip(),
                                                         str(corpo.get("corpo") or ""), utente_corrente(), corpo.get("modo") or None))
            except (ValueError, posta.PostaErrore) as e:
                return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/revisione")
    @protezione
    @solo_admin
    def api_manda_in_revisione(mese: str):
        conn = _conn()
        try:
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            return jsonify(revisione.manda_in_revisione(conn, mensile.leggi(conn, mese), utente_corrente(),
                                                        (request.get_json(silent=True) or {}).get("modo") or None))
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        except (ValueError, posta.PostaErrore) as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/<mese>/file-mese/<file>")
    @protezione
    @solo_admin
    def api_file_del_mese(mese: str, file: str):
        """I due file del monitoraggio: il file scorrimenti caricato e il file graduatorie compilato dall'estrazione SOL."""
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            if file == "scorrimenti":
                trovato = scorrimenti_compilato.contenuto_file(conn, mese)
                if not trovato:
                    return jsonify({"error": "File scorrimenti non ancora caricato"}), 404
                nome, contenuto = trovato
            elif file == "graduatorie":
                estratte = estrazione_sol.tutte(conn, mese)
                if not estratte:
                    return jsonify({"error": "Estrazione da Selezioni Online non ancora caricata"}), 404
                dal, al = mensile.periodo_dati(m)
                contenuto = excel_mese.excel_graduatorie_da_estrazione(conn, dal, al, *estrazione_sol.righe_excel(estratte, dal, al, _numeri_mobilita(conn, m)))
                nome = excel_mese.nome_graduatorie(m["mese_dati"])
            else:
                return jsonify({"error": "File non trovato"}), 404
        finally:
            conn.close()
        risposta = send_file(io.BytesIO(contenuto), mimetype=XLSX, as_attachment=request.args.get("vedi") != "1", download_name=nome)
        risposta.headers["Cache-Control"] = "no-store"  # dati personali dei candidati
        return risposta

    @bp.get("/api/monitoraggi/<mese>/file-mese/<file>/anteprima")
    @protezione
    @solo_admin
    def api_anteprima_file(mese: str, file: str):
        """Il contenuto dei file da vedere nella pagina, prima di scaricarli (solo amministratori: contiene nominativi)."""
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            if file == "scorrimenti":
                c = scorrimenti_compilato.caricato(conn, mese)
                righe = [{"foglio": v["foglio"], "riga": v["riga"], "bando": v["bando"], "protocolli": ", ".join(v["protocolli"]),
                          "tipologia": v["tipologia"], "nominativi": "; ".join(v.get("nominativi") or [])} for v in (c["voci"] if c else [])]
                colonne = [["foglio", "Foglio"], ["riga", "Riga"], ["bando", "Bando"], ["protocolli", "Protocolli"], ["tipologia", "Tipologia"], ["nominativi", "Nominativi"]]
            elif file == "graduatorie":
                dal, al = mensile.periodo_dati(m)
                concorsi, mob = estrazione_sol.righe_excel(estrazione_sol.tutte(conn, mese), dal, al, _numeri_mobilita(conn, m))
                from .punteggi import INTESTAZIONI_EXCEL
                indici = {h: INTESTAZIONI_EXCEL.index(h) for h in ("Codice bando", "Profilo/Livello", "Cognome", "Nome", "Totale Punteggi", "Graduatoria", "Esito",
                                                                    "Numero Protocollo Graduatoria")}
                righe = [{h: v[i] for h, i in indici.items()} for v, _ in concorsi + mob]
                colonne = [[h, h] for h in indici]
            else:
                return jsonify({"error": "File non trovato"}), 404
            risposta = jsonify({"colonne": colonne, "righe": righe})
            risposta.headers["Cache-Control"] = "no-store"
            return risposta
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/<mese>/controlli-file")
    @protezione
    @solo_admin
    def api_controlli_file(mese: str):
        """Cosa non torna nei file compilati dal software: si guarda e si sistema nel monitoraggio prima di scaricarli,
        perché il file non ha evidenziazioni né note (richiesta dell'utente del 2026-12-14)."""
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            risposta = jsonify({"scorrimenti": excel_compilati.scorrimenti_del_mese(conn, m, strutture.leggi_in_background)[1],
                                "graduatorie": excel_compilati.graduatorie_del_mese(conn, m, _numeri_mobilita(conn, m))[2]})
            risposta.headers["Cache-Control"] = "no-store"  # può contenere nominativi
            return risposta
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/<mese>/file-compilati")
    @protezione
    @solo_admin
    def api_file_compilati(mese: str):
        """I numeri del mese e i due file compilati dal software come tabelle, per la scheda «Riepilogo e revisione»
        (richiesta dell'utente del 2026-12-14)."""
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            dati = conferme.vista(conn, m, None, fresco=True)
            risposta = jsonify(dati if utenti.vede_candidati() else conferme.nascondi_candidati(dati))
            risposta.headers["Cache-Control"] = "no-store"  # contiene nominativi
            return risposta
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/<mese>/excel/<tipo>")
    @protezione
    @solo_admin
    def api_monitoraggio_excel(mese: str, tipo: str):
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m or tipo not in ("scorrimenti", "graduatorie", "graduatorie-con-dati", "scorrimenti-compilato", "graduatorie-compilato"):
                return jsonify({"error": "File non trovato"}), 404
            if tipo == "scorrimenti-compilato":  # compilati dal software, pronti da inviare, senza note (richieste del 2026-12-11 e 14)
                contenuto, nome = excel_compilati.excel_scorrimenti(conn, m, strutture.leggi_in_background), excel_mese.nome_scorrimenti(m["mese_dati"])
            elif tipo == "graduatorie-compilato":
                contenuto, nome = excel_compilati.excel_graduatorie(conn, m, _numeri_mobilita(conn, m)), excel_mese.nome_graduatorie(m["mese_dati"])
            elif tipo == "scorrimenti":
                contenuto, nome = excel_mese.excel_scorrimenti(), excel_mese.nome_scorrimenti(m["mese_dati"])
            elif tipo == "graduatorie":
                contenuto, nome = excel_mese.excel_graduatorie_vuoto(), excel_mese.nome_graduatorie(m["mese_dati"])
            else:
                contenuto, nome = excel_mese.excel_graduatorie(conn, *mensile.periodo_dati(m)), excel_mese.nome_graduatorie(m["mese_dati"])
        finally:
            conn.close()
        risposta = send_file(io.BytesIO(contenuto), mimetype=XLSX, as_attachment=True, download_name=nome)
        risposta.headers["Cache-Control"] = "no-store"  # può contenere dati personali dei candidati
        return risposta

    # --- email di richiesta
    @bp.get("/api/impostazioni/email")
    @protezione
    @solo_admin
    def api_impostazioni_email():
        conn = _conn()
        try:
            return jsonify(mensile.impostazioni_email(conn))
        finally:
            conn.close()

    @bp.put("/api/impostazioni/email")
    @protezione
    @solo_admin
    def api_impostazioni_email_salva():
        conn = _conn()
        try:
            return jsonify(mensile.salva_impostazioni_email(conn, request.get_json(silent=True) or {}, utente_corrente()))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/email-compilazione/invia")
    @protezione
    @solo_admin
    def api_invia_compilazione(mese: str):
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            mensile.verifica_aperto(conn, mese)
            email = mensile.email_compilazione(conn, m)
            if email["mancanti"]:
                return jsonify({"error": "Manca: " + ", ".join(email["mancanti"])}), 400
            return _invia(conn, "compilazione", mese, None, email["destinatari"], email["oggetto"], email["corpo"])
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    def _invia(conn, tipo, mese, numero_bando, destinatari, oggetto, corpo, cc=None):
        try:
            prova = posta.invia(destinatari, oggetto, corpo, cc=cc)
        except posta.PostaErrore as e:
            mensile.registra_invio(conn, tipo, mese, numero_bando, utente_corrente(), destinatari, oggetto, "errore", str(e))
            return jsonify({"error": str(e)}), 502
        mensile.registra_invio(conn, tipo, mese, numero_bando, utente_corrente(), destinatari, oggetto, "prova" if prova else "inviata")
        if tipo == "sollecito" and not prova:
            mensile.segna(conn, mese, numero_bando, "inviata", utente_corrente(), destinatari, oggetto)
        return jsonify({"ok": True, "prova": prova})

    # --- solleciti per bando
    @bp.get("/api/monitoraggi/<mese>/solleciti")
    @protezione
    def api_solleciti(mese: str):
        conn = _conn()
        try:
            m = _trova(conn, mese)
            if not m:
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            return jsonify({"etichetta": mensile.etichetta(m["mese_dati"]), "etichetta_dati": mensile.etichetta(m["mese_dati"]),
                            "mese_dati": m["mese_dati"], "stato": m["stato"], "solleciti": mensile.solleciti(conn, mese), "posta": posta.stato()})
        finally:
            conn.close()

    def _monitoraggio_del_periodo(conn, mese_dati: str):
        """Il monitoraggio del mese dei dati; se non c'è lo crea (mese successivo), come al primo invio dallo Stato complessivo.
        Ritorna (mese, None) oppure (None, risposta di errore)."""
        esistente = conn.execute("SELECT mese FROM monitoraggio_mese WHERE mese_dati = ? ORDER BY mese DESC LIMIT 1", (mese_dati,)).fetchone()
        if esistente:
            return esistente["mese"], None
        mese_monitoraggio = mensile.mese_successivo(mese_dati)
        if _trova(conn, mese_monitoraggio):
            return None, (jsonify({"error": "Esiste già un monitoraggio per il mese successivo, associato a un altro periodo di dati"}), 409)
        mensile.crea(conn, mese_monitoraggio, mese_dati, utente_corrente())
        difformita.sincronizza(conn, mese_monitoraggio, "primo sollecito dallo Stato complessivo", utente_corrente())
        return mese_monitoraggio, None

    @bp.post("/api/monitoraggi/per-mese-dati")
    @protezione
    @solo_admin
    def api_monitoraggio_per_mese_dati():
        """Dallo Stato complessivo (spec 009): il monitoraggio in cui inviare la comunicazione di un atto, creato se manca."""
        mese_dati = str((request.get_json(silent=True) or {}).get("mese_dati") or "")
        if not mensile.mese_valido(mese_dati):
            return jsonify({"error": "Mese dei dati non valido"}), 400
        conn = _conn()
        try:
            gia = conn.execute("SELECT 1 FROM monitoraggio_mese WHERE mese_dati = ?", (mese_dati,)).fetchone()
            mese_monitoraggio, errore = _monitoraggio_del_periodo(conn, mese_dati)
            return errore or jsonify({"mese": mese_monitoraggio, "creato": not gia})
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    @bp.get("/api/monitoraggi/solleciti-periodo")
    @protezione
    @solo_admin
    def api_solleciti_periodo():
        """Stato invii del mese dei dati, anche prima di aprire il monitoraggio mensile."""
        mese_dati = request.args.get("mese_dati")
        if not mensile.mese_valido(mese_dati):
            return jsonify({"error": "Mese dei dati non valido"}), 400
        conn = _conn()
        try:
            r = conn.execute("SELECT mese FROM monitoraggio_mese WHERE mese_dati = ? ORDER BY mese DESC LIMIT 1", (mese_dati,)).fetchone()
            m = mensile.leggi(conn, r["mese"]) if r else None
            mese_monitoraggio = m["mese"] if m else None
            return jsonify({"monitoraggio": mese_monitoraggio, "mese_dati": mese_dati,
                            "etichetta_dati": mensile.etichetta(mese_dati), "stato": m["stato"] if m else None,
                            "solleciti": mensile.solleciti(conn, mese_monitoraggio) if m else {}, "posta": posta.stato()})
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/solleciti-periodo/invia")
    @protezione
    @solo_admin
    def api_sollecito_periodo_invia():
        corpo = request.get_json(silent=True) or {}
        mese_dati = str(corpo.get("mese_dati") or "")
        numero = str(corpo.get("numero_bando") or "").strip()
        oggetto, testo = str(corpo.get("oggetto") or "").strip(), str(corpo.get("corpo") or "")
        destinatari = mensile.dividi_indirizzi(corpo.get("destinatari") or [])
        if not mensile.mese_valido(mese_dati):
            return jsonify({"error": "Mese dei dati non valido"}), 400
        if not numero or not oggetto or not testo.strip():
            return jsonify({"error": "Bando, oggetto e testo sono obbligatori"}), 400
        if not destinatari:
            return jsonify({"error": "Nessuna email RdP disponibile per questo bando"}), 400
        if mensile.contiene_dati_candidati(testo) or mensile.contiene_dati_candidati(oggetto):
            return jsonify({"error": "Il testo sembra contenere un codice fiscale: invio bloccato"}), 400
        conn = _conn()
        try:
            estranei = sorted(set(destinatari) - mensile.email_rdp(conn, numero))
            if estranei:
                return jsonify({"error": "Non sono RdP di questo bando: " + ", ".join(estranei)}), 400
            bloccata = _fonti_non_pronte(conn)
            if bloccata:
                return bloccata
            mese_monitoraggio, errore = _monitoraggio_del_periodo(conn, mese_dati)
            if errore:
                return errore
            mensile.verifica_aperto(conn, mese_monitoraggio)
            if numero in mensile.solleciti(conn, mese_monitoraggio) and not corpo.get("conferma"):
                return jsonify({"error": "Sollecito già segnato come inviato", "gia_inviato": True}), 409
            risposta, codice_http = _invia(conn, "sollecito", mese_monitoraggio, numero, destinatari, oggetto, testo)
            return risposta, codice_http
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        finally:
            conn.close()

    @bp.put("/api/monitoraggi/solleciti-periodo/spunta")
    @protezione
    @solo_admin
    def api_sollecito_periodo_spunta():
        corpo = request.get_json(silent=True) or {}
        mese_dati = str(corpo.get("mese_dati") or "")
        numero = str(corpo.get("numero_bando") or "").strip()
        if not mensile.mese_valido(mese_dati) or not numero:
            return jsonify({"error": "Mese e bando sono obbligatori"}), 400
        conn = _conn()
        try:
            mese_monitoraggio, errore = _monitoraggio_del_periodo(conn, mese_dati)
            if errore:
                return errore
            mensile.verifica_aperto(conn, mese_monitoraggio)
            if bool(corpo.get("inviata")):
                mensile.segna(conn, mese_monitoraggio, numero, "inviata_a_mano", utente_corrente())
            else:
                mensile.togli_segno(conn, mese_monitoraggio, numero)
            return jsonify({"ok": True, "monitoraggio": mese_monitoraggio, "solleciti": mensile.solleciti(conn, mese_monitoraggio)})
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.post("/api/monitoraggi/<mese>/solleciti/invia")
    @protezione
    @solo_admin
    def api_sollecito_invia(mese: str):
        corpo = request.get_json(silent=True) or {}
        numero = str(corpo.get("numero_bando") or "").strip()
        oggetto, testo = str(corpo.get("oggetto") or "").strip(), str(corpo.get("corpo") or "")
        destinatari = mensile.dividi_indirizzi(corpo.get("destinatari") or [])
        conn = _conn()
        try:
            bloccata = _fonti_non_pronte(conn)
            if bloccata:
                return bloccata
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            mensile.verifica_aperto(conn, mese)
            if not numero or not oggetto or not testo.strip():
                return jsonify({"error": "Bando, oggetto e testo sono obbligatori"}), 400
            scelte = mensile.indirizzi_messaggio(conn, mese, numero)  # chi è stato tolto dal messaggio non lo riceve neanche da qui
            destinatari = [d for d in destinatari if d not in scelte["esclusi"]]
            if not destinatari:
                return jsonify({"error": "Nessuna email RdP disponibile per questo bando"}), 400
            estranei = sorted(set(destinatari) - mensile.email_rdp(conn, numero))
            if estranei:
                return jsonify({"error": "Non sono RdP di questo bando: " + ", ".join(estranei)}), 400
            if mensile.contiene_dati_candidati(testo) or mensile.contiene_dati_candidati(oggetto):
                return jsonify({"error": "Il testo sembra contenere un codice fiscale: invio bloccato"}), 400
            if numero in mensile.solleciti(conn, mese) and not corpo.get("conferma"):
                return jsonify({"error": "Sollecito già segnato come inviato", "gia_inviato": True}), 409
            return _invia(conn, "sollecito", mese, numero, destinatari, oggetto, testo, cc=scelte["cc"])
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    @bp.put("/api/monitoraggi/<mese>/solleciti/<path:numero>")
    @protezione
    @solo_admin
    def api_sollecito_spunta(mese: str, numero: str):
        inviata = bool((request.get_json(silent=True) or {}).get("inviata"))
        conn = _conn()
        try:
            if not _trova(conn, mese):
                return jsonify({"error": "Monitoraggio non trovato"}), 404
            mensile.verifica_aperto(conn, mese)
            if inviata:
                mensile.segna(conn, mese, numero, "inviata_a_mano", utente_corrente())
            else:
                mensile.togli_segno(conn, mese, numero)
            return jsonify({"ok": True, "solleciti": mensile.solleciti(conn, mese)})
        except mensile.MeseChiuso as e:
            return jsonify({"error": str(e)}), 409
        finally:
            conn.close()

    return bp
