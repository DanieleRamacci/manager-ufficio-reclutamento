# Tasks: Concorsi deserti, revocati, senza esito ed esportazione Excel

- [X] T001 [US1] Regole deserto/revocato e tipo call_deserto in monitoraggio/classifica.py; test
- [X] T002 [US1] Schema 34: documento con le nuove categorie e riclassificazione in monitoraggio/db.py; test di migrazione
- [X] T003 [US1] Deserti e revoche nello stato complessivo, deserto URP dal protocollo SOL, segreteria non applicabile in monitoraggio/atti.py; test
- [X] T004 [US3] Righe senza esito (concorsi pubblici, scadenza > 12 mesi) in monitoraggio/atti.py; test
- [X] T005 [US4] API esporta-excel (amministrazione e area referenti); test
- [X] T006 [US2, US4] Filtri, Anno ed Esporta in riepilogo.html e consulta.html; App.esportaExcel in app.js
- [X] T007 [US2] Schede Deserti e Revocati nel monitoraggio (monitoraggi.html, consulta.html)
- [X] T008 Suite di test, controllo JS, rilascio
- [X] T010 [US5] Conteggio non ammessi (schema 35), giudizio sul concorso senza esito con file della segreteria e sua copertura; API di controllo e avanzamento; pulsante, filtro «Probabili deserti» ed esito nell'Excel; test
- [X] T011 [US6] Stato del deserto sulle righe (certo, senza provvedimento, graduatoria mancante, da verificare, in corso con attività negli ultimi 6 mesi); richiesta ai referenti (schema 36, API, finestra); scheda «Concorsi deserti» nello stato complessivo e nell'area referenti; scheda sempre visibile nel monitoraggio; test
- [X] T012 [US7] Sedi con graduatoria generale e senza vincitori su SOL; conteggio delle sedi da controllare; esito segnato a mano (schema 37, API, pulsanti); email per la sede; test
- [X] T013 [US6] Concorsi con i candidati convocati alle prove (avviso SOL call_convocazioni_candidati o URP) senza limite di 12 mesi; stato «convocati ma nessun punteggio» dopo 45 giorni; email; etichetta «Concorso senza esito»; test
- [X] T014 [US7] Codice di un bando con graduatoria generale senza nessun punteggio su SOL mentre altri codici li hanno: «probabile deserto: codice senza punteggi» (conta tra i probabili deserti), email; test
- [ ] T009 Verifica nell'app con i dati reali (367.391, 367.455, 367.433)
