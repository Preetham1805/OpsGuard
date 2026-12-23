"use strict";

const content = document.querySelector("#content");
const modal = document.querySelector("#modal");
const form = document.querySelector("#modal-form");
const toast = document.querySelector("#toast");
const pages = { overview: "Overview", hosts: "Hosts", logs: "Event logs", alerts: "Incidents", rules: "Alert rules" };
const severities = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"];
const colors = { DEBUG: "#a3afc1", INFO: "#6488e6", WARNING: "#e7ad5e", ERROR: "#e47c88", CRITICAL: "#bd4253" };
let data = {};
let page = "overview";
let filters = { q: "", severity: "", host_id: "", offset: 0 };
let alertFilter = "all";
let renderId = 0, toastTimer, saveAction;

const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt = val => Number(val ?? 0).toLocaleString();
const time = iso => iso ? new Date(iso).toLocaleString([], {month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"}) : "No events";
const label = s => String(s).replaceAll("_", " ");
const tag = s => `<span class="tag ${esc(String(s).toLowerCase())}">${esc(label(s).toUpperCase())}</span>`;
const btn = (label, action, cls="secondary", attrs="") => `<button class="button ${cls}" data-action="${action}" ${attrs} type="button">${esc(label)}</button>`;
const empty = text => `<div class="empty">${esc(text)}</div>`;
const pageHead = (title, desc, actions="") => `<div class="page-head"><div><h1>${title}</h1><p>${desc}</p></div><div class="actions">${actions}</div></div>`;
const cardHead = (title, desc="", extra="") => `<div class="card-head"><div><h2>${title}</h2>${desc ? `<p>${desc}</p>` : ""}</div>${extra}</div>`;
const table = (heads, body) => `<div class="table-wrap"><table><thead><tr>${heads.map(h=>`<th scope="col">${esc(h)}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>`;
const options = (values, selected="") => values.map(v => `<option value="${esc(v)}" ${String(v)===String(selected)?"selected":""}>${esc(v)}</option>`).join("");

async function api(path, method="GET", body) {
  const response = await fetch(path, {method, headers: {"Content-Type":"application/json"}, ...(body === undefined ? {} : {body: JSON.stringify(body)})});
  const result = await response.json().catch(() => ({}));
  if(!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
  return result;
}

function notice(message, error=false) {
  toast.textContent = message;
  toast.className = "visible" + (error ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {toast.className = "";}, 4200);
}

function currentPage() {
  const hash = location.hash.slice(1);
  return Object.hasOwn(pages, hash) ? hash : "overview";
}

async function load({loading=false}={}) {
  page = currentPage();
  const thisPage = page, id = ++renderId;
  document.querySelector("#breadcrumb").textContent = pages[page];
  document.title = `OpsGuard | ${pages[page]}`;
  document.querySelectorAll("nav a[data-page]").forEach(a => {
    const active = a.dataset.page === page;
    a.classList.toggle("active", active);
    if(active) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  if(loading) content.innerHTML = empty("Loading " + pages[page].toLowerCase() + "…");
  try {
    const [dashboard, hostData, alertData] = await Promise.all([api("/api/dashboard"),api("/api/hosts"),api("/api/alerts")]);
    let logs, rules;
    if(thisPage === "logs") {
      const query = new URLSearchParams({...filters, limit:50});
      logs = await api("/api/logs?" + query);
    }
    if(thisPage === "rules") rules = await api("/api/rules");
    if(id !== renderId) return;
    data = { dashboard, hosts:hostData.items, alerts:alertData.items, logs, rules:rules?.items || [] };
    document.querySelector("#nav-count").textContent = dashboard.totals.active_alerts;
    document.querySelector("#last-sync").textContent = "Updated " + new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"});
    const renders = { overview, hosts:hostsPage, logs:logsPage, alerts:alertsPage, rules:rulesPage };
    content.innerHTML = renders[thisPage]();
  } catch (err) {
    if(id !== renderId) return;
    content.innerHTML = `<div class="card"><div class="empty">${esc(err.message)}<br>${btn("Try again","refresh","secondary")}</div></div>`;
    document.querySelector("#last-sync").textContent = "Connection error";
  }
}

function kpi(title,value,note,symbol,cls="") {
  return `<div class="card kpi"><div class="kpi-label">${title}<span aria-hidden="true" class="kpi-symbol ${cls}">${symbol}</span></div><div class="kpi-value">${value}</div><div class="kpi-note">${note}</div></div>`;
}

function chart(series) {
  const max = Math.max(4, Math.ceil(Math.max(...series.map(x=>x.total))/4)*4);
  const ticks = [max, max*.75, max*.5,max*.25,0];
  const bars = series.map(x=>`<div class="bar" style="height:${x.total ? Math.max(1,100*x.total/max) : 0}%" title="${esc(time(x.hour))}: ${x.total} events, ${x.errors} errors"><i style="height:${x.total?100*x.errors/x.total:0}%"></i></div>`).join("");
  return `<div class="chart-wrap"><div class="chart" aria-label="Hourly event counts over the latest 24 hourly buckets"><div class="chart-axis">${ticks.map(v=>`<span>${fmt(v)}</span>`).join("")}</div><div class="chart-plot">${bars}</div></div><div class="chart-labels">${[0,6,12,18,23].map(i=>`<span>${new Date(series[i].hour).toLocaleTimeString([],{hour:"numeric"})}</span>`).join("")}</div></div>`;
}

function progress(value) {
  if(value === null || value === undefined) return '<span class="muted">No sample</span>';
  const numeric = Number(value);
  const cls = numeric>=90?"critical":numeric>=75?"high":"";
  return `<div class="progress"><span><i class="${cls}" style="width:${numeric}%"></i></span>${numeric.toFixed(0)}%</div>`;
}

function hostTable(items, preview=false) {
  return items.length ? table(
    preview ? ["Host","Status","CPU","Memory"] : ["Hostname","IP address","Environment","Status","CPU","Memory","Disk","Last event"],
    items.map(h => `<tr><td><strong>${esc(h.hostname)}</strong>${preview?"":`<div class="muted">ID: ${h.id}</div>`}</td>${preview?"":`<td>${esc(h.ip_address || "Not set")}</td><td>${esc(h.environment)}</td>`}<td>${tag(h.status)}</td><td>${progress(h.cpu)}</td><td>${progress(h.memory)}</td>${preview?"":`<td>${progress(h.disk)}</td><td>${esc(time(h.last_seen))}</td>`}</tr>`).join("")
  ) : empty("No hosts registered.");
}

function incidentTable(items, preview=false) {
  if(!items.length) return empty("No incidents match this view.");
  return table(preview?["Incident","Host","Status"]:["Incident / trigger","Host","Severity","Events","Created","Status","Actions"], items.map(a=>`<tr><td class="wrap"><strong>${esc(a.rule_name)}</strong>${preview?"":`<div class="muted">${esc(a.trigger_message)}</div>`}</td><td>${esc(a.hostname)}</td>${preview?"":`<td>${tag(a.severity)}</td><td>${fmt(a.log_count)}</td><td>${esc(time(a.created_at))}</td>`}<td>${tag(a.status)}</td>${preview?"":`<td>${a.status==="open"?btn("Acknowledge","ack","secondary small",`data-id="${a.id}"`):""} ${a.status!=="resolved"?btn("Resolve","resolve","secondary small",`data-id="${a.id}"`):""} ${btn("History","history","secondary small",`data-id="${a.id}"`)}</td>`}</tr>`).join(""));
}

function overview() {
  const d = data.dashboard, t = d.totals;
  const banner = t.total_hosts === 0 ? `<div class="banner"><div><strong>Start with a sample environment</strong>Load fictional hosts and monitoring events to explore the console.</div>${btn("Load demo data","seed","primary")}</div>`:"";
  const total = Object.values(d.severities).reduce((a,b)=>a+b,0);
  const distribution = severities.slice().reverse().map(s=>`<div class="severity-line"><span class="severity-label">${s}</span><div class="severity-track"><div class="severity-fill" style="width:${total?d.severities[s]*100/total:0}%;background:${colors[s]}"></div></div><span class="severity-num">${fmt(d.severities[s])}</span></div>`).join("");
  return pageHead("Infrastructure overview","Monitor host activity, incoming events, and active incidents.",btn("+ Ingest event","log","primary")) + banner +
    `<div class="kpis">
      ${kpi("Hosts online", `${fmt(t.online_hosts)}<span class="muted"> / ${fmt(t.total_hosts)}</span>`, "Event received in last 15 min", "▤")}
      ${kpi("Events · 24h",fmt(t.logs_24h),"All severity levels","▥")}
      ${kpi("Active incidents",fmt(t.active_alerts),"Open or acknowledged","◇","orange")}
      ${kpi("Error rate · 24h",`${t.error_rate}%`,`${fmt(t.errors_24h)} errors and critical events`,"!","red")}
    </div>
    <div class="grid-two">
      <section class="card">${cardHead("Event activity","Latest 24 hourly buckets",'<div class="legend"><span><i style="background:#90aaf1"></i>Events</span><span><i style="background:#ee9199"></i>Errors</span></div>')}${chart(d.series)}</section>
      <section class="card">${cardHead("Severity breakdown","Rolling last 24 hours")}<div class="severity-body">${distribution}</div></section>
    </div>
    <div class="grid-two">
      <section class="card hosts-preview">${cardHead("Host status","Latest reported metrics",'<a href="#hosts">All hosts →</a>')}${hostTable(data.hosts.slice(0,5),true)}</section>
      <section class="card">${cardHead("Active incidents","Needs attention",'<a href="#alerts">View all →</a>')}${incidentTable(data.alerts.filter(a=>a.status!=="resolved").slice(0,4),true)}</section>
    </div>`;
}

function hostsPage() {
  return pageHead("Hosts","Register infrastructure and inspect the last reported metrics.",btn("+ Add host","host","primary")+btn("Record metrics","metric")) +
    `<div class="card">${cardHead("Registered hosts",`${data.hosts.length} total · Status reflects recent events, not network reachability`)}${hostTable(data.hosts)}</div>`;
}

function logsPage() {
  const logData = data.logs;
  const items = logData.items;
  const hostOptions = data.hosts.map(h=>`<option value="${h.id}" ${String(h.id)===filters.host_id?"selected":""}>${esc(h.hostname)}</option>`).join("");
  const query = `<form class="filters" id="log-filter"><input type="search" name="q" aria-label="Search message or source" placeholder="Search message or source" value="${esc(filters.q)}"><select name="severity" aria-label="Filter severity"><option value="">All severities</option>${options(severities,filters.severity)}</select><select name="host_id" aria-label="Filter host"><option value="">All hosts</option>${hostOptions}</select><button type="submit" class="button primary">Filter</button>${btn("Clear","clear-filters")}</form>`;
  const logTable = items.length ? table(["Timestamp","Severity","Host","Source","Message"], items.map(l=>`<tr><td>${esc(time(l.created_at))}</td><td>${tag(l.severity)}</td><td><strong>${esc(l.hostname)}</strong></td><td>${esc(l.source)}</td><td class="wrap">${esc(l.message)}</td></tr>`).join("")) : empty("No matching events found.");
  return pageHead("Event logs","Search and inspect the events reported by monitored hosts.",btn("+ Ingest event","log","primary"))+
    `<div class="card">${query}${logTable}<div class="pager"><span class="muted">${logData.total?fmt(logData.offset+1):0}–${fmt(Math.min(logData.offset+logData.limit,logData.total))} of ${fmt(logData.total)} events</span><div>${btn("Previous","prev","secondary small",logData.offset===0?"disabled":"")}${btn("Next","next","secondary small",logData.offset+logData.limit>=logData.total?"disabled":"")}</div></div></div>`;
}

function alertsPage() {
  const visible = data.alerts.filter(a=>alertFilter==="all" || a.status===alertFilter || (alertFilter==="active"&&a.status!=="resolved"));
  return pageHead("Incidents","Track and resolve alerts created by your event rules.")+
    `<div class="card"><div class="filters"><label for="alert-filter" class="muted">Status</label><select id="alert-filter">${options(["all","active","open","acknowledged","resolved"],alertFilter)}</select><span class="muted">${visible.length} shown · Latest 250 incidents, active first</span></div>${incidentTable(visible)}</div>`;
}

function rulesPage() {
  const body = data.rules.length ? table(["Rule","Severity","Message contains","Threshold","Window","Status","Action"],data.rules.map(r=>`<tr><td><strong>${esc(r.name)}</strong></td><td>${tag(r.severity)}</td><td class="wrap">${esc(r.pattern||"Any message")}</td><td>${r.threshold} events</td><td>${r.window_minutes} min</td><td>${tag(r.enabled?"enabled":"disabled")}</td><td>${btn(r.enabled?"Disable":"Enable","toggle-rule","secondary small",`data-id="${r.id}" data-enabled="${r.enabled}`)} </td></tr>`).join("")) : empty("No rules configured. Create a rule to generate incidents from incoming events.");
  return pageHead("Alert rules","Define per-host event thresholds to automatically detect recurring issues.",btn("+ Create rule","rule","primary")) + `<div class="card">${cardHead("Configured rules","Rules match one exact severity and optional case-insensitive message text.")}${body}</div>`;
}

function showModal(title, description, fields, submitText, action) {
  document.querySelector("#modal-title").textContent = title;
  document.querySelector("#modal-description").textContent = description;
  document.querySelector("#modal-fields").innerHTML = fields;
  document.querySelector("#form-error").textContent = "";
  document.querySelector("#submit-modal").textContent = submitText || "Save";
  document.querySelector("#submit-modal").hidden = !action;
  document.querySelector("#cancel-modal").textContent = action ? "Cancel" : "Close";
  saveAction = action;
  modal.showModal();
}

const field = (label, input, hint="") => `<label>${label}${input}${hint?`<small>${hint}</small>`:""}</label>`;
const hostSelect = () => field("Host",`<select name="host_id" required>${data.hosts.map(h=>`<option value="${h.id}">${esc(h.hostname)}</option>`).join("")}</select>`);
const severityField = () => field("Severity",`<select name="severity">${options(severities,"INFO")}</select>`);

function dialogFor(action) {
  if(action === "host") {
    showModal("Register a host","Add a host to your monitoring inventory.",
      field("Hostname",'<input name="hostname" required maxlength="80" placeholder="api-server-01">')+
      field("IP address (optional)",'<input name="ip_address" maxlength="45" placeholder="192.0.2.10">')+
      field("Environment",`<select name="environment">${options(["production","staging","development"])}</select>`),
      "Add host", async d=>{await api("/api/hosts","POST",d); return "Host added.";});
  } else if(action === "log") {
    if(!data.hosts.length) {notice("Register a host or load demo data first.",true);return;}
    showModal("Ingest event","Submit an event manually. Matching rules will be evaluated.",
      hostSelect()+severityField()+field("Source",'<input name="source" required maxlength="80" placeholder="application">')+
      field("Message",'<textarea name="message" required maxlength="2000" placeholder="Describe the event"></textarea>'),
      "Submit event", async d=>{d.host_id=Number(d.host_id);const r=await api("/api/logs","POST",d);return r.alert_ids.length?`Event recorded. ${r.alert_ids.length} new incident(s).`:"Event recorded.";});
  } else if(action === "metric") {
    if(!data.hosts.length) {notice("Register a host first.",true);return;}
    showModal("Record host metrics","Submit CPU, memory, and disk utilization percentages.",
      hostSelect()+["cpu","memory","disk"].map(k=>field(k.toUpperCase() + " (%)",`<input name="${k}" type="number" min="0" max="100" step="0.1" required placeholder="45">`)).join(""),
      "Record metrics",async d=>{["host_id","cpu","memory","disk"].forEach(k=>d[k]=Number(d[k]));await api("/api/metrics","POST",d);return "Metrics recorded.";});
  } else if(action === "rule") {
    showModal("Create alert rule","New matching events will be counted within the rule window.",
      field("Rule name",'<input name="name" required maxlength="80" placeholder="Repeated login errors">')+
      severityField()+field("Message contains (optional)",'<input name="pattern" maxlength="200" placeholder="connection timeout">',"Leave empty to match any message.")+
      field("Threshold (events)",'<input name="threshold" type="number" min="1" max="1000" required value="3">')+
      field("Time window (minutes)",'<input name="window_minutes" type="number" min="1" max="1440" required value="10">'),
      "Create rule",async d=>{d.threshold=Number(d.threshold);d.window_minutes=Number(d.window_minutes);await api("/api/rules","POST",d);return "Alert rule created.";});
  }
}

content.addEventListener("click",async e=>{
  const button = e.target.closest("button[data-action]");
  if(!button || button.disabled) return;
  const a = button.dataset.action;
  if(["host","log","metric","rule"].includes(a)) {dialogFor(a);return;}
  if(a==="refresh") {await load({loading:true});return;}
  if(a==="clear-filters") {filters={q:"",severity:"",host_id:"",offset:0};await load();return;}
  if(a==="prev"||a==="next") {filters.offset=Math.max(0,filters.offset+(a==="prev"?-50:50));await load();return;}
  button.disabled=true;
  try {
    if(a==="seed") {const r=await api("/api/demo/seed","POST",{});notice(r.message);}
    else if(a==="ack"||a==="resolve") {
      await api("/api/alerts/"+button.dataset.id,"PATCH",{status:a==="ack"?"acknowledged":"resolved"});
      notice(a==="ack"?"Incident acknowledged.":"Incident resolved.");
    } else if(a==="toggle-rule") {
      await api("/api/rules/"+button.dataset.id,"PATCH",{enabled:button.dataset.enabled==="0"});
      notice("Rule updated.");
    } else if(a==="history") {
      const r=await api("/api/alerts/"+button.dataset.id+"/history");
      const details = r.items.map(h=>`<div>${tag(h.new_status)} <span class="muted">${esc(time(h.changed_at))}</span></div>`).join("");
      showModal("Incident history","Recorded status changes in chronological order.",details,"",null);
      return;
    }
    await load();
  } catch(err) {notice(err.message,true);}
  finally {button.disabled=false;}
});
content.addEventListener("submit",e=>{
  if(e.target.id!=="log-filter") return;
  e.preventDefault(); filters={...Object.fromEntries(new FormData(e.target)),offset:0};load();
});
content.addEventListener("change",e=>{
  if(e.target.id==="alert-filter") {alertFilter=e.target.value;content.innerHTML=alertsPage();}
});
form.addEventListener("submit",async e=>{
  e.preventDefault();
  if(!saveAction) return;
  const button = document.querySelector("#submit-modal");
  button.disabled=true;
  document.querySelector("#form-error").textContent="";
  try {
    const result = await saveAction(Object.fromEntries(new FormData(form)));
    modal.close();notice(result);await load();
  } catch(err) {document.querySelector("#form-error").textContent=err.message;}
  finally {button.disabled=false;}
});
document.querySelector("#close-modal").addEventListener("click",()=>modal.close());
document.querySelector("#cancel-modal").addEventListener("click",()=>modal.close());
document.querySelector("#refresh").addEventListener("click",()=>load({loading:true}));
window.addEventListener("hashchange",()=>load({loading:true}));
load({loading:true});

// Keep the overview and host inventory fresh without interrupting open forms.
setInterval(() => { if (!document.hidden && !modal.open && ["overview", "hosts"].includes(currentPage())) load(); }, 30000);
