"use strict";
const $ = (id) => document.getElementById(id);
const NAMES = { os: "Router software", python: "Halo's Python parts", kernel: "Traffic-control support",
  tools: "Network tools", wan: "Internet port", lan: "Home network", memory: "Free memory",
  offload: "Flow offloading", sqm: "Other QoS (SQM)" };
const PILL = { ok: "Passed", warning: "Will be handled", error: "Needs attention" };

async function api(path, body) {
  const opts = { credentials: "same-origin", cache: "no-store" };
  if (body !== undefined) Object.assign(opts, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const r = await fetch(path, opts);
  if (r.status === 401) { window.location.replace("/login"); throw new Error("login"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "HTTP " + r.status);
  return data;
}

function show(n) {
  document.querySelectorAll("section[data-step]").forEach((s) => { s.hidden = s.dataset.step !== String(n); });
  document.querySelectorAll(".steps li").forEach((li, i) => li.classList.toggle("on", i < n));
}

function row(c) {
  const li = document.createElement("li");
  const name = document.createElement("span"); name.className = "name"; name.textContent = NAMES[c.id] || c.id;
  const kind = c.ok ? "ok" : c.severity;
  const pill = document.createElement("span"); pill.className = "pill " + kind; pill.textContent = PILL[kind] || kind;
  const detail = document.createElement("span"); detail.className = "detail";
  detail.textContent = c.ok ? c.detail : c.detail + (c.fix_hint ? ". " + c.fix_hint : "");
  li.append(name, pill, detail);
  return li;
}

async function stepOne() {
  const st = await api("/v1/router/status");
  const list = $("checks"); list.replaceChildren(...st.doctor.checks.map(row));
  $("to2").disabled = st.doctor.verdict !== "READY";
  if (st.config) { $("dl").value = st.config.plan_dl; $("ul").value = st.config.plan_ul; }
  if (st.lan_address) $("address").textContent = "http://halo.lan:" + (st.config.api_port || 8080) + "  or  http://" + st.lan_address + ":" + (st.config.api_port || 8080);
  if (st.status && st.status.running) { show(4); waitRunning(); }
}

async function stepThree() {
  const plan = await api("/v1/router/plan");
  $("changes").replaceChildren(...plan.changes.map((t) => { const li = document.createElement("li"); li.textContent = t; return li; }));
  show(3);
}

function speed(id) {
  const v = Number($(id).value);
  return Number.isInteger(v) && v >= 1 && v <= 1000 ? v : null;
}

async function waitRunning() {
  for (let i = 0; i < 60; i++) {
    const st = await api("/v1/router/status");
    if (st.status && st.status.running) { $("waiting").hidden = true; $("ready").hidden = false; return; }
    if (st.status && st.status.last_error && !st.status.enabled) break;
    if (st.status && st.status.last_error) $("wait-text").textContent = "Still working: " + st.status.last_error;
    await new Promise((r) => setTimeout(r, 2000));
  }
  const e = $("run-error"); e.textContent = "Halo did not start. Your network was left as it was. Open Status > System Log for lines tagged halo."; e.classList.add("show");
}

$("to2").addEventListener("click", () => show(2));
$("to3").addEventListener("click", () => {
  if (speed("dl") === null || speed("ul") === null) { alert("Enter whole numbers from 1 to 1000."); return; }
  stepThree().catch(() => {});
});
$("approve").addEventListener("change", (e) => { $("enable").disabled = !e.target.checked; });
document.querySelectorAll("[data-back]").forEach((b) => b.addEventListener("click", () => show(Number(b.dataset.back))));
$("enable").addEventListener("click", async () => {
  const err = $("enable-error"); err.classList.remove("show");
  try {
    await api("/v1/router/enable", { plan_dl: speed("dl"), plan_ul: speed("ul"), mode: "halo", approve: $("approve").checked });
    show(4); waitRunning();
  } catch (e) { if (e.message !== "login") { err.textContent = "Could not turn Halo on: " + e.message; err.classList.add("show"); } }
});
show(1);
stepOne().catch((e) => { if (e.message !== "login") $("checks").replaceChildren(row({ id: "error", ok: false, severity: "error", detail: e.message })); });
