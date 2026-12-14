# Feature Specification: Conferma dei referenti sui dati dei file Excel del monitoraggio

**Feature Branch**: `014-conferma-referenti-excel`

**Created**: 2026-12-14

**Status**: Da decidere e progettare. Solo l'idea: niente da realizzare finché l'utente non la riprende.

**Input**: Richiesta dell'utente del 2026-12-14: trovare un modo perché i vari referenti confermino i loro dati sul file Excel che verrà mandato. «Dobbiamo vederlo dopo, segna questa cosa come spec da decidere e progettare.»

## Contesto (2026-12-14)

- Da adesso i file del monitoraggio (scorrimenti, graduatorie e bandi) non vengono più compilati a mano: si scaricano dal software, già pronti da inviare. Al più, dopo averli scaricati, si verificano con l'AI. Il file scaricato non ha righe evidenziate né note: quello che non va si vede e si sistema prima, nella pagina del monitoraggio (difformità).
- Il file della segreteria è la fonte dei nominativi e degli atti. Selezioni Online e URP servono per i controlli.
- A novembre 2026, il confronto con URP ha dato questo risultato: file della segreteria senza persone mancanti né in più. Selezioni Online aveva 6 nominativi in più e 3 mancanti. Il file compilato a mano dai colleghi aveva 15 persone mancanti.
- Per ora STRUTTURA RICHIEDENTE, PROT. RICHIESTA e PROVVEDIMENTO DG restano vuote nel file degli scorrimenti, perché nessuna fonte affidabile le ha (decisione del 2026-12-14). Le conferme dei referenti potrebbero essere anche il modo per completarle.
- Ci sono già un'area referenti (link via email, «Segnala errore» su ogni riga, spec 009) e «Chiedi verifica» dei file del mese agli RdP del bando (spec 011).

## Da decidere

- **Chi conferma.** Gli RdP del bando, i coordinatori di profilo, le persone dell'ufficio, o la segreteria per tutto?
- **Che cosa conferma.** Le righe del proprio bando (nominativi, protocolli, date, tipologia)? Le colonne oggi vuote (struttura, richiesta, DG)?
- **Dove e come conferma.** Nell'area referenti, riga per riga o bando per bando? Oppure con un link via email, come «Chiedi verifica»? Con «confermo» / «c'è un errore» e una nota?
- **Quando.** Prima di scaricare il file da inviare, cioè durante la revisione? Quali scadenze e solleciti?
- **Cosa succede alle conferme mancanti.** Il file si scarica comunque? Il monitoraggio mostra cosa non è stato confermato? Si può chiudere il mese?
- **Cosa succede a una correzione.** Chi la applica (amministratore o segreteria) e su quale fonte (file della segreteria, SOL)? Come resta traccia di chi ha confermato o corretto e quando?
- **Dati personali.** Che cosa vede ogni referente: solo i nominativi dei suoi bandi? Coerenza con il Principio II della costituzione.

## Da progettare dopo le decisioni

- Stato di conferma per riga o per bando, nel database, con autore e data.
- Vista nel monitoraggio: confermati, da confermare, contestati.
- Email di richiesta e di sollecito, con le stesse regole di indirizzi delle comunicazioni del monitoraggio.
- Rapporto con «Chiedi verifica» (spec 011) e con «Segnala errore» (spec 009): unire o tenere separati.
