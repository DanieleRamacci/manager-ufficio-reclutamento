# Feature Specification: Assistente ChatGPT sul monitoraggio (MCP) e ruolo «responsabile informatico»

**Feature Branch**: `013-assistente-chatgpt-mcp`

**Created**: 2026-12-04

**Status**: Bozza, chiarimenti risolti il 2026-12-04

**Input**: Richiesta dell'utente del 2026-12-04: usare ChatGPT (account Edu) per interagire con il sistema oltre che dall'interfaccia, da un Progetto ChatGPT dedicato. Dalla chat: resoconti sullo stato del monitoraggio e sullo stato complessivo, informazioni su un bando, verifiche incrociate con i dati del sito e con URP e Selezioni Online, lettura dei PDF in caso di dubbio, segnalazioni di dati non corretti, azioni dirette come aprire il monitoraggio del mese o inviare le email, «come se lo stessi facendo io». Include anche i dati arrivati dal protocollo. Nuovo ruolo «responsabile informatico» con un perimetro definito.

## Contesto (2026-12-04)

- Il sito non è collegato all'SSO del CNR. Oggi si entra in due modi:
  - con il ticket di Selezioni Online (login su SOL, il sito legge il cookie);
  - con un link monouso inviato all'indirizzo registrato in Utenti, solo per i visualizzatori e sempre in sola lettura.
- Ruoli esistenti: amministratore, dirigente, segreteria, lettura.
- I connettori personalizzati di ChatGPT usano un server MCP remoto con autenticazione OAuth. Su ChatGPT Edu un amministratore del workspace li deve abilitare.
- I punteggi dei candidati si leggono da SOL solo con la sessione SOL di chi è collegato. Di notte non si leggono. Nel database ci sono i conteggi e, per gli amministratori, i nominativi.

## Decisioni (2026-12-04)

- L'autenticazione per ChatGPT la gestisce il sito. Deve funzionare **senza** login a SOL e senza SSO CNR, con un codice monouso inviato via email all'indirizzo registrato. Il login con il ticket di SOL è un'alternativa facoltativa.
- ChatGPT agisce **come l'utente che lo ha collegato**, con il suo ruolo e niente di più.
- I documenti pubblicati su URP e Selezioni Online sono pubblici: ChatGPT può leggerli integralmente, servono per i controlli incrociati e per la verifica delle difformità a fine monitoraggio. Questa spec è l'eccezione prevista dal Principio II della costituzione, limitata ai documenti pubblici.
- Punteggi e nominativi dei candidati salvati nel database **non** vengono mai dati a ChatGPT, qualunque sia il ruolo.
- Nuovo ruolo **responsabile informatico**:
  - vede tutti i bandi, il file della segreteria e il monitoraggio come l'amministratore, comprese le sezioni File e Riepilogo;
  - invia le email per le difformità e fa segnalazioni;
  - non vede i punteggi nel sito, ma ha i link a SOL e alla pagina dei punteggi di SOL, che potrà aprire se l'amministratore lo abilita su SOL.

## Anticipato nella dashboard (2026-12-09)

Su richiesta dell'utente la parte di US9 che non dipende da ChatGPT è già nel sito (schema 38, tabella `errore_lettura`):
- su ogni atto del monitoraggio c'è il pulsante «Errore di lettura…»: si spunta cosa il software non ha letto bene, la fonte, il tipo giusto e il link, e si può indicare che i dati sono giusti. In quel caso la riga non è più una difformità, non parte l'email e il registro la conta come corretta;
- la scheda «Errori di lettura» elenca le segnalazioni di tutti i mesi, permette di segnalare un atto non rilevato e di scaricare il report in Markdown per correggere il software.

Nello stesso giorno: le rettifiche di graduatoria sono seguite come graduatorie e scorrimenti (difformità ed email ai referenti), e gli scorrimenti scritti come «Graduatoria - utilizzo», «Utiizzo graduatoria» o «scrrimento» sono riconosciuti.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Collegare ChatGPT al sito (Priority: P1)

Un amministratore o un responsabile informatico aggiunge il connettore «Monitoraggio CNR» in ChatGPT Edu. ChatGPT apre la pagina di autorizzazione del sito, dove l'utente scrive il suo nome utente e riceve un codice nella casella registrata. Dopo l'inserimento del codice, ChatGPT è collegato a nome dell'utente. In alternativa l'utente entra con il ticket di Selezioni Online. In Impostazioni l'utente vede i propri collegamenti e li revoca; l'amministratore vede e revoca quelli di tutti.

**Why this priority**: senza un accesso sicuro nessun'altra funzione si può usare.

**Independent Test**: collegare ChatGPT con il codice email e verificare che la chat legga lo stato generale. Revocare e verificare che la chat riceva «accesso revocato».

**Acceptance Scenarios**:

1. **Given** un utente registrato con email, **When** chiede il codice dalla pagina di autorizzazione, **Then** il codice arriva solo all'indirizzo registrato, vale 15 minuti e si usa una volta sola.
2. **Given** un nome utente sconosciuto o senza email, **When** si chiede il codice, **Then** la pagina mostra lo stesso messaggio neutro di un invio riuscito e non parte nessuna email.
3. **Given** un'autorizzazione concessa, **When** passano fino a 30 giorni senza revoca, **Then** ChatGPT resta collegato senza chiedere di nuovo il codice. Dopo 30 giorni il codice va richiesto.
4. **Given** un collegamento revocato in Impostazioni o un utente tolto dagli utenti, **When** ChatGPT chiama il sito, **Then** la chiamata è rifiutata subito.
5. **Given** una richiesta di autorizzazione che chiede di tornare a un indirizzo diverso da quelli di ChatGPT, **When** arriva al sito, **Then** viene rifiutata.
6. **Given** un utente con ruolo «lettura», **When** collega ChatGPT, **Then** può solo leggere i dati della consultazione.

---

### User Story 2 - Resoconti e informazioni dalla chat (Priority: P1)

Dalla chat l'utente chiede:
- «com'è andata stanotte?», «qual è la situazione generale?»;
- «a che punto è il monitoraggio di novembre?»;
- «dimmi tutto sul 367.550», «quali difformità sono aperte nel monitoraggio di novembre?»;
- «quali concorsi del 2026 sono probabilmente deserti?»;
- «cosa è arrivato da protocollo questa settimana?».

ChatGPT risponde con i dati del sito e con i link alle pagine della dashboard, di SOL e di URP.

**Why this priority**: è l'uso più frequente e non modifica nulla.

**Independent Test**: confrontare le risposte della chat con quanto mostra la dashboard per lo stesso utente.

**Acceptance Scenarios**:

1. **Given** l'utente chiede lo stato generale, **When** ChatGPT interroga il sito, **Then** riceve:
   - esito e ora delle ultime raccolte SOL e URP, e se una fonte è in attesa o fallita;
   - numero di difformità aperte;
   - concorsi deserti per stato;
   - protocolli in arrivo da approvare;
   - monitoraggio del mese in corso con la sua fase.
2. **Given** un numero di bando, **When** si chiede la scheda, **Then** ChatGPT riceve:
   - per ogni codice e atto: presenza su SOL, URP, file della segreteria e protocollo, con numero e data di protocollo;
   - difformità aperte e risolte;
   - stato deserto o senza esito con la motivazione;
   - link a SOL, a URP e alla pagina della dashboard.
3. **Given** un utente senza accesso ai punteggi, **When** chiede la scheda, **Then** non riceve conteggi né nominativi dei candidati, ma riceve il link alla pagina dei punteggi su SOL.
4. **Given** un amministratore, **When** chiede la scheda, **Then** riceve al massimo i conteggi dei candidati (domande, con punteggi, V/I/S), mai i nominativi.
5. **Given** un dato che il sito non ha, per esempio perché la fonte non è stata raggiunta, **When** ChatGPT lo chiede, **Then** la risposta distingue «assente nella fonte» da «fonte non raggiunta» e dice a quando risale l'ultima lettura (Principio V).

---

### User Story 3 - Verifica incrociata e lettura dei documenti pubblici (Priority: P1)

L'utente chiede:
- «verifica il 367.580 su URP e SOL»;
- «a fine monitoraggio controlla se le difformità sono ancora vere»;
- «leggi la graduatoria, c'è un dubbio sul protocollo».

Il sito rilegge subito quel bando dalle pagine pubbliche di SOL e URP e ricalcola le difformità. ChatGPT riceve l'elenco dei documenti pubblici con i link e ne può leggere il testo per confrontare numero, data e protocollo con quanto risulta nel sito.

**Why this priority**: è il motivo principale per cui si vuole la chat: una controprova sulle fonti originali.

**Independent Test**: su un bando con una difformità nota, chiedere la verifica dalla chat. Controllare che la scheda si aggiorni anche nella dashboard e che il testo letto dal PDF pubblico corrisponda al documento.

**Acceptance Scenarios**:

1. **Given** un bando, **When** si chiede la verifica mirata, **Then** il sito rilegge solo quel bando, e i suoi codici, da SOL e URP pubblici. Le difformità vengono ricalcolate e la risposta dice cosa è cambiato rispetto a prima.
2. **Given** una verifica mirata dello stesso bando già in corso, **When** se ne chiede un'altra, **Then** la risposta dice che è già in corso, senza avviarne una seconda.
3. **Given** un documento pubblico di URP o SOL del bando, **When** ChatGPT ne chiede il testo, **Then** riceve il testo integrale con titolo, fonte, data e protocollo del documento.
4. **Given** un PDF scansionato senza testo, **When** se ne chiede il testo, **Then** la risposta dice che il testo non è leggibile e dà il link al documento.
5. **Given** un documento non pubblico (file della segreteria, documenti su Titulus), **When** ChatGPT ne chiede il testo, **Then** non lo riceve. Del file della segreteria riceve solo le righe dei dati come le vede l'utente nella dashboard.
6. **Given** un amministratore collegato con il ticket di SOL ancora valido, **When** chiede la verifica, **Then** si rileggono anche i conteggi dei punteggi. Senza ticket la risposta dice che per gli esiti V/I/S serve collegare SOL e dà il link.

---

### User Story 4 - Segnalare un dato non corretto (Priority: P1)

Dopo una verifica l'utente, o ChatGPT su sua richiesta, crea una segnalazione: «su URP la data della graduatoria del 367.580 è sbagliata». La segnalazione è visibile nella dashboard, con l'origine «via ChatGPT» e il nome dell'utente, e si gestisce come le altre.

**Independent Test**: creare una segnalazione dalla chat e trovarla nella dashboard con origine e autore.

**Acceptance Scenarios**:

1. **Given** un bando, un atto e una fonte, **When** si crea la segnalazione con una nota, **Then** compare nell'elenco delle segnalazioni del monitoraggio del mese dell'atto, oppure, se l'atto non è in nessun monitoraggio, in quello dello stato complessivo. Lo stato è «aperta».
2. **Given** una segnalazione uguale già aperta, **When** la si crea di nuovo, **Then** non si duplica e la risposta lo dice.
3. **Given** il responsabile informatico nella dashboard, **When** apre un bando o una difformità, **Then** può fare la stessa segnalazione dall'interfaccia.

---

### User Story 5 - Azioni dalla chat (Priority: P2)

Dalla chat l'utente fa le azioni che il suo ruolo gli permette nella dashboard:
- aprire il monitoraggio del mese, dopo l'anteprima;
- segnare un codice come deserto o non deserto, o annullare il segno;
- decidere su un protocollo in arrivo: approvare, correggere il tipo o scartare;
- avviare una raccolta SOL o URP o il confronto delle fonti.

Ogni azione chiede conferma in chat e finisce nello storico come «utente, via ChatGPT».

**Independent Test**: aprire dalla chat il monitoraggio di un mese di prova e verificare che la dashboard lo mostri con autore e origine.

**Acceptance Scenarios**:

1. **Given** l'utente chiede di aprire il monitoraggio di dicembre, **When** ChatGPT chiama l'azione, **Then** prima riceve l'anteprima (atti del mese, referenti trovati) e solo dopo la conferma il monitoraggio viene creato.
2. **Given** un monitoraggio già aperto per quel mese, **When** si chiede di aprirlo, **Then** la risposta lo dice e non ne crea un altro.
3. **Given** un utente il cui ruolo non permette l'azione, **When** ChatGPT la chiama, **Then** il sito la rifiuta con lo stesso controllo della dashboard (Principio IV).
4. **Given** un'azione esclusa (chiusura o riapertura del monitoraggio, gestione utenti, impostazioni, chiavi), **When** la si chiede dalla chat, **Then** non esiste tra le funzioni disponibili e la chat rimanda alla dashboard.

---

### User Story 6 - Email dalla chat (Priority: P2)

L'utente chiede «manda ai referenti le email per le difformità del monitoraggio di novembre» oppure «scrivi ai referenti del 367.550 se è andato deserto». ChatGPT prepara gli stessi messaggi che prepara la dashboard e li mostra: destinatari, copie, oggetto, testo. Dopo la conferma esplicita li invia dal sito, come il pulsante della dashboard. Gli invii finiscono nello stesso registro.

**Independent Test**: con la posta in modalità prova, chiedere l'invio dalla chat. Verificare che il registro degli invii riporti autore, origine e testo uguali a un invio dalla dashboard.

**Acceptance Scenarios**:

1. **Given** una richiesta di invio, **When** ChatGPT la prepara, **Then** riceve l'anteprima completa senza che parta nessuna email.
2. **Given** l'anteprima mostrata, **When** l'utente conferma, **Then** le email partono solo per i messaggi dell'anteprima confermata. Se nel frattempo i dati sono cambiati, il sito chiede una nuova anteprima.
3. **Given** messaggi già inviati per lo stesso mese e codice, **When** si chiede di nuovo l'invio, **Then** la risposta lo segnala come fa la dashboard e chiede una conferma specifica.
4. **Given** un testo modificato in chat, **When** si invia, **Then** il sito blocca i testi con dati dei candidati, come già fa per le richieste sui deserti.
5. **Given** il server di posta non configurato o in modalità prova, **When** si invia, **Then** la risposta lo dice chiaramente.

---

### User Story 7 - Ruolo «responsabile informatico» nella dashboard (Priority: P1)

L'amministratore crea in Utenti uno o più utenti con ruolo «responsabile informatico». Questi utenti:
- vedono tutti i bandi e lo stato complessivo come la segreteria;
- vedono il file della segreteria;
- vedono tutti i monitoraggi come l'amministratore, comprese le sezioni File e Riepilogo;
- inviano le email per le difformità e fanno segnalazioni.

Non vedono i punteggi. Dove l'amministratore vede i punteggi, loro vedono i link alla pagina del bando e dei punteggi su SOL.

**Independent Test**: entrare come responsabile informatico, con l'anteprima «vedi come» o con un utente di prova, e scorrere menu, monitoraggio, File, Riepilogo, segreteria e punteggi.

**Acceptance Scenarios**:

1. **Given** un responsabile informatico, **When** apre il menu, **Then** vede stato complessivo, monitoraggi, File e Riepilogo del mese, file della segreteria, segnalazioni, protocolli in arrivo e le attività da avviare, ma non Punteggi, Utenti, Impostazioni e chiavi.
2. **Given** un responsabile informatico, **When** chiama direttamente una pagina o un dato dei punteggi (elenco, candidati, Excel dei punteggi), **Then** il sito risponde «non autorizzato» (Principio IV).
3. **Given** una riga con i punteggi, **When** la vede un responsabile informatico, **Then** al posto dei numeri c'è il link «apri su SOL» alla pagina del bando e dei punteggi su SOL.
4. **Given** il monitoraggio del mese con difformità, **When** il responsabile informatico usa «Invia» o «Invia a tutti» per le comunicazioni e i solleciti, **Then** le email partono come per l'amministratore. Il registro mostra lui come autore.
5. **Given** il file della segreteria, **When** il responsabile informatico lo apre, **Then** lo vede. Il caricamento di una nuova versione resta della segreteria e dell'amministratore.
6. **Given** un'azione riservata all'amministratore (chiudere o riaprire il monitoraggio, gestire utenti, impostazioni e chiavi), **When** il responsabile informatico la tenta, **Then** è rifiutata.
7. **Given** un responsabile informatico, **When** apre il monitoraggio del mese, segna un deserto o approva un protocollo in arrivo, **Then** l'azione riesce come per l'amministratore e lo storico mostra lui come autore.
8. **Given** una difformità calcolata dai punteggi, **When** la vede un responsabile informatico, **Then** vede il rilievo con i numeri aggregati, mai i nomi, e non può aprire l'elenco dei candidati.

---

### User Story 8 - Controllo di fine monitoraggio: difformità giuste e atti sfuggiti (Priority: P1, richiesta del 2026-12-04)

Prompt tipo: «verifica che i dati del sito siano corretti, che tutte le difformità segnate nel monitoraggio attuale siano giuste e se ce ne sono di sfuggite».

ChatGPT segue un percorso fisso, guidato dal sito:
1. **Fonti aggiornate.** Le ultime raccolte di SOL e URP sono riuscite e recenti. Se no, lo dice e propone di rilanciarle.
2. **Verifica mirata di tutti gli atti del mese.** Il sito rilegge le pagine pubbliche dei bandi del mese e ricalcola. Se i bandi sono tanti procede a blocchi e ne riporta l'avanzamento.
3. **Ogni difformità aperta viene confermata o smentita.** Il controllo usa il documento pubblico, cioè numero e data di protocollo letti nel PDF di URP o SOL. Una difformità smentita diventa una segnalazione «falso positivo» con la prova (documento e pagina).
4. **Ricerca degli atti sfuggiti** con i controlli del catalogo (FR-041).
5. **Resoconto finale**, diviso in:
   - difformità confermate;
   - falsi positivi;
   - atti sfuggiti;
   - casi da chiedere ai referenti.

**Acceptance Scenarios**:

1. **Given** un monitoraggio aperto, **When** si chiede il controllo di fine monitoraggio, **Then** la chat riceve dal sito l'elenco dei passi e per ogni atto lo stato prima e dopo la verifica mirata.
2. **Given** una difformità «protocollo diverso» e il PDF pubblico che riporta il protocollo del file della segreteria, **When** ChatGPT lo legge, **Then** crea una segnalazione «falso positivo» con fonte, documento e testo trovato. La difformità resta visibile finché la gestisce un amministratore o un responsabile informatico, e nessun dato viene corretto in automatico (Principio I).
3. **Given** un documento su URP classificato «altro» con titolo «Utilizzo graduatoria…», **When** si cercano gli atti sfuggiti, **Then** il caso compare come «possibile scorrimento non riconosciuto» con il link.

### User Story 9 - Report degli errori di lettura per migliorare il software (Priority: P1, richiesta del 2026-12-04)

Durante i controlli, quando il problema non sta nei dati ma in come il software li ha letti, ChatGPT lo registra come **errore di lettura**. Esempi:
- un documento classificato male;
- un protocollo o una data letti male;
- il codice di una sede sbagliato;
- un bando non collegato.

A fine attività il sito produce il **report per lo sviluppo**: un documento scaricabile, leggibile anche dalla chat, da dare a Claude per correggere il software.

**Acceptance Scenarios**:

1. **Given** un errore di lettura, **When** ChatGPT lo registra, **Then** il registro tiene:
   - tipo (classificazione, protocollo, data, sede o codice, collegamento bando, falso positivo, atto sfuggito, altro);
   - fonte e bando;
   - documento con il link;
   - cosa ha letto il software e cosa riporta il documento;
   - autore e origine.
2. **Given** errori registrati, **When** si chiede il report, **Then** il sito restituisce un documento con:
   - gli errori raggruppati per tipo;
   - per ognuno il testo esatto della fonte (titolo, riga del PDF) e il valore atteso.
   Il documento è senza nominativi di candidati: le righe dei PDF che ne contengono riportano solo numero e data di protocollo.
3. **Given** un errore poi corretto nel software, **When** la raccolta successiva lo legge bene, **Then** il registro lo segna «risolto» e il report non lo ripete.

### User Story 10 - Resoconto degli scorrimenti (Priority: P1, richiesta del 2026-12-04)

Prompt tipo: «dammi il resoconto degli scorrimenti: quanti sono indicati e quanti non sono indicati nel software».

**Acceptance Scenarios**:

1. **Given** un monitoraggio, **When** si chiede il resoconto, **Then** la chat riceve:
   - gli scorrimenti del mese per fonte (URP, SOL, file della segreteria, protocolli in arrivo) e per tipologia (scorrimento, subentro, cessazione);
   - quanti sono su tutte le fonti;
   - quanti mancano su una o più fonti;
   - quanti risultano solo da una fonte e non sono nel monitoraggio, cioè «non indicati nel software»: protocolli in arrivo non approvati, documenti «altro» che sembrano scorrimenti, righe del file della segreteria non abbinate;
   - se è caricato il file scorrimenti compilato, quanti sono nel file e non nel monitoraggio e viceversa.
2. **Given** un conteggio, **When** l'utente chiede il dettaglio, **Then** la chat riceve l'elenco per bando e codice con i link, senza nominativi.

### User Story 11 - Verifica degli Excel del mese e preparazione dei file finali (Priority: P1, richiesta del 2026-12-04)

A fine controlli l'utente prepara i due Excel del mese da inviare per email, nel formato dei modelli del sito:
- scorrimenti, un foglio per gruppo di concorsi;
- graduatorie e bandi pubblicati.

Una parte delle righe è compilata a mano. Dalla chat l'utente chiede:
- «verifica che i dati inseriti nell'Excel corrispondano»;
- «preparami gli Excel corretti e completi».

Il sito fa i controlli della spec 011 e quelli aggiuntivi del catalogo (FR-042), poi genera i file finali dai modelli. ChatGPT riceve l'esito e il link per scaricarli. L'invio resta quello del flusso di revisione (spec 011), dopo la conferma.

**Acceptance Scenarios**:

1. **Given** il file scorrimenti compilato caricato nel sito, **When** si chiede la verifica, **Then** la chat riceve l'elenco di ciò che non torna con foglio, riga, bando, tipo di problema e correzione proposta. I nominativi sono trattati come indicato in FR-043.
2. **Given** la richiesta di preparare gli Excel, **When** il sito li genera, **Then**:
   - i file seguono i modelli;
   - le righe aggiunte o corrette rispetto al file compilato sono evidenziate e commentate con la fonte;
   - la chat riceve il riepilogo delle modifiche e i link di download, che richiedono l'accesso al sito.
3. **Given** righe che il sito non può completare da solo (es. tipologia non deducibile), **When** si preparano i file, **Then** restano evidenziate come «da completare» e la chat le elenca.
4. **Given** i file pronti, **When** l'utente chiede di inviarli, **Then** il sito mostra l'anteprima del messaggio di revisione e invia solo dopo la conferma (FR-022).

### Edge Cases

- **ChatGPT collegato e ruolo cambiato** nella dashboard: il ruolo si rilegge a ogni chiamata e vale subito.
- **Codice email**:
  - dopo 5 codici sbagliati il codice è annullato e se ne chiede un altro;
  - non si manda più di un codice al minuto allo stesso utente.
- **Più collegamenti dello stesso utente** (più account ChatGPT o più dispositivi): ognuno compare e si revoca a parte.
- **Fonte non raggiungibile durante la verifica mirata**: i dati salvati restano. La risposta dice che la fonte non è stata raggiunta e non segna niente come mancante (Principio V).
- **Raccolta notturna in corso** mentre si chiede la verifica mirata: la verifica aspetta o risponde «riprova tra poco», senza dati a metà.
- **Bando con più codici**: scheda e verifica riguardano tutti i codici. La risposta li separa.
- **Documento pubblico molto lungo**: il testo arriva a parti, con l'indicazione di quante sono.
- **Rimozione da URP o SOL**: un documento non più presente su URP o SOL non si legge più come «pubblico». Resta solo il suo riferimento.
- **Visualizzatori entrati con il link email**: oggi sono sempre in sola lettura. Con ChatGPT restano in sola lettura.
- **Anteprima «vedi come» dell'amministratore**: non vale per ChatGPT. Il collegamento è sempre dell'utente reale.

## Requirements *(mandatory)*

### Functional Requirements

**Collegamento e sicurezza**

- **FR-001**: Il sito MUST esporre un connettore per ChatGPT (server MCP remoto) raggiungibile solo in HTTPS e solo con un'autorizzazione valida.
- **FR-002**: L'autorizzazione MUST essere rilasciata dal sito stesso, dopo che l'utente ha dimostrato chi è:
  - con un codice monouso inviato solo all'indirizzo registrato in Utenti, valido 15 minuti, per al massimo 5 tentativi;
  - oppure con il ticket di Selezioni Online, come per l'accesso al sito.
- **FR-003**: L'autorizzazione MUST durare al massimo 30 giorni, rinnovata da sola mentre è in uso. MUST essere salvata solo come impronta e revocabile:
  - dall'utente per i suoi collegamenti;
  - dall'amministratore per tutti.
  Togliere un utente MUST revocare i suoi collegamenti.
- **FR-004**: Il ritorno dopo l'autorizzazione MUST essere ammesso solo verso gli indirizzi di ChatGPT indicati nella configurazione.
- **FR-005**: Ogni chiamata MUST verificare l'utente e il suo ruolo attuale con gli stessi controlli della dashboard, prima di leggere o modificare dati (Principio IV).
- **FR-006**: Ogni azione fatta dalla chat MUST finire nello storico con l'utente, l'origine «via ChatGPT», data e ora.
- **FR-007**: Chiavi, codici e ticket MUST NOT comparire nei log né nelle risposte.

**Lettura**

- **FR-010**: Funzioni di lettura disponibili secondo il ruolo:
  - stato generale;
  - stato di un monitoraggio ed elenco dei monitoraggi;
  - ricerca di bandi (numero, testo, anno, sede, stato) e scheda di un bando;
  - difformità di un mese o di un bando;
  - concorsi deserti e senza esito;
  - protocolli in arrivo;
  - storico delle attività e delle raccolte;
  - documenti pubblici di un bando con i link;
  - testo di un documento pubblico.
- **FR-011**: Le risposte MUST contenere i link alle pagine della dashboard e, dove esistono, a SOL e URP.
- **FR-012**: Il testo dei documenti MUST essere fornito solo per i documenti pubblicati su URP o Selezioni Online e ancora presenti. Anche integrale e anche se contiene nomi, perché è pubblico.
- **FR-013**: Nominativi dei candidati, punteggi individuali ed elenchi dei candidati salvati nel sito MUST NOT essere forniti alla chat, per nessun ruolo.
- **FR-014**: I conteggi derivati dai punteggi (domande, con punteggi, V/I/S, non ammessi) MAY essere forniti solo ai ruoli che li vedono nella dashboard.
- **FR-015**: I protocolli in arrivo MUST essere forniti con i campi che la dashboard mostra al ruolo: numero, data, oggetto, tipo proposto con la frase da cui viene, stato. I documenti su Titulus non si aprono mai.

**Azioni**

- **FR-020**: Funzioni di azione, ognuna con conferma in chat e controllo del ruolo:
  - verifica mirata di un bando (rilettura pubblica di SOL e URP e ricalcolo delle difformità);
  - apertura del monitoraggio del mese, dopo l'anteprima;
  - segna o annulla deserto e non deserto;
  - segnalazione di dato non corretto;
  - decisione sui protocolli in arrivo;
  - preparazione e invio delle email già previste dalla dashboard;
  - avvio delle attività di raccolta e confronto.
- **FR-021**: La verifica mirata MUST rileggere solo il bando indicato e i suoi codici, rispettando le pause verso le fonti. MUST NOT sovrapporsi a una raccolta della stessa fonte in corso.
- **FR-022**: L'invio di email MUST avvenire in due passi:
  1. anteprima con destinatari, copie, oggetto e testo;
  2. invio confermato dei soli messaggi dell'anteprima.
  MUST usare gli stessi testi, controlli, registro e modalità prova della dashboard.
- **FR-023**: MUST NOT esistere funzioni per:
  - chiudere o riaprire un monitoraggio;
  - gestire utenti, impostazioni e chiavi;
  - scrivere su SOL, URP o Titulus (Principio III).
- **FR-024**: La segnalazione di dato non corretto MUST indicare bando, codice, atto, fonte e nota. MUST comparire nella dashboard con origine e autore, e MUST NOT duplicare una segnalazione uguale aperta.

**Ruolo responsabile informatico**

- **FR-030**: Nuovo ruolo «responsabile informatico», assegnabile dall'amministratore in Utenti.
- **FR-031**: Il ruolo MUST poter vedere:
  - stato complessivo e bandi come la segreteria;
  - file della segreteria, in sola lettura;
  - tutti i monitoraggi come l'amministratore, comprese le sezioni File e Riepilogo;
  - difformità, segnalazioni, concorsi deserti e protocolli in arrivo, in sola lettura.
- **FR-032**: Il ruolo MUST poter inviare le comunicazioni e i solleciti per le difformità, e fare e gestire segnalazioni.
- **FR-033**: Il ruolo MUST NOT vedere i punteggi:
  - né le pagine e i dati dei punteggi;
  - né l'elenco dei candidati;
  - né l'Excel dei punteggi.
  Il blocco vale anche chiamando i dati direttamente. Al loro posto MUST vedere i link alla pagina del bando e dei punteggi su SOL. Vede però i rilievi e gli stati calcolati dai punteggi, con i soli numeri aggregati e mai i nomi (es. «nessun esito V/I/S compilato su SOL», «protocollo non valorizzato sui candidati (12)», «possibile deserto: convocati ma nessun punteggio»), anche via ChatGPT, perché servono per le email sulle difformità (decisione dell'utente del 2026-12-04).
- **FR-034**: Il ruolo MUST poter fare tutte le azioni dell'amministratore (aprire il monitoraggio del mese, segnare o annullare deserto e non deserto, decidere sui protocolli in arrivo, avviare raccolte, confronto e verifiche mirate, inviare email) tranne: chiudere o riaprire i monitoraggi; gestire utenti, impostazioni e chiavi; caricare il file della segreteria; collegare SOL per leggere i punteggi (decisione dell'utente del 2026-12-04).
- **FR-035**: Dalla chat il ruolo MUST avere lo stesso perimetro che ha nella dashboard.

**Controlli di fine monitoraggio (richiesta del 2026-12-04)**

- **FR-040**: Il sito MUST offrire il controllo di fine monitoraggio (US8) come percorso a passi:
  - fonti, verifica mirata, conferma delle difformità, atti sfuggiti, resoconto;
  - ogni passo restituisce il suo esito e può essere ripreso se interrotto.
- **FR-041**: Catalogo dei controlli sugli atti, in aggiunta ai rilievi già esistenti:

  **Atti sfuggiti**
  - **a.** Documenti URP o SOL del periodo classificati «altro» il cui titolo o tipo SOL fa pensare a graduatoria, scorrimento o utilizzo, rettifica, deserto o revoca.
  - **b.** Protocolli in arrivo da Titulus del periodo non approvati o non abbinati a nessun atto del monitoraggio.
  - **c.** Righe del file della segreteria del periodo non abbinate a nessun atto delle fonti pubbliche.
  - **d.** Scorrimenti registrati su SOL (candidati S con protocollo di assunzione) senza uno scorrimento nel monitoraggio.

  **Coerenza**
  - **e.** Lo stesso numero di protocollo usato per atti o bandi diversi.
  - **f.** Date incoerenti:
    - data del protocollo successiva alla pubblicazione;
    - graduatoria anteriore alla scadenza delle domande;
    - atto assegnato a un mese diverso da quello del protocollo.
  - **g.** Rettifica senza la graduatoria che rettifica.
  - **h.** Subentro senza una rinuncia registrata; scorrimento senza l'autorizzazione del DG tra i protocolli in arrivo, solo dove la segreteria la registra.
  - **i.** Vincitori su SOL più dei posti del bando o del codice.
  - **j.** Codice o sede dell'atto diverso tra le fonti.

  **Controprova sul documento pubblico**, fatta da ChatGPT e registrata
  - **k.** Numero e data di protocollo nel PDF diversi da quelli registrati.
  - **l.** Codici dichiarati deserti nella graduatoria generale ma non segnati nel sito.
  - **m.** Numero di vincitori nel PDF diverso dai V su SOL. Si confronta solo il numero.

  Ogni controllo produce un rilievo con la prova (fonte, documento, link) e non corregge nulla (Principio I).
- **FR-042**: Catalogo dei controlli sugli Excel del mese, in aggiunta a quelli della spec 011:

  **File scorrimenti**
  - righe «TOTALE UNITÀ» diverse dal numero di righe;
  - «N. posizioni» diverso dal numero di nominativi della riga;
  - stesso nominativo in due scorrimenti del mese;
  - bando non riconoscibile o in un foglio di un altro gruppo;
  - protocollo del provvedimento del DG o di reclutamento mancante o diverso da quello del monitoraggio;
  - data fuori dal mese;
  - tipologia mancante o diversa da quella attesa.

  **File graduatorie e bandi**
  - ogni graduatoria e bando del mese presente;
  - posti e protocollo uguali a quelli pubblicati;
  - nessuna riga di un mese diverso.
- **FR-043**: I nominativi presenti negli Excel caricati e nel file della segreteria sono trattati così: il confronto persona per persona lo fa solo il sito; la chat riceve foglio, riga, bando e tipo di problema senza il nome (es. «foglio CTER, riga 14: nominativo non presente nel file della segreteria») e il link alla pagina del sito dove l'utente autorizzato vede il nome. Nessun nominativo non pubblico va a ChatGPT (decisione del 2026-12-04, opzione consigliata).
- **FR-044**: Il sito MUST generare gli Excel finali del mese dai modelli esistenti, unendo il file compilato con i dati del monitoraggio:
  - le righe aggiunte o corrette sono evidenziate e commentate con la fonte;
  - quelle non completabili sono segnate «da completare».
  I file restano nel sito e si scaricano solo con l'accesso.
- **FR-045**: Registro degli errori di lettura (US9) con il report per lo sviluppo scaricabile e leggibile dalla chat. Il report:
  - è senza nominativi dei candidati;
  - tiene aperto un errore finché una lettura successiva non lo smentisce.
- **FR-046**: Il resoconto degli scorrimenti (US10) MUST contare gli scorrimenti per fonte, per tipologia e per stato (su tutte le fonti, mancanti, non indicati nel software, solo nel file). Su richiesta MUST dare il dettaglio per bando e codice.

### Key Entities

- **Collegamento ChatGPT**: utente, come si è autenticato (codice email o ticket SOL), quando è stato creato e usato l'ultima volta, scadenza, stato (attivo o revocato, da chi e quando). Le chiavi sono salvate solo come impronta.
- **Codice di autorizzazione**: utente, impronta del codice, scadenza, tentativi rimasti. Monouso.
- **Azione via ChatGPT**: voce dello storico con utente, azione, oggetto (mese, bando, codice), esito, data e ora, origine.
- **Segnalazione di dato non corretto**: bando, codice, atto, fonte, nota, autore, origine (dashboard o ChatGPT), stato.
- **Errore di lettura**: tipo, fonte, bando e codice, documento con link, valore letto dal software, valore nel documento, prova (testo della fonte senza nominativi), autore, origine, stato (aperto o risolto).
- **Controllo di fine monitoraggio**: mese, passi con esito e avanzamento, data, autore. Contiene i rilievi trovati, i falsi positivi e gli atti sfuggiti.
- **Ruolo «responsabile informatico»**: nuovo valore dei ruoli degli utenti con il perimetro di FR-031…FR-034.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Un utente registrato collega ChatGPT al sito in meno di 3 minuti, senza login a SOL.
- **SC-002**: Le risposte della chat su stato generale, monitoraggio e scheda bando coincidono al 100% con la dashboard dello stesso utente, sugli stessi dati.
- **SC-003**: La verifica mirata di un bando restituisce l'esito in meno di 2 minuti per un bando fino a 10 codici.
- **SC-004**: Nessun nominativo né punteggio individuale salvato nel sito arriva alla chat, per nessun ruolo. Lo verificano test automatici su tutte le funzioni.
- **SC-005**: Ogni azione fatta dalla chat compare nello storico con autore e origine.
- **SC-006**: Un collegamento revocato smette di funzionare alla chiamata successiva.
- **SC-007**: Il responsabile informatico completa un giro di invio delle email per le difformità del mese senza l'aiuto dell'amministratore e senza vedere i punteggi.

## Assumptions

- Un amministratore del workspace ChatGPT Edu abilita i connettori personalizzati. Il sito resta raggiungibile da ChatGPT in HTTPS all'indirizzo pubblico attuale.
- La posta del sito è già configurata, come per comunicazioni e solleciti.
- Il codice email vale anche per amministratori e responsabili informatici e dà il loro ruolo pieno, solo per il collegamento di ChatGPT. Il link monouso per entrare nel sito resta come oggi, in sola lettura per i visualizzatori.
- La controprova sulle pagine pubbliche può farla anche ChatGPT da solo navigando URP e SOL. Il sito dà i link giusti.
- Il ruolo «dirigente» via ChatGPT ha lo stesso perimetro che ha oggi nel sito.
- Le istruzioni consigliate per il Progetto ChatGPT «Monitoraggio CNR» sono un documento a corredo, non un requisito del sito.

## Fuori ambito

- Lettura notturna dei punteggi: serve un utente di servizio SOL approvato, da chiedere a parte.
- Scritture su SOL, URP o Titulus.
- Apertura dei documenti su Titulus e invio alla chat del contenuto del file della segreteria come file.
- Altri assistenti diversi da ChatGPT. Il connettore segue lo standard MCP, quindi potrebbe funzionare anche con altri, ma non viene verificato.
