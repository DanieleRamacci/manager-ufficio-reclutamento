// Funzioni comuni delle pagine (specifiche grafiche, sezione 2): celle fonte, RdP, candidati, finestre, toast.
// app installabile (spec 009): manifest e service worker, una volta sola per pagina
if (!document.querySelector('script[src="/pwa.js"]')) { const s = document.createElement("script"); s.src = "/pwa.js"; s.defer = true; document.head.appendChild(s); }
window.App = (() => {
  const $ = (id) => document.getElementById(id);
  const esc = (t) => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ora = (iso) => iso ? new Date(iso).toLocaleString("it-IT", { dateStyle: "short", timeStyle: "short" }) : "";
  const dataIt = (d) => (d || "").slice(0, 10).split("-").reverse().join("/");
  const MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"];
  const TIPOLOGIE = { TI: "Tempo indeterminato", MOB: "Mobilità" };
  const NOMI_TIPOLOGIA = { tempo_indeterminato: "Tempo indeterminato", reclutamento_speciale: "Reclutamento speciale", categorie_protette: "Categorie protette", mobilita: "Mobilità", comando: "Comando" };
  const ATTI = { bando: "Bando", graduatoria: "Graduatoria pubblica con i soli vincitori", scorrimento: "Scorrimento", rettifica: "Rettifica",
    deserto: "Concorso deserto", revocato: "Bando revocato", senza_esito: "Concorso senza esito",
    probabile_deserto: "Probabili deserti (controllati su SOL)" };
  // spec 012: esito del controllo su SOL di un concorso senza esito
  const ESITO_CONTROLLO = { deserto: ["p-ko", "probabile deserto"], graduatoria_mancante: ["p-ko", "graduatoria mancante"],
    non_determinabile: ["p-warn", "non si può dire"], da_controllare: ["p-na", "da controllare su SOL"],
    in_corso: ["p-na", "probabilmente in corso"], sede_senza_esito: ["p-warn", "sede senza vincitori"],
    convocati_senza_punteggi: ["p-warn", "convocati, nessun punteggio"], sede_senza_punteggi: ["p-ko", "probabile deserto"] };
  // spec 012: stati della scheda «Concorsi deserti» (classe, etichetta, spiegazione)
  const STATI_DESERTO = {
    certo: ["p-ok", "Deserto con provvedimento", "il provvedimento di deserto o di esito negativo è pubblicato su Selezioni Online e/o su URP"],
    senza_provvedimento: ["p-ko", "Deserto senza provvedimento", "Selezioni Online lo dimostra (nessuna domanda valida, o tutti i candidati non ammessi) ma il provvedimento non è pubblicato"],
    graduatoria_mancante: ["p-ko", "Non deserto: manca la graduatoria", "su Selezioni Online ci sono vincitori o idonei ma la graduatoria non è pubblicata"],
    da_verificare: ["p-warn", "Da verificare con i referenti", "nessun esito su SOL, URP e file della segreteria e i dati di SOL non bastano: può essere deserto o mancano i dati"],
    in_corso: ["p-na", "Probabilmente in corso", "nessun esito ma ci sono documenti pubblicati negli ultimi 6 mesi (commissione...) o la convocazione alle prove è di meno di 45 giorni fa"],
    convocati_senza_punteggi: ["p-warn", "Possibile deserto: convocati ma nessun punteggio", "i candidati sono stati convocati alle prove da più di 45 giorni ma su Selezioni Online nessuno ha punteggi e non c'è graduatoria: le prove potrebbero essere andate deserte, o mancano i punteggi"],
    sede_senza_punteggi: ["p-ko", "Probabile deserto: codice senza punteggi", "il bando padre ha la graduatoria generale e gli altri codici hanno i punteggi su Selezioni Online, ma questo codice non ne ha nessuno: nessun candidato valutato"],
    sede_senza_esito: ["p-warn", "Possibile deserto: sede senza vincitori", "il bando padre ha una graduatoria generale ma su Selezioni Online questo codice non ha vincitori né idonei"],
    segnato_deserto: ["p-ok", "Deserto (segnato da noi)", "segnato a mano dopo la verifica con i referenti"],
    segnato_non_deserto: ["p-na", "Non deserto (segnato da noi)", "segnato a mano dopo la verifica con i referenti"],
  };
  const ORDINE_DESERTI = ["certo", "segnato_deserto", "senza_provvedimento", "sede_senza_punteggi", "sede_senza_esito", "convocati_senza_punteggi", "graduatoria_mancante", "da_verificare", "in_corso", "segnato_non_deserto"];
  const pillolaDeserto = (r) => { const s = STATI_DESERTO[r.stato_deserto]; return s ? `<span class="pillola ${s[0]}" title="${esc(s[2])}">${esc(s[1])}</span>` : ""; };
  function chipControllo(r) {
    const e = r.esito_verifica;
    if (!e) return "";
    const [classe, titolo] = ESITO_CONTROLLO[e.codice] || ["p-na", e.codice];
    return `<div class="small" style="margin-top:3px"><span class="pillola ${classe}">${esc(titolo)}</span> ${esc(e.testo)}${e.segreteria ? ` · ${esc(e.segreteria)}` : ""}</div>`;
  }
  // tipi di atto con una scheda propria (spec 012: deserti e revocati); gli altri vanno in «Altri atti»
  const ATTI_CON_SCHEDA = ["bando", "graduatoria", "scorrimento", "rettifica", "deserto", "revocato"];

  async function chiama(url, opzioni) {
    const r = await fetch(url, { cache: "no-store", ...opzioni });
    const corpo = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(corpo.error || corpo.msg || `Errore ${r.status}`); e.corpo = corpo; e.status = r.status; throw e; }
    return corpo;
  }
  const json = (metodo, dati) => ({ method: metodo, headers: { "Content-Type": "application/json" }, body: JSON.stringify(dati ?? {}) });

  let timerToast;
  function toast(testo) {
    let el = $("toast");
    if (!el) { el = document.createElement("div"); el.id = "toast"; el.setAttribute("role", "status"); document.body.appendChild(el); }
    el.textContent = testo;
    el.hidden = false;
    clearTimeout(timerToast);
    timerToast = setTimeout(() => { el.hidden = true; }, 2500);
  }

  function apriFinestra(html) {
    chiudiFinestra();
    const o = document.createElement("div");
    o.className = "sovrapposta";
    o.id = "sovrapposta";
    o.innerHTML = `<div class="finestra" role="dialog" aria-modal="true">${html}</div>`;
    o.addEventListener("mousedown", (e) => { if (e.target === o) chiudiFinestra(); });
    document.body.appendChild(o);
    return o;
  }
  function chiudiFinestra() { $("sovrapposta")?.remove(); }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") chiudiFinestra(); });

  function chipTipologia(tipologia) {
    const gruppo = ["mobilita", "comando"].includes(tipologia) ? "MOB" : tipologia ? "TI" : "altro";
    return `<span class="chip t-${gruppo}">${esc(NOMI_TIPOLOGIA[tipologia] || tipologia || "Non indicata")}</span>`;
  }

  // Cella fonte: presente, mancante, protocollo diverso, fuori periodo, non caricato.
  function avvisoAttesa(attesa) {
    if (!attesa?.length) return "";
    return `<div class="avviso" role="status"><b>Difformità sospese.</b> Le fonti non si possono ancora confrontare, quindi nessuna difformità viene segnata e non si possono inviare messaggi né chiudere il mese.
      Aggiornamento da concludere: ${attesa.map(f => `${esc(f.nome)} (${esc(f.motivo)})`).join(", ")}. <a class="solo-admin" href="/monitoraggio/impostazioni#aggiornamenti">Vai agli aggiornamenti</a></div>`;
  }
  const DOVE_FONTE = { sol: "Apri il bando su Selezioni Online", urp: "Apri su URP la pagina con tutti i documenti del bando", segreteria: "Apri nel file della segreteria" };
  function cellaFonte(riga, chiave) {
    const c = riga.fonti?.[chiave] || {};
    const diverso = c.stato === "presente" && riga.protocollo_diverso && c.protocollo && riga.protocollo && String(c.protocollo) !== String(riga.protocollo);
    const [classe, testoStato] = diverso ? ["f-diverso", "protocollo diverso"] : c.data_diversa ? ["f-diverso", "data diversa"] : c.stato === "presente" ? ["f-presente", "presente"]
      : c.stato === "mancante" ? ["f-mancante", "mancante"] : c.stato === "non_applicabile" ? ["f-na", "fuori periodo"] : c.stato === "in_attesa" ? ["f-nonprev", "in attesa"] : ["f-nonprev", "non caricato"];
    const testo = c.testo || testoStato;  // spec 012: «non nel file», «nessun esito»
    const contenuto = `${esc(testo)}${c.stato === "presente" ? `<small>${esc(c.protocollo || "")}</small>` : ""}${c.automatico ? `<small title="Protocollo approvato dalle email di Titulus, non ancora nel file caricato">aggiunto automaticamente</small>` : ""}`;
    return `<td class="cella-fonte ${classe}">${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener" title="${DOVE_FONTE[chiave]}">${contenuto}<span class="freccia"> ↗</span></a>` : contenuto}</td>`;
  }

  // RdP compatti: al massimo 2 nomi, poi "+N altri · email"; il clic apre i dettagli nella cella.
  const nomeRdp = (p) => [p.nome, p.cognome].filter(Boolean).join(" ");
  function cellaRdp(riga) {
    const persone = riga.rdp || [];
    if (!persone.length) return `<td class="rdp muted2">–</td>`;
    const altri = persone.length - 2;
    const dati = esc(JSON.stringify(persone));
    return `<td class="rdp" data-rdp="${dati}">${persone.slice(0, 2).map(p => `<div class="nome" title="${esc(nomeRdp(p))}">${esc(nomeRdp(p))}</div>`).join("")}
      <button type="button" class="link rdp-apri">${altri > 0 ? `+${altri} altri · email` : "email"}</button></td>`;
  }
  function collegaRdp(radice) {
    radice.querySelectorAll(".rdp-apri").forEach(b => b.onclick = (e) => {
      e.stopPropagation();
      const td = b.closest("td");
      const persone = JSON.parse(td.dataset.rdp);
      const chiuso = td.innerHTML;
      td.classList.add("rdp-aperto");
      td.innerHTML = persone.map(p => `<div class="nome">${esc(nomeRdp(p))}</div><div class="email">${p.email ? `<a href="mailto:${esc(p.email)}">${esc(p.email)}</a>` : "email non disponibile"}</div>`).join("") +
        `<button type="button" class="link rdp-copia">Copia indirizzi</button> · <button type="button" class="link rdp-chiudi">chiudi</button>`;
      td.querySelector(".rdp-copia").onclick = (ev) => { ev.stopPropagation(); copia(persone.map(p => p.email).filter(Boolean).join("; "), "Indirizzi copiati"); };
      td.querySelector(".rdp-chiudi").onclick = (ev) => { ev.stopPropagation(); td.classList.remove("rdp-aperto"); td.innerHTML = chiuso; collegaRdp(td); };
    });
  }

  // ricerca a testo libero: tutte le parole cercate devono comparire, in qualsiasi ordine
  const contieneTesto = (cerca, testo) => String(cerca || "").toLowerCase().split(/\s+/).filter(Boolean).every(p => String(testo || "").toLowerCase().includes(p));
  async function copia(testo, messaggio) {
    try { await navigator.clipboard.writeText(testo); toast(messaggio || "Copiato"); return true; }
    catch { toast("Copia automatica non disponibile"); return false; }
  }

  // Candidati e punteggi SOL, in un pannello sotto la riga.
  function celleCandidati(riga) {
    const p = riga.punteggi;
    const candidati = p?.candidati ? `<button type="button" class="piccolo apri-candidati" data-scheda="${p.scheda_id}">${p.con_punteggi ?? ""} candidati ▾</button>` : "";
    const sol = riga.url_punteggi ? `<a class="small" href="${esc(riga.url_punteggi)}" target="_blank" rel="noopener">Punteggi su SOL ↗</a>` : "";
    return candidati || sol ? `<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:4px">${candidati}${sol}</div>` : "";
  }
  function collegaCandidati(radice, colonne) {
    radice.querySelectorAll(".apri-candidati").forEach(b => b.onclick = async (e) => {
      e.stopPropagation();
      const tr = b.closest("tr");
      if (tr.nextElementSibling?.classList.contains("riga-candidati")) { tr.nextElementSibling.remove(); return; }
      const riga = document.createElement("tr");
      riga.className = "riga-candidati";
      riga.innerHTML = `<td colspan="${colonne}" class="pannello-candidati">Caricamento…</td>`;
      tr.after(riga);
      const cella = riga.firstElementChild;
      try { cella.innerHTML = pannelloCandidati(await chiama(`/api/punteggi/candidati/${b.dataset.scheda}`)); }
      catch (err) { cella.innerHTML = `<span class="etichetta">${esc(err.message)}</span>`; }
    });
  }
  // Supporto monitoraggio (richiesta del 2026-12-17): di ogni candidato solo esito, protocolli e date; gli altri dati il server non li manda.
  function pannelloProtocolli(d) {
    const lista = d.candidati || [], pubblica = d.graduatoria_pubblica || {};
    const norm = (v) => String(v || "").trim().replace(/^0+/, "");
    const giorno = (v) => !v ? "" : String(/T.*(Z|[+-]\d\d:?\d\d)$/.test(v) ? new Date(v).toLocaleDateString("sv-SE", { timeZone: "Europe/Rome" }) : v).slice(0, 10);
    const noti = new Map();
    (d.scorrimenti_noti || []).forEach(g => g.protocolli.forEach(p => noti.set(norm(p), g.data)));
    const cella = (testo, atteso, diverso, titolo) => !testo ? `<td class="${atteso ? "f mancante f-mancante" : ""}">${atteso ? "mancante" : "–"}</td>`
      : `<td class="${diverso ? "f mancante f-mancante" : ""}"${diverso ? ` title="${esc(titolo)}"` : ""}>${esc(testo)}</td>`;
    let senzaG = 0, senzaS = 0;
    const righe = lista.map(c => {
      const e = (c.esito || "").trim().toUpperCase(), graduato = ["V", "I", "S"].includes(e), s = e === "S";
      const pg = norm(c.numero_protocollo_graduatoria), dg = giorno(c.data_protocollo_graduatoria);
      const ps = norm(c.numero_protocollo_assunzione_idoneo), ds = giorno(c.data_protocollo_assunzione_idoneo);
      if (graduato && (!pg || !dg)) senzaG++;
      if (s && (!ps || !ds)) senzaS++;
      return `<tr><td>${esc(e) || "–"}</td>${cella(c.numero_protocollo_graduatoria, graduato, pubblica.protocollo && pg !== norm(pubblica.protocollo), "diverso dalla graduatoria pubblicata")}
        ${cella(dataIt(dg), graduato, pubblica.data && dg !== pubblica.data, "diversa dalla graduatoria pubblicata")}
        ${cella(c.numero_protocollo_assunzione_idoneo, s, s && !noti.has(ps), "scorrimento non presente in URP, file della segreteria o allegati di Selezioni Online")}
        ${cella(dataIt(ds), s, s && noti.get(ps) && ds !== noti.get(ps), "diversa dalle fonti")}</tr>`;
    }).join("");
    const avviso = (n, testo) => n ? ` <span class="etichetta">${n} ${testo}</span>` : "";
    return `<div style="margin-bottom:8px">${lista.length} candidati con punteggi${avviso(senzaG, "senza protocollo o data della graduatoria")}${avviso(senzaS, "S senza protocollo o data dello scorrimento")}
      ${pubblica.protocollo || pubblica.data ? `<div class="small">Graduatoria pubblicata: ${pubblica.protocollo ? `prot. ${esc(pubblica.protocollo)}` : ""}${pubblica.data ? ` del ${esc(dataIt(pubblica.data))}` : ""}</div>` : ""}</div>
      <div class="scroll"><table><thead><tr><th>Esito</th><th>Prot. graduatoria</th><th>Data prot. graduatoria</th><th>Prot. scorrimento</th><th>Data prot. scorrimento</th></tr></thead><tbody>${righe}</tbody></table></div>`;
  }
  function pannelloCandidati(d) {
    if (d.solo_protocolli) return pannelloProtocolli(d);
    const lista = d.candidati || [];
    const conta = (e) => lista.filter(c => (c.esito || "").toUpperCase() === e).length;
    const manca = (c) => ["V", "I", "S"].includes((c.esito || "").trim().toUpperCase()) && !String(c.numero_protocollo_graduatoria || "").trim();  // solo a loro Selezioni Online scrive il protocollo
    const senza = lista.filter(manca).length;
    const prove = d.prove || [];
    const ESITI = { V: "Vincitore", I: "Idoneo", S: "Scorrimento" };
    const pubblica = d.graduatoria_pubblica || {};
    // Selezioni Online dà l'istante in UTC: conta il giorno in Italia, come nelle sue pagine
    const giorno = (v) => v && /T.*(Z|[+-]\d\d:?\d\d)$/.test(v) ? new Date(v).toLocaleDateString("sv-SE", { timeZone: "Europe/Rome" }) : v;
    const dataDiversa = (c) => pubblica.data && c.data_protocollo_graduatoria && String(giorno(c.data_protocollo_graduatoria)).slice(0, 10) !== pubblica.data;
    return `<div style="margin-bottom:8px">${lista.length} candidati con punteggi · V ${conta("V")} · I ${conta("I")} · S ${conta("S")}
      ${senza ? ` <span class="etichetta">${senza} senza protocollo graduatoria</span>` : ""}
      ${d.url_punteggi ? ` · <a href="${esc(d.url_punteggi)}" target="_blank" rel="noopener"><b>Apri i punteggi su Selezioni Online ↗</b></a>` : ""}
      ${pubblica.protocollo || pubblica.data ? `<div class="small">Graduatoria pubblica con i soli vincitori allegata: ${pubblica.protocollo ? `prot. ${esc(pubblica.protocollo)}` : ""}${pubblica.data ? ` del ${esc(dataIt(pubblica.data))}` : ""}</div>` : ""}</div>
      <div class="scroll"><table><thead><tr><th>Pos.</th><th>Cognome</th><th>Nome</th><th>Nascita</th><th>Codice fiscale</th><th>Email</th><th>Email PEC</th>
        ${prove.map(p => `<th>${esc(p.nome || `Prova ${p.n}`)}${p.max ? ` /${esc(p.max)}` : ""}</th>`).join("")}<th>Totale</th><th>Esito</th><th>Prot. graduatoria</th><th>Data prot.</th></tr></thead><tbody>
      ${lista.map(c => `<tr><td>${esc(c.graduatoria)}</td><td>${esc(c.cognome)}</td><td>${esc(c.nome)}</td><td>${esc(dataIt(c.data_nascita))}</td><td class="mono">${esc(c.codice_fiscale)}</td><td>${esc(c.email)}</td><td>${esc(c.email_pec)}</td>
        ${prove.map(p => `<td>${esc(c.prove?.[p.n]?.punteggio)}</td>`).join("")}<td><b>${esc(c.totale_punteggio)}</b></td><td>${esc(c.esito)} ${esc(ESITI[(c.esito || "").toUpperCase()] || "")}</td>
        <td class="${manca(c) ? "f-mancante" : ""}">${esc(c.numero_protocollo_graduatoria) || (manca(c) ? "mancante" : "–")}</td>
        <td class="${dataDiversa(c) ? "f-mancante" : ""}" title="${esc(c.data_protocollo_graduatoria)}">${esc(dataIt(giorno(c.data_protocollo_graduatoria)))}</td></tr>`).join("")}
      </tbody></table></div>`;
  }

  // Atto unico per più sedi: i rilievi «sede «X»: …» vanno nella sotto-riga di quella sede, sotto la riga del bando padre.
  const PREFISSO_SEDE = /^sede «([^»]*)»: /;
  function dividiPerSede(voci) {
    const perSede = new Map(), generali = [];
    voci.forEach(v => {
      const m = PREFISSO_SEDE.exec(v.testo);
      if (!m) { generali.push(v); return; }
      if (!perSede.has(m[1])) perSede.set(m[1], []);
      perSede.get(m[1]).push({ ...v, testo: v.testo.slice(m[0].length) });
    });
    return { generali, perSede };
  }
  // Le sedi di una riga: quelle note dal server, più quelle che compaiono solo nei rilievi
  function sediDellaRiga(riga, perSede) {
    const sedi = [...(riga.sedi || [])];
    perSede.forEach((_, codice) => { if (!sedi.some(s => s.codice === codice)) sedi.push({ codice }); });
    return sedi.length > 1 || perSede.size ? sedi : [];
  }
  const elencoRilievi = (voci) => voci.length ? `<ul class="rilievi">${voci.map(v => `<li class="${v.risolto ? "risolto" : ""}">${esc(v.testo)}</li>`).join("")}</ul>` : `<span class="muted small">nessuna difformità</span>`;

  // Testata dell'area referenti (RdP e coordinatori): le stesse due pagine del sito, più i profili per i coordinatori.
  function testataArea(v, attiva) {
    const voci = [["stato", "Stato complessivo", "/referenti/stato"], ["monitoraggi", "Monitoraggi", "/referenti/monitoraggi"],
      ...(v.coordinatore ? [["profili", "Profili che coordino", "/referenti/profili"]] : [])];
    const barra = document.createElement("div");
    barra.className = "mm-barra testata-area";
    barra.setAttribute("role", "navigation");
    barra.style.cssText = "display:flex;flex-wrap:wrap;align-items:center;gap:4px 14px;background:#1f3a5f;color:#fff;padding:8px 16px;font-size:14px";
    barra.innerHTML = `<b style="margin-right:8px">Monitoraggio bandi</b>` + voci.map(([k, nome, url]) =>
      `<a href="${url}" style="color:#fff;text-decoration:none;padding:6px 10px;border-radius:6px;${k === attiva ? "background:rgba(255,255,255,.18)" : ""}"${k === attiva ? ' aria-current="page"' : ""}>${nome}</a>`).join("") +
      `<span style="margin-left:auto;display:flex;gap:10px;align-items:center;font-size:13px">${esc(v.email)} <button type="button" class="piccolo" id="esci-area">${v.anteprima ? "Chiudi l'anteprima" : "Esci"}</button></span>`;
    document.body.prepend(barra);
    if (v.anteprima) {
      const avviso = document.createElement("div");
      avviso.setAttribute("role", "status");
      avviso.style.cssText = "background:#7a4b00;color:#fff;padding:8px 16px;font-weight:600";
      avviso.textContent = `Anteprima dell'amministratore: stai vedendo l'area come ${v.email}. Le azioni sono disattivate.`;
      barra.after(avviso);
    }
    $("esci-area").onclick = async () => {
      await fetch("/api/area-referenti/esci", { method: "POST" });
      if (v.anteprima) { document.body.innerHTML = `<main><p>Anteprima chiusa. Puoi chiudere questa scheda.</p></main>`; return; }
      location.href = "/referenti";
    };
  }

  // Tabella dei totali del monitoraggio (spec 011): per voce quanti atti risultano a noi e quanti sono nei file caricati.
  // `link(codice)`: indirizzo della pagina del monitoraggio filtrata sul bando, per controllare un atto che manca.
  function tabellaTotali(tot, link) {
    const pers = (n, c) => c.senza_persone || !n ? "" : ` <span class="muted small">(${n} ${n === 1 ? "persona" : "persone"})</span>`;
    const confronto = (c) => !c.nei_file_da || c.categoria === "Bandi pubblicati";
    const coppia = (v, c) => `${v.attesi}${confronto(c) ? ` <span class="muted small">· nei file</span> ${v.nei_file}` : ""}`;
    const righe = tot.categorie.map(c => {
      const t = c.totale, mancano = confronto(c) ? t.attesi - t.nei_file : null;
      return `<tr><td><b>${esc(c.categoria)}</b>${c.nei_file_da ? `<div class="muted small">${esc(c.nei_file_da)}</div>` : ""}</td>
        <td style="text-align:center"><b>${t.attesi}</b>${pers(t.persone_attese, c)}</td>
        <td style="text-align:center">${confronto(c) ? `<b>${t.nei_file}</b>${pers(t.persone_nei_file, c)}` : `<span class="muted2">–</span>`}</td>
        <td style="text-align:center">${mancano === null ? `<span class="muted2">–</span>` : mancano > 0 ? `<b style="color:var(--ko)">${mancano}</b>` : mancano < 0 ? `<b style="color:var(--warn)">${-mancano} in più</b>` : `<span style="color:var(--ok)">0</span>`}
          ${(c.mancanti || []).length ? `<div class="small" style="text-align:left;margin-top:4px">${c.mancanti.map(x => `<div>${link ? `<a href="${esc(link(x.codice))}" title="Apri il monitoraggio filtrato su questo bando">${esc(x.codice)}</a>` : esc(x.codice)}${x.protocollo ? ` <span class="muted">prot. ${esc(x.protocollo)}</span>` : ""}${x.mobilita ? ` <span class="muted">(mobilità)</span>` : ""}</div>`).join("")}</div>` : ""}</td>
        <td class="small">${coppia(c.concorsi, c)}</td><td class="small">${coppia(c.mobilita, c)}</td>
        <td class="small">${c.per_gruppo.map(g => `${esc(g.nome)}: ${coppia(g, c)}`).join("<br>")}</td></tr>`;
    }).join("");
    const tip = Object.entries(tot.scorrimenti_per_tipologia || {}).map(([k, n]) => `${esc(k)} ${n}`).join(" · ");
    return `<div class="scroll"><table><thead><tr><th>Voce</th><th style="text-align:center">Risultano a noi</th><th style="text-align:center">Nei file caricati</th>
      <th style="text-align:center">Mancano nei file</th><th>Concorsi</th><th>Mobilità</th><th>Per profilo</th></tr></thead><tbody>${righe}</tbody></table></div>
      ${tip ? `<p class="small" style="margin:6px 0 0">Scorrimenti per tipologia indicata nel file: ${tip}</p>` : ""}`;
  }

  // Riepilogo e revisione (spec 011): scorrimenti e graduatorie che mancano o non tornano nei file del mese.
  // Usato dall'amministratore (con «Chiedi verifica» in `azione`) e dalla segreteria (sola lettura). Sezione vuota se il file non è caricato.
  function sezioniVerifica(r, azione = () => "") {
    const STATI = { manca: ["p-ko", "manca"], da_verificare: ["p-warn", "da verificare"], solo_file: ["p-warn", "solo nel file"], ok: ["p-ok", "c'è"] };
    const sfondo = { manca: "background:var(--ko-bg)", solo_file: "background:var(--warn-bg)" };
    const riga = (x, file, persone) => `<tr style="${sfondo[x.stato] || ""}"><td><span class="pillola ${STATI[x.stato][0]}">${STATI[x.stato][1]}</span></td><td>${esc(x.codice || "")}</td>
      <td class="mono small">${esc(x.protocollo || "")}</td><td>${esc(dataIt(x.data))}</td><td class="small">${esc(x.gruppo || "")}</td><td class="small">${persone(x)}</td>
      <td>${x.gravi.length ? `<ul class="rilievi">${x.gravi.map(p => `<li>${esc(p)}</li>`).join("")}</ul>` : ""}</td>
      <td class="small">${x.rdp.map(p => esc([p.nome, p.cognome].filter(Boolean).join(" ") || p.email)).join("<br>")}</td>
      <td>${x.richiesta ? `<div class="small"><span class="pillola ${x.richiesta.esito === "inviata" ? "p-ok" : "p-blu"}">${x.richiesta.esito === "inviata" ? "richiesta inviata" : "inviata in prova"}</span><div class="muted">${ora(x.richiesta.quando)}</div></div>` : ""}${azione(x, file)}</td></tr>`;
    const testa = `<thead><tr><th>Stato</th><th>Bando</th><th>Prot.</th><th>Data</th><th>Gruppo</th><th>Persone</th><th>Cosa non torna</th><th>RdP</th><th></th></tr></thead>`;
    const conteggio = (c) => `<span class="small">c'è ${c.ok + c.da_verificare} · <b style="color:var(--ko)">mancano ${c.manca}</b> · solo nel file ${c.solo_file} · <b>totale ${c.totale}</b>${c.da_verificare ? ` <span class="muted">(${c.da_verificare} con dati da verificare)</span>` : ""}</span>`;
    const personeS = (x) => [x.nominativi ? `nel file ${x.nominativi}` : "", x.persone_segreteria ? `segreteria ${x.persone_segreteria}` : "", x.persone_sol ? `SOL ${x.persone_sol}` : ""].filter(Boolean).join(" · ");
    const personeG = (x) => [x.candidati ? `SOL ${x.candidati}` : "", x.persone_segreteria ? `segreteria ${x.persone_segreteria}` : ""].filter(Boolean).join(" · ");
    const sezioneScorrimenti = !r.file.scorrimenti.caricato ? "" : r.scorrimenti_per_tipologia.map(gr =>
      `<h3 style="margin:14px 0 4px">${esc(gr.nome)} ${conteggio(gr.conteggi)}</h3><div class="scroll"><table style="min-width:1100px">${testa}<tbody>${gr.righe.map(x => riga(x, "scorrimenti", personeS)).join("")}</tbody></table></div>`).join("")
      + (r.conteggi_bando.length ? `<h3 style="margin:14px 0 4px">Bandi con più scorrimenti nel file di quanti risultano dalla segreteria e da URP</h3><div class="scroll"><table><thead><tr><th>Bando</th><th>Nel file</th><th>Segreteria e URP</th></tr></thead><tbody>
        ${r.conteggi_bando.map(c => `<tr style="background:var(--warn-bg)"><td>${esc(c.numero_bando)}</td><td>${c.scorrimenti_file} scorrimenti, di cui ${c.subentri_file} subentri</td><td>${c.scorrimenti_rif} scorrimenti, di cui ${c.subentri_rif} subentri</td></tr>`).join("")}</tbody></table></div>` : "");
    const gc = r.graduatorie.reduce((c, x) => ({ ...c, [x.stato]: (c[x.stato] || 0) + 1, totale: c.totale + 1 }), { ok: 0, da_verificare: 0, manca: 0, solo_file: 0, totale: 0 });
    const sezioneGraduatorie = !r.file.graduatorie.caricato ? ""
      : `<p>${conteggio(gc)}</p><div class="scroll"><table style="min-width:1100px">${testa}<tbody>${r.graduatorie.map(x => riga(x, "graduatorie", personeG)).join("")}</tbody></table></div>`;
    const minori = r.minori.length ? `<details style="margin-top:6px"><summary><b>Errori minori</b> <span class="muted">(${r.minori.reduce((n, x) => n + x.minori.length, 0)} su ${r.minori.length} atti)</span> — nomi scritti diversi (vale il nome di Selezioni Online), posizioni e punteggi, foglio o bando scritto male, dati non ancora aggiornati su SOL</summary>
        <div class="scroll"><table><thead><tr><th>File</th><th>Bando</th><th>Prot.</th><th>Errori minori</th></tr></thead><tbody>${r.minori.map(x => `<tr><td class="small">${x.file === "scorrimenti" ? "Scorrimenti" : "Graduatorie"}</td><td>${esc(x.codice || "")}</td><td class="mono small">${esc(x.protocollo || "")}</td>
        <td><ul class="rilievi">${x.minori.map(p => `<li>${esc(p)}</li>`).join("")}</ul></td></tr>`).join("")}</tbody></table></div></details>` : "";
    return { sezioneScorrimenti, sezioneGraduatorie, minori };
  }

  // Di cosa è fatto il totale della scheda «Tutti»: i subentri sono già tra gli scorrimenti, le rettifiche non hanno una scheda.
  function scomposizioneAtti(righe) {
    const n = (f) => righe.filter(f).length, plurale = (k, uno, molti) => `${k} ${k === 1 ? uno : molti}`;
    const parti = [plurale(n(r => r.atto === "bando"), "bando pubblicato", "bandi pubblicati"), plurale(n(r => r.atto === "graduatoria"), "graduatoria", "graduatorie"),
      `${plurale(n(r => r.atto === "scorrimento"), "scorrimento", "scorrimenti")} (di cui ${plurale(n(r => r.sottotipo === "subentro"), "subentro", "subentri")})`];
    const rettifiche = n(r => r.atto === "rettifica"), altri = n(r => !ATTI_CON_SCHEDA.includes(r.atto));
    const deserti = n(r => r.atto === "deserto"), revocati = n(r => r.atto === "revocato");
    if (rettifiche) parti.push(plurale(rettifiche, "rettifica di graduatoria", "rettifiche di graduatoria"));
    if (deserti) parti.push(plurale(deserti, "concorso deserto", "concorsi deserti"));
    if (revocati) parti.push(plurale(revocati, "bando revocato", "bandi revocati"));
    if (altri) parti.push(plurale(altri, "altro atto", "altri atti"));
    return `${plurale(righe.length, "atto", "atti")}: ${parti.join(", ")}.`;
  }

  // Comunicazione ai referenti di un atto (monitoraggio e stato complessivo, spec 009): stato, protocollo dell'email, storico.
  // Ritorna i pezzi; ogni pagina aggiunge le sue azioni.
  function partiComunicazione(c) {
    const storico = [...(c.storico || [])].sort((a, b) => String(a.data || "").localeCompare(String(b.data || "")));
    let numeroInvio = 0;
    const righeStorico = storico.map(s => {
      const inviata = s.stato === "inviata";
      const tipo = inviata ? (++numeroInvio === 1 ? "Prima comunicazione" : `Sollecito ${numeroInvio - 1}`)
        : s.stato === "prova" ? "Invio di prova" : s.stato === "annullata" ? "Annullata" : "Da confermare";
      const statoInvio = inviata ? (s.canale === "Segnata a mano" ? "segnata come inviata" : "inviata") : s.stato;
      return `<div class="small" style="padding:4px 0;border-top:1px solid var(--border-soft)"><b>${tipo}</b> · ${ora(s.data)} · ${esc(statoInvio)}${s.utente ? ` · ${esc(s.utente)}` : ""}${s.oggetto ? `<div class="muted" title="${esc(s.oggetto)}" style="max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(s.oggetto)}</div>` : ""}</div>`;
    }).join("");
    const invii = storico.filter(s => s.stato === "inviata").length, prove = storico.filter(s => s.stato === "prova").length;
    const storicoHtml = storico.length ? `<details style="margin-top:5px"><summary class="small">Storico: ${invii} ${invii === 1 ? "invio" : "invii"}${prove ? ` · ${prove} prove` : ""}</summary>${righeStorico}</details>` : "";
    const P = { in_attesa: ["p-na", "in attesa delle fonti"], in_regola: ["p-na", "in regola"], da_inviare: ["p-ko", "da inviare"],
      da_confermare: ["p-warn", "copiata · da confermare"], inviata: ["p-ok", `inviata ${dataIt(c.quando).slice(0, 5)}`],
      inviata_a_mano: ["p-ok", `inviata ${dataIt(c.quando).slice(0, 5)}`], escluso: ["p-na", "escluso dal monitoraggio"], dubbio: ["p-warn", "dubbio: data da verificare"] }[c.stato] || ["p-blu", String(c.stato || "").replace(/_/g, " ")];
    return { pillola: `<span class="pillola ${P[0]}">${esc(P[1])}</span>`, storico: storicoHtml,
      id: c.id ? `<div class="mono muted2" style="font-size:10.5px;margin-top:3px">${esc(c.id)}</div>` : "",
      azionabile: !["in_attesa", "in_regola", "escluso", "dubbio"].includes(c.stato), inviata: ["inviata", "inviata_a_mano"].includes(c.stato) };
  }

  // Spec 012: esporta in Excel le righe visibili. colonne: [[chiave, titolo, (riga) => valore], ...]; la scelta delle colonne
  // resta nel browser per pagina. url: l'API che fa il file (amministrazione o area referenti).
  function esportaExcel({ colonne, righe, nome, url, chiave }) {
    const memoria = `esporta-colonne:${chiave || location.pathname}`;
    let scelte = null;
    try { scelte = JSON.parse(localStorage.getItem(memoria) || "null"); } catch { scelte = null; }
    const attive = new Set(Array.isArray(scelte) ? scelte : colonne.map(c => c[0]));
    document.getElementById("esporta-finestra")?.remove();
    const o = document.createElement("div");
    o.id = "esporta-finestra";
    o.style.cssText = "position:fixed;inset:0;background:rgba(20,28,40,.4);z-index:3000;display:flex;align-items:center;justify-content:center;padding:16px";
    o.innerHTML = `<div role="dialog" aria-modal="true" aria-labelledby="esporta-titolo" style="background:var(--surface,#fff);color:inherit;border-radius:12px;box-shadow:0 20px 60px rgba(0,0,0,.25);width:100%;max-width:560px;max-height:90vh;display:flex;flex-direction:column">
      <div style="padding:14px 18px;border-bottom:1px solid #e3e6ea"><b id="esporta-titolo">Esporta in Excel</b><div style="font-size:12.5px;opacity:.75;margin-top:2px">${righe.length} ${righe.length === 1 ? "riga" : "righe"}, con i filtri attivi. Scegli le colonne.</div></div>
      <div style="padding:12px 18px;overflow:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:6px">
        ${colonne.map(([k, t]) => `<label style="display:flex;gap:6px;align-items:center;font-size:13.5px"><input type="checkbox" value="${esc(k)}"${attive.has(k) ? " checked" : ""}> ${esc(t)}</label>`).join("")}</div>
      <div style="padding:12px 18px;border-top:1px solid #e3e6ea;display:flex;gap:8px;justify-content:space-between;flex-wrap:wrap">
        <span><button type="button" data-tutte="1">Tutte</button> <button type="button" data-tutte="0">Nessuna</button></span>
        <span><button type="button" id="esporta-annulla">Annulla</button> <button type="button" class="primario" id="esporta-scarica">Scarica Excel</button></span></div></div>`;
    document.body.appendChild(o);
    const caselle = () => [...o.querySelectorAll("input[type=checkbox]")];
    o.querySelectorAll("[data-tutte]").forEach(b => b.onclick = () => caselle().forEach(c => { c.checked = b.dataset.tutte === "1"; }));
    const chiudi = () => o.remove();
    o.addEventListener("mousedown", (e) => { if (e.target === o) chiudi(); });
    o.querySelector("#esporta-annulla").onclick = chiudi;
    o.querySelector("#esporta-scarica").onclick = async (e) => {
      const scelte = caselle().filter(c => c.checked).map(c => c.value);
      if (!scelte.length) return toast("Scegli almeno una colonna");
      try { localStorage.setItem(memoria, JSON.stringify(scelte)); } catch { /* solo comodità */ }
      const usate = colonne.filter(c => scelte.includes(c[0]));
      const valore = (v) => v === null || v === undefined ? "" : typeof v === "number" ? v : String(v);
      e.target.disabled = true;
      try {
        const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, cache: "no-store",
          body: JSON.stringify({ nome, colonne: usate.map(c => c[1]), righe: righe.map(x => usate.map(c => valore(c[2](x)))) }) });
        if (!r.ok) { const c = await r.json().catch(() => ({})); throw new Error(c.error || `Errore ${r.status}`); }
        const blob = await r.blob();
        const nomeFile = (/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(r.headers.get("Content-Disposition") || "") || [])[1] || `${nome || "esportazione"}.xlsx`;
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob); a.download = decodeURIComponent(nomeFile);
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 2000);
        chiudi();
      } catch (err) { toast(err.message); e.target.disabled = false; }
    };
  }
  // Colonne comuni delle righe degli atti (stato complessivo): valori come li vede la pagina
  function colonneAtti() {
    const fonte = (k) => (r) => { const c = r.fonti?.[k] || {}; return c.testo || { presente: "presente", mancante: "mancante", non_applicabile: "fuori periodo", non_caricato: "non caricato", in_attesa: "in attesa" }[c.stato] || c.stato || ""; };
    const persone = (l) => (l || []).map(p => [p.nome, p.cognome].filter(Boolean).join(" ") || p.email).join("; ");
    return [
      ["data", "Data", r => dataIt(r.data)], ["numero_bando", "N. bando", r => r.numero_bando], ["codice", "Codice", r => r.codice],
      ["titolo_bando", "Titolo del bando", r => r.titolo_bando], ["tipologia", "Tipologia", r => NOMI_TIPOLOGIA[r.tipologia] || r.tipologia],
      ["atto", "Atto", r => ATTI[r.atto] || r.atto], ["sottotipo", "Sottotipo", r => r.sottotipo && r.sottotipo !== "non_specificato" ? r.sottotipo : ""],
      ["protocollo", "Protocollo", r => r.protocollo], ["titolo", "Titolo del documento", r => r.titolo],
      ["sol", "Selezioni Online", fonte("sol")], ["prot_sol", "Protocollo SOL", r => r.fonti?.sol?.protocollo], ["link_sol", "Link SOL", r => r.fonti?.sol?.url || r.link_sol],
      ["urp", "URP", fonte("urp")], ["prot_urp", "Protocollo URP", r => r.fonti?.urp?.protocollo], ["link_urp", "Link URP", r => r.fonti?.urp?.url],
      ["segreteria", "File segreteria", fonte("segreteria")], ["prot_segreteria", "Protocollo segreteria", r => r.fonti?.segreteria?.protocollo],
      ["difforme", "Con difformità", r => r.difforme ? "sì" : "no"], ["note", "Note e difformità", r => [...(r.note || []), ...(r.avviso ? [r.avviso] : [])].join("; ")],
      ["rdp", "RdP", r => persone(r.rdp)], ["rdp_email", "Email RdP", r => (r.rdp || []).map(p => p.email).filter(Boolean).join("; ")],
      ["coordinatore", "Coordinatore", r => r.coordinatore?.email || ""], ["persone", "Persone nel file segreteria", r => r.persone ?? ""],
      ["stato_deserto", "Stato (concorsi deserti)", r => (STATI_DESERTO[r.stato_deserto] || [])[1] || ""],
      ["controllo_sol", "Controllo su SOL (senza esito)", r => r.esito_verifica ? `${(ESITO_CONTROLLO[r.esito_verifica.codice] || [, r.esito_verifica.codice])[1]}: ${r.esito_verifica.testo}; ${r.esito_verifica.segreteria || ""}` : ""],
    ];
  }

  // Anomalie segnalate alla segreteria su un bando (richiesta del 2026-12-14): le vedono amministratore, supporto e segreteria.
  async function segnalaAnomalia(dati, dopo) {
    const nota = prompt(`Anomalia sul bando ${dati.codice || dati.numero_bando}${dati.protocollo ? ` (prot. ${dati.protocollo})` : ""}.\n\nScrivi cosa non va: la vede la segreteria.`, "");
    if (nota === null) return;
    if (!nota.trim()) return toast("Scrivi cosa non va");
    try { await chiama("/api/segreteria/anomalie", json("POST", { ...dati, nota })); toast("Anomalia segnalata alla segreteria"); if (dopo) dopo(); }
    catch (err) { toast(err.message); }
  }
  function tabellaAnomalie(lista, linkBando) {
    if (!lista.length) return `<p class="muted small">Nessuna anomalia.</p>`;
    return `<div class="scroll"><table><thead><tr><th>Stato</th><th>Bando</th><th>Mese</th><th>Atto</th><th>Cosa non va</th><th>Segnalata da</th><th>Risposta</th><th></th></tr></thead><tbody>${lista.map(a => `<tr>
      <td>${a.stato === "aperta" ? `<span class="pillola p-ko">aperta</span>` : `<span class="pillola p-ok">risolta</span>`}</td>
      <td>${linkBando ? `<a href="${esc(linkBando(a))}">${esc(a.codice || a.numero_bando)}</a>` : esc(a.codice || a.numero_bando)}</td>
      <td class="small">${esc(a.mese || "")}</td><td class="small">${esc(a.atto || "")}${a.protocollo ? ` <span class="mono">${esc(a.protocollo)}</span>` : ""}</td>
      <td style="white-space:pre-wrap">${esc(a.nota)}</td><td class="small">${esc(a.creata_da || "")}<div class="muted">${ora(a.creata_il)}</div></td>
      <td class="small" style="white-space:pre-wrap">${a.stato === "risolta" ? `${esc(a.risposta || "")}<div class="muted">${esc(a.risolta_da || "")} · ${ora(a.risolta_il)}</div>` : ""}</td>
      <td>${a.stato === "aperta" ? `<button type="button" class="piccolo" data-anomalia-risolvi="${a.id}">Risolta</button>` : `<button type="button" class="piccolo" data-anomalia-riapri="${a.id}">Riapri</button>`}</td></tr>`).join("")}</tbody></table></div>`;
  }
  function collegaAnomalie(radice, dopo) {
    radice.querySelectorAll("[data-anomalia-risolvi]").forEach(b => b.onclick = async () => {
      const risposta = prompt("Cosa è stato fatto? (facoltativo)", "");
      if (risposta === null) return;
      try { await chiama(`/api/segreteria/anomalie/${b.dataset.anomaliaRisolvi}`, json("PUT", { stato: "risolta", risposta })); dopo(); } catch (err) { toast(err.message); }
    });
    radice.querySelectorAll("[data-anomalia-riapri]").forEach(b => b.onclick = async () => {
      try { await chiama(`/api/segreteria/anomalie/${b.dataset.anomaliaRiapri}`, json("PUT", { stato: "aperta" })); dopo(); } catch (err) { toast(err.message); }
    });
  }

  // Un file Excel mostrato come tabelle, un foglio per scheda (riepilogo e revisione, richiesta del 2026-12-14); le righe «TOTALE …» in
  // grassetto. Con le conferme (spec 014): una colonna «Conferma» con chi ha confermato; il referente conferma le righe dei suoi bandi
  // e cambia la sede di assegnazione degli scorrimenti. opzioni: { conferme, puoConfermare, referente, conferma(meta, extra), annulla(meta), strutture() }
  function vistaExcel(radice, file, chiave, opzioni = {}) {
    const fogli = file.fogli || [];
    if (!fogli.length) { radice.innerHTML = `<p class="muted small">Il file non ha fogli.</p>`; return; }
    // opzioni.memoria: foglio e filtri restano dopo un nuovo disegno della pagina (conferma, annulla)
    const mem = opzioni.memoria || radice;
    let scelto = fogli.find(f => f.nome === mem.foglioScelto) ? mem.foglioScelto : fogli.find(f => f.nome === radice.dataset.foglio) ? radice.dataset.foglio : fogli[0].nome;
    // il referente vede tutte le righe: le sue in evidenza, quelle degli altri bandi in grigio (richiesta del 2026-12-14)
    const filtri = mem._filtri || (mem._filtri = { daConfermare: false, miei: false, rdp: "" });
    if (opzioni.referente && !mem.foglioScelto) {  // si apre il primo foglio dove il referente ha qualcosa da fare
      const primo = fogli.find(f => (f.meta || []).some(x => x && x.prima && x.puo && !x.conferma)) || fogli.find(f => (f.meta || []).some(x => x && x.mia));
      if (primo) scelto = primo.nome;
    }
    // nelle schede il livello in numeri romani, perché non si confonda con i conteggi: «PT 2 (2)» → «PT II»
    const ROMANI = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
    const nomeScheda = (n) => n.replace(/\s(\d{1,2})$/, (t, d) => ROMANI[Number(d)] ? ` ${ROMANI[Number(d)]}` : t);
    // da fare nel foglio: per il referente le sue righe senza risposta, per l'ufficio tutte le righe senza risposta
    const confermabile = (x) => x && x.prima && (x.n_anomalie === undefined || x.righe_blocco !== undefined);  // non i bandi pubblicati
    const daFare = (f) => (f.meta || []).filter(x => confermabile(x) && !x.conferma && (!opzioni.referente || x.puo)).length;
    const cella = (v) => v === null || v === undefined ? "" : esc(v);
    // in anteprima i pulsanti si vedono ma non fanno nulla (richiesta del 2026-12-14)
    const off = opzioni.anteprima ? ' disabled title="Disattivato nell\'anteprima"' : "";
    // graduatorie e bandi: lo stato del confronto delle fonti (allineato o anomalie)
    const stato = (x) => x.n_anomalie === undefined ? "" : !x.n_anomalie ? `<span class="pillola p-ok">✓ allineato</span>`
      : `<details><summary><span class="pillola p-warn">${x.n_anomalie} ${x.n_anomalie === 1 ? "anomalia" : "anomalie"}</span></summary>${x.anomalie.length ? `<ul class="rilievi small">${x.anomalie.map(t => `<li>${esc(t)}</li>`).join("")}</ul>` : `<div class="small muted">Dettagli visibili all'ufficio e agli RdP del bando.</div>`}</details>`;
    // l'RdP conferma scorrimenti (con scorrimento o subentro) e graduatorie dei suoi bandi, o segnala che manca qualcosa
    const esitoConferma = (x) => {
      const c = x.conferma;
      if (!c) return "";
      // anche un altro RdP dello stesso bando può annullare: resta scritto chi l'ha fatto
      const annulla = (c.mia || x.puo) && opzioni.puoConfermare
        ? ` <button type="button" class="piccolo" data-annulla="${esc(x.chiave)}"${off} title="${c.mia ? "Annulla la tua risposta" : `Annulla la risposta di ${esc(c.nome)}: resterà scritto che l'hai annullata tu`}">${c.mia ? "Annulla" : "Annulla la sua risposta"}</button>` : "";
      if (c.esito === "manca") return `<div><span class="pillola p-ko" title="${esc(ora(c.quando))}">⚠ manca qualcosa · ${esc(c.nome)}</span>${annulla}${c.nota ? `<div class="small">${esc(c.nota)}</div>` : ""}</div>`;
      const tipo = c.tipologia ? `<div class="small ${c.tipologia_diversa ? "rosso" : "muted"}">${esc(c.tipologia)}${c.tipologia_diversa ? " (diverso dal file della segreteria)" : ""}</div>` : "";
      return `<div><span class="pillola p-ok" title="Confermata il ${esc(ora(c.quando))}">✓ ${esc(c.nome)}</span>${annulla}${tipo}${c.sede_origine === "lista" || c.sede_origine === "mano" ? `<div class="small muted">sede ${c.sede_origine === "mano" ? "scritta a mano" : "cambiata"}</div>` : ""}</div>`;
    };
    const annullata = (x) => x.annullata ? `<div class="small muted" title="${esc(ora(x.annullata.il))}">risposta di ${esc(x.annullata.nome)} annullata${x.annullata.da && x.annullata.da !== x.annullata.nome ? ` da ${esc(x.annullata.da)}` : ""}</div>` : "";
    const cellaConferma = (x) => {
      if (!x) return "<td></td>";
      if (!x.prima) return `<td class="muted small" title="Stessa graduatoria: vale la prima riga">↑</td>`;
      const st = stato(x);
      if (x.conferma) return `<td style="min-width:170px">${st}${esitoConferma(x)}</td>`;
      if (opzioni.puoConfermare && x.puo) return `<td style="min-width:190px;white-space:nowrap">${st}<div class="rosso small" style="font-weight:600">Da confermare</div>
        <div style="margin-top:3px"><button type="button" class="piccolo primario" data-conferma="${esc(x.chiave)}"${off}>✓ Confermo</button>
        <button type="button" class="piccolo" data-manca="${esc(x.chiave)}"${off}>⚠ Manca qualcosa</button></div>${annullata(x)}</td>`;
      const bando = x.n_anomalie !== undefined && x.righe_blocco === undefined;  // i bandi pubblicati non si confermano
      const altri = opzioni.referente && !x.mia;
      return `<td style="min-width:150px">${st}${bando ? "" : `<div class="muted small" title="${esc((x.rdp || []).join(", "))}">${altri
        ? `non è un tuo bando${(x.rdp || []).length ? ` (RdP: ${esc(x.rdp.join(", "))})` : ""}` : esc(opzioni.chiConferma ? opzioni.chiConferma(x) : "da confermare")}</div>`}${annullata(x)}</td>`;
    };
    const disegna = () => {
      radice.dataset.foglio = scelto; mem.foglioScelto = scelto;
      const f = fogli.find(x => x.nome === scelto), meta = f.meta || [];
      const conConferme = opzioni.conferme && meta.some(Boolean);
      const soloStato = meta.some(x => x && x.n_anomalie !== undefined) && !meta.some(x => x && x.righe_blocco !== undefined);  // fogli dei bandi
      const iSede = f.intestazioni.indexOf("STRUTTURA RICHIEDENTE");
      const rdpTutti = [...new Set(meta.filter(Boolean).flatMap(x => x.rdp || []))].sort();
      let righe = f.righe.map((r, i) => [r, meta[i]]);
      if (conConferme) {
        // una graduatoria resta intera: si filtra sulla prima riga del blocco
        const passa = (x) => x && (!filtri.daConfermare || (soloStato ? x.n_anomalie > 0 : !x.conferma)) && (!filtri.miei || x.mia) && (!filtri.rdp || (x.rdp || []).includes(filtri.rdp));
        const chiaviOk = new Set(meta.filter(x => x && x.prima && passa(x)).map(x => x.chiave));
        if (filtri.daConfermare || filtri.miei || filtri.rdp) righe = righe.filter(([, x]) => x && chiaviOk.has(x.chiave));
      }
      // referente: in cima le sue righe (prima quelle da confermare), poi gli altri bandi in sola lettura (richiesta del 2026-12-14).
      // Si spostano interi i gruppi: la graduatoria con tutte le sue righe, il bando degli scorrimenti con la riga del totale.
      let separa = -1;
      if (opzioni.referente && conConferme) {
        const gruppi = [];
        righe.forEach(([r, x]) => {
          const k = x ? (x.codice || x.chiave) : null;
          const ultimo = gruppi[gruppi.length - 1];
          if (ultimo && (k === null || k === ultimo.k)) ultimo.righe.push([r, x]);
          else gruppi.push({ k, righe: [[r, x]] });
        });
        const rango = (g) => {
          const m = g.righe.map(([, x]) => x).filter(x => x && x.prima);
          return !m.some(x => x.mia) ? 2 : m.some(x => x.puo && !x.conferma) ? 0 : 1;
        };
        const ordinati = gruppi.map((g, i) => ({ ...g, r: rango(g), i })).sort((a, b) => a.r - b.r || a.i - b.i);
        righe = ordinati.flatMap(g => g.righe);
        const nMiei = ordinati.filter(g => g.r < 2).reduce((n, g) => n + g.righe.length, 0);
        if (nMiei && nMiei < righe.length) separa = nMiei;
      }
      radice.innerHTML = `<div class="schede" role="tablist" style="margin-bottom:8px">${fogli.map(x => `<button type="button" role="tab" data-foglio-${chiave}="${esc(x.nome)}" aria-selected="${x.nome === scelto}"${opzioni.conferme && daFare(x) ? ' class="scheda-da-fare"' : ""}>${esc(nomeScheda(x.nome))}${x.nome === "Riepilogo" ? ""
        : ` <span class="muted small" title="Righe nel foglio">${x.persone ?? x.righe.length}</span>`}${opzioni.conferme && daFare(x) ? ` <span class="numero-ko" title="${opzioni.referente ? "Righe dei tuoi bandi ancora da confermare" : "Righe ancora da confermare dagli RdP"}">${daFare(x)}</span>` : ""}</button>`).join("")}</div>
        ${conConferme ? `<div class="riga" style="margin-bottom:8px;align-items:center"><label class="spunta"><input type="checkbox" data-filtro="daConfermare"${filtri.daConfermare ? " checked" : ""}> ${soloStato ? "solo con anomalie" : "solo da confermare"}</label>
          ${opzioni.referente ? `<label class="spunta"><input type="checkbox" data-filtro="miei"${filtri.miei ? " checked" : ""}> solo i miei bandi</label>` : `<select data-filtro-rdp aria-label="RdP"><option value="">Tutti gli RdP</option>${rdpTutti.map(n => `<option${n === filtri.rdp ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>`}</div>` : ""}
        ${opzioni.referente && conConferme && !righe.some(([, x]) => x && x.mia) && righe.length ? `<p class="small muted" style="margin:0 0 6px">In questo foglio non ci sono righe dei tuoi bandi: sono tutte in sola lettura.</p>` : ""}
        ${righe.length ? `<div class="scroll" style="max-height:620px"><table class="vista-excel"><thead><tr>${conConferme ? `<th>${soloStato ? "Stato" : meta.some(x => x && x.n_anomalie !== undefined) ? "Stato e conferma" : "Conferma"}</th>` : ""}${f.intestazioni.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${righe.map(([r, x], n) => {
          const totale = /^TOTALE/i.test(String(r[0] ?? "")) || /^Totale$/i.test(String(r[0] ?? ""));
          // referente: le sue righe da confermare in evidenza, le altre sue in azzurro, quelle degli altri bandi in grigio
          const stile = totale ? ' style="font-weight:600;background:#f3f4f6"' : !opzioni.referente || !x ? ""
            : x.mia ? (x.puo && !x.conferma && x.prima !== false ? ' style="background:#fff4e5;box-shadow:inset 3px 0 0 #d6453a"' : ' style="background:#eef6ff"')
            : ' style="color:#8a9099;background:#fafafa" title="Non è un tuo bando: non puoi modificarlo"';
          const titolo = opzioni.referente && conConferme && n === 0 && separa !== 0 && x && x.mia ? `<tr><td colspan="${f.intestazioni.length + 1}" style="background:#fff;font-weight:600;padding-top:6px">I tuoi bandi</td></tr>` : "";
          const sopra = n === separa ? `<tr><td colspan="${f.intestazioni.length + 1}" style="background:#fff;font-weight:600;color:#6b7280;padding-top:10px;border-top:2px solid #d0d5dd">Altri bandi — solo lettura</td></tr>` : "";
          return `${titolo}${sopra}<tr${stile}>${conConferme ? cellaConferma(x) : ""}${r.map((v, j) => j === iSede && x && x.puo && opzioni.puoConfermare
            ? `<td>${cella(v) || `<span class="muted small">sede non trovata nel provvedimento</span>`} <button type="button" class="piccolo" data-sede="${esc(x.chiave)}"${off}>Cambia</button></td>`
            : `<td>${cella(v)}</td>`).join("")}</tr>`;
        }).join("")}</tbody></table></div>` : `<p class="muted small">${f.righe.length ? "Nessuna riga con questi filtri." : "Foglio vuoto: nel mese non ci sono righe per questo foglio."}</p>`}`;
      radice.querySelectorAll(`[data-foglio-${chiave}]`).forEach(b => b.onclick = () => { scelto = b.getAttribute(`data-foglio-${chiave}`); disegna(); });
      radice.querySelectorAll("[data-filtro]").forEach(c => c.onchange = () => { filtri[c.dataset.filtro] = c.checked; disegna(); });
      radice.querySelectorAll("[data-filtro-rdp]").forEach(c => c.onchange = () => { filtri.rdp = c.value; disegna(); });
      const trova = (k) => meta.find(x => x && x.chiave === k && x.prima);
      radice.querySelectorAll("[data-conferma]").forEach(b => b.onclick = () => {
        const x = trova(b.dataset.conferma);
        if (x.tipologia_file) return chiediTipologia(x);  // scorrimenti: scorrimento o subentro
        b.disabled = true; opzioni.conferma(x, {});
      });
      radice.querySelectorAll("[data-manca]").forEach(b => b.onclick = () => segnalaManca(trova(b.dataset.manca)));
      radice.querySelectorAll("[data-annulla]").forEach(b => b.onclick = () => { b.disabled = true; opzioni.annulla(trova(b.dataset.annulla)); });
      radice.querySelectorAll("[data-sede]").forEach(b => b.onclick = () => cambiaSede(trova(b.dataset.sede)));
    };
    function chiediTipologia(x) {
      const o = apriFinestra(`<header><b>Conferma dello scorrimento</b></header><div class="corpo">
        <p class="small" style="margin-top:0">${esc(x.codice || "")} · ${esc(x.persona || "")} · ${esc(x.atto || "")}</p>
        <p class="small">È uno scorrimento o un subentro (scorrimento dopo la rinuncia di un vincitore o di un idoneo)? Nel file della segreteria risulta <b>${esc(x.tipologia_file)}</b>.</p>
        <label class="spunta"><input type="radio" name="tipo-conf" value="scorrimento"${x.tipologia_file === "scorrimento" ? " checked" : ""}> scorrimento</label>
        <label class="spunta" style="margin-left:14px"><input type="radio" name="tipo-conf" value="subentro"${x.tipologia_file === "subentro" ? " checked" : ""}> subentro</label>
        <p class="muted small">La sede di assegnazione si cambia con «Cambia» nella colonna STRUTTURA RICHIEDENTE.</p></div>
        <footer><button type="button" id="tc-no">Annulla</button><button class="primario" type="button" id="tc-si">Confermo</button></footer>`);
      o.querySelector("#tc-no").onclick = chiudiFinestra;
      o.querySelector("#tc-si").onclick = () => {
        const t = o.querySelector('input[name="tipo-conf"]:checked')?.value;
        if (!t) return toast("Scegli scorrimento o subentro");
        chiudiFinestra(); opzioni.conferma(x, { tipologia: t });
      };
    }
    function segnalaManca(x) {
      const o = apriFinestra(`<header><b>Manca qualcosa o non torna</b></header><div class="corpo">
        <p class="small" style="margin-top:0">${esc(x.codice || "")}${x.persona ? ` · ${esc(x.persona)}` : ""}${x.atto ? ` · ${esc(x.atto)}` : ""}</p>
        <p class="small muted">Scrivi cosa manca o cosa non torna (una persona, il protocollo, la data, la sede…): lo vede l'ufficio. Se il dato è sbagliato su Selezioni Online, correggilo lì.</p>
        <textarea id="manca-nota" style="width:100%;min-height:90px"></textarea></div>
        <footer><button type="button" id="mn-no">Annulla</button><button class="primario" type="button" id="mn-si">Invia la segnalazione</button></footer>`);
      o.querySelector("#mn-no").onclick = chiudiFinestra;
      o.querySelector("#mn-si").onclick = () => {
        const nota = o.querySelector("#manca-nota").value.trim();
        if (!nota) return toast("Scrivi cosa manca");
        chiudiFinestra(); opzioni.conferma(x, { esito: "manca", nota });
      };
    }
    async function cambiaSede(x) {
      let elenco = [];
      try { elenco = await opzioni.strutture(); } catch (err) { toast(err.message); }
      const o = apriFinestra(`<header><b>Sede di assegnazione</b></header><div class="corpo">
        <p class="small muted" style="margin-top:0">Letta dal provvedimento: <b>${esc(x.sede || "non trovata")}</b>. Cerca per nome, sigla o città e scegli dall'elenco (istituti CNR, sedi secondarie, uffici e strutture lette dai provvedimenti); se non c'è, scrivila nella forma «Nome (SIGLA) - sede di Città».</p>
        <input type="search" id="sede-cerca" list="sede-elenco" style="width:100%" placeholder="es. IRSA Bari" autocomplete="off">
        <datalist id="sede-elenco">${elenco.map(s => `<option value="${esc(s)}"></option>`).join("")}</datalist>
        <div class="small muted" id="sede-tipo" style="margin-top:6px"></div></div>
        <footer><button type="button" id="sede-no">Annulla</button><button class="primario" type="button" id="sede-si">Conferma questa sede</button></footer>`);
      const campo = o.querySelector("#sede-cerca"), tipo = () => elenco.includes(campo.value.trim()) ? "lista" : "mano";
      campo.oninput = () => { o.querySelector("#sede-tipo").textContent = campo.value.trim() ? (tipo() === "lista" ? "Dall'elenco" : "Scritta a mano: l'ufficio la controllerà") : ""; };
      campo.focus();
      o.querySelector("#sede-no").onclick = chiudiFinestra;
      o.querySelector("#sede-si").onclick = () => {
        if (!campo.value.trim()) return toast("Scegli o scrivi la sede");
        chiudiFinestra(); opzioni.conferma(x, { sede: campo.value.trim(), sede_origine: tipo() });
      };
    }
    disegna();
  }

  return { segnalaAnomalia, tabellaAnomalie, collegaAnomalie, vistaExcel, $, esc, ora, dataIt, MESI, TIPOLOGIE, ATTI, ATTI_CON_SCHEDA, esportaExcel, colonneAtti, chipControllo, STATI_DESERTO, ORDINE_DESERTI, pillolaDeserto, chiama, json, toast, partiComunicazione, scomposizioneAtti, tabellaTotali, sezioniVerifica, apriFinestra, chiudiFinestra, avvisoAttesa, chipTipologia, cellaFonte, cellaRdp, collegaRdp, copia, celleCandidati, collegaCandidati, contieneTesto, pannelloCandidati, testataArea, dividiPerSede, sediDellaRiga, elencoRilievi };
})();
