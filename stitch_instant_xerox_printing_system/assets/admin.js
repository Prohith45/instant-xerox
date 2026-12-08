"use strict";
(() => {
  const {byId: $, api, json, money, message} = ix;
  const notice = $("admin-message"), tbody = document.querySelector("tbody");
  const signIn = $("admin-sign-in"), auto = $("mode-auto-btn"), manual = $("mode-manual-btn");
  let password = sessionStorage.getItem("instant-xerox-admin"), blocked = false;
  let refreshing = false, acting = false, timer;
  const drafts = new Map();
  const upiForm = $("upi-settings-form"), upiVpa = $("upi-vpa"), upiName = $("upi-name");
  const upiNotice = $("upi-settings-message");
  let upiDirty = false, upiVersion = 0;
  upiForm.addEventListener("input", () => { upiDirty = true; });
  function promptPassword() {
    password = window.prompt("Enter the library admin password");
    blocked = !password;
    if (password) sessionStorage.setItem("instant-xerox-admin", password);
    signIn.hidden = !blocked;
    if (blocked) message(notice, "Sign in to view and approve print jobs.");
  }
  async function adminApi(path, options = {}) {
    try {
      return await api(path, {...options, headers: {...options.headers, "X-Admin-Pass": password}});
    } catch (error) {
      if (error.status === 401) {
        blocked = true;
        password = null;
        sessionStorage.removeItem("instant-xerox-admin");
        signIn.hidden = false;
        tbody.replaceChildren();
        $("today-revenue").textContent = "—";
        $("today-pages").textContent = "—";
        $("queue-count").textContent = "Sign in required";
        upiForm.querySelectorAll("input, button").forEach((element) => { element.disabled = true; });
      }
      throw error;
    }
  }
  function setMode(mode) {
    [auto, manual].forEach((button, index) => {
      const selected = mode === (index ? "MANUAL" : "MACRODROID");
      button.setAttribute("aria-pressed", String(selected));
      button.classList.toggle("bg-success", selected && !index);
      button.classList.toggle("text-on-success", selected && !index);
      button.classList.toggle("bg-secondary", selected && Boolean(index));
      button.classList.toggle("text-on-secondary", selected && Boolean(index));
      button.classList.toggle("bg-transparent", !selected);
      button.classList.toggle("text-on-surface-variant", !selected);
    });
  }
  function cell(row, text, mono = false) {
    const element = document.createElement("td");
    element.className = `px-lg py-md text-body-md text-on-surface ${mono ? "font-mono tabular-nums whitespace-nowrap" : "font-body break-all"}`;
    element.textContent = text;
    row.append(element);
    return element;
  }
  function renderJobs(jobs) {
    // Preserve the focused UTR field while the attendant is entering a reference.
    if (tbody.contains(document.activeElement)) return;
    const rows = document.createDocumentFragment();
    for (const job of jobs) {
      const row = document.createElement("tr");
      row.className = "queue-row hover:bg-surface-container-low transition-colors duration-state-change";
      cell(row, `#${job.job_code}`, true);
      cell(row, job.filename);
      cell(row, `${job.selected_pages} Pages • ${job.copies} Copies • ${job.duplex ? "2" : "1"}-Sided`);
      cell(row, money(job.amount), true);
      const statusCell = cell(row, "");
      const badge = document.createElement("span");
      const color = job.status === "WAITING_PAYMENT" ? "bg-warning-container text-on-warning-container" : job.status === "PAID" ? "bg-success-container text-on-success-container" : "bg-surface-container text-on-surface-variant";
      badge.className = `status-badge inline-flex font-label text-label-md px-md py-xs rounded-full ${color}`;
      badge.textContent = job.status;
      statusCell.append(badge);
      cell(row, job.status === "PAID" ? job.pin : "—", true);
      const actions = cell(row, "");
      if (job.status === "WAITING_PAYMENT") {
        const wrapper = document.createElement("div");
        wrapper.className = "action-cell flex flex-wrap items-center gap-sm";
        const input = document.createElement("input");
        input.type = "text";
        input.placeholder = "UTR (Optional)";
        input.setAttribute("aria-label", `Optional UTR for job ${job.job_code}`);
        input.className = "w-44 bg-surface-container-lowest text-on-surface font-mono text-mono-sm border border-outline-variant rounded px-md py-sm";
        input.value = drafts.get(job.id) || "";
        input.oninput = () => drafts.set(job.id, input.value);
        wrapper.append(input);
        for (const printNow of [false, true]) {
          const button = document.createElement("button");
          button.type = "button";
          button.className = `inline-flex items-center justify-center font-label text-label-md px-md py-sm rounded whitespace-nowrap ${printNow ? "bg-secondary text-on-secondary" : "bg-success text-on-success"}`;
          button.textContent = printNow ? "Approve & Print" : "Approve & Unlock PIN";
          button.onclick = async () => {
            if (acting || blocked) return;
            acting = true;
            wrapper.querySelectorAll("button, input").forEach((element) => { element.disabled = true; });
            message(notice, printNow ? "Verifying payment and submitting print…" : "Verifying payment…");
            try {
              const result = await adminApi(`/api/admin/approve/${job.id}`, json({utr: input.value.trim() || null, print_now: printNow}));
              drafts.delete(job.id);
              message(notice, printNow ? `Job #${result.job_code} printed. Uploaded PDF deleted.` : `Job #${result.job_code} unlocked. Release PIN: ${result.pin}`);
              button.blur();
            } catch (error) {
              message(notice, error.message, true);
            } finally {
              acting = false;
              wrapper.querySelectorAll("button, input").forEach((element) => { element.disabled = false; });
              refresh();
            }
          };
          wrapper.append(button);
        }
        actions.append(wrapper);
      } else {
        actions.textContent = job.status === "PAID" ? "Awaiting Kiosk PIN" : job.status === "PRINTED" ? "Wiped • Done" : "Expired";
      }
      rows.append(row);
    }
    if (!jobs.length) {
      const row = document.createElement("tr");
      cell(row, "No print jobs yet.").colSpan = 7;
      rows.append(row);
    }
    tbody.replaceChildren(rows);
  }
  async function refresh() {
    if (blocked || acting || refreshing) return;
    refreshing = true;
    const requestedUpiVersion = upiVersion;
    try {
      const data = await adminApi("/api/admin/jobs");
      $("today-revenue").textContent = money(data.today_revenue);
      $("today-pages").textContent = data.today_pages;
      $("queue-count").textContent = `${data.jobs.filter((job) => ["WAITING_PAYMENT", "PAID"].includes(job.status)).length} Active Jobs • Auto-refreshing`;
      setMode(data.verification_mode);
      if (requestedUpiVersion === upiVersion && !upiDirty && !upiForm.contains(document.activeElement)) {
        upiVpa.value = data.upi_vpa;
        upiName.value = data.upi_name;
      }
      if (!acting) upiForm.querySelectorAll("input, button").forEach((element) => { element.disabled = false; });
      renderJobs(data.jobs);
    } catch (error) {
      message(notice, error.message, true);
    } finally {
      refreshing = false;
    }
  }
  async function changeMode(mode) {
    if (blocked || acting) return;
    acting = true;
    auto.disabled = manual.disabled = true;
    try {
      const result = await adminApi("/api/admin/mode", json({mode}));
      setMode(result.verification_mode);
      message(notice, mode === "MANUAL" ? "Manual verification enabled." : "MacroDroid verification enabled.");
    } catch (error) { message(notice, error.message, true); }
    finally { acting = false; auto.disabled = manual.disabled = false; refresh(); }
  }
  auto.onclick = () => changeMode("MACRODROID");
  upiForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (blocked || acting) return;
    acting = true;
    upiVersion += 1;
    upiForm.setAttribute("aria-busy", "true");
    upiForm.querySelectorAll("input, button").forEach((element) => { element.disabled = true; });
    message(upiNotice, "Saving UPI settings…");
    try {
      const saved = await adminApi("/api/admin/upi", json({upi_vpa: upiVpa.value, upi_name: upiName.value}));
      upiVpa.value = saved.upi_vpa;
      upiName.value = saved.upi_name;
      upiDirty = false;
      message(upiNotice, "UPI settings saved. New payment links and QR codes use these details.");
    } catch (error) {
      message(upiNotice, error.message, true);
    } finally {
      acting = false;
      upiForm.setAttribute("aria-busy", "false");
      upiForm.querySelectorAll("input, button").forEach((element) => { element.disabled = blocked; });
      refresh();
    }
  });
  manual.onclick = () => changeMode("MANUAL");
  signIn.onclick = () => { promptPassword(); refresh(); };
  if (!password) promptPassword();
  refresh();
  timer = setInterval(refresh, 3000);
  window.addEventListener("pagehide", () => clearInterval(timer));
})();
