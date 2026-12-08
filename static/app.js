"use strict";

const $ = id => document.getElementById(id);
const write = (id, value) => { $(id).textContent = value; };
const pct = value => value === null ? "—" : (value * 100).toFixed(1) + "%";
const label = value => value === 1 ? "Urgent" : "Standard";
const thresholdInput = $("threshold");
const filter = $("filter");
const pageSize = 6;
let report, selection, thresholdSetter, costChoice, reviewPending = false, page = 0;
let reviews = new Map();
let auditMode = "local-sqlite";
let browserPersistence = true;
const auditKey = "reviewgate:synth-v1:review-audit";
const auditLabels = {
  "local-sqlite": "Local SQLite mode: reviews survive a server restart.",
  "postgres": "Database mode: reviews are kept for this anonymous browser session only. Clearing the session cookie disconnects this browser from its prior reviews.",
  "browser-session": "Browser-only mode: reviews stay in this tab, survive reload, and are not sent to a server. Closing this tab clears the demo session.",
  "unavailable": "Review storage is unavailable. The benchmark is still usable, but recording reviews is disabled."
};
function restoreBrowserReviews() {
  try {
    const restored = JSON.parse(sessionStorage.getItem(auditKey) || "[]");
    return Array.isArray(restored) ? restored.filter(row => row && typeof row.ticket === "string" &&
      typeof row.recorded_at === "string" && typeof row.confidence === "number") : [];
  } catch {
    browserPersistence = false;
    return [];
  }
}
function saveBrowserReviews() {
  try {
    sessionStorage.setItem(auditKey, JSON.stringify(Array.from(reviews.values())));
  } catch {
    browserPersistence = false;
  }
}
function setAuditLabel() {
  write("audit-storage", auditMode === "browser-session" && !browserPersistence
    ? "Review records are in memory only because browser storage is unavailable. Reloading clears them."
    : auditLabels[auditMode]);
}
function scores(rows, threshold) {
  const auto = rows.filter(r => r.confidence >= threshold);
  const wrong = auto.filter(r => r.label !== r.prediction);
  return {coverage: auto.length / rows.length, accuracy: auto.length ? 1 - wrong.length / auto.length : null, auto: auto.length, errors: wrong.length,
    review: rows.length - auto.length, misses: wrong.filter(r => r.label === 1).length};
}
function element(name, text, klass) {
  const el = document.createElement(name);
  if (text !== undefined) el.textContent = text;
  if (klass) el.className = klass;
  return el;
}
const svgNS = "http://www.w3.org/2000/svg";
function node(name, attributes, text) {
  const el = document.createElementNS(svgNS, name);
  Object.entries(attributes).forEach(([key, value]) => el.setAttribute(key, value));
  if (text) el.textContent = text;
  return el;
}
function refreshCurve(threshold, current) {
  const svg = $("curve");
  const x = t => 51 + (t - .5) / .49 * 609;
  const y = v => 191 - v * 164;
  svg.replaceChildren(node("title", {}, "Coverage and accuracy for every confidence threshold"));
  for (let i = 0; i <= 4; i++) {
    const v = i / 4;
    svg.append(node("line", {x1:51, x2:660, y1:y(v), y2:y(v), stroke:"#2a3750"}));
    svg.append(node("text",{x:44, y:y(v)+4, "text-anchor":"end", fill:"#aebbd0", "font-size":12}, i*25 + "%"));
  }
  for (const n of [50, 60, 70, 80, 90, 99]) {
    svg.append(node("text",{x:x(n/100), y:215, "text-anchor":"middle", fill:"#aebbd0", "font-size":12}, n + "%"));
  }
  const points = Array.from({length:50}, (_,i) => {
    const t = (50+i)/100;
    return { t, ...scores(report.tickets,t) };
  });
  for (const [key, color] of [["coverage","#70a6ff"],["accuracy","#73ebc5"]]) {
    let path = "", move = true;
    for (const point of points) {
      if (point[key] === null) {move = true; continue;}
      path += (move ? "M" : "L") + x(point.t).toFixed(2) + " " + y(point[key]).toFixed(2) + " ";
      move = false;
    }
    svg.append(node("path",{d:path, fill:"none", stroke:color, "stroke-width":3}));
    if (current[key] !== null) svg.append(node("circle",{cx:x(threshold), cy:y(current[key]), r:5, fill:color, stroke:"#0c1120", "stroke-width":2}));
  }
  svg.append(node("line",{x1:x(threshold),x2:x(threshold),y1:20,y2:193,stroke:"#e2d6ac","stroke-dasharray":"4 5",opacity:.78}));
}
function validationBudget() {
  const budget = Number($("review-budget").value);
  const miss = Number($("miss-cost").value);
  const manual = Number($("review-cost").value);
  const cost = row => miss * row.urgent_misses + 2 * row.false_urgent + manual * row.review;
  const sweep = report.validation_sweep;
  costChoice = sweep.filter(row => 100 * row.review <= budget * row.eligible)
    .reduce((best, row) => best === null || cost(row) < cost(best) ? row : best, null);
  write("budget-value", budget + "%");
  write("miss-cost-value", miss + " pts");
  write("review-cost-value", manual + (manual === 1 ? " pt" : " pts"));
  write("cost-cutoff", Math.round(costChoice.threshold * 100) + "%");
  write("cost-result", cost(costChoice) + " cost points vs " + cost(sweep[0]) +
    " with auto-route all. " + costChoice.review + " of " + costChoice.eligible +
    " validation tickets would be reviewed; " + costChoice.urgent_misses + " urgent misses remain among automatic decisions.");
}
function renderAudit() {
  const list = $("audit-list");
  list.replaceChildren();
  write("audit-count", reviews.size + " recorded");
  if (!reviews.size) {
    list.append(element("li", "No decisions yet. Pick Human review in the queue and make one routing call."));
    return;
  }
  const rows = Array.from(reviews.values()).sort((a,b) => b.recorded_at.localeCompare(a.recorded_at));
  for (const row of rows) {
    const entry = element("li");
    entry.append(element("strong", row.ticket + " · " + (row.prediction === row.decision ? "Accepted" : "Overrode") + " → " + label(row.decision)),
      element("small", "Model: " + label(row.prediction) + " at " + pct(row.confidence) + " · " + row.threshold + "% cutoff · " + new Date(row.recorded_at).toLocaleString()));
    if (row.note) entry.append(element("span", row.note));
    list.append(entry);
  }
}
async function saveReview(ticket, threshold, decision, note, action) {
  if (reviewPending) return;
  reviewPending = true;
  action.disabled = true;
  write("review-status", "Recording review…");
  try {
    let data;
    if (auditMode === "browser-session") {
      if (reviews.has(ticket.id)) throw Error("This ticket already has a recorded review.");
      data = {ticket: ticket.id, prediction: ticket.prediction, confidence: ticket.confidence,
        threshold: Math.round(threshold * 100), decision, note: note.trim(), recorded_at: new Date().toISOString()};
    } else {
      const response = await fetch("/api/reviews", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ticket: ticket.id, threshold: Math.round(threshold * 100), decision, note})});
      data = await response.json();
      if (!response.ok) throw Error(data.error || "Couldn’t record this decision.");
    }
    reviews.set(data.ticket, data);
    if (auditMode === "browser-session") { saveBrowserReviews(); setAuditLabel(); }
    write("review-status", data.ticket + " recorded as " + label(data.decision) + ".");
    renderAudit();
    renderTickets(Number(thresholdInput.value) / 100);
  } catch (error) {
    write("review-status", error.message);
    action.disabled = false;
  } finally {
    reviewPending = false;
  }
}
function reviewForm(ticket, threshold) {
  const form = element("form", undefined, "review-form");
  const route = element("label", "Final route");
  const select = element("select");
  select.setAttribute("aria-label", "Final route");
  for (const value of [ticket.prediction, 1-ticket.prediction]) {
    const option = element("option", label(value) + (value === ticket.prediction ? " · accept model" : " · override model"));
    option.value = String(value);
    select.append(option);
  }
  route.append(select);
  const rationale = element("label", "Reason (required for override)");
  const note = element("input");
  note.maxLength = 160;
  note.placeholder = "e.g. failures confirmed across stores";
  rationale.append(note);
  select.addEventListener("change", () => { note.setCustomValidity(""); note.required = Number(select.value) !== ticket.prediction; });
  note.addEventListener("input", () => note.setCustomValidity(""));
  const button = element("button", "Record review");
  button.type = "submit";
  form.append(route, rationale, button);
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (Number(select.value) !== ticket.prediction && !note.value.trim()) {
      note.setCustomValidity("Enter a short reason when overriding the model.");
      note.reportValidity();
      return;
    }
    saveReview(ticket,threshold,Number(select.value),note.value,button);
  });
  return form;
}
function renderReceipt(ticket, threshold) {
  const card = $("receipt");
  card.replaceChildren();
  if (!ticket) {
    card.append(element("p","No tickets match this filter at the current threshold."));
    return;
  }
  const auto = ticket.confidence >= threshold, reviewed = reviews.get(ticket.id);
  card.append(element("p",ticket.id + " · " + ticket.area,"eyebrow"), element("h3",ticket.subject));
  card.append(element("p", ticket.reports + " report(s) · open " + ticket.age + " min · " + (ticket.blocked ? "no workaround" : "workaround available") + " · " + (ticket.multistore ? "multiple stores" : "one store")));
  const decision = element("p");
  decision.append(element("strong", auto ? "Auto-route → " + label(ticket.prediction) : "Send to human review"), document.createTextNode(" · model confidence " + pct(ticket.confidence)));
  card.append(decision, element("p","Model suggestion: " + label(ticket.prediction) +
    (auto || reviewed ? " · simulated reference: " + label(ticket.label) : " · reference hidden in the workbench until review")));
  if (reviewed) {
    card.append(element("p", "Recorded human route → " + label(reviewed.decision) + " at " + reviewed.threshold + "% cutoff" +
      (reviewed.note ? ". Reason: " + reviewed.note : ""), "reviewed-receipt"));
  }
  card.append(element("p","Largest active model contributions (log odds):"));
  const factors = element("ul");
  for (const factor of ticket.factors) factors.append(element("li", factor.name + ": " + (factor.effect >= 0 ? "+" : "") + factor.effect.toFixed(2) + (factor.effect >= 0 ? " toward urgent" : " toward standard")));
  card.append(factors);
  if (!auto && !reviewed) {
    if (auditMode === "unavailable") card.append(element("p", "Review recording is currently unavailable."));
    else card.append(reviewForm(ticket,threshold));
  }
}
function renderTickets(threshold) {
  const rows = report.tickets.filter(row => {
    const auto = row.confidence >= threshold;
    return ({all:true, review: !auto && !reviews.has(row.id), reviewed: reviews.has(row.id), auto, error: auto && row.prediction !== row.label})[filter.value];
  });
  page = Math.min(page, Math.max(0,Math.ceil(rows.length / pageSize)-1));
  const start = page * pageSize, seen = rows.slice(start,start+pageSize);
  if (!seen.some(r => r.id === selection)) selection = seen[0]?.id;
  $("ticket-list").replaceChildren();
  for (const row of seen) {
    const auto = row.confidence >= threshold, mistake = auto && row.prediction !== row.label;
    const button = element("button",undefined,"ticket-row");
    button.type = "button";
    button.dataset.ticket = row.id;
    button.setAttribute("aria-pressed",row.id === selection);
    button.append(element("strong",row.subject),
                  element("span",reviews.has(row.id) ? "Reviewed" : auto ? (mistake ? "Auto error" : "Auto-route") : "Review","pill" + (mistake && !reviews.has(row.id) ? " error-pill" : auto || reviews.has(row.id) ? "" : " review")),
                  element("span",row.id + " · " + pct(row.confidence) + " confidence","meta"));
    button.addEventListener("click",() => {
      selection = row.id;
      for (const entry of $("ticket-list").children) entry.setAttribute("aria-pressed",entry === button);
      renderReceipt(row,threshold);
    });
    $("ticket-list").append(button);
  }
  $("prev").disabled = page === 0;
  $("next").disabled = start + pageSize >= rows.length;
  write("page-summary",rows.length ? (start+1) + "–" + Math.min(start+pageSize,rows.length) + " of " + rows.length : "0 matching tickets");
  renderReceipt(seen.find(r => r.id === selection),threshold);
}
function refresh() {
  const threshold = Number(thresholdInput.value)/100;
  const current = scores(report.tickets,threshold);
  write("threshold-value",Math.round(threshold*100) + "%");
  write("coverage",pct(current.coverage));
  write("auto-count",current.auto + " of " + report.tickets.length + " test tickets");
  write("accuracy",pct(current.accuracy));
  write("auto-error",current.auto ? current.errors + " incorrect auto-routes" : "No automated tickets to score");
  write("review-count",current.review);
  write("urgent-misses",current.misses);
  refreshCurve(threshold,current);
  renderTickets(threshold);
}
const request = url => fetch(url).then(res => {
  if (!res.ok) throw Error("Couldn’t load ReviewGate data");
  return res.json();
});
Promise.all([request("/api/report"),request("/api/reviews").catch(() => ({mode:"unavailable",reviews:[]}))]).then(([data, audit]) => {
  report = data;
  auditMode = Object.hasOwn(auditLabels, audit.mode) ? audit.mode : "unavailable";
  const prior = auditMode === "browser-session" ? restoreBrowserReviews() : audit.reviews;
  reviews = new Map(prior.map(row => [row.ticket,row]));
  setAuditLabel();
  renderAudit();
  const recommended = data.recommendation;
  $("validation-preset").disabled = !recommended;
  const setThreshold = thresholdSetter = value => {thresholdInput.value = value; page = 0; selection = null; refresh();};
  $("validation-preset").addEventListener("click",() => setThreshold(Math.round(recommended.threshold*100)));
  $("baseline-preset").addEventListener("click",() => setThreshold(50));
  for (const id of ["review-budget","miss-cost","review-cost"]) $(id).addEventListener("input",validationBudget);
  $("cost-apply").addEventListener("click",() => thresholdSetter(Math.round(costChoice.threshold * 100)));
  validationBudget();
  thresholdInput.addEventListener("input",() => {page = 0; refresh();});
  filter.addEventListener("change",() => {page = 0; refresh();});
  $("prev").addEventListener("click",() => {page--; refresh();});
  $("next").addEventListener("click",() => {page++; refresh();});
  const why = recommended ? ("Validation chose " + Math.round(recommended.threshold*100) + "%: " + pct(recommended.coverage) + " validation coverage at " + pct(recommended.accuracy) + " automated accuracy. ") : "No cutoff met the validation constraints. ";
  write("policy-note",why + "The chart and tiles use test tickets only. Auto-route all scored " + pct(report.auto_all.accuracy) + " accuracy on that set.");
  write("methods","Logistic regression was trained on " + data.dataset.train + " tickets. Temperature and policy were chosen on " + data.dataset.validation + " different tickets; validation log loss went from " + data.nll_before.toFixed(3) + " to " + data.nll_after.toFixed(3) + ". The validation policy maximizes coverage subject to " + Math.round(data.validation_target*100) + "% validation accuracy and at least " + data.validation_min + " auto-routed validation tickets. " + data.dataset.test + " held-out tickets are used for the dashboard. Operating points shown after moving the slider are exploratory, not new validated policies.");
  setThreshold(recommended ? Math.round(recommended.threshold*100) : 50);
  $("lab").hidden = false;
}).catch(() => { $("error").hidden = false; });
