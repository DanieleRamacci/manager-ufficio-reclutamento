# Feature Specification: Conferma dei referenti, riga per riga, sui file del monitoraggio

**Feature Branch**: `014-conferma-referenti-excel`

**Created**: 2026-12-14 (idea). **Riscritta**: 2026-12-14, con le decisioni dell'utente.

**Status**: Realizzata il 2026-12-14 («procedi a implementare così vediamo come va»), da provare sul monitoraggio di novembre 2026. Per D1 è applicata la proposta (file intero in pagina, nominativi e dati personali solo sulle righe dei propri bandi, niente download per i referenti), in attesa di conferma esplicita.

**Decisioni successive (2026-12-14)**:
- Per l'ufficio, graduatorie e bandi hanno una colonna «Stato»: «allineato» oppure il numero di anomalie e il loro elenco. Il dettaglio, che può contenere nominativi, lo vedono l'ufficio e gli RdP del bando.
- L'RdP conferma uno per uno gli scorrimenti dei suoi bandi, dicendo se è uno scorrimento o un subentro (un riscontro in più oltre al file della segreteria), e ogni graduatoria (protocollo, numero e nomi dei candidati). I bandi pubblicati non si confermano.
- Al posto della conferma l'RdP può segnalare «manca qualcosa» con una nota, anche per un atto che manca del tutto nel file. L'ufficio vede le segnalazioni nel riepilogo.
- La nota «subentro da indicare nel file scorrimenti» è tolta: il subentro lo dice il file della segreteria e lo conferma l'RdP.
- Nelle pagine dei referenti un banner dice quante righe dei loro bandi devono ancora confermare e porta al riepilogo del monitoraggio.
- In anteprima i pulsanti si vedono, disattivati.
- Gli RdP dipendono dal codice completo del bando (numero e tematica): un bando con più tematiche (es. 367.500) ha RdP diversi per tematica e conferma, annulla o segnala solo l'RdP della tematica della riga. Non si ripiega sul numero del bando: se il codice della riga non si riconosce non conferma nessun referente (vale il solo codice su SOL quando il bando ne ha uno). Anche «manca un atto» si segnala per codice completo.
- Il referente vede tutte le righe del foglio. Le sue righe da confermare sono evidenziate, con «Da confermare» e i pulsanti «✓ Confermo» e «⚠ Manca qualcosa». Le righe degli altri bandi sono in grigio e non si modificano.
- Nelle schede dei fogli il livello è in numeri romani («PT II»), il numero delle righe è in grigio e un pallino rosso conta le righe ancora da confermare (per il referente, le sue).
- Un altro RdP dello stesso bando vede chi ha confermato e può annullare la conferma o la segnalazione: resta scritto chi l'ha annullata.

**Dove**: nella pagina del monitoraggio (area referenti e sito), scheda «File da inviare e conferme»; per l'ufficio, colonna «Conferma» nei file mostrati in «Riepilogo e revisione». Codice: `monitoraggio/conferme.py`, rotte in `monitoraggio/consulta.py`, vista in `App.vistaExcel`.

**Input**: Richieste dell'utente del 2026-12-14:
- «Per ogni referente, nel monitoraggio di quel mese, nella scheda di ogni scorrimento deve comparire se è giusta la sede di assegnazione estratta in modo automatico: il referente deve poter confermare che è giusta e, se non è giusta, sceglierla tra una lista o scriverla a mano.»
- «Ogni referente deve avere la visualizzazione dell'Excel una volta che l'avrò generato, e vedere l'Excel complessivo che sarà oggetto di invio.»
- Decisioni successive dello stesso giorno:
  - «Come RdP di solito ci sono più persone e io non so chi, tra gli RdP di un bando, si è occupato dello scorrimento, quindi un invio di notifica a tutti gli RdP per richiedere la conferma crea un problema. Quindi niente notifica, ma semplicemente un pulsante di conferma a fianco della riga o all'inizio della riga del file Excel: i referenti segnano che hanno confermato e a fianco alla conferma c'è il nome di chi ha confermato quel dato.»
  - «Le anomalie non devono essere segnate dagli RdP e mandate alla segreteria: se non confermano i dati vuol dire che devono aggiornare qualcosa, e allora lo devono aggiornare su Selezioni Online.»
  - «Sono io a contattare gli RdP per richiedere la conferma e mandare la mail "confermate i vostri dati"; lo vediamo dopo, al più si può riutilizzare la scheda delle difformità per mandare la richiesta.»
  - Sulla lista delle strutture: «se hai modo di avere una lista completa va bene».

## Contesto

- Da dicembre 2026 i file del monitoraggio (scorrimenti; graduatorie e bandi) li genera il software, pronti da inviare. Si vedono come tabelle e si scaricano dalla scheda «Riepilogo e revisione».
- Nel file scorrimenti, la colonna STRUTTURA RICHIEDENTE contiene la struttura di assegnazione letta nel PDF del provvedimento su URP, scritta sempre nella forma «Nome (SIGLA) - sede di Città». A novembre 2026 è stata riconosciuta per 61 persone su 61. È comunque una lettura automatica di un testo libero.
- Le anomalie verso la segreteria (2026-12-14) le segnala solo l'ufficio: amministratore, supporto monitoraggio e segreteria. I referenti non le usano.

## Decisioni

1. **Niente notifiche automatiche.** Confermare non fa partire email. Gli RdP li contatta l'utente quando vuole, con la richiesta «confermate i vostri dati». Come mandarla si decide dopo; si può riutilizzare la scheda delle comunicazioni e delle difformità.
2. **Una conferma per riga del file.** Accanto alla riga, o in testa, c'è il pulsante **Confermo**. Dopo la conferma compaiono il **nome di chi ha confermato** e la data. Qualunque RdP del bando può confermare, perché l'ufficio non sa chi tra loro ha seguito quell'atto.
3. **Chi non conferma corregge alla fonte.** Se un dato non è giusto, il referente non conferma e lo corregge su Selezioni Online. Il file si rigenera dai dati aggiornati. Non ci sono pulsanti «contesta», né anomalie create dai referenti.
4. **La sede di assegnazione è l'unica cosa che il referente corregge qui**, perché non viene da Selezioni Online ma dal PDF. Sulla riga di uno scorrimento il referente può confermare la sede letta, sceglierne un'altra da una lista o scriverla a mano.
5. **Lista completa delle strutture.** Si compone da tre fonti, tutte nella forma «Nome (SIGLA) - sede di Città»:
   - l'elenco ufficiale degli istituti CNR su www.cnr.it (pagina «Istituti»: 83 istituti con nome e sigla). Per ogni istituto, la pagina dell'istituto dà la città della sede principale, dall'indirizzo, e le sedi secondarie, dall'elenco «Sedi secondarie»;
   - le strutture lette dai provvedimenti di scorrimento su URP, che coprono anche quello che non è un istituto: uffici e unità dell'amministrazione centrale (DG, DCRU, DCSR…), Aree della ricerca, Dipartimenti;
   - le strutture di Selezioni Online.

   L'elenco ufficiale si aggiorna da solo, per esempio una volta al mese, come le altre raccolte.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Il referente conferma le righe dei suoi bandi (Priority: P1)

Nell'area referenti, il referente apre il file del mese come tabella, foglio per foglio, cioè lo stesso file che si scarica. Accanto a ogni riga dei suoi bandi c'è «Confermo». Premuto, al posto del pulsante compaiono «Confermato da <nome> il <data>».

**Independent Test**: un bando con due RdP e tre righe di scorrimento. Il primo RdP conferma due righe e il secondo la terza. Nell'area referenti e nella scheda «Riepilogo e revisione» le tre righe risultano confermate, ognuna con il nome di chi l'ha confermata.

**Acceptance Scenarios**:

1. **Given** una riga di un suo bando, **When** il referente preme Confermo, **Then** la riga risulta confermata, con il suo nome e la data.
2. **Given** una riga già confermata da un altro RdP dello stesso bando, **When** il referente la guarda, **Then** vede il nome di chi l'ha confermata e non deve fare altro.
3. **Given** una riga di un bando di cui non è RdP, **When** la guarda, **Then** non ha il pulsante.
4. **Given** una riga confermata, **When** il dato cambia (per esempio la persona o il protocollo, corretti su Selezioni Online o nel file della segreteria), **Then** la conferma non vale più e la riga torna da confermare. Nello storico resta la conferma precedente.
5. **Given** un referente che ha sbagliato a confermare, **When** preme «Annulla conferma», **Then** la riga torna da confermare. Si può annullare solo la propria conferma.
6. Nel file graduatorie i candidati di una graduatoria sono molte righe: la conferma è **una per graduatoria**, sulla sua prima riga, e vale per tutto il blocco. Per i bandi pubblicati è una per riga.

### User Story 2 - Il referente conferma o corregge la sede di assegnazione (Priority: P1)

Sulle righe di scorrimento la sede letta dal PDF ha «Confermo» oppure «Cambia». «Cambia» apre la lista delle strutture, in cui si cerca per nome, sigla o città, e permette anche di scrivere la sede a mano.

**Independent Test**: un provvedimento con due persone. Il referente conferma la sede della prima e cambia quella della seconda scegliendola dalla lista. Il file scaricato dopo ha la prima sede letta dal PDF e la seconda scelta dal referente, ognuna con il nome di chi l'ha confermata nella pagina, non nel file.

**Acceptance Scenarios**:

1. **Given** una sede sbagliata, **When** il referente ne sceglie un'altra dalla lista, **Then** la nuova sede vale nel file e la riga risulta confermata con la sede cambiata.
2. **Given** una struttura che non è nella lista, **When** il referente la scrive a mano, **Then** il sistema la accetta. Nella scheda «Riepilogo e revisione» risulta «scritta a mano».
3. **Given** uno scorrimento senza sede, perché il PDF non è stato riconosciuto, **When** il referente lo apre, **Then** vede «sede non trovata nel provvedimento» e può solo sceglierla o scriverla.

### User Story 3 - L'ufficio vede le conferme (Priority: P1)

Nella scheda «Riepilogo e revisione», nella vista dei file da inviare, ogni riga mostra se è confermata e da chi. In alto c'è il conteggio, per esempio «48 righe confermate su 61». Un filtro mostra solo le righe da confermare e un altro solo quelle di un RdP. Scaricare il file non dipende dalle conferme, e il file scaricato non contiene le conferme.

### User Story 4 - Richiesta di conferma (Priority: P3, da progettare dopo)

L'utente decide a chi scrivere e quando: «confermate i vostri dati», con il link all'area referenti. Si valuterà se riutilizzare la scheda delle comunicazioni e delle difformità del monitoraggio, che ha già destinatari per bando, invii e storico.

### Edge Cases

- Un bando senza RdP noto: nessuno può confermarlo dall'area referenti. Resta «da confermare» e lo vede l'ufficio.
- Un atto che esce dal file, perché annullato su URP o spostato a un altro mese dal file della segreteria: la sua conferma non conta più.
- La stessa persona su un provvedimento e sulla sua rettifica: è una sola riga, quindi una sola conferma.
- Una sede scritta a mano uguale a una della lista, salvo maiuscole e spazi: si usa quella della lista.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Ogni riga dei file compilati MUST avere una chiave stabile e un'impronta dei suoi dati:
  - scorrimenti: bando, protocollo, persona;
  - graduatorie: bando, protocollo della graduatoria;
  - bandi: bando, protocollo.

  Una conferma vale finché l'impronta resta la stessa.
- **FR-002**: Una conferma MUST registrare la chiave, l'impronta, chi ha confermato (nome leggibile ed email), la data e, per gli scorrimenti, la sede confermata e la sua origine: PDF, lista o scritta a mano.
- **FR-003**: Può confermare MUST solo un RdP del bando. Il nome di chi ha confermato MUST comparire accanto alla riga, per il referente e per l'ufficio.
- **FR-004**: Confermare MUST NOT mandare email né creare anomalie.
- **FR-005**: Una sede scelta o scritta dal referente MUST valere nel file scaricato al posto di quella letta dal PDF, finché la riga resta la stessa.
- **FR-006**: La lista delle strutture MUST unire l'elenco ufficiale degli istituti CNR (nome, sigla, sede principale e sedi secondarie, da www.cnr.it), le strutture lette dai provvedimenti e quelle di Selezioni Online, senza doppioni, nella forma «Nome (SIGLA) - sede di Città». L'elenco ufficiale MUST aggiornarsi da solo.
- **FR-007**: La scheda «Riepilogo e revisione» MUST mostrare per ogni riga lo stato della conferma, chi ha confermato e i conteggi, con i filtri «da confermare» e «per RdP».
- **FR-008**: I nominativi MUST restare nel database e nelle pagine riservate, mai nei log e mai nelle email (Principio II della costituzione).

### Key Entities

- **Conferma di riga**: mese, file (scorrimenti, graduatorie o bandi), chiave della riga, impronta, chi (nome ed email), quando, annullata il. Per gli scorrimenti anche la sede e la sua origine.
- **Struttura**: nome, sigla, città, tipo (istituto, sede secondaria, ufficio dell'amministrazione centrale, area, dipartimento), fonte (cnr.it, provvedimento, SOL), aggiornata il.

## Success Criteria *(mandatory)*

- **SC-001**: Un referente con 3 bandi conferma le sue righe in meno di 3 minuti.
- **SC-002**: Nessuna sede corretta da un referente si perde nel file scaricato dopo.
- **SC-003**: Per ogni riga del file l'ufficio sa se è confermata e da chi, senza scrivere a nessuno.

## Domanda aperta

- **D1 – Il file complessivo e i nominativi.** Il file che si invia contiene i nominativi di tutti i bandi. Il referente lo vede intero, oppure vede i nominativi solo nelle righe dei suoi bandi? Può scaricarlo? La proposta è che veda in pagina tutto il file con i nominativi delle sue sole righe, e che non lo scarichi. La scelta riguarda il Principio II della costituzione e serve una decisione esplicita.
- **Coordinatori di profilo.** Possono confermare le righe dei bandi del loro profilo? La proposta è che li vedano senza confermare, perché confermano gli RdP.
