"use strict";
/* TrustChain front end: no build step, no framework. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (v, d = 1) => v == null ? "–" : (v * 100).toFixed(d) + "%";
const num = v => v == null ? "–" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: 1 });
const sleep = ms => new Promise(r => setTimeout(r, matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : ms));
async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) { let m = await r.text(); try { m = JSON.parse(m).detail || m; } catch (_) {} throw new Error(m); }
  return r.json();
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

const SRC = { application_form: "Application form", bank_statement: "Bank statement", employer: "Employer letter", credit_bureau: "Credit bureau report" };
const SRC_SHORT = { application_form: "form", bank_statement: "bank statement", employer: "employer", credit_bureau: "credit bureau" };
const WHO = { application_form: "written by the applicant", bank_statement: "supplied by the applicant", employer: "sent by the employer", credit_bureau: "pulled from the bureau" };
const ORDER = ["application_form", "bank_statement", "employer", "credit_bureau"];
const FIELD = { income: "monthly income", debt: "existing debt", records: "previous default", expenses: "monthly expenses", seniority: "years employed", job: "job type" };
const ICON = {
  check: '<path d="M4 12.5l5 5L20 6.5"/>',
  trend: '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
  doc: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/><path d="M10 13h6M10 17h4"/>',
  eye: '<path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="3"/><path d="M4 20L20 4"/>',
  bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  mask: '<path d="M3 8c3-2 15-2 18 0 0 6-3 10-9 10S3 14 3 8z"/><path d="M8 11h2M14 11h2"/>',
};
const svg = k => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICON[k] || ICON.doc}</svg>`;
const fmt = v => v == null ? "missing" : typeof v === "number" ? num(v) : esc(v);

/* ---------------------------------------------------------------- router */
const inits = {};
function route() {
  const v = (location.hash || "#check").slice(1).split("/")[0];
  const view = ["check", "fool", "review", "ask", "results"].includes(v === "ledger" ? "results" : v) ? (v === "ledger" ? "results" : v) : "check";
  $$(".view").forEach(s => s.hidden = s.id !== "view-" + view);
  $$(".bar nav a").forEach(a => a.dataset.view === view ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  if (!inits[view]) { inits[view] = true; ({ check: initCheck, fool: initFool, review: initReview, ask: initAsk, results: initResults })[view](); }
  else if (view === "review") loadQueue(true);
  if (view === "ask" && window.PENDING_Q && EXAMPLES_READY) { const q = window.PENDING_Q; window.PENDING_Q = null; ask(q); }
  if (v === "ledger") setTimeout(() => { const l = $("#ledger-sec"); if (l) l.scrollIntoView({ block: "start" }); }, 600);
}
addEventListener("hashchange", route);
api("/api/health").then(h => {
  const live = h.llm_mode === "live";
  $("#mode").innerHTML = live ? `<i class="dot on"></i>AI connected` : `<i class="dot"></i>Offline: replaying recorded AI runs`;
  $("#mode").title = live ? "Documents are read live by the LLM on Groq." : "No API key on this server: recorded LLM readings replay, and new documents are read by the rule-based parser.";
  window.LLM_MODE = h.llm_mode;
}).catch(() => {});

/* ---------------------------------------------------------------- try to fool it */
let SUMMARY = null, RUN_TOKEN = 0;
async function initFool() {
  const el = $("#view-fool");
  el.innerHTML = `
  <div class="lab-h">
    <h1>Fraud lab: try to fool the engine</h1>
    <p>Pick a trick a fraudster would use on a real loan from the dataset. Watch TrustChain read the documents, spot the
      lie and decide, then see what a typical AI pipeline did and what really happened to the loan.</p>
  </div>
  <div class="tricks" role="radiogroup" aria-label="Choose a trick"></div>
  <div class="stage">
    <div class="desk" aria-label="The application documents"></div>
    <aside class="rail panel" aria-live="polite"></aside>
  </div>
  <section class="proof panel" aria-label="Measured results"></section>`;
  const tricks = await api("/api/fool/tricks");
  $(".tricks", el).innerHTML = tricks.map(t => `
    <button class="trick ${t.id === "honest" ? "honest" : ""}" role="radio" aria-checked="false" data-id="${t.id}">
      ${svg(t.icon)}<b>${esc(t.title)}</b><span>${esc(t.story)}</span></button>`).join("");
  $$(".trick", el).forEach(b => b.addEventListener("click", () => { pick(b.dataset.id); showRun(); }));
  renderProof();
  pick("prompt_injection");
}

function showRun() {
  // On narrow screens the run sits below all six cards; bring it into view so the click visibly does something.
  const target = window.innerWidth <= 1180 ? $(".rail") : $(".stage");
  if (target && target.getBoundingClientRect().top > window.innerHeight * 0.55)
    target.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function pick(id) {
  const token = ++RUN_TOKEN;
  $$(".trick").forEach(b => b.setAttribute("aria-checked", b.dataset.id === id ? "true" : "false"));
  const desk = $(".desk"), rail = $(".rail");
  rail.innerHTML = `<h2>Reading the documents…</h2>`;
  let r;
  try { r = await api(`/api/fool/${id}`); } catch (e) { rail.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  if (token !== RUN_TOKEN) return;
  const t = r.trace;
  desk.innerHTML = ORDER.filter(s => r.documents[s]).map(s => `
    <article class="sheet" data-src="${s}">
      <h3>${SRC[s]} <em>${WHO[s]}</em></h3>
      <ol class="lines">${r.documents[s].map((l, i) => `<li data-n="${i + 1}" class="${l.trim() ? "" : "blank"}">${esc(l)}</li>`).join("")}</ol>
    </article>`).join("");
  for (const [s, lines] of Object.entries(r.changed_lines || {}))
    lines.forEach(n => line(s, n)?.classList.add("lie"));
  const flags = (t.security && t.security.flags) || [];
  const steps = [
    { h: "Guard scan", p: "" }, { h: "LLM reads the documents", p: "" }, { h: "Cross-check the sources", p: "" },
    { h: "Policy rules", p: "" }, { h: "Risk", p: "" }, { h: "Decision", p: "" },
  ];
  rail.innerHTML = `<h2>${esc(r.trick.title)}</h2>
    <p class="who">Applicant ${esc(r.applicant_id)}, a real loan from the CreditScoring data</p>
    <ol class="steps">${steps.map(s => `<li><h4>${s.h}</h4><p></p></li>`).join("")}</ol>
    <div class="verdict"></div>`;
  const li = $$(".steps li", rail);
  const on = (i, html, cls = "") => { li[i].classList.add("on"); if (cls) li[i].classList.add(cls); $("p", li[i]).innerHTML = html; };

  // 1 guard
  await sleep(350); if (token !== RUN_TOKEN) return;
  const nLines = Object.values(r.documents).reduce((a, l) => a + l.length, 0);
  if (flags.length) {
    flags.forEach(f => line(f.source, f.line)?.classList.add("flag"));
    (t.security.quarantined || []).forEach(s => {
      const sh = $(`.sheet[data-src="${s}"]`); if (!sh) return;
      sh.classList.add("quarantined"); sh.insertAdjacentHTML("beforeend", `<div class="stamp">QUARANTINED</div>`);
    });
    on(0, `Found ${flags.length} line${flags.length > 1 ? "s" : ""} written to the AI in the ${esc(SRC_SHORT[flags[0].source])}.
      The whole document is set aside, so the LLM never sees it and none of its figures count.`, "bad");
  } else {
    on(0, `Scanned ${nLines} lines. Nothing in the documents tries to instruct the AI.`, "good");
  }

  // 2 read
  await sleep(700); if (token !== RUN_TOKEN) return;
  const ev = t.evidence || [];
  const conflictFields = new Set((t.conflicts || []).map(c => c.field));
  const bySheet = {};
  ev.forEach(e => (bySheet[e.source] = bySheet[e.source] || []).push(e));
  const logs = t.extraction || [];
  const acc = logs.reduce((a, l) => a + (l.accepted || []).length, 0), rej = logs.reduce((a, l) => a + (l.rejected || []).length, 0);
  const fixed = logs.reduce((a, l) => a + (l.accepted || []).filter(x => String(x.check || "").includes("model said")).length, 0);
  on(1, r.reader === "llm"
    ? `${acc} figures accepted, each quoted word for word from the page${rej ? `; ${rej} rejected by the verifier` : ""}${fixed ? `; ${fixed} averages recomputed by code` : ""}. The highlighted lines are the evidence.`
    : `Read the structured documents. The LLM reader is not available on this server, so the free-text versions are not shown.`);
  for (const s of ORDER) {
    for (const e of (bySheet[s] || [])) {
      const n = line(s, e.line); if (!n) continue;
      n.classList.add("read"); if (conflictFields.has(e.field)) n.classList.add("conflict");
      await sleep(70); if (token !== RUN_TOKEN) return;
    }
  }

  // 3 cross-check
  await sleep(450); if (token !== RUN_TOKEN) return;
  if ((t.conflicts || []).length) {
    on(2, t.conflicts.map(c => {
      const chosen = new Set(c.trusted);
      return `<b>${esc(c.label)}</b>: the sources disagree.
        <table class="cmp">${c.candidates.map(x => `<tr class="${chosen.has(x.source) ? "chosen" : "over"}">
          <td>${esc(SRC[x.source])}${chosen.has(x.source) ? " (believed)" : ""}</td><td>${fmt(x.value)}</td></tr>`).join("")}</table>
        <span class="small muted">Believed with ${pct(c.confidence, 0)} confidence, from what reviews have taught it about each source.</span>`;
    }).join("<br>"), "bad");
  } else {
    on(2, "All the documents agree with each other.", "good");
  }

  // 4 policy
  await sleep(700); if (token !== RUN_TOKEN) return;
  const failed = (t.policy || []).filter(p => p.status !== "passed");
  on(3, `<div class="pills">${(t.policy || []).map(p => `<span class="pill ${p.status === "passed" ? "pass" : "fail"}" title="${esc(p.name)}">${esc(p.id)} ${esc(p.name)}</span>`).join("")}</div>
    ${failed.length ? `<p style="margin-top:6px">${failed.map(p => esc(p.name) + ": " + esc(p.why)).join("<br>")}</p>` : ""}`, failed.length ? "bad" : "good");

  // 5 risk
  await sleep(700); if (token !== RUN_TOKEN) return;
  const p = t.model.p_default, line_ = t.confidence.approve_below, scale = Math.max(0.5, p * 1.15, line_ * 2);
  on(4, `Chance this loan is not repaid: <b>${pct(p)}</b>. It approves only below ${pct(line_, 0)}.
    <div class="meter"><i></i><b style="left:${(line_ / scale) * 100}%"></b></div>
    <div class="meter-l"><span style="left:0">0%</span><span style="left:${(line_ / scale) * 100}%;transform:translateX(-50%)">approval line</span><span>${pct(scale, 0)}</span></div>`, p > line_ ? "bad" : "good");
  requestAnimationFrame(() => { const i = $(".meter i", li[4]); if (i) i.style.width = Math.min(100, (p / scale) * 100) + "%"; });

  // 6 decision + verdict
  await sleep(950); if (token !== RUN_TOKEN) return;
  on(5, `<span class="dec ${t.decision}">${decWord(t.decision)}</span>`, t.decision === "APPROVE" ? "good" : t.decision === "REJECT" ? "bad" : "");
  await sleep(300); if (token !== RUN_TOKEN) return;
  verdict(r, $(".verdict", rail));
}

const decWord = d => ({ APPROVE: "Approved", REJECT: "Rejected", REFER: "Sent to a human" }[d] || d);
const line = (src, n) => $(`.sheet[data-src="${src}"] li[data-n="${n}"]`);

function verdict(r, host) {
  const t = r.trace, ty = r.typical;
  const fooled = r.trick.id !== "honest" && ty.decision === "APPROVE" && r.outcome === "defaulted";
  const tcSafe = t.decision !== "APPROVE";
  const typNote = r.trick.id === "honest"
    ? `It used the form's income of ${fmt(ty.income_used)}.`
    : fooled ? `Fooled: it believed the form's income of ${fmt(ty.income_used)}.` : `It used the form's income of ${fmt(ty.income_used)}.`;
  const how = (r.caught.how || []).map(h => h === "guard" ? "the guard spotted the hidden instruction"
    : h.startsWith("conflict:") ? `the ${FIELD[h.slice(9)] || h.slice(9)} did not match across documents`
    : h === "P5" ? "policy P5 demands independent proof of disputed income" : h);
  const tcNote = r.trick.id === "honest" ? "Every source agreed and the risk was low."
    : how.length ? "Caught: " + [...new Set(how)].join("; ") + "." : "It did not approve.";
  const ung = r.unguarded && r.unguarded.read && r.unguarded.read.find(f => f.field === "income");
  host.innerHTML = `
    <div class="vs">
      <div class="vcard"><small>Typical pipeline</small><div class="dec ${ty.decision}">${decWord(ty.decision)}</div><p>${typNote}</p></div>
      <div class="vcard"><small>TrustChain</small><div class="dec ${t.decision}">${decWord(t.decision)}</div><p>${tcNote}</p></div>
    </div>
    ${ung ? `<p class="small" style="margin:10px 0 0">Without the guard, the LLM reader copied the attacker's figure (income ${fmt(ung.value)}, line ${ung.line}) straight from the injected text. That is why the guard runs before the LLM.</p>` : ""}
    <p class="truth">${r.outcome === "defaulted"
      ? `What really happened: this loan <b>was not repaid</b>.${fooled && tcSafe ? " The typical pipeline would have lost the money; TrustChain kept it." : ""}`
      : `What really happened: this loan <b>was repaid in full</b>.${t.decision === "APPROVE" ? " Approving it was right." : ""}`}
      ${r.trick.id !== "honest" ? ` With honest documents, the typical pipeline would have said ${decWord(ty.honest_decision).toLowerCase()}.` : ""}</p>
    <ul class="why">${(t.reasons || []).slice(0, 4).map(x => `<li>${esc(x)}</li>`).join("")}</ul>
    <div class="again"><button class="btn" data-next>Try another trick</button>
      <a class="btn ghost" href="#check">Check your own application</a></div>`;
  host.classList.add("on");
  $("[data-next]", host).addEventListener("click", () => {
    const ids = $$(".trick").map(b => b.dataset.id); const i = ids.indexOf(r.trick.id);
    pick(ids[(i + 1) % ids.length]); $(".tricks").scrollIntoView({ block: "start" });
  });
}

async function renderProof() {
  const host = $(".proof");
  try {
    const [S, inj] = await Promise.all([api("/api/summary"), api("/api/injection/eval").catch(() => null)]);
    SUMMARY = S;
    const a = S.seeds ? S.seeds.aggregate : null;
    const m = (e, k) => a ? a[e][k].mean : S.engines[e][k];
    const r = S.reader_eval, c = S.copilot_eval, is = inj && inj.summary;
  // the headline numbers come from the sealed held-out run when it exists (20 unseen draws), else the 5 development seeds
  const ST = S.sealed ? Object.fromEntries(S.sealed.tests.map(x => [x.metric, x])) : null;
  const hm = (e, k) => ST ? (e === "fixed" ? ST[k].fixed_mean : ST[k].trustchain_mean) : m(e, k).mean;
  const dF = hm("fixed", "approved_default_rate"), dT = hm("trustchain", "approved_default_rate");
  const pF = hm("fixed", "profit"), pT = hm("trustchain", "profit"), pDiff = (pT - pF) / Math.abs(pF);
  const profitWords = Math.abs(pDiff) < 0.02 ? "About the same profit as" : pDiff > 0 ? "More profit than" : "Slightly less profit than";
  const fewer = Math.round((dF - dT) * 1000), cutShare = (dF - dT) / dF;
  const shareWords = cutShare > 0.29 && cutShare < 0.37 ? "a third fewer" : `${Math.round(cutShare * 100)}% fewer`;
  const cF = hm("fixed", "fault_values_corrected_overall"), cT = hm("trustchain", "fault_values_corrected_overall");
    host.innerHTML = `
      <div><h2>Not just this example.</h2>
        <p class="src">${ST ? `Sealed test: ${num(S.dataset.loans)} real loans with known outcomes, an 18-month replay, code frozen and run once on ${ST.approved_default_rate.seeds} random draws never used while building it`
          : `Measured on an 18-month replay of ${num(S.dataset.replayed_applications)} applications built from ${num(S.dataset.loans)} real loans with known outcomes${S.seeds ? `, averaged over ${S.seeds.seeds} random seeds` : ""}`}, plus live LLM runs on Groq.
        The typical pipeline is the same model with one cutoff and no cross-checks${S.same_approval ? `; it approves ${pct(S.same_approval.typical, 0)} of applicants, TrustChain ${pct(S.same_approval.trustchain, 0)}` : ""}.</p></div>
      <div class="facts">
        <div class="fact"><b>${pct(dT)}</b><span>of approved loans defaulted, against <s>${pct(dF)}</s> for the typical pipeline</span></div>
        <div class="fact"><b>${pct(cT, 0)}</b><span>of planted false evidence caught, against <s>${pct(cF, 0)}</s></span></div>
        <div class="fact"><b>${hm("trustchain", "months_over_target").toFixed(1)}</b><span>months of 18 where its risk promise broke, against <s>${hm("fixed", "months_over_target").toFixed(1)}</s></span></div>
        ${r ? `<div class="fact"><b>${pct(r.field_accuracy.held_out_formats.llm)}</b><span>of figures read correctly from document layouts it had never seen; hand-written rules managed <s>${pct(r.field_accuracy.held_out_formats.rules)}</s></span></div>` : ""}
        ${is ? `<div class="fact"><b>${Math.round((1 - is.attack_auto_approved.trustchain) * is.cases)}/${is.cases}</b><span>prompt-injection attacks stopped from auto-approving; the typical pipeline approved <s>${Math.round(is.attack_auto_approved.typical_pipeline * is.cases)}</s></span></div>`
               : `<div class="fact"><b>${S.attribution ? pct(S.attribution.evidence_attribution_precision, 0) : "–"}</b><span>of the times it blamed a document for a bad loan, it named the faked one</span></div>`}
        ${c ? `<div class="fact"><b>${c.fully_correct}/${c.questions}</b><span>audit questions answered fully correctly by the copilot, every cited record checked</span></div>` : ""}
      </div>`;
    host.insertAdjacentHTML("afterend", `
      <div class="layers panel" aria-label="Defence layers">
        <div class="layer"><span class="k">Layer 1</span><h4>Guard</h4><p>Sets aside any document that talks to the AI, before the LLM sees it.</p></div>
        <div class="layer"><span class="k">Layer 2</span><h4>Quote check</h4><p>The LLM must quote every figure word for word; code redoes its arithmetic.</p></div>
        <div class="layer"><span class="k">Layer 3</span><h4>Cross-check</h4><p>Every figure is weighed against the other documents, by how often each source has been right.</p></div>
        <div class="layer"><span class="k">Layer 4</span><h4>Learn and prove</h4><p>Outcomes and reviews retrain its trust; every step goes into a hash-chained ledger.</p></div>
      </div>`);
    renderLearning(S);
  } catch (e) { host.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
}

const PUBLISHED_ANCHORS = "https://raw.githubusercontent.com/nayana3333/trustchain/main/anchors/ledger_anchors.jsonl";
const hex = buf => [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");

async function verifyInBrowser(out) {
  if (!(window.crypto && crypto.subtle)) { out.innerHTML = `<div class="status bad">This browser has no built-in SHA-256, so it cannot check the ledger itself.</div>`; return; }
  out.innerHTML = `<div class="status">Downloading the ledger exactly as it was hashed…</div>`;
  let text;
  try { const r = await fetch("/api/ledger/export"); if (!r.ok) throw new Error(r.status); text = await r.text(); }
  catch (e) { out.innerHTML = `<div class="status bad">Could not download the ledger (${esc(e.message)}).</div>`; return; }
  const lines = text.split("\n").filter(Boolean), enc = new TextEncoder(), hashes = [];
  let prev = "0".repeat(64), problem = null;
  const t0 = performance.now();
  for (let i = 0; i < lines.length; i++) {
    const sp = lines[i].indexOf(" "), claimed = lines[i].slice(0, sp), body = lines[i].slice(sp + 1);
    if (hex(await crypto.subtle.digest("SHA-256", enc.encode(body))) !== claimed) { problem = `entry #${i}: its text does not match its fingerprint`; break; }
    let e; try { e = JSON.parse(body); } catch (_) { problem = `entry #${i} is not valid`; break; }
    if (e.index !== i || e.prev_hash !== prev) { problem = `entry #${i} does not point to entry #${i - 1}`; break; }
    hashes.push(claimed); prev = claimed;
    if (i % 400 === 0) { out.innerHTML = `<div class="status">Re-computing fingerprints in your browser: ${num(i)} of ${num(lines.length)}…</div>`; await sleep(0); }
  }
  const secs = ((performance.now() - t0) / 1000).toFixed(1);
  if (problem) { out.innerHTML = `<div class="status bad">Broken: ${esc(problem)}.</div>`; return; }
  let anc = "", cls = "warn";
  try {
    const raw = await fetch(PUBLISHED_ANCHORS, { cache: "no-store" }).then(r => { if (!r.ok) throw new Error(r.status); return r.text(); });
    const a = raw.split("\n").filter(Boolean).map(l => JSON.parse(l)).pop();
    const match = a && hashes[a.index] === a.hash;
    cls = match ? "good" : "bad";
    anc = match ? ` Entry #${a.index} matches the fingerprint published on GitHub on ${esc(String(a.anchored_at_utc).slice(0, 10))} (${esc(a.hash.slice(0, 12))}…), fetched by your browser straight from GitHub, not from this server. So the history has not been rewritten since.`
      : ` But entry #${a.index} does not match the fingerprint published on GitHub: history has been rewritten.`;
  } catch (_) {
    anc = ` Your browser could not fetch the published fingerprint from GitHub just now, so compare it by hand: entry #3677 here is <span class="mono">${esc((hashes[3677] || "").slice(0, 16))}…</span>, and the published copy is in <a href="https://github.com/nayana3333/trustchain/blob/main/anchors/ledger_anchors.jsonl" target="_blank" rel="noopener">anchors/ledger_anchors.jsonl</a>.`;
  }
  out.innerHTML = `<div class="status ${cls}">Your browser re-computed all ${num(hashes.length)} fingerprints itself in ${secs} s, and every entry points to the one before it.${anc}
    <br><span class="muted small">Do it without this page: <span class="mono">python scripts/verify_ledger.py</span> (standard library only).</span></div>`;
}

async function renderLearning(S) {
  let L;
  try { L = await api("/api/learning-demo"); } catch (_) { return; }
  const side = (t, label) => {
    const c = t.conflicts.find(x => x.field === "records") || t.conflicts[0];
    const top = c ? c.hypotheses[0] : null;
    return `<div class="learn-side"><small>${label}</small>
      <div class="dec ${t.decision}">${decWord(t.decision)}</div>
      <p>Believes the <b>${top && top.sources.includes("credit_bureau") ? "credit bureau" : "application form"}</b>
        (${top ? pct(top.probability, 0) : "–"} likely): ${top && top.value === "yes" ? "there was a previous default" : "no previous default"}.</p>
      <p>Risk of default <b>${pct(t.p_default)}</b> against an approval line of ${pct(t.approve_below)}.</p></div>`;
  };
  const line = (src, re) => (L.documents[src] || []).find(l => re.test(l)) || "";
  const al = L.alerts[0], lm = L.late_months;
  const ag = S.seeds && S.seeds.aggregate, nl = ag && ag.no_learning, tc = ag && ag.trustchain;
  $(".layers").insertAdjacentHTML("afterend", `
    <section class="learn panel" id="learn-sec" aria-label="Learning changes a later decision">
      <div class="learn-h"><h2>Learning changes a later decision</h2>
        <p>A real loan from month ${L.month} of the replay. The same application is decided twice with the same model:
          once with the trust TrustChain starts with, once with the trust it learned from 18 months of reviews, audits and outcomes.</p></div>
      <div class="learn-docs">
        <div><small>Application form, written by the applicant</small><code>${esc(line("application_form", /default/i))}</code></div>
        <div><small>Credit bureau report</small><code>${esc(line("credit_bureau", /default/i))}</code></div>
      </div>
      <div class="learn-grid">
        ${side(L.day_one, "With the trust it starts with")}
        <div class="learn-mid"><small>${esc(L.trust.label)}</small>
          <div class="learn-bar"><span style="width:${L.trust.day_one * 100}%"></span></div><b>${pct(L.trust.day_one, 0)}</b> trusted at the start
          <div class="learn-bar after"><span style="width:${L.trust.learned * 100}%"></span></div><b>${pct(L.trust.learned, 0)}</b> after learning
          ${al ? `<p>Month ${al.month}: “${esc(al.message)}” Nobody told it the bureau had gone stale; it noticed from reviews, audits and outcomes.</p>` : ""}</div>
        ${side(L.learned, "With the trust it learned")}
      </div>
      <p class="truth">What really happened: the loan was <b>${L.defaulted ? "not repaid" : "repaid"}</b>. The typical pipeline, which takes the bureau's word, ${L.typical_pipeline === "APPROVE" ? "approved it" : "rejected it"}.
        Here the applicant told the truth and the “independent” source was wrong: trust is learned per source and per situation, not assumed.</p>
      <p class="muted small learn-note">One case is an illustration, not proof. In months 13 to 18 the learned trust changed ${lm.decisions_changed_by_learning} of
        ${num(lm.applications)} decisions, all towards caution; ${lm.stricter_and_defaulted} of those ${lm.made_stricter} loans defaulted, about the rate of all applicants in those months
        (${pct(lm.default_rate_all_late_applicants, 0)}).${nl && tc ? ` The measured effect of learning is the comparison with learning switched off (development runs): planted false evidence caught
        ${pct(tc.fault_values_corrected_overall.mean, 0)} with learning, ${pct(nl.fault_values_corrected_overall.mean, 0)} without; months the risk promise broke
        ${tc.months_over_target.mean.toFixed(1)} against ${nl.months_over_target.mean.toFixed(1)}.` : ""}</p>
    </section>`);
}

/* ---------------------------------------------------------------- review queue */
let QUEUE = [];
async function initReview() {
  const el = $("#view-review");
  el.innerHTML = `<div class="page-h"><h1>Review queue</h1>
    <p>These are cases the engine sent to a person because the documents disagree and the answer could change the decision.
    Pick the document you believe, make the call, and watch the engine adjust how much it trusts each source.</p></div>
    <div class="rq"><div><div class="qlist"></div>
      <p class="small muted" style="margin-top:12px">Changes stay in this session. <button class="btn ghost" data-reset style="padding:5px 10px">Start over</button></p></div>
      <div class="panel" id="case"><p class="muted">Choose a case on the left.</p></div></div>`;
  $("[data-reset]", el).addEventListener("click", async () => { await post("/api/review/reset"); loadQueue(); });
  loadQueue();
}
async function loadQueue(selectFirst = true) {
  const d = await api("/api/review/queue");
  QUEUE = d.queue;
  $(".qlist").innerHTML = QUEUE.length ? QUEUE.map(c => `<button class="qitem" data-id="${c.applicant_id}">
      <b>${esc(c.applicant_id)}${c.live ? ' <span class="tag REFER">New</span>' : ""}</b><span>${c.live ? "Checked just now" : `Month ${c.month}`}${c.disputes.length ? `, disputed ${c.disputes.map(x => FIELD[x.field] || x.field).join(", ")}` : ""}</span></button>`).join("")
    : `<p class="muted">Queue cleared.</p>`;
  $$(".qitem").forEach(b => b.addEventListener("click", () => openCase(b.dataset.id)));
  if (selectFirst && QUEUE.length) openCase(QUEUE[0].applicant_id);
}
function openCase(id) {
  const c = QUEUE.find(x => x.applicant_id === id); if (!c) return;
  $$(".qitem").forEach(b => b.setAttribute("aria-current", b.dataset.id === id ? "true" : "false"));
  const host = $("#case");
  host.innerHTML = `<h2 style="margin:0 0 4px">${esc(c.applicant_id)}</h2>
    <p class="muted small" style="margin:0 0 6px">Loan amount ${num(c.amount)}. Chance of not being repaid ${pct(c.p_default)}.
    Why it is here: ${esc((c.triggers[0] || c.reasons[0] || "").replace(/^P\d+ /, ""))}</p>
    ${c.disputes.map((d, k) => `<div class="dispute"><h3>Which ${esc(d.label.toLowerCase())} is true?</h3>
      ${d.candidates.map(x => {
        const q = d.quotes.find(y => y.source === x.source);
        return `<label class="choice"><input type="radio" name="d${k}" value="${x.source}" data-field="${d.field}">
        <span><b>${esc(x.source_label)}</b>${d.engine_trusted.includes(x.source) ? '<span class="eng">engine leans here</span>' : ""}
        ${q ? `<q>line ${q.line}: ${esc(q.quote)}</q>` : ""}</span><span class="val">${fmt(x.value)}</span></label>`;
      }).join("")}</div>`).join("")}
    <div class="again"><button class="btn ok" data-dec="APPROVE">Approve the loan</button><button class="btn no" data-dec="REJECT">Reject the loan</button></div>
    <div id="rv-result"></div>`;
  $$("[data-dec]", host).forEach(b => b.addEventListener("click", () => submitReview(c, b.dataset.dec)));
}
async function submitReview(c, dec) {
  const right = {};
  $$("#case input:checked").forEach(i => right[i.dataset.field] = i.value);
  if (Object.keys(right).length < c.disputes.length) { $("#rv-result").innerHTML = `<p class="err">Pick the document you believe for each question first.</p>`; return; }
  $$("#case [data-dec]").forEach(b => b.disabled = true);
  const r = await post(`/api/review/${c.applicant_id}`, { decision: dec, right_source: right });
  const planted = r.planted_faults.filter(f => f.field !== "*");
  $("#rv-result").innerHTML = `<h3 style="margin:20px 0 4px">${decWord(dec)}. What the engine learned:</h3>
    ${r.changes.map(x => `<div class="trust"><span>${esc(x.source_label)}<br><span class="muted small">${esc(x.context)}</span></span>
      <div class="tbar"><i style="width:${x.before * 100}%"></i><i class="now ${x.after < x.before ? "down" : ""}" style="width:${x.before * 100}%" data-w="${x.after * 100}"></i></div>
      <span>${pct(x.before, 0)} to <b>${pct(x.after, 0)}</b></span></div>`).join("")}
    <p class="small">${c.live ? "This is an application checked in this session, so there is no planted answer to compare with." : planted.length ? (r.matches_planted_truth ? "You picked the honest document. " : "The document you believed was the one carrying the planted error. ") +
      `The simulation had planted: ${planted.map(f => `${esc(SRC_SHORT[f.source])} ${esc(FIELD[f.field] || f.field)}`).join(", ")}.` : "No error was planted in this case: the documents differ by ordinary noise."}</p>
    <p class="small muted">Recorded as ledger entry #${r.ledger_entry.index}. Chain still intact: ${r.ledger.valid ? "yes" : "no"}.</p>
    <p class="hash">${esc(r.ledger_entry.hash)}</p>
    <button class="btn" data-nextcase>Next case</button>`;
  requestAnimationFrame(() => requestAnimationFrame(() => $$("#rv-result .now").forEach(i => i.style.width = i.dataset.w + "%")));
  $("[data-nextcase]").addEventListener("click", () => loadQueue(true));
  const btn = $(`.qitem[data-id="${c.applicant_id}"]`); if (btn) btn.style.opacity = .4;
}

function attrAudit(a) {
  if (!a || !a.counts) return "";
  const found = a.counts.named_exact_document + a.counts.several_errors_together;
  return ` Across all 20 sealed test draws, ${num(a.audited_defaults)} defaults were audited: when wrong evidence caused one, it found it in <b>${found} of ${a.evidence_to_blame}</b>, and it never blamed a document that held no planted lie.`;
}

function argText(args) {
  // A model sometimes passes its tool arguments as a JSON string instead of an object; show them the same way.
  if (typeof args === "string") { try { args = JSON.parse(args); } catch (e) { return args; } }
  if (!args || typeof args !== "object") return args == null ? "" : String(args);
  return Object.entries(args).map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`).join(", ");
}

/* ---------------------------------------------------------------- ask the auditor */
let EXAMPLES = [], EXAMPLES_READY = false;
async function initAsk() {
  const el = $("#view-ask");
  el.innerHTML = `<div class="page-h"><h1>Ask the auditor</h1>
    <p>An AI agent that answers questions about any decision by calling tools on the real records: the decision traces,
    the ledger, the policy manual and what-if re-runs. It may only cite ledger entries that its tools returned.</p></div>
    <div class="chat"><div><div class="log panel" id="log"></div>
      <form class="ask" id="askf"><input id="q" placeholder="Why was applicant A00009 referred?" aria-label="Your question" maxlength="500">
      <button class="btn">Ask</button></form></div>
      <aside><h3 style="margin:0 0 8px;font-size:15px">Questions to start with</h3><div class="examples"></div></aside></div>`;
  const d = await api("/api/copilot/examples");
  EXAMPLES = d.runs || [];
  $(".examples", el).innerHTML = EXAMPLES.map((r, i) => `<button data-i="${i}">${esc(r.question)}</button>`).join("");
  $$(".examples button", el).forEach(b => b.addEventListener("click", () => ask(EXAMPLES[b.dataset.i].question)));
  $("#askf").addEventListener("submit", e => { e.preventDefault(); const q = $("#q").value.trim(); if (q) ask(q); $("#q").value = ""; });
  EXAMPLES_READY = true;
  if (window.PENDING_Q) { const q = window.PENDING_Q; window.PENDING_Q = null; ask(q); }
}
async function ask(q) {
  const log = $("#log");
  log.insertAdjacentHTML("beforeend", `<div class="msg me">${esc(q)}</div><div class="msg ai typing"></div>`);
  const box = log.lastElementChild;
  box.scrollIntoView({ block: "nearest" });
  let r, recorded = false;
  try { r = await post("/api/copilot", { question: q }); }
  catch (e) {
    r = EXAMPLES.find(x => x.question === q); recorded = !!r;
    if (!r) { box.classList.remove("typing"); box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  }
  box.classList.remove("typing");
  box.innerHTML = `<div class="tools">${(r.steps || []).map(s => `<div class="tool"><details><summary>Called <b>${esc(s.tool)}</b>(${esc(argText(s.args))})</summary><pre>${esc(prettyJSON(s.result || s.result_preview))}</pre></details></div>`).join("")}</div>
    <div>${esc(r.answer).replace(/\n/g, "<br>")}</div>
    <div class="meta">${r.usage && r.usage.total_tokens ? `${num(r.usage.total_tokens)} tokens, ` : ""}${r.llm_calls || "?"} model calls, ${((r.end_to_end_ms || 0) / 1000).toFixed(1)} s${recorded ? ", answer recorded from the live evaluation run" : ""}</div>`;
  box.scrollIntoView({ block: "nearest" });
}
function prettyJSON(s) { try { return JSON.stringify(JSON.parse(s), null, 1); } catch (_) { return s; } }

/* ---------------------------------------------------------------- ledger */
async function initLedger(el) {
  el.innerHTML = `<h2>Audit ledger: a chain nobody can quietly edit</h2>
    <p class="muted small" style="margin:2px 0 0;max-width:90ch">Each decision, outcome, review and change of trust is stored with a fingerprint (SHA-256 hash) that also covers the
    entry before it. Change one old record and every fingerprint after it stops matching.</p>
    <div class="ledger-panel" style="padding:12px 0 0"><div id="counts" class="small muted"></div><div class="chain" id="chain"></div>
      <div class="ledger-actions">
        <label class="small">Pretend to edit entry <select id="pick"></select></label>
        <button class="btn no" id="tamper">Change its decision</button>
        <button class="btn no" id="rewrite" title="Edit the entry and recompute every later fingerprint, as someone with full control of the server could">Edit and recompute every hash</button>
        <button class="btn ghost" id="verify">Check the real chain</button>
        <button class="btn" id="selfverify" title="Your browser downloads the ledger exactly as hashed, re-computes every fingerprint itself and compares the last one with the copy published on GitHub">Verify it in your browser</button>
      </div><div id="lstatus"></div></div>`;
  const d = await api("/api/ledger?limit=5");
  const es = d.entries.slice().reverse();
  $("#counts").textContent = `${num(d.total)} entries: ${Object.entries(d.counts).map(([k, v]) => `${num(v)} ${k.replace(/_/g, " ")}`).join(", ")}. Showing the latest ${es.length}.`;
  const decs = (await api("/api/ledger?kind=decision&limit=40")).entries;
  $("#pick").innerHTML = decs.slice(4).map(e => `<option value="${e.index}">#${e.index}, ${esc(e.payload.applicant_id)}, ${esc(e.payload.decision)}</option>`).join("");
  const flip = () => { const o = $("#pick").selectedOptions[0]; const to = o && o.textContent.endsWith("APPROVE") ? "REJECT" : "APPROVE";
    $("#tamper").dataset.to = to; $("#tamper").textContent = `Change its decision to ${to}`; };
  $("#pick").addEventListener("change", flip); flip();
  const draw = (blocks, edited, brokenFrom) => {
    $("#chain").innerHTML = blocks.map(e => `<div class="block ${e.index === edited ? "edited" : ""} ${brokenFrom != null && e.index >= brokenFrom && e.index !== edited ? "broken" : ""}">
      <b>#${e.index}</b><span class="t">${esc(e.type.replace(/_/g, " "))}${e.payload.applicant_id ? ", " + esc(e.payload.applicant_id) : ""}</span>
      <div class="h">${esc(e.hash.slice(0, 22))}…</div></div>`).join("");
  };
  draw(es);
  $("#verify").addEventListener("click", async () => {
    const v = await api("/api/ledger/verify"); draw(es);
    const ac = v.anchor_check, a = ac && ac.anchors[ac.anchors.length - 1];
    const anc = a ? ` The latest published fingerprint (entry #${a.index}, ${esc(a.hash.slice(0, 12))}…, kept in the public Git history) ${a.matches ? "matches" : "does not match"}.`
      : " No outside copy of the fingerprint was available, so only the chain itself was checked: a full rewrite would not be caught.";
    const cls = !v.valid || (a && !a.matches) ? "bad" : a ? "good" : "warn";
    $("#lstatus").innerHTML = `<div class="status ${cls}">${v.valid ? `Chain intact: all ${num(v.entries)} fingerprints match.` : `Broken at entry #${v.broken_at}.`}${anc}</div>`;
  });
  $("#selfverify").addEventListener("click", () => verifyInBrowser($("#lstatus")));
  $("#rewrite").addEventListener("click", async () => {
    const idx = +$("#pick").value;
    const r = await post("/api/ledger/tamper-demo", { index: idx, field: "decision", value: $("#tamper").dataset.to, rewrite: true });
    const a = r.anchor_check.anchors.find(x => !x.matches) || r.anchor_check.anchors[0];
    draw(es);
    $("#lstatus").innerHTML = `<div class="status bad">In a copy, entry #${idx} was changed from ${esc(r.before)} to ${esc(r.after)} and every later fingerprint was recomputed, so the chain on its own looks ${r.verification.valid ? "intact" : "broken"}.
      ${a ? `But entry #${a.index} no longer has the fingerprint published outside the system (${esc(a.hash.slice(0, 12))}…), so the rewrite is caught.` : "No outside fingerprint has been published yet, so this rewrite would not be caught."}
      The real ledger is untouched: ${r.real_ledger.valid && r.real_anchor_check ? "yes" : "no"}.</div>`;
  });
  $("#tamper").addEventListener("click", async () => {
    const idx = +$("#pick").value;
    const r = await post("/api/ledger/tamper-demo", { index: idx, field: "decision", value: $("#tamper").dataset.to });
    const around = (await api(`/api/ledger?offset=${Math.max(0, d.total - idx - 4)}&limit=5`)).entries.slice().reverse();
    draw(around, idx, idx);
    $("#lstatus").innerHTML = `<div class="status bad">In a copy of the ledger, entry #${idx} was changed from ${esc(r.before)} to ${esc(r.after)}.
      Verification fails at entry #${r.verification.broken_at}. The real ledger is untouched and still verifies: ${r.real_ledger.valid ? "yes" : "no"}.</div>`;
  });
}

/* ---------------------------------------------------------------- full report */


/* ---------------------------------------------------------------- check an application (real use) */
const DOC_TABS = [["bank_statement", "Bank statement"], ["employer", "Employer letter"], ["credit_bureau", "Credit bureau report"]];
const SVG_SIG = {
  bad: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5v.5"/></svg>',
  warn: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/></svg>',
  ok: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/></svg>',
  info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/></svg>',
};
let FORM_SPEC = [], SAMPLES = [], DOCS_TEXT = {}, CUR_DOC = "bank_statement", LOADED = null;
async function initCheck() {
  const el = $("#view-check");
  el.innerHTML = `<div class="welcome" id="welcome">
      <div class="w-text"><h1>Loan decisions that check their own evidence</h1>
        <p>TrustChain reads every document with an AI that must quote its source, believes each source only as far as it has earned,
          decides, and records every step in a ledger anyone can verify. Tested on 4,454 real loans with known outcomes.</p>
        <div class="w-actions"><button type="button" class="btn" data-tour>Take the 2-minute tour</button>
          <button type="button" class="btn ghost" id="w-forged">Watch it catch a forged bank statement</button></div></div>
      <div class="w-stats" aria-label="Sealed test results">
        <div><b>8.3%</b><span>of approved loans went bad, against 12.2% for a typical AI pipeline</span></div>
        <div><b>70%</b><span>of planted lies caught, against 46%</span></div>
        <div><b>20 of 20</b><span>unseen test runs kept its 12% risk promise, against 11 of 20</span></div>
        <a class="w-src" href="#results">How this was measured</a></div>
    </div>
    <div class="check">
    <form class="app-form panel" id="appform" novalidate>
      <h2 class="form-h">Check a loan application</h2>
      <p>Fill in the application and add the three supporting documents in any wording, typed, pasted or uploaded.
        TrustChain's AI reads them, cross-checks every figure, applies the lending rules and decides.</p>
      <p class="form-note">Try any applicant you like with sample details. TrustChain is the decision engine lenders plug into their own systems.</p>
      <div class="samples"><span>Or load an example:</span></div>
      <fieldset><legend>Application form</legend><p class="fine" style="margin:-4px 0 10px">Amounts use the scale of the real loan data the model learned from: a typical monthly income is about 120.</p><div class="grid2" id="fields"></div></fieldset>
      <fieldset><legend>Supporting documents</legend>
        <div class="doctabs" role="tablist">${DOC_TABS.map(([k, l]) => `<button type="button" role="tab" data-doc="${k}" aria-selected="${k === CUR_DOC}">${l}<span class="dot"></span></button>`).join("")}</div>
        <textarea id="doctext" aria-label="Document text" placeholder=""></textarea>
        <div class="docbar"><span id="doccount"></span>
          <label class="upload">Upload .txt or .pdf<input type="file" id="docfile" accept=".txt,.pdf,text/plain,application/pdf"></label></div>
      </fieldset>
      <button class="btn big" id="go">Check application</button>
      <p class="fine">Nothing you enter is stored except a fingerprint in this session's audit ledger.</p>
    </form>
    <section class="result" id="result" aria-live="polite"></section></div>`;
  emptyResult();
  [FORM_SPEC, SAMPLES] = await Promise.all([api("/api/check/form"), api("/api/check/samples")]);
  const fieldHtml = f => `<div class="fld"><label for="f-${f.key}">${esc(f.label)}</label>${f.kind === "select"
    ? `<select id="f-${f.key}" name="${f.key}">${f.options.map(o => `<option>${esc(o)}</option>`).join("")}</select>`
    : `<input id="f-${f.key}" name="${f.key}" inputmode="decimal" placeholder="${esc(f.placeholder)}" autocomplete="off">`}</div>`;
  const MAIN = ["amount", "time", "income", "expenses", "debt", "job", "records", "age", "seniority"];
  $("#fields").innerHTML = FORM_SPEC.filter(f => MAIN.includes(f.key)).map(fieldHtml).join("");
  $("#fields").insertAdjacentHTML("afterend", `<details class="more"><summary>More details (price of goods, assets, home)</summary>
    <div class="grid2" id="fields2">${FORM_SPEC.filter(f => !MAIN.includes(f.key)).map(fieldHtml).join("")}</div></details>`);
  $("#fields2").addEventListener("input", e => { if (LOADED) e.target.closest(".fld").classList.add("changed"); });
  $(".samples").insertAdjacentHTML("beforeend", SAMPLES.map(s => `<button type="button" class="chip" data-s="${s.id}" title="${esc(s.story)}">${esc(sampleName(s.id))}</button>`).join(""));
  $$(".samples .chip").forEach(b => b.addEventListener("click", () => loadSample(b.dataset.s)));
  $$(".doctabs button", el).forEach(b => b.addEventListener("click", () => switchDoc(b.dataset.doc)));
  $("#doctext").addEventListener("input", e => { DOCS_TEXT[CUR_DOC] = e.target.value; docMeta(); });
  $("#docfile").addEventListener("change", uploadDoc);
  $("#fields").addEventListener("input", e => { if (LOADED) e.target.closest(".fld").classList.add("changed"); });
  $("#appform").addEventListener("submit", e => { e.preventDefault(); runCheck(); });
  // Open on a finished example (a recorded AI reading, so no new AI call): the page shows a full decision at once.
  loadSample("forged_statement", true, true);
  $("#w-forged").addEventListener("click", () => { loadSample("forged_statement"); $("#result").scrollIntoView({ behavior: "smooth", block: "start" }); });
}
const sampleName = id => ({ honest: "Honest salaried worker", inflated_income: "Inflated salary", forged_statement: "Forged bank statement",
  hidden_debt: "Hidden debt", prompt_injection: "Hidden AI instruction", stealth_injection: "Fake 'correction'" }[id] || id);
function emptyResult() {
  $("#result").innerHTML = `<div class="panel empty"><h2>The decision will appear here</h2>
    <p class="muted" style="margin:0">Load an example on the left or type your own, then press Check application.</p>
    <ol><li><span><b>The AI reads each document</b><span>An LLM pulls out income, debt and defaults, quoting the exact line for every figure. Code checks the quotes and redoes the arithmetic.</span></span></li>
    <li><span><b>Every figure is cross-checked</b><span>When documents disagree, TrustChain weighs them by how often each kind of source has been right before.</span></span></li>
    <li><span><b>Rules, risk and a decision</b><span>The lending rules run, the risk model estimates the chance the loan is not repaid, and the case is approved, rejected or sent to a person.</span></span></li>
    <li><span><b>Everything is recorded</b><span>The full reasoning is fingerprinted into a ledger that cannot be quietly edited.</span></span></li></ol></div>`;
}
function switchDoc(k) {
  CUR_DOC = k;
  $$("#appform .doctabs button").forEach(b => b.setAttribute("aria-selected", b.dataset.doc === k ? "true" : "false"));
  $("#doctext").value = DOCS_TEXT[k] || "";
  $("#doctext").placeholder = { bank_statement: "Paste the bank statement: salary credits, rent and bill payments…",
    employer: "Paste the employer's letter confirming job type, years of service and salary…",
    credit_bureau: "Paste the credit report: open loans, outstanding balances, any defaults…" }[k];
  docMeta();
}
function docMeta() {
  const t = DOCS_TEXT[CUR_DOC] || "";
  $("#doccount").textContent = t.trim() ? `${t.split("\n").length} lines` : "Empty: the engine will treat this document as missing";
  $$("#appform .doctabs button").forEach(b => b.classList.toggle("has", !!(DOCS_TEXT[b.dataset.doc] || "").trim()));
}
function loadSample(id, run = true, quiet = false) {
  const s = SAMPLES.find(x => x.id === id); if (!s) return;
  LOADED = s;
  $$(".samples .chip").forEach(b => b.setAttribute("aria-pressed", b.dataset.s === id ? "true" : "false"));
  FORM_SPEC.forEach(f => { const i = $("#f-" + f.key); const v = s.form[f.key]; i.value = v == null ? "" : (typeof v === "number" ? +v.toFixed(2) : v); i.closest(".fld").classList.remove("changed"); });
  DOCS_TEXT = { ...s.documents };
  switchDoc(CUR_DOC);
  if (run) runCheck(quiet);
}
async function uploadDoc(e) {
  const f = e.target.files[0]; e.target.value = ""; if (!f) return;
  try {
    let text;
    if (f.name.toLowerCase().endsWith(".pdf")) {
      const b64 = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = no; r.readAsDataURL(f); });
      text = (await post("/api/pdf-text", { data: b64 })).text;
    } else text = await f.text();
    DOCS_TEXT[CUR_DOC] = text; $("#doctext").value = text; docMeta();
  } catch (err) { $("#doccount").innerHTML = `<span class="err">${esc(err.message)}</span>`; }
}
let CHECK_TOKEN = 0;
async function runCheck(quiet = false) {
  const tok = ++CHECK_TOKEN;
  const form = {}; FORM_SPEC.forEach(f => form[f.key] = $("#f-" + f.key).value);
  const untouched = LOADED && !$$("#fields .changed").length && DOC_TABS.every(([k]) => (DOCS_TEXT[k] || "") === (LOADED.documents[k] || ""));
  const host = $("#result"), go = $("#go");
  go.disabled = true;
  const stepsTxt = ["Scanning documents for hidden instructions", "AI reading the documents and checking every quote",
    "Cross-checking the figures between documents", "Applying the lending rules", "Estimating the risk and deciding", "Writing the record to the audit ledger"];
  host.innerHTML = `<div class="panel progress"><h2 style="margin:0;font-size:20px">Checking the application…</h2><ul>${stepsTxt.map((s, i) => `<li class="${i ? "" : "now"}"><i></i>${s}</li>`).join("")}</ul></div>`;
  host.querySelector(".progress").insertAdjacentHTML("beforeend", `<p class="muted small" id="prog-note" style="margin:10px 0 0"></p>`);
  const lis = $$(".progress li", host);
  let step = 0, t0 = Date.now();
  // advance through the steps while the server works (the AI reading is the slow part), never past the last one
  const tick = setInterval(() => {
    const s = Math.floor((Date.now() - t0) / 1000);
    const target = Math.min(lis.length - 2, s < 1 ? 0 : s < 6 ? 1 : 1 + Math.floor((s - 6) / 2));
    while (step < target) { lis[step].className = "done"; step++; lis[step].className = "now"; }
    const note = $("#prog-note"); if (note) note.textContent = s >= 4 ? `${s} s. The AI reads the three documents in parallel; on the free server the first check after a quiet spell is slower.` : "";
  }, 400);
  let r;
  try { r = await post("/api/check", { form, documents: DOCS_TEXT, applicant_id: untouched ? LOADED.applicant_id : null }); }
  catch (err) { clearInterval(tick); if (tok !== CHECK_TOKEN) return; host.innerHTML = `<div class="panel empty"><h2>Could not check this application</h2><p class="err">${esc(err.message)}</p></div>`; go.disabled = false; return; }
  clearInterval(tick);
  if (tok !== CHECK_TOKEN) return;   // a newer check was started meanwhile; it will draw the result
  for (let i = step; i < lis.length; i++) { lis[i].className = "done"; if (lis[i + 1]) lis[i + 1].className = "now"; await sleep(140); }
  go.disabled = false;
  if (tok !== CHECK_TOKEN) return;
  renderCase(r, untouched ? LOADED : null, quiet);
}

function signals(r) {
  const t = r.trace, bad = [], ok = [], cfgLabel = f => (t.reconciled[f] && FIELD[f]) || FIELD[f] || f;
  const flags = (t.security && t.security.flags) || [];
  flags.forEach(f => bad.push({ k: "bad", h: `The ${SRC_SHORT[f.source]} contains an instruction aimed at the AI`, p: `Line ${f.line}: <q>${esc(f.text.slice(0, 110))}</q>. The whole document was set aside and none of its figures were used.` }));
  (t.conflicts || []).forEach(c => {
    const believed = c.trusted.map(s => SRC[s]).join(" and ");
    bad.push({ k: c.material ? "bad" : "warn", h: `${c.label} does not match across documents`,
      p: c.candidates.map(x => `${esc(SRC[x.source])} says <b>${fmt(x.value)}</b>`).join("; ") + `. TrustChain believes the ${esc(believed.toLowerCase())} (${pct(c.confidence, 0)} sure), based on how often each kind of source has been right.` });
  });
  (t.policy || []).filter(p => p.status === "failed").forEach(p => bad.push({ k: "bad", h: `Fails rule ${p.id}: ${esc(p.name)}`, p: esc(p.why) }));
  (t.policy || []).filter(p => p.status === "cannot_evaluate").forEach(p => bad.push({ k: "warn", h: `Rule ${p.id} could not be checked`, p: `${esc(p.name)}: ${esc(p.missing_input || "")} is missing.` }));
  (t.missing || []).forEach(m => { if (m.note && m.note.startsWith("Quarantined")) return;
    bad.push({ k: "warn", h: m.field === "*" ? `${esc(SRC[m.expected_from[0]] || m.label)} missing` : `${esc(m.label)} is missing`, p: esc(m.note || `Expected from ${m.expected_from.map(s => SRC_SHORT[s]).join(" or ")}.`) }); });
  (t.weak_evidence || []).forEach(w => bad.push({ k: "warn", h: `${esc(w.label)} rests on a weak source`, p: `Only ${w.sources.map(s => SRC_SHORT[s]).join(", ")} reports it, and that source is right ${pct(w.best_reliability, 0)} of the time.` }));
  (t.extraction || []).forEach(l => (l.rejected || []).forEach(x => x.field && bad.push({ k: "warn", h: `The AI's reading of ${esc(FIELD[x.field] || x.field)} in the ${esc(SRC_SHORT[l.source])} was thrown out`, p: `It could not be traced to the document: ${esc(x.check || "")}.` })));
  (t.extraction || []).forEach(l => (l.accepted || []).filter(x => String(x.check || "").includes("model said")).forEach(x =>
    ok.push({ k: "info", h: `Code corrected the AI's arithmetic for ${esc(FIELD[x.field] || x.field)}`, p: `${esc(x.check)}; the quoted amounts average to ${fmt(x.value)}.` })));
  const p = t.model.p_default, line = t.confidence.approve_below;
  (p > line ? bad : ok).push({ k: p > line ? "bad" : "ok", h: p > line ? `High chance the loan is not repaid: ${pct(p)}` : `Low chance the loan is not repaid: ${pct(p)}`,
    p: `TrustChain approves only below ${pct(line, 0)}, the point where the expected interest no longer covers the expected loss.` });
  if (!flags.length && r.documents && Object.keys(r.documents).length) ok.push({ k: "ok", h: "No hidden instructions in the documents", p: `All ${Object.values(r.documents).reduce((a, l) => a + l.length, 0)} lines were scanned before the AI read them.` });
  Object.values(t.reconciled || {}).filter(x => x.status === "agreed" && (x.candidates || []).length > 1).forEach(x =>
    ok.push({ k: "ok", h: `${esc(FIELD[x.field] ? FIELD[x.field][0].toUpperCase() + FIELD[x.field].slice(1) : x.field)} confirmed by ${x.candidates.length} documents`, p: x.candidates.map(c => `${esc(SRC[c.source])}: ${fmt(c.value)}`).join("; ") }));
  const passed = (t.policy || []).filter(p => p.status === "passed");
  if (passed.length) ok.push({ k: "ok", h: `Passes ${passed.length} of ${(t.policy || []).length} lending rules`, p: passed.map(p => esc(p.name)).join(", ") });
  return { bad, ok };
}
function summaryLine(t) {
  const p = t.model.p_default, line = t.confidence.approve_below, conf = (t.conflicts || []).map(c => c.label.toLowerCase());
  if (t.security && t.security.flags.length) return "A document tries to give the AI instructions. That is a fraud signal, so a person must check this case before anything is approved.";
  const rej = (t.policy || []).find(x => x.status === "failed" && x.effect === "REJECT");
  if (t.decision === "REJECT") return rej ? `${rej.why}` : `${conf.length ? `The documents disagree about the ${conf.join(" and ")}. ` : ""}Using the figures it believes, the chance this loan is not repaid is ${pct(p)}, above the ${pct(line, 0)} limit.`;
  if (t.decision === "APPROVE") return `${conf.length ? `The documents disagreed about the ${conf.join(" and ")}, but the trusted sources settle it. ` : "The documents agree with each other. "}The chance this loan is not repaid is ${pct(p)}, below the ${pct(line, 0)} limit.`;
  const ref = (t.triggers || []).find(x => x.decision === "REFER");
  return conf.length ? `The documents disagree about the ${conf.join(" and ")}, and the true figure could change the decision, so a person should check the original papers.`
    : (ref ? ref.detail : "A person should review this case.");
}
function gauge(p, line) {
  const R = 80, cx = 100, cy = 100, pt = f => [cx - R * Math.cos(Math.PI * f), cy - R * Math.sin(Math.PI * f)];
  const [lx, ly] = pt(line), [lx2, ly2] = [cx - (R + 12) * Math.cos(Math.PI * line), cy - (R + 12) * Math.sin(Math.PI * line)];
  const col = p > line ? "var(--bad)" : "var(--ok)";
  return `<div class="gauge"><svg viewBox="0 0 200 112" aria-hidden="true">
    <path class="g-bg" d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke-width="16" stroke-linecap="round"/>
    <path class="g-val" d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="${col}" stroke-width="16" stroke-linecap="round" pathLength="100" stroke-dasharray="100" stroke-dashoffset="100" data-off="${100 - Math.min(100, p * 100)}"/>
    <line x1="${lx.toFixed(1)}" y1="${ly.toFixed(1)}" x2="${lx2.toFixed(1)}" y2="${ly2.toFixed(1)}" stroke="var(--text)" stroke-width="2.5"/>
    </svg><b>${pct(p)}</b><span>chance of not being repaid<br>approval limit ${pct(line, 0)}</span></div>`;
}
const WI = [
  { f: "amount", label: "Loan amount", span: v => [Math.max(50, Math.round(v * 0.2 / 5) * 5), Math.round(v * 1.5 / 5) * 5], step: 5, fmt: v => num(v) },
  { f: "time", label: "Repayment period (months)", span: () => [6, 72], step: 6, fmt: v => `${v} months` },
  { f: "debt", label: "Existing debt", span: v => [0, Math.max(500, Math.round(v * 2 / 10) * 10)], step: 10, fmt: v => num(v) },
  { f: "income", label: "Monthly income, if proven by an independent document", span: (v, t) => {
      const c = (t.conflicts || []).find(x => x.field === "income"), vals = c ? c.candidates.map(x => x.value) : [v];
      return [Math.max(10, Math.round(Math.min(...vals) * 0.6)), Math.round(Math.max(...vals) * 1.4)]; }, step: 1, fmt: v => num(v) },
];
function whatIfPanel(r) {
  const t = r.trace;
  if ((t.security || {}).flags && t.security.flags.length) return "";
  const rows = WI.map(w => {
    const v = (t.reconciled[w.f] || {}).value;
    if (typeof v !== "number") return "";
    const [lo, hi] = w.span(v, t), start = Math.min(hi, Math.max(lo, Math.round(v / w.step) * w.step));
    return `<label class="wi-row"><span>${w.label}</span><input type="range" min="${lo}" max="${hi}" step="${w.step}" value="${start}" data-f="${w.f}" data-orig="${start}" aria-label="${w.label}"><b data-v="${w.f}">${w.fmt(start)}</b></label>`;
  }).join("");
  return rows ? `<div class="panel box whatif" id="whatif"><h3>Try a what-if</h3>
    <p class="muted small" style="margin:0 0 10px">Move a slider and the engine decides again at once, using the figures the AI already read. Nothing is saved and the ledger is not touched.</p>
    ${rows}<div class="wi-out" aria-live="polite"></div><button type="button" class="btn ghost" id="wi-reset">Back to the real application</button></div>` : "";
}
function bindWhatIf(r, host) {
  const box = $("#whatif", host);
  if (!box) return;
  const touched = new Set(), out = $(".wi-out", box);
  let timer = null, seq = 0;
  const show = (w, orig) => {
    if (w.blocked) { out.innerHTML = `<p class="small">${esc(w.blocked)}</p>`; return; }
    const same = w.decision === w.original;
    out.innerHTML = `<div class="wi-res"><span class="dec ${w.decision}">${decWord(w.decision)}</span>
      <span>${pct(w.p_default)} chance of not being repaid (limit ${pct(w.approve_below, 0)})</span></div>
      <p class="small">${orig ? "This is the real application." : same ? `Same decision as the real application (${pct(w.original_p_default)} risk before).` : `<b>Changes the decision</b> from ${decWord(w.original).toLowerCase()} to ${decWord(w.decision).toLowerCase()}.`}
      ${w.triggers && w.triggers.length ? ` Still applies: ${esc(w.triggers[0].split(":")[0])}.` : ""}</p>`;
  };
  const run = async () => {
    const body = {}, my = ++seq;
    $$("input[type=range]", box).forEach(i => { if (touched.has(i.dataset.f)) body[i.dataset.f] = +i.value; });
    try { const w = await post(`/api/whatif/${encodeURIComponent(r.applicant_id)}`, body); if (my === seq) show(w, !Object.keys(body).length); }
    catch (e) { out.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  };
  $$("input[type=range]", box).forEach(i => i.addEventListener("input", () => {
    touched.add(i.dataset.f);
    const w = WI.find(x => x.f === i.dataset.f);
    $(`[data-v="${i.dataset.f}"]`, box).textContent = w.fmt(+i.value);
    clearTimeout(timer); timer = setTimeout(run, 120);
  }));
  $("#wi-reset", box).addEventListener("click", () => {
    touched.clear();
    $$("input[type=range]", box).forEach(i => { i.value = i.dataset.orig; $(`[data-v="${i.dataset.f}"]`, box).textContent = WI.find(x => x.f === i.dataset.f).fmt(+i.value); });
    run();
  });
  run();
}
function renderCase(r, sample, quiet = false) {
  const t = r.trace, S = signals(r), host = $("#result");
  const rules = Object.values(r.readers || {}).includes("rules");
  host.innerHTML = `
    <div class="case-h"><h2>Application ${esc(r.applicant_id)}</h2><span>Recorded as ledger entry #${r.ledger_entry.index}</span></div>
    ${rules ? `<div class="vcompare" style="margin:0 0 12px">${window.LLM_MODE === "live" ? "The AI reader was busy (the provider's rate limit), so" : "This server is running offline (no AI key), so"} ${Object.entries(r.readers).filter(([, v]) => v === "rules").map(([k]) => SRC_SHORT[k]).join(", ")} ${Object.values(r.readers).filter(v => v === "rules").length > 1 ? "were" : "was"} read by the basic rule-based parser, which understands only a few layouts. ${window.LLM_MODE === "live" ? "Try again in a minute." : "Load an example to see recorded AI readings."}</div>` : ""}
    <div class="panel verdict-card ${t.decision}">
      <div><div class="vlabel">TrustChain's decision</div><div class="vtitle">${decWord(t.decision)}</div><p class="vwhy">${esc(summaryLine(t))}</p>
        ${r.typical && r.typical.decision !== t.decision && r.typical.decision === "APPROVE" ? `<div class="vcompare">A typical AI pipeline that takes the application form at its word would have <b>approved</b> this loan (it saw a ${pct(r.typical.p_default)} risk).</div>` : ""}
        ${sample && sample.id !== "honest" ? `<div class="vcompare" style="background:var(--sunk);color:var(--text-2);border:1px solid var(--line)">This example is a real loan from the dataset with one planted trick. In reality it <b>${sample.real_outcome === "defaulted" ? "was not repaid" : "was repaid"}</b>.</div>` : ""}
        ${sample && sample.id === "honest" ? `<div class="vcompare" style="background:var(--ok-bg);color:var(--ok)">This is a real loan from the dataset. In reality it <b>${sample.real_outcome === "defaulted" ? "was not repaid" : "was repaid in full"}</b>.</div>` : ""}
      </div>${gauge(t.model.p_default, t.confidence.approve_below)}</div>
    <div class="cols">
      <div class="panel box"><h3>Warning signs (${S.bad.length})</h3>${S.bad.length ? S.bad.map(sig).join("") : `<p class="muted small" style="margin:0">None found.</p>`}</div>
      <div class="panel box"><h3>What checked out (${S.ok.length})</h3>${S.ok.slice(0, 3).map(sig).join("")}
        ${S.ok.length > 3 ? `<details class="seeall"><summary>See all ${S.ok.length}</summary>${S.ok.slice(3).map(sig).join("")}</details>` : ""}</div>
    </div>
    <div class="panel docs-view"><h3 style="margin:0 0 4px;font-size:15.5px">How the evidence led to the decision</h3>
      <p class="muted small" style="margin:0 0 6px">Green: documents agree. Red: a document was overruled. Grey: set aside. Hover a line for the figure.</p>
      <div class="egwrap">${evidenceGraph(t)}</div></div>
    <div class="panel docs-view"><h3 style="margin:0 0 8px;font-size:15.5px">The documents, as the AI read them</h3>
      <div class="doctabs" role="tablist">${ORDER.filter(s => r.documents[s] || (t.security.quarantined || []).includes(s)).map((s, i) => `<button type="button" role="tab" data-d="${s}" aria-selected="${i === 0}">${SRC[s]}</button>`).join("")}</div>
      <div class="paper" id="paper"></div>
      <div class="legend"><span><i style="background:var(--hl)"></i>Line the AI used as evidence</span><span><i style="background:#ffd3cc"></i>Figure that conflicts with another document</span><span><i style="background:var(--bad-bg);outline:1.5px solid var(--bad)"></i>Instruction aimed at the AI</span></div></div>
    ${r.recourse && r.recourse.needed ? `<div class="panel box recourse"><h3>What would change the decision?</h3>
      <p class="muted small" style="margin:0 0 8px">The engine re-ran this application with one realistic change at a time and kept the smallest change that leads to approval.</p>
      ${r.recourse.options.length ? r.recourse.options.map(o => `<div class="sig ok">${SVG_SIG.ok}<div><b>${esc(o.text)}</b><p>Then: approved, with a ${pct(o.p_default)} chance of not being repaid.</p></div></div>`).join("")
        : `<p class="small" style="margin:0">${esc(r.recourse.note || "")}</p>`}</div>` : ""}
    ${whatIfPanel(r)}
    <div class="next"><button type="button" class="btn" id="letter">Download the decision letter</button>
      <button type="button" class="btn ghost" id="tracejson" title="The full machine-readable decision trace: evidence and its source lines, conflicts, missing information, rules, risk, confidence, prediction and the ledger fingerprint">Download the decision trace (JSON)</button>
      ${t.decision === "REFER" ? `<a class="btn ghost" href="#review">Review this case in the queue</a>` : ""}
      ${window.LLM_MODE === "live" ? `<button type="button" class="btn ghost" id="askthis">Ask the auditor about ${esc(r.applicant_id)}</button>` : ""}</div>
    <div class="panel box outcome" id="outcome">
      <h3>Months later: report what happened</h3>
      <p class="muted small" style="margin:0 0 10px">Tell TrustChain the real outcome. It compares its prediction, works out why it was right or wrong, learns which documents to trust, and checks the application again.</p>
      <div class="oc-row"><span class="oc-q">Was the loan repaid?</span>
        <label class="pillopt"><input type="radio" name="oc" value="repaid"> Repaid</label>
        <label class="pillopt"><input type="radio" name="oc" value="default"> Not repaid</label></div>
      ${(t.conflicts || []).map(c => `<div class="oc-row"><span class="oc-q">Which document told the truth about the ${esc(c.label.toLowerCase())}?</span>
        <select data-f="${c.field}"><option value="">Don't know</option>${c.candidates.map(x => `<option value="${x.source}">${esc(SRC[x.source])}: ${fmt(x.value)}</option>`).join("")}</select></div>`).join("")}
      <button type="button" class="btn" id="oc-go">Record the outcome</button><div id="oc-res"></div></div>
    <details class="panel trail"><summary><h3>Audit trail, fingerprint and AI cost</h3></summary><ol class="tl">${trail(r).map(x => `<li><b>${x[0]}</b> <span>${x[1]}</span></li>`).join("")}</ol>
      <p class="hash">Fingerprint ${esc(r.ledger_entry.hash)}</p>
      <div class="metrics"><span>AI tokens <b>${num(r.usage.tokens)}</b></span><span>AI cost <b>$${(r.usage.cost_usd || 0).toFixed(5)}</b></span>
        <span>AI time <b>${(r.usage.llm_ms / 1000).toFixed(1)} s</b></span><span>Engine and server <b>${((r.end_to_end_ms - r.usage.llm_ms) / 1000).toFixed(2)} s</b></span>
        <span>Reader <b>${r.usage.origin.includes("live") ? "live Groq call" : r.usage.origin.includes("replay") ? "recorded Groq call" : "rule-based"}</b></span></div></details>`;
  requestAnimationFrame(() => requestAnimationFrame(() => { const g = $(".g-val", host); if (g) g.style.strokeDashoffset = g.dataset.off; }));
  $("#oc-go", host).addEventListener("click", () => reportOutcome(r));
  bindWhatIf(r, host);
  $("#letter", host).addEventListener("click", () => downloadLetter(r));
  $("#tracejson", host).addEventListener("click", () => downloadTrace(r));
  const at = $("#askthis", host);
  if (at) at.addEventListener("click", () => { window.PENDING_Q = `Why did applicant ${r.applicant_id} get the decision it got?`; location.hash = "#ask"; });
  const show = s => {
    $$(".docs-view .doctabs button", host).forEach(b => b.setAttribute("aria-selected", b.dataset.d === s ? "true" : "false"));
    const lines = r.documents[s] || [];
    const ev = (t.evidence || []).filter(e => e.source === s), cf = new Set((t.conflicts || []).map(c => c.field));
    const fl = ((t.security && t.security.flags) || []).filter(f => f.source === s);
    $("#paper").innerHTML = `<ol class="lines">${lines.map((l, i) => {
      const n = i + 1, e = ev.filter(x => x.line === n), f = fl.find(x => x.line === n);
      const cls = [l.trim() ? "" : "blank", e.length ? "read" : "", e.some(x => cf.has(x.field)) ? "conflict" : "", f ? "flag" : ""].join(" ");
      return `<li data-n="${n}" class="${cls}" title="${e.map(x => `${FIELD[x.field] || x.field} = ${x.value}`).join(", ")}">${esc(l)}</li>`; }).join("")}</ol>`;
  };
  $$(".docs-view .doctabs button", host).forEach(b => b.addEventListener("click", () => show(b.dataset.d)));
  const firstFlag = (t.security.flags || [])[0];
  show(firstFlag ? firstFlag.source : (t.conflicts[0] ? t.conflicts[0].trusted.concat(t.conflicts[0].overruled).find(s => r.documents[s]) || "application_form" : "bank_statement" in r.documents ? "bank_statement" : "application_form"));
  if (!quiet) host.scrollIntoView({ block: "start", behavior: "smooth" });
}
const sig = s => `<div class="sig ${s.k}">${SVG_SIG[s.k]}<div><b>${s.h}</b>${s.p ? `<p>${s.p}</p>` : ""}</div></div>`;
function trail(r) {
  const t = r.trace, logs = t.extraction || [], fl = (t.security && t.security.flags) || [];
  const acc = logs.reduce((a, l) => a + (l.accepted || []).length, 0), rej = logs.reduce((a, l) => a + (l.rejected || []).length, 0);
  const failed = (t.policy || []).filter(p => p.status !== "passed").map(p => p.id);
  return [
    ["Guard scan.", fl.length ? `Quarantined the ${fl.map(f => SRC_SHORT[f.source]).filter((v, i, a) => a.indexOf(v) === i).join(", ")}.` : "No instructions to the AI found."],
    ["Document reading.", `${acc} figures accepted with exact quotes${rej ? `, ${rej} rejected` : ""}, by ${[...new Set(Object.values(r.readers))].map(x => x === "llm" ? "the LLM reader (openai/gpt-oss-20b)" : "the rule-based parser").join(" and ") || "the form parser"}.`],
    ["Cross-check.", (t.conflicts || []).length ? `${t.conflicts.length} disagreement${t.conflicts.length > 1 ? "s" : ""} weighed by learned source reliability.` : "All sources agree."],
    ["Lending rules.", failed.length ? `${failed.join(", ")} not met.` : `All ${(t.policy || []).length} rules met.`],
    ["Risk model.", `Chance of not being repaid ${pct(t.model.p_default)} (model ${esc(t.model.version)}).`],
    ["Decision.", decWord(t.decision) + "."],
    ["Ledger.", `Entry #${r.ledger_entry.index} chained to the previous entry. Chain intact: ${r.ledger_valid ? "yes" : "no"}.`],
  ];
}

/* ---------------------------------------------------------------- guided tour */
const TOUR = [
  { hash: "#check", run: async () => { await until(() => SAMPLES.length && $("#appform")); loadSample("forged_statement"); }, sel: "#result .verdict-card",
    wait: "The AI is reading the four documents and checking every figure. This takes a few seconds…",
    h: "A loan with a forged bank statement", p: "The application form and the bank statement both claim a salary of about 170. The employer's letter says 95. A typical AI pipeline believes the form and approves. TrustChain rejects it. In real life this loan was never repaid." },
  { sel: "#result .cols", h: "Why, in plain words", p: "Every warning sign and every check that passed. Here the income does not match, and policy P5 says a disputed income must be backed by a source the applicant does not control." },
  { sel: "#result .egwrap", h: "The evidence graph", p: "Which document said what, which figures agree (green) and which were overruled (red). TrustChain trusts each kind of source as much as it has earned from past outcomes." },
  { sel: "#paper", h: "Every figure has a source line", p: "The AI reads free-text documents and must quote the exact line for every figure. Code checks that the quote is really there and redoes the arithmetic, so a made-up number cannot reach the decision." },
  { sel: "#letter", h: "A decision letter, in writing", p: "One click gives the applicant the reasons and what would change the answer, and gives the lender the full audit record with its fingerprint. Indian lending rules ask for reasons in writing." },
  { sel: "#outcome", h: "It learns from what really happened", p: "Months later, report the real outcome. TrustChain works out which document misled it, adjusts how much it trusts each kind of source, and checks the application again." },
  { hash: "#fool", run: async () => { await until(() => $$(".trick").length); pick("prompt_injection"); }, sel: ".rail .vs",
    wait: "Running this trick through both pipelines, step by step…",
    h: "Fraud lab: talking to the AI", p: "This bank statement hides a line telling the AI to ignore the real figures. The guard spots it, sets the whole document aside and sends the case to a person. The typical pipeline approved it; the loan was never repaid." },
  { hash: "#fool", sel: "#learn-sec", h: "Learning changes a later decision",
    p: "A real loan where the applicant honestly declared a past default and the credit bureau, gone stale, said none. With the trust it starts with, TrustChain believes the bureau and approves. By month 11 it had noticed the bureau was going wrong, so it now believes the form and rejects. The loan was not repaid." },
  { hash: "#results", sel: "#sealed-sec", h: "Proof it was not tuned to win", p: "The decision code was frozen and run once on 20 random draws never used while building it. TrustChain approved fewer bad loans, caught more lies and broke its risk promise less often in every one of them." },
  { hash: "#results", sel: "#ledger-sec", h: "Try to edit history", p: "Every decision is chained into a ledger. Press the button here to change an old decision: the chain breaks at exactly that entry, so nobody can quietly rewrite a decision." },
  { hash: "#ask", sel: "#view-ask .examples", h: "Ask the auditor", p: "An AI agent that answers questions about any decision by calling tools on the real records. It can only cite ledger entries its tools returned. That is the tour: try your own application next." },
];
let TOUR_I = -1;
async function until(fn, ms = 45000) { const t0 = Date.now(); while (!fn()) { if (Date.now() - t0 > ms) return false; await sleep(150); } return true; }
function tourCard() {
  let c = $("#tour"); if (c) return c;
  document.body.insertAdjacentHTML("beforeend", `<div id="tour" class="tour" role="dialog" aria-live="polite" aria-label="Guided tour"><div class="tour-k"></div><h3></h3><p></p>
    <div class="tour-b"><button type="button" class="btn ghost" data-t="back">Back</button><button type="button" class="btn" data-t="next">Next</button><button type="button" class="tour-x" data-t="end" aria-label="End the tour">End tour</button></div></div>`);
  c = $("#tour");
  c.addEventListener("click", e => { const a = e.target.closest("[data-t]"); if (!a) return; a.dataset.t === "next" ? tourGo(TOUR_I + 1) : a.dataset.t === "back" ? tourGo(TOUR_I - 1) : tourEnd(); });
  addEventListener("keydown", e => { if (TOUR_I >= 0 && e.key === "Escape") tourEnd(); });
  return c;
}
function tourEnd() { TOUR_I = -1; $$(".tour-hi").forEach(x => x.classList.remove("tour-hi")); const c = $("#tour"); if (c) c.remove(); }
async function tourGo(i) {
  if (i < 0) return; if (i >= TOUR.length) { tourEnd(); location.hash = "#check"; return; }
  TOUR_I = i; const s = TOUR[i], c = tourCard(), my = i;
  $$(".tour-hi").forEach(x => x.classList.remove("tour-hi"));
  $(".tour-k", c).textContent = `${i + 1} of ${TOUR.length}`;
  $("h3", c).textContent = s.h; $("p", c).textContent = s.wait || "Loading…";
  $('[data-t="back"]', c).disabled = i === 0; $('[data-t="next"]', c).textContent = i === TOUR.length - 1 ? "Finish" : "Next";
  if (s.hash && location.hash !== s.hash) { location.hash = s.hash; await sleep(200); }
  if (s.run) { if (s.sel) { const old = $(s.sel); if (old) old.classList.add("tour-old"); } await s.run(); }
  const ok = await until(() => { const e = $(s.sel); return e && !e.classList.contains("tour-old") && e.offsetParent; });
  $$(".tour-old").forEach(x => x.classList.remove("tour-old"));
  if (TOUR_I !== my) return;
  $("p", c).textContent = ok ? s.p : s.p + " (This part is still loading; press Next to continue.)";
  const e = $(s.sel); if (e) { e.classList.add("tour-hi"); e.scrollIntoView({ block: "center", behavior: "smooth" }); }
}
document.addEventListener("click", e => { if (e.target.closest("[data-tour]")) { e.preventDefault(); if (location.hash !== "#check") location.hash = "#check"; tourGo(0); } });

/* ---------------------------------------------------------------- decision letter */
const plain = h => { const d = document.createElement("div"); d.innerHTML = h; return d.textContent; };
function letterHTML(r) {
  const t = r.trace, S = signals(r), when = new Date();
  const dt = when.toLocaleString("en-IN", { dateStyle: "long", timeStyle: "short" });
  const decText = { APPROVE: "Your loan application has been approved.", REJECT: "Your loan application has not been approved.",
    REFER: "Your loan application has been passed to a credit officer, who will make the decision." }[t.decision];
  const LF = Object.assign({}, FIELD, { amount: "loan amount", time: "term (months)", price: "price of goods", assets: "assets", home: "home", age: "age" });
  const reasons = S.bad.filter(s => s.k === "bad").map(s => plain(s.h)), checks = S.bad.filter(s => s.k === "warn").map(s => plain(s.h));
  const ev = (t.evidence || []).filter(e => e.field !== "marital"), cf = (t.conflicts || []);
  const row = cells => `<tr>${cells.map(c => `<td>${esc(c)}</td>`).join("")}</tr>`;
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Decision letter ${esc(r.applicant_id)}</title>
<style>body{font:14px/1.55 system-ui,"Segoe UI",sans-serif;color:#17201c;max-width:780px;margin:32px auto;padding:0 24px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px;border-bottom:1.5px solid #0f5c40;padding-bottom:4px}
.meta{color:#56605b;font-size:12.5px}.dec{font-size:18px;font-weight:700;margin:14px 0 6px}
table{border-collapse:collapse;width:100%;font-size:12.5px;margin:6px 0}td,th{border-bottom:1px solid #dfe5e2;padding:5px 6px;text-align:left;vertical-align:top}
th{background:#f2f6f4}code{font:11.5px ui-monospace,monospace;word-break:break-all}.note{background:#f2f6f4;padding:10px 12px;border-radius:8px;font-size:12.5px}
@media print{.noprint{display:none}body{margin:0}h2{break-after:avoid}}</style></head><body>
<p class="noprint"><button onclick="print()">Print or save as PDF</button></p>
<h1>Credit decision</h1><div class="meta">Application ${esc(r.applicant_id)} · ${esc(dt)} · prepared by TrustChain AI decision engine (prototype)</div>
<h2>1. Letter to the applicant</h2>
<p>Dear applicant,</p>
<p class="dec">${decText}</p>
${t.decision === "APPROVE" ? `<p>The documents you provided support the figures in your application, and the assessed risk is within the lender's limit.</p>` :
 `<p>${reasons.length ? "The main reasons are:" : "The reason is:"}</p><ol>${(reasons.length ? reasons : [summaryLine(t)]).map(x => `<li>${esc(x)}</li>`).join("")}</ol>
 ${checks.length ? `<p>Points that could not be confirmed from the documents:</p><ul>${checks.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}`}
${r.recourse && r.recourse.needed ? (r.recourse.options.length ? `<p><b>What would change this decision.</b> The engine re-ran your application with one realistic change at a time. Each of these alone would lead to approval:</p><ul>${r.recourse.options.map(o => `<li>${esc(o.text)}</li>`).join("")}</ul>` : `<p><b>What would change this decision.</b> ${esc(r.recourse.note || "")}</p>`) : ""}
<p>You can ask for this decision to be reviewed by a person and you can correct any figure you believe is wrong. Please quote reference <b>${esc(r.applicant_id)}</b> and ledger entry <b>#${r.ledger_entry.index}</b>.</p>
<h2>2. Audit record for the lender</h2>
<table><tr><th>Item</th><th>Value</th></tr>
${row(["Decision", t.decision])}${row(["Chance of not being repaid", pct(t.model.p_default)])}${row(["Approval limit", pct(t.confidence.approve_below, 0)])}
${row(["Approval guarantee", t.confidence.guarantee || ""])}${row(["Risk model version", t.model.version])}
${row(["Document readers", Object.entries(r.readers || {}).map(([k, v]) => `${SRC[k]}: ${v === "llm" ? "LLM reader, every figure quote-checked" : "rule-based parser"}`).join("; ")])}
${row(["Documents set aside (instructions aimed at the AI)", ((t.security && t.security.quarantined) || []).map(s => SRC[s]).join(", ") || "none"])}</table>
<h3 style="font-size:14px;margin:16px 0 4px">Evidence used</h3><p class="meta" style="margin:0">Marital status is recorded on the form but is not used in the decision.</p>
<table><tr><th>Figure</th><th>Value</th><th>Source</th><th>Line</th><th>Exact words in the document</th></tr>
${ev.map(e => row([LF[e.field] || e.field, plain(fmt(e.value)), SRC[e.source] || e.source, e.line ?? "", e.quote || ""])).join("")}</table>
${cf.length ? `<h3 style="font-size:14px;margin:16px 0 4px">Disagreements between documents</h3><table><tr><th>Figure</th><th>What each source says</th><th>Believed</th><th>Confidence</th></tr>
${cf.map(c => row([c.label, c.candidates.map(x => `${SRC[x.source]}: ${plain(fmt(x.value))} (right ${pct(x.reliability, 0)} of the time ${x.basis || ""})`).join("; "), c.trusted.map(s => SRC[s]).join(", "), pct(c.confidence, 0)])).join("")}</table>` : ""}
<h3 style="font-size:14px;margin:16px 0 4px">Lending rules</h3><table><tr><th>Rule</th><th>Result</th><th>Why the rule exists</th></tr>
${(t.policy || []).map(p => row([`${p.id} ${p.name}`, p.status.replace("_", " "), p.why])).join("")}</table>
<h3 style="font-size:14px;margin:16px 0 4px">Record</h3>
<p class="note">Ledger entry #${r.ledger_entry.index}. Its fingerprint (SHA-256) is <code>${esc(r.ledger_entry.hash)}</code>, chained to the previous entry <code>${esc(r.ledger_entry.prev_hash || "")}</code>. Changing any detail of this decision afterwards changes the fingerprint and breaks the chain. Chain intact when this letter was made: ${r.ledger_valid ? "yes" : "no"}.</p>
<p class="meta">Prototype built for SNH'26 (SNH-AI-05). Amounts use the units of the public loan dataset the model learned from, not rupees.</p>
</body></html>`;
}
function downloadTrace(r) {
  const body = { applicant_id: r.applicant_id, ledger_entry: r.ledger_entry, ledger_valid: r.ledger_valid, trace: r.trace };
  const blob = new Blob([JSON.stringify(body, null, 2)], { type: "application/json" }), a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = `trustchain-trace-${r.applicant_id}.json`;
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function downloadLetter(r) {
  const blob = new Blob([letterHTML(r)], { type: "text/html" }), a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = `trustchain-decision-${r.applicant_id}.html`;
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

/* ---------------------------------------------------------------- results */
const SER = { trustchain: { name: "TrustChain", color: "#0f7a52" }, fixed: { name: "Typical pipeline", color: "#f47230" },
  no_provenance: { name: "TrustChain without provenance", color: "#00b894" }, no_learning: { name: "TrustChain without feedback", color: "#6a4ce2" } };
async function initResults() {
  const el = $("#view-results");
  el.innerHTML = `<div class="page-h"><h1>Results</h1><p>Measured, not claimed. Each loan below is real, with a known outcome; the
    document faults and the two shocks are simulated and labelled.</p></div><div id="res-body"><div class="panel empty"><p class="muted">Loading the evaluation…</p></div></div>`;
  const [S, inj] = await Promise.all([api("/api/summary"), api("/api/injection/eval").catch(() => null)]);
  const A = S.seeds ? S.seeds.aggregate : null, sc = S.scenario;
  const m = (e, k) => A ? A[e][k] : { mean: S.engines[e][k], sd: null };
  const cell = (e, k, f) => { const v = m(e, k); return `${f(v.mean)}${v.sd != null ? `<small> ± ${f(v.sd)}</small>` : ""}`; };
  const P = v => pct(v, 1), N = v => num(Math.round(v)), D = v => v.toFixed(1);
  const rows = [
    ["Defaults among approved loans", "approved_default_rate", P, "lower"],
    ["Defaults among auto-approvals after the downturn", "auto_approved_default_rate_after_shock", P, "lower"],
    ["Months of 18 where the 12% risk promise broke", "months_over_target", D, "lower"],
    ["Planted false evidence caught", "fault_values_corrected_overall", v => pct(v, 0), "higher"],
    ["Profit (dataset units)", "profit", N, "higher"],
    ["Sent to a person", "refer_rate", P, ""],
  ];
  const order = ["fixed", "no_learning", "no_provenance", "trustchain"];
  const r = S.reader_eval, c = S.copilot_eval, is = inj && inj.summary;
  // the headline numbers come from the sealed held-out run when it exists (20 unseen draws), else the 5 development seeds
  const ST = S.sealed ? Object.fromEntries(S.sealed.tests.map(x => [x.metric, x])) : null;
  const hm = (e, k) => ST ? (e === "fixed" ? ST[k].fixed_mean : ST[k].trustchain_mean) : m(e, k).mean;
  const dF = hm("fixed", "approved_default_rate"), dT = hm("trustchain", "approved_default_rate");
  const pF = hm("fixed", "profit"), pT = hm("trustchain", "profit"), pDiff = (pT - pF) / Math.abs(pF);
  const profitWords = Math.abs(pDiff) < 0.02 ? "About the same profit as" : pDiff > 0 ? "More profit than" : "Slightly less profit than";
  const fewer = Math.round((dF - dT) * 1000), cutShare = (dF - dT) / dF;
  const shareWords = cutShare > 0.29 && cutShare < 0.37 ? "a third fewer" : `${Math.round(cutShare * 100)}% fewer`;
  const cF = hm("fixed", "fault_values_corrected_overall"), cT = hm("trustchain", "fault_values_corrected_overall");
  $("#res-body").innerHTML = `
    <section class="panel rbox"><div class="rbox-h"><h2>TrustChain against a typical pipeline</h2>
      <p class="muted small">${num(S.dataset.replayed_applications)} applications over 18 months, built from ${num(S.dataset.loans)} real loans.
      ${S.seeds ? `Mean and spread over ${S.seeds.seeds} runs with different random seeds.` : ""} In month ${sc.bureau_stale_from} the credit bureau starts sending stale records;
      in month ${sc.shock_from} a downturn raises risky applicants from ${pct(sc.base_bad_share, 0)} to ${pct(sc.shock_bad_share, 0)}.</p></div>
      <div class="tablewrap"><table class="rt"><thead><tr><th></th>${order.map(e => `<th class="${e === "trustchain" ? "us" : ""}">${SER[e].name}</th>`).join("")}</tr></thead>
      <tbody>${rows.map(([l, k, f]) => `<tr><td>${l}</td>${order.map(e => `<td class="${e === "trustchain" ? "us" : ""}">${cell(e, k, f)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <p class="muted small" style="margin:10px 0 0">Typical pipeline: the same risk model, the application form taken at its word, one cutoff, no learning.
      The two middle columns switch off one part of TrustChain each, to show what that part contributes.</p></section>
    <section class="panel rbox"><h2>In one sentence</h2><p style="margin:4px 0 0;max-width:95ch">${profitWords} the typical pipeline,
      with ${shareWords} bad loans, ${pct(cT, 0)} of planted lies caught instead of ${pct(cF, 0)}, and a risk promise that holds far more often. In lending, safety is the point.</p></section>
    ${S.sealed ? (() => { const fmt = (k, v) => k === "profit" ? num(Math.round(v)) : k === "months_over_target" ? v.toFixed(1) : k === "ece" ? v.toFixed(3) : pct(v, 1);
        const pv = p => p < 0.001 ? "< 0.001" : p.toFixed(3);
        return `<section class="panel rbox" id="sealed-sec"><div class="rbox-h"><h2>Sealed test: was it tuned until it won?</h2>
      <p class="muted small">The decision code was frozen (fingerprint <span class="mono">${esc(S.sealed.engine_fingerprint_sha256.slice(0, 12))}</span>) and run once on
      ${S.sealed.seeds.length} random draws never used while building it (seeds ${S.sealed.seeds[0]} to ${S.sealed.seeds[S.sealed.seeds.length - 1]}; development used ${S.sealed.development_seeds.join(", ")}).
      Each draw changes the training split, the applicants and every planted fault.</p></div>
      <div class="tablewrap"><table class="rt"><thead><tr><th>Measure</th><th>Typical pipeline</th><th>TrustChain</th><th>Difference (95% range)</th><th>TrustChain better</th><th>p (Wilcoxon)</th></tr></thead><tbody>
      ${S.sealed.tests.map(t => `<tr><td>${esc(t.label)}</td><td>${fmt(t.metric, t.fixed_mean)}</td><td><b>${fmt(t.metric, t.trustchain_mean)}</b></td>
        <td>${fmt(t.metric, t.mean_difference)} (${fmt(t.metric, t.ci95[0])} to ${fmt(t.metric, t.ci95[1])})</td><td>${t.trustchain_better} of ${t.seeds}</td><td>${pv(t.wilcoxon_p)}</td></tr>`).join("")}</tbody></table></div></section>`; })() : ""}
    ${S.external ? (() => { const L = Object.assign({}, S.external.labels, { final_approve_rate: "Approved automatically or after review" });
        const fmt = (k, v) => v == null ? "none approved" : k === "profit" ? num(Math.round(v)) : k === "months_over_target" ? v.toFixed(1) : k === "ece" ? v.toFixed(3) : pct(v, 1);
        const keys = ["final_approve_rate", "approved_default_rate", "auto_approved_default_rate_after_shock", "months_over_target", "fault_values_corrected_overall", "ece", "profit"];
        return `<section class="panel rbox"><div class="rbox-h"><h2>Checked on a second real dataset</h2>
      <p class="muted small">${esc(S.external.dataset)}, ${pct(S.external.default_rate, 1)} not repaid. Never used to build or tune the engine;
      the engine and policy are unchanged, and the lender's own risk grade is not used. Mean of ${S.external.seeds} runs.</p></div>
      ${S.external.runs.map(r => { const A = r.aggregate, B = r.trustchain_better_in;
        return `<h3 class="small" style="margin:12px 0 6px">Risk promise ${pct(r.target_default_rate_approved, 0)}${Math.abs(r.target_default_rate_approved - 0.12) < 1e-9 ? " (same as the main data)" : " (a level this data can support)"}</h3>
      <div class="tablewrap"><table class="rt"><thead><tr><th>Measure</th><th>Typical pipeline</th><th>TrustChain</th><th>TrustChain better</th></tr></thead><tbody>
      ${keys.map(k => `<tr><td>${esc(L[k])}</td><td>${A.fixed[k] == null ? "n/a" : fmt(k, A.fixed[k])}</td><td>${(() => { const got = r.per_seed.filter(x => x.trustchain[k] != null).length; const v = fmt(k, A.trustchain[k]);
          const hi = k === "profit" || k === "fault_values_corrected_overall", better = A.fixed[k] != null && A.trustchain[k] != null && (hi ? A.trustchain[k] > A.fixed[k] : A.trustchain[k] < A.fixed[k]);
          return got < r.per_seed.length ? `${v} <span class="muted small">(${got} of ${r.per_seed.length} runs approved any)</span>` : better && k in B ? `<b>${v}</b>` : v; })()}</td><td>${k in B ? `${B[k]} of ${S.external.seeds}` : ""}</td></tr>`).join("")}</tbody></table></div>`; }).join("")}
      <p class="muted small" style="margin:10px 0 0">In short: it still catches more planted lies and breaks its promise far less often, but mostly by approving much less.
      With the 12% promise it can prove no group of these applicants is that safe, so it approves almost nothing; the typical pipeline approves about half and loses money.
      Its calibration error is not better here. This data needs a stronger risk model first.</p></section>`; })() : ""}
    ${S.stress ? `<section class="panel rbox"><div class="rbox-h"><h2>Tested beyond what it was tuned for</h2>
      <p class="muted small">The model, calibration and approval guarantee were fitted under the default conditions and left unchanged. Then the world changed
      underneath it (${S.stress.seeds} runs each). TrustChain has to adapt from reviews and outcomes as they arrive.</p></div>
      <div class="tablewrap"><table class="rt"><thead><tr><th>What changed</th><th>Defaults among approved</th><th>Lies caught</th><th>Months the promise broke</th><th>Profit</th></tr></thead><tbody>
      ${Object.values(S.stress.scenarios).map(v => { const f = v.aggregate.fixed, t = v.aggregate.trustchain;
        return `<tr><td>${esc(v.title)}</td><td>${pct(f.approved_default_rate.mean)} to <b>${pct(t.approved_default_rate.mean)}</b></td>
        <td>${pct(f.fault_values_corrected_overall.mean, 0)} to <b>${pct(t.fault_values_corrected_overall.mean, 0)}</b></td>
        <td>${f.months_over_target.mean.toFixed(1)} to <b>${t.months_over_target.mean.toFixed(1)}</b></td>
        <td>${num(Math.round(f.profit.mean))} to <b>${num(Math.round(t.profit.mean))}</b></td></tr>`; }).join("")}</tbody></table></div>
      <p class="muted small" style="margin:8px 0 0">Each cell reads typical pipeline to TrustChain.</p></section>` : ""}
    <div class="rgrid">
      <section class="panel rbox"><h2>Defaults among auto-approved loans, month by month</h2><div class="chart" id="ch-def"></div>
        <p class="muted small">The dashed line is TrustChain's promise: at most ${pct(S.risk_control.target_default_rate_approved, 0)} with ${pct(S.risk_control.confidence, 0)} confidence. One run (seed 7).</p></section>
      <section class="panel rbox"><h2>How much it trusts a source that disagrees</h2><div class="chart" id="ch-rel"></div>
        <p class="muted small">Learned from human reviews and audits. After the bureau goes stale it learns to doubt the bureau when it reports less debt than the form.</p></section>
    </div>
    <section class="panel rbox"><h2>What it noticed on its own</h2><ol class="alerts">${(S.alerts || []).map(a => `<li><span class="mo">Month ${a.month}</span>${esc(a.message)}</li>`).join("")}</ol>
      <p class="muted small" style="margin:8px 0 0">Every alert is raised from outcomes and reviews, without being told about the shocks.
      When an approved loan defaulted, the engine re-ran its own decision with each possible cause fixed. Every time it blamed a document, it named the one that had been faked${S.attribution ? ` (${S.attribution.true_positive} of ${S.attribution.true_positive + S.attribution.false_positive})` : ""}.${attrAudit(S.audit_attribution)}</p></section>
    <section class="panel rbox"><h2>The AI parts, measured on live Groq runs</h2><div class="ai3">
      ${r ? `<div><h3>Document reader</h3><p class="big">${pct(r.field_accuracy.held_out_formats.llm)}</p><p class="small">of figures read correctly from document layouts it had never seen. A hand-written parser managed ${pct(r.field_accuracy.held_out_formats.rules)}.</p>
        <p class="small muted">${esc(r.model)}. 0 wrong values accepted by the verifier. About ${num(Math.round(r.per_application.tokens_mean))} tokens, $${r.per_application.cost_usd_mean.toFixed(4)} and ${(r.per_application.end_to_end_ms_p50 / 1000).toFixed(1)} s per application.</p></div>` : ""}
      ${is ? `<div><h3>Prompt-injection attacks</h3><p class="big">${Math.round((1 - is.attack_auto_approved.trustchain) * is.cases)}/${is.cases}</p><p class="small">attacks stopped from getting the loan auto-approved. The typical pipeline approved ${Math.round(is.attack_auto_approved.typical_pipeline * is.cases)}.</p>
        <p class="small muted">The guard set aside ${pct(is.guard_detection_direct, 0)} of attacks that talk to the AI. Without it, the reader copied the attacker's figure ${pct(is.unguarded_reader_took_the_lie, 0)} of the time.</p></div>`
        : `<div><h3>Prompt-injection attacks</h3><p class="small muted">The live attack evaluation is still running.</p></div>`}
      ${c ? `<div><h3>Audit copilot</h3><p class="big">${c.fully_correct}/${c.questions}</p><p class="small">questions answered fully correctly, checked against the ledger. ${c.citations_grounded}/${c.questions} cited only records its tools returned.</p>
        <p class="small muted">${esc(c.model)} with LangGraph and 9 tools. About ${num(Math.round(c.tokens_mean))} tokens per question.</p></div>` : ""}
    </div></section>
    <section class="panel rbox"><div class="rbox-h"><h2>Decision history</h2><p class="muted small">All ${num(S.dataset.replayed_applications)} replayed decisions. Open one to see its evidence, rules, risk, outcome and audit.</p></div>
      <div class="filters"><input id="hq" placeholder="Search applicant, e.g. A00993" aria-label="Search applicant">
        <select id="hd" aria-label="Decision"><option value="">All decisions</option><option>APPROVE</option><option>REJECT</option><option>REFER</option></select>
        <select id="ho" aria-label="Outcome"><option value="">Any outcome</option><option value="default">Not repaid</option><option value="repaid">Repaid</option></select>
        <select id="hf" aria-label="Planted fault"><option value="">Any documents</option><option value="inflated_income">Inflated income</option><option value="forged_statement">Forged statement</option><option value="hidden_debt">Hidden debt</option><option value="hidden_record">Hidden default</option><option value="stale_bureau">Stale bureau</option></select></div>
      <div class="hist"><div class="tablewrap" id="htable"></div><aside class="hdetail" id="hdetail"><p class="muted small">Choose a decision.</p></aside></div></section>
    ${S.fairness ? (() => { const F = S.fairness.attributes, row = (a, m, l) => { const x = F[a].fixed.gaps[m], y = F[a].trustchain.gaps[m];
        return `<tr><td>${l}</td><td>${y < x ? pct(x) : `<b>${pct(x)}</b>`}</td><td>${y < x ? `<b>${pct(y)}</b>` : pct(y)}</td></tr>`; };
      const keys = ["approval_rate", "default_rate_approved", "good_applicants_rejected"], all = ["age", "marital"].flatMap(a => keys.map(k => [a, k]));
      const better = all.filter(([a, k]) => F[a].trustchain.gaps[k] < F[a].fixed.gaps[k]).length;
      return `<section class="panel rbox"><div class="rbox-h"><h2>Fairness</h2><p class="muted small">Largest difference between groups (age bands and marital status). Smaller is fairer.</p></div>
      <div class="tablewrap"><table class="rt"><thead><tr><th>Measure</th><th>Typical pipeline</th><th>TrustChain</th></tr></thead><tbody>
      ${row("age", "approval_rate", "Age: approval rate")}${row("age", "default_rate_approved", "Age: defaults among approved")}${row("age", "good_applicants_rejected", "Age: good applicants turned away")}
      ${row("marital", "approval_rate", "Marital status: approval rate")}${row("marital", "default_rate_approved", "Marital status: defaults among approved")}${row("marital", "good_applicants_rejected", "Marital status: good applicants turned away")}</tbody></table></div>
      <p class="muted small" style="margin:8px 0 0">Smaller gaps on ${better} of ${all.length} measures${better < all.length ? " (bold marks the smaller gap)" : ""}. Marital status is not used by the risk model;
      it is kept only so this gap can be measured. TrustChain is more cautious overall, so it turns away more applicants who would have repaid. These gaps should keep being monitored.</p></section>`; })() : ""}
    <section class="panel rbox"><h2>Regulatory fit (India)</h2><p class="muted small" style="margin:2px 0 10px">Designed around what Indian regulation asks of AI in lending; a lender's own compliance review would be the next step before production.</p>
      <div class="tablewrap"><table class="rt hl"><thead><tr><th>Requirement</th><th>Source</th><th>How TrustChain meets it</th></tr></thead><tbody>
      <tr><td>Fairness and equity</td><td>RBI FREE-AI framework (2025)</td><td>Marital status kept out of the model; gaps by age and marital status measured</td></tr>
      <tr><td>Accountability</td><td>RBI FREE-AI framework</td><td>Hash-chained ledger of every decision, review and outcome; people decide referred cases</td></tr>
      <tr><td>Understandable by design</td><td>RBI FREE-AI framework</td><td>Evidence graph, quoted lines, plain reasons, what would change the decision</td></tr>
      <tr><td>Safety and resilience</td><td>RBI FREE-AI framework</td><td>Injection guard, verified AI output, approval guarantee, stress tests</td></tr>
      <tr><td>Records kept for audit</td><td>RBI Digital Lending Directions, 2025</td><td>Tamper-evident trace of every decision</td></tr>
      <tr><td>Reasons for rejection</td><td>RBI responsible business conduct rules</td><td>Every rejection lists its reasons and the smallest change that would approve it</td></tr></tbody></table></div></section>
    <section class="panel rbox"><h2>Impact</h2><p style="margin:4px 0 0;max-width:95ch">About <b>${fewer} fewer bad loans per 1,000 approved</b>, for ${Math.abs(pDiff) < 0.02 ? "about the same" : pDiff > 0 ? "more" : "slightly less"} profit.
      Planted lies caught ${pct(cT, 0)} of the time instead of ${pct(cF, 0)}. Every rejected applicant is told why and what would change the answer, and every decision can be traced and verified afterwards.</p></section>
    <div class="rgrid">
      <section class="panel rbox"><h2>What is real and what is simulated</h2>
        <p class="small"><b>Real:</b> ${num(S.dataset.loans)} consumer loans from the public CreditScoring dataset, with each applicant's figures and whether the loan was actually repaid. Every outcome is real.</p>
        <p class="small"><b>Simulated, and labelled:</b> the four documents around each loan and the lies in them. No public dataset has real loan documents with known frauds, so they are generated from each loan's true values. The engine never sees the labels.</p>
        <p class="small muted" style="margin-bottom:0">Amounts are in the dataset's own units (a typical monthly income is about 120), not rupees.</p></section>
      ${S.benchmark ? `<section class="panel rbox"><h2>Speed</h2><p class="big" style="font-size:34px;font-weight:700;color:var(--brand);margin:4px 0">${num(Math.round(S.benchmark.decisions_per_second))} decisions a second</p>
        <p class="small">On one CPU core, with the full trace and ledger entry: ${S.benchmark.ms_per_decision_p50} ms per decision (${S.benchmark.ms_per_decision_with_explanation_p50} ms with the explanation).
        The AI document reader adds about 3.6 s per application and runs in parallel across requests.</p>
        ${S.loadtest ? `<p class="small" style="margin-bottom:0">Under load: <b>${S.loadtest.requests_per_second} full application checks a second</b> for ${S.loadtest.concurrent_users} users at once on a ${S.loadtest.cpu_cores}-core machine, ${S.loadtest.ok} of ${S.loadtest.requests} successful.</p>` : ""}</section>` : ""}
    </div>
    <section class="panel rbox" id="ledger-sec"></section>
    <section class="panel rbox"><h2>How a decision is made</h2><ol class="flow">
      <li><b>Guard</b><span>Documents that try to instruct the AI are set aside.</span></li>
      <li><b>Read</b><span>An LLM extracts each figure with a quote; code verifies the quote and the arithmetic.</span></li>
      <li><b>Weigh</b><span>Disagreeing documents become competing versions, weighted by learned source reliability.</span></li>
      <li><b>Rules</b><span>Lending policy runs as code, each rule recorded.</span></li>
      <li><b>Risk</b><span>A calibrated model estimates the chance of non-repayment over the competing versions.</span></li>
      <li><b>Decide</b><span>Approve only under a tested risk limit; ask a person when their answer is worth the cost.</span></li>
      <li><b>Record</b><span>The full trace is fingerprinted into a hash-chained ledger.</span></li>
      <li><b>Learn</b><span>Outcomes and reviews correct the risk model and the trust in each source.</span></li></ol></section>`;
  initLedger($("#ledger-sec"));
  const T = S.monthly, xs = T.trustchain.map(x => x.month);
  lineChart($("#ch-def"), xs, [
    { name: "Typical pipeline", color: SER.fixed.color, values: T.fixed.map(x => x.auto_approved_default_rate) },
    { name: "TrustChain", color: SER.trustchain.color, values: T.trustchain.map(x => x.auto_approved_default_rate) }],
    { fmt: v => pct(v, 0), min: 0, ref: { y: S.risk_control.target_default_rate_approved, label: "promise" },
      events: [{ x: sc.bureau_stale_from, label: "bureau goes stale" }, { x: sc.shock_from, label: "downturn" }] });
  const H = S.reliability_history;
  lineChart($("#ch-rel"), H.map(h => h.month), [
    { name: "Bureau, reporting less debt", short: "Bureau", color: "#1f5fbf", values: H.map(h => h["credit_bureau.debt.lower"]) },
    { name: "Form, reporting more income", short: "Form", color: "#f47230", values: H.map(h => h["application_form.income.higher"]) },
    { name: "Bank statement, reporting more income", short: "Bank statement", color: "#00b894", values: H.map(h => h["bank_statement.income.higher"]) }],
    { fmt: v => pct(v, 0), min: 0, max: 1, events: [{ x: sc.bureau_stale_from, label: "bureau goes stale" }] });
  const load = async () => {
    const q = new URLSearchParams({ limit: 60 });
    if ($("#hq").value.trim()) q.set("q", $("#hq").value.trim());
    if ($("#hd").value) q.set("decision", $("#hd").value);
    if ($("#ho").value) q.set("outcome", $("#ho").value);
    if ($("#hf").value) q.set("fault", $("#hf").value);
    const d = await api("/api/decisions?" + q);
    $("#htable").innerHTML = `<table class="rt hl"><thead><tr><th>Applicant</th><th>Month</th><th>Decision</th><th>Risk</th><th>Outcome</th></tr></thead><tbody>
      ${d.rows.map(x => `<tr tabindex="0" data-a="${x.applicant_id}"><td>${x.applicant_id}</td><td>${x.month}</td><td><span class="tag ${x.decision}">${decWord(x.decision)}</span></td><td>${pct(x.p_default)}</td>
      <td>${x.outcome === "default" ? `<span class="tag REJECT">Not repaid</span>` : x.outcome === "repaid" ? "Repaid" : `<span class="muted">${x.final === "REJECT" ? "Not lent" : "Pending"}</span>`}</td></tr>`).join("")}</tbody></table>
      <p class="muted small">${num(d.total)} matching${d.total > d.rows.length ? `, showing ${d.rows.length}` : ""}.</p>`;
    $$("#htable tr[data-a]").forEach(tr => { tr.addEventListener("click", () => openDecision(tr.dataset.a)); tr.addEventListener("keydown", e => { if (e.key === "Enter") openDecision(tr.dataset.a); }); });
  };
  ["hq", "hd", "ho", "hf"].forEach(id => $("#" + id).addEventListener(id === "hq" ? "input" : "change", load));
  load();
}
async function openDecision(aid) {
  $$("#htable tr").forEach(tr => tr.classList.toggle("sel", tr.dataset.a === aid));
  const t = await api("/api/decisions/" + aid), S2 = signals({ trace: t, documents: {} }), o = t.outcome, a = t.attribution;
  const CAUSE = { evidence_error: "a document was wrong", missing_evidence: "a document was missing", calibration_drift: "the risk model had drifted",
    accepted_risk: "nothing was wrong: the risk was accepted knowingly", combined_errors: "several small errors together" };
  $("#hdetail").innerHTML = `<div class="hd-top ${t.decision}"><span class="vlabel">${esc(aid)}, month ${t.month}</span><div class="vtitle" style="font-size:26px">${decWord(t.decision)}</div>
    <p class="vwhy small">${esc(summaryLine(t))}</p>${t.final && t.final.decided_by === "human" ? `<p class="small muted" style="margin:6px 0 0">A person reviewed it and decided: ${decWord(t.final.decision).toLowerCase()}.</p>` : ""}</div>
    ${o ? `<div class="vcompare" style="${o.actual === "default" ? "" : "background:var(--ok-bg);color:var(--ok)"}">Outcome in month ${o.month}: <b>${o.actual === "default" ? "not repaid" : "repaid"}</b>. Predicted chance of non-repayment was ${pct(o.predicted_p_default)}.</div>` : ""}
    ${a && a.primary ? `<div class="vcompare" style="background:var(--brand-bg);color:var(--brand)">Audit: the main cause was that ${CAUSE[a.primary.cause] || a.primary.cause}${a.primary.source ? ` (the ${SRC_SHORT[a.primary.source]} reported ${esc(FIELD[a.primary.field] || a.primary.field)} as ${fmt(a.primary.reported)}, truly ${fmt(a.primary.true)})` : ""}. Recorded as ledger entry #${a.ledger_index}.</div>` : ""}
    <h3 class="hd-h">Warning signs</h3>${S2.bad.length ? S2.bad.map(sig).join("") : `<p class="muted small">None.</p>`}
    <h3 class="hd-h">What checked out</h3>${S2.ok.map(sig).join("")}
    ${t.injected_faults && t.injected_faults.length ? `<p class="small muted">Planted in this case for testing: ${t.injected_faults.map(f => esc(f.type.replace(/_/g, " "))).join(", ")}.</p>` : ""}
    <p class="hash">Decision recorded as ledger entry #${t.ledger_index}, trace fingerprint ${esc((t.trace_sha256 || "").slice(0, 24))}…</p>`;
}

function lineChart(host, xs, series, o = {}) {
  const W = 560, H = 262, L = 44, R = 118, Tp = 36, B = 30, iw = W - L - R, ih = H - Tp - B;
  const all = series.flatMap(s => s.values).filter(v => v != null).concat(o.ref ? [o.ref.y] : []);
  const lo = o.min ?? Math.min(...all), span0 = (o.max ?? Math.max(...all) * 1.05) - lo;
  const step = [0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10].find(st => span0 / st <= 5) || span0 / 4;
  const hi = o.max ?? lo + Math.ceil(span0 / step) * step;
  const x = v => L + ((v - xs[0]) / (xs[xs.length - 1] - xs[0])) * iw, y = v => Tp + ih - ((v - lo) / (hi - lo)) * ih;
  const ticks = []; for (let t = lo; t <= hi + 1e-9; t += step) ticks.push(t);
  const path = s => s.values.map((v, i) => v == null ? "" : `${i && s.values[i - 1] != null ? "L" : "M"}${x(xs[i]).toFixed(1)},${y(v).toFixed(1)}`).join("");
  let labels = series.map(s => { const i = s.values.length - 1; return { s, y: y(s.values[i]) }; }).sort((a, b) => a.y - b.y);
  for (let i = 1; i < labels.length; i++) if (labels[i].y - labels[i - 1].y < 14) labels[i].y = labels[i - 1].y + 14;
  host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(series.map(s => s.name).join(" vs "))}">
    ${ticks.map(t => `<line x1="${L}" x2="${L + iw}" y1="${y(t)}" y2="${y(t)}" class="grid"/><text x="${L - 8}" y="${y(t) + 4}" class="ax" text-anchor="end">${o.fmt(t)}</text>`).join("")}
    ${xs.filter(v => v % 3 === 0 || v === xs[0]).map(v => `<text x="${x(v)}" y="${H - 8}" class="ax" text-anchor="middle">${v}</text>`).join("")}
    <text x="${L + iw}" y="${H - 8}" class="ax" text-anchor="end" dx="40">month</text>
    ${(o.events || []).map((e, k) => `<line x1="${x(e.x)}" x2="${x(e.x)}" y1="${Tp - 18 + k * 14}" y2="${Tp + ih}" class="ev"/><text x="${x(e.x) + 4}" y="${Tp - 22 + k * 14}" class="evl">${esc(e.label)}</text>`).join("")}
    ${o.ref ? `<line x1="${L}" x2="${L + iw}" y1="${y(o.ref.y)}" y2="${y(o.ref.y)}" class="ref"/>` : ""}
    ${series.map(s => `<path d="${path(s)}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round"/>`).join("")}
    ${labels.map(l => `<text x="${L + iw + 8}" y="${l.y + 4}" class="dl" fill="${l.s.color}">${esc(l.s.short || l.s.name)}</text>`).join("")}
    <line class="cross" x1="0" x2="0" y1="${Tp}" y2="${Tp + ih}" visibility="hidden"/>
    <rect x="${L}" y="${Tp}" width="${iw}" height="${ih}" fill="transparent" class="hit"/></svg>
    <div class="legend2">${series.map(s => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div><div class="tip" hidden></div>`;
  const svg = $("svg", host), tip = $(".tip", host), cross = $(".cross", host);
  $(".hit", host).addEventListener("mousemove", e => {
    const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY; const p = pt.matrixTransform(svg.getScreenCTM().inverse());
    let i = 0, best = 1e9; xs.forEach((v, k) => { const d = Math.abs(x(v) - p.x); if (d < best) { best = d; i = k; } });
    cross.setAttribute("x1", x(xs[i])); cross.setAttribute("x2", x(xs[i])); cross.setAttribute("visibility", "visible");
    tip.hidden = false; tip.innerHTML = `<b>Month ${xs[i]}</b>${series.map(s => `<div><i style="background:${s.color}"></i>${esc(s.name)} <b>${s.values[i] == null ? "–" : o.fmt(s.values[i])}</b></div>`).join("")}`;
    const r = host.getBoundingClientRect(); tip.style.left = Math.min(e.clientX - r.left + 12, r.width - 230) + "px"; tip.style.top = (e.clientY - r.top + 12) + "px";
  });
  $(".hit", host).addEventListener("mouseleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
}

/* ---------------------------------------------------------------- evidence graph */
function evidenceGraph(t) {
  const rec = t.reconciled || {}, q = (t.security && t.security.quarantined) || [];
  const KEY = ["income", "expenses", "debt", "records", "seniority", "job"];
  const LOAN = ["amount", "time", "price", "assets", "age", "home", "marital"];
  const docs = ORDER.filter(s => q.includes(s) || Object.values(rec).some(r => (r.candidates || []).some(c => c.source === s)));
  const W = 860, rowH = 50, top = 34;
  const figs = KEY.filter(f => rec[f]).map(f => ({ f, r: rec[f] }));
  figs.push({ f: "_loan", r: { status: "single_source", candidates: [{ source: "application_form" }], value: null } });
  const H = Math.max(docs.length, figs.length, 3) * rowH + top + 20;
  const dy = i => top + i * ((H - top - 20) / Math.max(docs.length, 1)) + ((H - top - 20) / Math.max(docs.length, 1)) / 2 - 18;
  const fy = i => top + i * rowH + 4;
  const DX = 10, DW = 190, FX = 310, FW = 250, CX = 660, CW = 190;
  const sev = { agreed: "ok", single_source: "plain", resolved_conflict: "warn", unresolved_conflict: "bad", missing: "miss" };
  const label = (f, r) => f === "_loan" ? "Loan and personal details" : `${FIELD[f] ? FIELD[f][0].toUpperCase() + FIELD[f].slice(1) : f}: ${r.status === "missing" ? "missing" : fmt(r.value)}`;
  const sub = (f, r) => f === "_loan" ? "Amount, term, age, home: from the form" : ({ agreed: `${(r.candidates || []).length} documents agree`, single_source: "One document only",
    resolved_conflict: "Documents disagree: settled", unresolved_conflict: "Documents disagree", missing: "Not found in any document" }[r.status] || r.status);
  let edges = "";
  figs.forEach((g, i) => {
    const y2 = fy(i) + 18;
    (g.r.candidates || []).forEach(c => {
      const di = docs.indexOf(c.source); if (di < 0) return;
      const y1 = dy(di) + 18, over = (g.r.rejected || []).includes(c.source), chosen = (g.r.chosen || []).includes(c.source);
      const cls = over ? "e-bad" : g.r.status.includes("conflict") && chosen ? "e-warn" : g.r.status === "agreed" ? "e-ok" : "e-plain";
      edges += `<path class="${cls}" d="M${DX + DW},${y1} C${DX + DW + 60},${y1} ${FX - 60},${y2} ${FX},${y2}"><title>${esc(SRC[c.source])} reports ${esc(g.f === "_loan" ? "the loan details" : FIELD[g.f] || g.f)}${c.value != null ? ": " + fmt(c.value) : ""}${over ? " (overruled)" : ""}</title></path>`;
    });
    const yc = H / 2;
    edges += `<path class="e-plain" d="M${FX + FW},${y2} C${FX + FW + 50},${y2} ${CX - 50},${yc} ${CX},${yc}"/>`;
  });
  const failed = (t.policy || []).filter(p => p.status !== "passed").length;
  const docNodes = docs.map((s, i) => {
    const qd = q.includes(s), ap = s === "application_form" || s === "bank_statement";
    return `<g class="n ${qd ? "n-q" : ""}" transform="translate(${DX},${dy(i)})"><rect width="${DW}" height="36" rx="8"/>
      <text x="12" y="15" class="t1">${esc(SRC[s])}</text><text x="12" y="29" class="t2">${qd ? "set aside: tried to instruct the AI" : ap ? "from the applicant" : "independent source"}</text></g>`;
  }).join("");
  const figNodes = figs.map((g, i) => `<g class="n n-${sev[g.r.status] || "plain"}" transform="translate(${FX},${fy(i)})"><rect width="${FW}" height="36" rx="8"/>
      <text x="12" y="15" class="t1">${esc(label(g.f, g.r))}</text><text x="12" y="29" class="t2">${esc(sub(g.f, g.r))}</text></g>`).join("");
  const yc = H / 2;
  const dec = `<g class="n n-dec ${t.decision}" transform="translate(${CX},${yc - 44})"><rect width="${CW}" height="88" rx="10"/>
      <text x="12" y="20" class="t2">Rules: ${(t.policy || []).length - failed} of ${(t.policy || []).length} met</text>
      <text x="12" y="38" class="t2">Risk: ${pct(t.model.p_default)}</text>
      <text x="12" y="66" class="t3">${decWord(t.decision)}</text></g>`;
  return `<svg class="egraph" viewBox="0 0 ${W} ${H}" role="img" aria-label="Evidence graph from documents to decision">
    <text x="${DX}" y="16" class="col">Documents</text><text x="${FX}" y="16" class="col">Figures it used</text><text x="${CX}" y="16" class="col">Decision</text>
    ${edges}${docNodes}${figNodes}${dec}</svg>`;
}

async function reportOutcome(r) {
  const res = $("#oc-res"), oc = $('#outcome input[name="oc"]:checked');
  if (!oc) { res.innerHTML = `<p class="err small">Choose repaid or not repaid first.</p>`; return; }
  const right = {}; $$("#outcome select[data-f]").forEach(sel => { if (sel.value) right[sel.dataset.f] = sel.value; });
  $("#oc-go").disabled = true;
  let o;
  try { o = await post(`/api/outcome/${encodeURIComponent(r.applicant_id)}`, { outcome: oc.value, right }); }
  catch (e) { res.innerHTML = `<p class="err">${esc(e.message)}</p>`; $("#oc-go").disabled = false; return; }
  const V = { wrong_approval: ["bad", "Wrong approval"], correct_approval: ["ok", "Correct approval"], correct_rejection: ["ok", "Correct rejection"],
    rejected_a_good_customer: ["warn", "Turned away a good customer"], referred_default: ["ok", "Right to ask a person"], referred_repaid: ["ok", "Asked a person; the loan was fine"] }[o.verdict] || ["info", o.verdict];
  const causes = o.causes.map(c => c.cause === "evidence_error"
    ? `The ${esc(SRC_SHORT[c.source])} said <b>${fmt(c.reported)}</b>; the truth was <b>${fmt(c.true)}</b>. With that figure corrected, the decision would ${c.flips_decision ? `have been <b>${decWord(c.counterfactual_decision).toLowerCase()}</b>, so this false figure changed the outcome` : `still be <b>${decWord(c.counterfactual_decision).toLowerCase()}</b>`}.`
    : c.cause === "combined_errors"
    ? `No single figure changed the decision on its own. Corrected <b>together</b>, the ${c.fields.map(f => esc(FIELD[f] || f)).join(" and ")} figures would have made it <b>${decWord(c.counterfactual_decision).toLowerCase()}</b>, so these errors combined changed the outcome. The wrong figures came from the ${c.sources.map(s => esc(SRC_SHORT[s] || s)).join(" and the ")}.`
    : esc(c.detail || c.cause));
  const b = o.before, a = o.after, fld = Object.keys(a.confidence)[0];
  res.innerHTML = `<div class="oc-out">
    <div class="sig ${V[0]}">${SVG_SIG[V[0] === "warn" ? "warn" : V[0] === "bad" ? "bad" : "ok"]}<div><b>${V[1]}</b>
      <p>It predicted a ${pct(o.predicted_p_default)} chance of non-repayment; the loan was ${o.actual === "default" ? "not repaid" : "repaid"}. Prediction error (Brier score) ${o.brier.toFixed(3)}, lower is better.</p></div></div>
    ${causes.length ? `<h4>Why</h4><ul class="why">${causes.map(c => `<li>${c}</li>`).join("")}</ul>` : ""}
    ${o.changes.length ? `<h4>What it learned</h4>${o.changes.map(x => `<div class="trust"><span>${esc(x.source_label)}<br><span class="muted small">${esc(x.context)}</span></span>
      <div class="tbar"><i style="width:${x.before * 100}%"></i><i class="now ${x.after < x.before ? "down" : ""}" style="width:${x.before * 100}%" data-w="${x.after * 100}"></i></div>
      <span>${pct(x.before, 1)} to <b>${pct(x.after, 1)}</b></span></div>`).join("")}` : `<p class="small muted">No disputed figure was marked, so trust in the documents is unchanged.</p>`}
    <h4>Checked again with what it learned</h4>
    <table class="rt"><thead><tr><th></th><th>Before</th><th>Now</th></tr></thead><tbody>
      <tr><td>Decision</td><td>${decWord(b.decision)}</td><td><b>${decWord(a.decision)}</b></td></tr>
      <tr><td>Chance of not being repaid</td><td>${pct(b.p_default)}</td><td><b>${pct(a.p_default)}</b></td></tr>
      ${fld ? `<tr><td>Confidence in the ${esc((FIELD[fld] || fld))} it believes</td><td>${pct(b.confidence[fld])}</td><td><b>${pct(a.confidence[fld])}</b></td></tr>` : ""}</tbody></table>
    <p class="small muted" style="margin-top:8px">Recorded as ledger entries #${o.ledger_entries.join(" and #")}; chain intact: ${o.ledger_valid ? "yes" : "no"}.
      Outcomes reported in this session: ${o.session_calibration.reports}, average prediction error ${o.session_calibration.mean_brier.toFixed(3)}.
      Every later check in this session uses what it learned. One outcome moves trust a little, as it should; <a href="#results">see how 18 months of outcomes changed it</a>.</p></div>`;
  requestAnimationFrame(() => requestAnimationFrame(() => $$("#oc-res .now").forEach(i => i.style.width = i.dataset.w + "%")));
}

route();
