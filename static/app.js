"use strict";

const $ = id => document.getElementById(id);
const write = (id, value) => { $(id).textContent = value; };
const pct = value => value === null ? "—" : (value * 100).toFixed(1) + "%";
const label = value => value === 1 ? "Urgent" : "Standard";
const thresholdInput = $("threshold");
const filter = $("filter");
const pageSize = 6;
let report, selection, page = 0;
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
function renderReceipt(ticket, threshold) {
  const card = $("receipt");
  card.replaceChildren();
  if (!ticket) {
    card.append(element("p","No tickets match this filter at the current threshold."));
    return;
  }
  const auto = ticket.confidence >= threshold;
  card.append(element("p",ticket.id + " · " + ticket.area,"eyebrow"), element("h3",ticket.subject));
  card.append(element("p", ticket.reports + " report(s) · open " + ticket.age + " min · " + (ticket.blocked ? "no workaround" : "workaround available") + " · " + (ticket.multistore ? "multiple stores" : "one store")));
  const decision = element("p");
  decision.append(element("strong", auto ? "Auto-route → " + label(ticket.prediction) : "Send to human review"), document.createTextNode(" · model confidence " + pct(ticket.confidence)));
  card.append(decision, element("p","Model suggestion: " + label(ticket.prediction) + " · simulated reference: " + label(ticket.label)));
  card.append(element("p","Largest active model contributions (log odds):"));
  const factors = element("ul");
  for (const factor of ticket.factors) factors.append(element("li", factor.name + ": " + (factor.effect >= 0 ? "+" : "") + factor.effect.toFixed(2) + (factor.effect >= 0 ? " toward urgent" : " toward standard")));
  card.append(factors);
}
function renderTickets(threshold) {
  const rows = report.tickets.filter(row => {
    const auto = row.confidence >= threshold;
    return ({all:true, review: !auto, auto, error: auto && row.prediction !== row.label})[filter.value];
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
                  element("span",auto ? (mistake ? "Auto error" : "Auto-route") : "Review","pill" + (mistake ? " error-pill" : auto ? "" : " review")),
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
fetch("/api/report").then(res => {
  if (!res.ok) throw Error("No report");
  return res.json();
}).then(data => {
  report = data;
  const recommended = data.recommendation;
  $("validation-preset").disabled = !recommended;
  const setThreshold = value => {thresholdInput.value = value; page = 0; selection = null; refresh();};
  $("validation-preset").addEventListener("click",() => setThreshold(Math.round(recommended.threshold*100)));
  $("baseline-preset").addEventListener("click",() => setThreshold(50));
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
