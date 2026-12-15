"use strict";

(function () {
  const FALLBACK_DASHBOARD_URL = "http://10.43.0.1:8080/ui/#/dashboard/gateway";
  const CHECK_LABELS = {
    os: "Operating system",
    kernel_modules: "Kernel traffic-control modules",
    commands: "Required system tools",
    network_manager: "NetworkManager",
    uplink: "Internet connection (Wi-Fi)",
    radio_ap: "Wi-Fi card can host a network",
    ethernet: "Ethernet port",
    python_runtime: "Halo runtime",
    virtualization: "Physical machine or VM",
  };

  // doctor details are key=value strings; show the uplink in words
  function friendlyDetail(id, detail) {
    if (id !== "uplink") return detail;
    const kv = Object.fromEntries(detail.split(",").map((p) => p.trim().split("=")).filter((p) => p.length === 2));
    if (!kv.if) return detail;
    const kind = kv.kind === "ethernet" ? "Ethernet" : "Wi-Fi";
    return kv.ssid ? `${kind} ${kv.if}, connected to "${kv.ssid}"` : `${kind} ${kv.if}`;
  }
  const token = new URLSearchParams(window.location.search).get("t") || "";

  let currentStep = 1;
  let doctorReport = null;
  let planData = null;
  let pollTimer = null;

  const byId = (id) => document.getElementById(id);

  function setVisible(el, visible) {
    if (!el) return;
    el.classList.toggle("is-hidden", !visible);
  }

  async function apiFetch(path, options) {
    const opts = Object.assign({}, options || {});
    const headers = Object.assign({ "X-Halo-Setup-Token": token }, opts.headers || {});
    if ((opts.method || "GET").toUpperCase() === "POST") {
      headers["Content-Type"] = "application/json";
    }
    opts.headers = headers;
    const resp = await fetch(path, opts);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.detail || `Request failed (${resp.status})`);
    }
    return data;
  }

  function showStep(step) {
    currentStep = step;
    byId("step-counter").textContent = `Step ${step} of 5`;
    for (let i = 1; i <= 5; i += 1) {
      setVisible(byId(`step-${i}`), i === step);
    }
    document.querySelectorAll("#stepper .stepper-item").forEach((item) => {
      const n = Number(item.getAttribute("data-step"));
      item.classList.toggle("is-active", n === step);
      item.classList.toggle("is-done", n < step);
    });
  }

  function renderDoctor(report) {
    doctorReport = report;
    const verdict = report.verdict || "NOT_READY";
    const badge = byId("verdict-badge");
    const title = byId("verdict-title");
    const desc = byId("verdict-desc");
    badge.textContent = { LIVE_CAPABLE: "Ready", DEMO_ONLY: "Demo only" }[verdict] || "Not ready";
    badge.title = verdict;
    badge.className = "badge";

    if (verdict === "LIVE_CAPABLE") {
      badge.classList.add("badge-pass");
      title.textContent = "This laptop can run Halo Gateway.";
      desc.textContent = "Every required check passed. Continue to choose your internet connection.";
    } else if (verdict === "DEMO_ONLY") {
      badge.classList.add("badge-warn");
      title.textContent = "This laptop can run Demo Mode, but not the live gateway.";
      desc.textContent = "The traffic tools are installed, but the Wi-Fi card cannot host a network while staying online, or there is no internet connection.";
    } else {
      badge.classList.add("badge-fail");
      title.textContent = "This laptop isn't ready yet.";
      desc.textContent = "Some required checks failed. Fix the items below, then press Check again.";
    }

    setVisible(byId("demo-callout"), verdict === "DEMO_ONLY");
    const demoHintEl = byId("verdict-demo-hint");
    if (demoHintEl) {
      const demoHint = report.demo_hint || "";
      demoHintEl.textContent = demoHint;
      setVisible(demoHintEl, Boolean(demoHint) && verdict !== "LIVE_CAPABLE");
    }

    const checks = Array.isArray(report.checks) ? report.checks : [];
    const tbody = byId("checks-tbody");
    tbody.replaceChildren();
    const hints = [];

    for (const check of checks) {
      const tr = document.createElement("tr");
      const rawId = check.id || "";
      const label = CHECK_LABELS[rawId] || rawId;

      const tdId = document.createElement("td");
      tdId.textContent = label;
      if (rawId) {
        tdId.title = rawId;
      }
      tr.appendChild(tdId);

      const tdStatus = document.createElement("td");
      const statusBadge = document.createElement("span");
      statusBadge.className = "badge";
      if (check.ok) {
        statusBadge.classList.add("badge-pass");
        statusBadge.textContent = "Passed";
      } else if (check.severity === "required") {
        statusBadge.classList.add("badge-fail");
        statusBadge.textContent = "Failed";
      } else {
        statusBadge.classList.add("badge-warn");
        statusBadge.textContent = "Optional";
      }
      tdStatus.appendChild(statusBadge);
      tr.appendChild(tdStatus);

      const tdDetail = document.createElement("td");
      tdDetail.textContent = friendlyDetail(rawId, check.detail || "");
      tr.appendChild(tdDetail);

      const tdHint = document.createElement("td");
      tdHint.textContent = check.ok ? "—" : (check.fix_hint || "—");
      tr.appendChild(tdHint);

      tbody.appendChild(tr);

      if (!check.ok && check.fix_hint) {
        hints.push(`${label}: ${check.fix_hint}`);
      }
    }

    const hintsBox = byId("fix-hints-box");
    const hintsList = byId("fix-hints-list");
    hintsList.replaceChildren();
    for (const hint of hints) {
      const li = document.createElement("li");
      li.textContent = hint;
      hintsList.appendChild(li);
    }
    setVisible(hintsBox, hints.length > 0 && verdict !== "LIVE_CAPABLE");

    byId("step1-next").disabled = verdict !== "LIVE_CAPABLE";
  }

  function renderPlan(plan) {
    planData = plan;
    const uplink = plan.uplink || {};
    const kind = uplink.kind || "wifi";
    const iface = uplink.interface || "unknown";
    const ssid = uplink.ssid || "<not connected>";
    const eth = plan.ethernet || {};
    const ethOption = byId("eth-option");
    const ethRadio = byId("uplink-ethernet");
    const wifiOption = byId("wifi-option");
    const wifiRadio = byId("uplink-wifi");

    if (kind === "ethernet") {
      byId("uplink-step-hint").textContent = "Your laptop uses its wired Ethernet connection for internet access and opens a temporary Wi-Fi hotspot (HALO-Walk-WiFi) on the Wi-Fi radio.";
      byId("eth-title").textContent = "Ethernet (detected)";
      byId("eth-uplink-detail").textContent = `Interface ${iface} (wired link active, IPv4 default route and DNS verified)`;
      ethRadio.disabled = false;
      ethRadio.checked = true;
      wifiRadio.checked = false;
      ethOption.classList.remove("is-disabled");
      ethOption.classList.add("is-selected");
      wifiOption.classList.remove("is-selected");
      setVisible(ethOption, true);
      byId("wifi-title").textContent = "Wi-Fi";
      byId("wifi-uplink-detail").textContent = "Use the Wi-Fi station interface as the uplink instead (requires a connected Wi-Fi uplink).";
    } else {
      byId("uplink-step-hint").textContent = "Your laptop stays connected to your existing Wi-Fi network for internet access and opens a temporary hotspot (HALO-Walk-WiFi) for the phones or laptops you want to shape.";
      byId("wifi-title").textContent = "Wi-Fi (detected)";
      byId("wifi-uplink-detail").textContent = `Interface ${iface} connected to "${ssid}"`;
      wifiRadio.checked = true;
      ethRadio.checked = false;
      ethRadio.disabled = true;
      wifiOption.classList.add("is-selected");
      ethOption.classList.remove("is-selected");
      ethOption.classList.add("is-disabled");
      if (eth.present) {
        byId("eth-title").textContent = "Ethernet (not active default route)";
        byId("eth-uplink-detail").textContent = eth.detail || "Detected Ethernet adapter";
        setVisible(ethOption, true);
      } else {
        setVisible(ethOption, false);
      }
    }

    const defaults = plan.defaults || {};
    if (defaults.rate && currentStep === 1) {
      byId("rate-input").value = String(defaults.rate);
    }
    if (defaults.mode === "static" && currentStep === 1) {
      byId("mode-static").checked = true;
    } else if (currentStep === 1) {
      byId("mode-halo").checked = true;
    }

    const list = byId("change-list");
    list.replaceChildren();
    for (const item of (plan.changes || [])) {
      const li = document.createElement("li");
      li.textContent = item;
      list.appendChild(li);
    }
  }

  function selectedRate() {
    const raw = byId("rate-input").value.trim();
    if (!/^\d+$/.test(raw)) return null;
    const n = Number(raw);
    if (!Number.isInteger(n) || n < 1 || n > 1000) return null;
    return n;
  }

  function selectedMode() {
    return byId("mode-static").checked ? "static" : "halo";
  }

  function selectedUplink() {
    return byId("uplink-ethernet").checked ? "ethernet" : "wifi";
  }

  function updateSummary() {
    const uplink = (planData && planData.uplink) || {};
    const kind = selectedUplink();
    const iface = uplink.interface || (kind === "ethernet" ? "ethernet" : "wlo1");
    if (kind === "ethernet") {
      byId("summary-uplink").textContent = uplink.kind === "ethernet" ? `Ethernet (${iface})` : "Ethernet";
    } else {
      const ssid = uplink.ssid ? ` (${uplink.ssid})` : "";
      byId("summary-uplink").textContent = uplink.kind === "wifi" ? `Wi-Fi (${iface}${ssid})` : "Wi-Fi";
    }
    const rate = selectedRate() || 100;
    byId("summary-rate").textContent = `${rate} Mbit/s`;
    byId("summary-mode").textContent = selectedMode() === "static" ? "Static CAKE (baseline)" : "HALO";
  }

  async function refreshChecks() {
    const errBox = byId("doctor-error");
    setVisible(errBox, false);
    byId("recheck-btn").disabled = true;
    try {
      const [report, plan] = await Promise.all([
        apiFetch("/api/doctor"),
        apiFetch("/api/plan"),
      ]);
      renderDoctor(report);
      renderPlan(plan);
    } catch (err) {
      errBox.textContent = err.message;
      setVisible(errBox, true);
    } finally {
      byId("recheck-btn").disabled = false;
    }
  }

  function renderProgress(data) {
    const state = data.state || "idle";
    if (state === "starting") {
      setVisible(byId("starting-panel"), true);
      setVisible(byId("ready-panel"), false);
      setVisible(byId("failed-panel"), false);
      return false;
    }
    if (state === "ready") {
      setVisible(byId("starting-panel"), false);
      setVisible(byId("ready-panel"), true);
      setVisible(byId("failed-panel"), false);
      const readyLine = byId("ready-line");
      if (data.ready_line) {
        readyLine.textContent = data.ready_line;
      }
      setVisible(readyLine, Boolean(data.ready_line));
      setVisible(byId("ready-log"), Boolean(data.ready_line));
      byId("dashboard-link").href = data.dashboard_url || FALLBACK_DASHBOARD_URL;
      return true;
    }
    if (state === "failed") {
      setVisible(byId("starting-panel"), false);
      setVisible(byId("ready-panel"), false);
      setVisible(byId("failed-panel"), true);
      byId("failed-error").textContent = data.error || "The gateway failed to start.";
      const tailEl = byId("journal-tail");
      const tail = Array.isArray(data.journal_tail) ? data.journal_tail : [];
      if (tail.length > 0) {
        tailEl.textContent = tail.join("\n");
        setVisible(tailEl, true);
      } else {
        setVisible(tailEl, false);
      }
      return true;
    }
    return false;
  }

  function startProgressPolling() {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer);
    }
    const pollOnce = async () => {
      try {
        const data = await apiFetch("/api/progress");
        const done = renderProgress(data);
        if (done && pollTimer !== null) {
          window.clearInterval(pollTimer);
          pollTimer = null;
        }
      } catch (_err) {
        // Keep polling while launch may still be settling.
      }
    };
    pollOnce();
    pollTimer = window.setInterval(pollOnce, 1000);
  }

  byId("recheck-btn").addEventListener("click", refreshChecks);
  byId("step1-next").addEventListener("click", () => {
    if (doctorReport && doctorReport.verdict === "LIVE_CAPABLE") {
      showStep(2);
    }
  });
  byId("uplink-wifi").addEventListener("change", () => {
    byId("wifi-option").classList.toggle("is-selected", byId("uplink-wifi").checked);
    byId("eth-option").classList.toggle("is-selected", byId("uplink-ethernet").checked);
  });
  byId("uplink-ethernet").addEventListener("change", () => {
    byId("wifi-option").classList.toggle("is-selected", byId("uplink-wifi").checked);
    byId("eth-option").classList.toggle("is-selected", byId("uplink-ethernet").checked);
  });
  byId("step2-back").addEventListener("click", () => showStep(1));
  byId("step2-next").addEventListener("click", () => showStep(3));
  byId("step3-back").addEventListener("click", () => showStep(2));

  document.querySelectorAll(".rate-preset").forEach((btn) => {
    btn.addEventListener("click", () => {
      byId("rate-input").value = btn.getAttribute("data-rate") || "100";
      setVisible(byId("rate-error"), false);
    });
  });

  byId("rate-input").addEventListener("input", () => {
    setVisible(byId("rate-error"), selectedRate() === null);
  });

  byId("step3-next").addEventListener("click", () => {
    if (selectedRate() === null) {
      setVisible(byId("rate-error"), true);
      return;
    }
    setVisible(byId("rate-error"), false);
    updateSummary();
    showStep(4);
  });

  byId("step4-back").addEventListener("click", () => showStep(3));
  byId("copy-ready").addEventListener("click", async () => {
    const label = byId("copy-ready-label");
    try {
      await navigator.clipboard.writeText(byId("ready-line").textContent);
      label.textContent = "Copied";
    } catch (_err) {
      label.textContent = "Copy failed";
    }
    window.setTimeout(() => { label.textContent = "Copy"; }, 2000);
  });

  byId("approve-checkbox").addEventListener("change", (ev) => {
    byId("start-btn").disabled = !ev.target.checked;
  });

  byId("start-btn").addEventListener("click", async () => {
    const rate = selectedRate();
    const approve = byId("approve-checkbox").checked;
    const errBox = byId("start-error");
    setVisible(errBox, false);
    if (rate === null || !approve) {
      return;
    }
    byId("start-btn").disabled = true;
    try {
      await apiFetch("/api/start", {
        method: "POST",
        body: JSON.stringify({ rate: rate, mode: selectedMode(), uplink: selectedUplink(), approve: true }),
      });
      showStep(5);
      renderProgress({ state: "starting" });
      startProgressPolling();
    } catch (err) {
      errBox.textContent = err.message;
      setVisible(errBox, true);
      byId("start-btn").disabled = !byId("approve-checkbox").checked;
    }
  });

  showStep(1);
  refreshChecks();
})();
