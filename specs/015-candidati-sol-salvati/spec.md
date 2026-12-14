# Feature Specification: Candidati di Selezioni Online salvati e confrontati con il file della segreteria

**Feature Branch**: `015-candidati-sol-salvati`

**Created**: 2026-12-14. **Status**: Realizzata il 2026-12-14, da provare sul monitoraggio di novembre 2026.

**Input**: richiesta dell'utente del 2026-12-14: «se puoi prendere i candidati da Selezioni Online quando io mi collego e anche facendo un confronto con il file della segreteria io preferirei, in questo modo non devo sempre andare a prendere il file, scaricarlo e ricaricarlo […] poi fai il confronto con il file della segreteria e se ci sono discrepanze di numero e nominativi o date me lo segnali nel riepilogo e anche nella vista della segreteria sulle anomalie».

## Contesto

Fino a oggi i candidati delle graduatorie per il file «Graduatorie e bandi» venivano dall'export «Punteggi» di Selezioni Online, scaricato e caricato a mano. La verifica dei punteggi (spec 004) li leggeva già da Selezioni Online con la sessione dell'utente, ma li teneva solo in memoria: si perdevano a ogni riavvio e all'uscita da Selezioni Online. Così un'estrazione vecchia lasciava fuori le graduatorie più recenti (novembre 2026: 8 graduatorie del 27-30/11).

## Requisiti

- **FR-001**: L'ultima lettura dei candidati di ogni scheda SOL MUST essere salvata nel database (tabella `candidati_sol`). Sostituisce la precedente e resta dopo un riavvio o l'uscita da Selezioni Online.
- **FR-002**: Il file «Graduatorie e bandi» MUST prendere i candidati dalla lettura salvata. L'estrazione «Punteggi» caricata vale solo se ha la graduatoria ed è più recente della lettura. Per un bando a più sedi si usano le letture di tutte le sedi.
- **FR-003**: Per ogni graduatoria del mese il software MUST confrontare Selezioni Online con il file della segreteria. Le differenze sono anomalie da verificare, perché l'errore può essere dell'una o dell'altro:
  - nominativi presenti in una sola fonte;
  - posizioni e punteggi diversi;
  - numero dei candidati in graduatoria diverso;
  - protocollo della graduatoria diverso o mancante;
  - data della graduatoria diversa da quella dell'atto.
- **FR-004**: Le anomalie MUST comparire nell'elenco «Da controllare prima di scaricare» del riepilogo e nella scheda «Anomalie» della pagina della segreteria («Rilevate dal confronto delle fonti»).
- **FR-005**: Che i candidati siano letti da Selezioni Online non è un'anomalia e NON va segnalato.

## Dati personali (Principio II)

Questa spec è la decisione che permette di salvare i nominativi dei candidati nel database: solo nella tabella `candidati_sol`, visibili solo a utenti autenticati, mai nei log, mai inviati a servizi esterni. I test verificano che i nominativi non finiscano in altre tabelle.
