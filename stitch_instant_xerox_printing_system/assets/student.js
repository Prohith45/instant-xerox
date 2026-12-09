"use strict";
(() => {
  const {byId: $, api, money, message} = ix;
  const configure = $("configure-card"), pay = $("step-2-card"), verified = $("step-3-card");
  const notice = $("student-message"), proceed = $("proceed-pay-btn");
  let copies = 1, duplex = false, job = null, pollTimer, busy = false;
  let nextFileId = 0;
  const selectedFiles = [];
  const acceptance = $("accept-responsibility");
  function updateSubmission() {
    proceed.disabled = busy || Boolean(job) || !selectedFiles.length || !acceptance.checked;
  }
  function requireReview() { acceptance.checked = false; updateSubmission(); }
  acceptance.onchange = updateSubmission;
  $("page-range-input").addEventListener("input", requireReview);
  $("copies-dec").onclick = () => { copies = Math.max(1, copies - 1); $("copies-value").textContent = copies; requireReview(); };
  $("copies-inc").onclick = () => { copies = Math.min(99, copies + 1); $("copies-value").textContent = copies; requireReview(); };
  function setSide(value) {
    duplex = value;
    requireReview();
    [$("side-1-btn"), $("side-2-btn")].forEach((button, index) => {
      const selected = Boolean(index) === value;
      button.setAttribute("aria-pressed", String(selected));
      button.classList.toggle("bg-secondary", selected);
      button.classList.toggle("text-on-secondary", selected);
      button.classList.toggle("bg-transparent", !selected);
      button.classList.toggle("text-on-surface-variant", !selected);
    });
  }
  $("side-1-btn").onclick = () => setSide(false);
  $("side-2-btn").onclick = () => setSide(true);
  function renderFiles() {
    const list = $("selected-files-list");
    list.replaceChildren();
    $("selected-files-section").hidden = !selectedFiles.length;
    $("selected-filename").textContent = selectedFiles.length ? `${selectedFiles.length} selected files • Tap to add more` : "Add PDFs or images to print";
    const bytes = selectedFiles.reduce((sum, entry) => sum + entry.file.size, 0);
    $("file-info").textContent = selectedFiles.length ? `${(bytes / 1024 / 1024).toFixed(2)} MB • Combined page count checked after upload` : "Page count is checked after upload";
    for (const entry of selectedFiles) {
      const row = document.createElement("li");
      row.className = "selected-file";
      const details = document.createElement("div");
      details.className = "selected-file-details";
      const name = document.createElement("strong");
      name.textContent = entry.file.name;
      const metadata = document.createElement("span");
      metadata.textContent = `${entry.file.name.split(".").pop().toUpperCase()} • ${(entry.file.size / 1024).toFixed(1)} KB`;
      details.append(name, metadata);
      const actions = document.createElement("div");
      actions.className = "selected-file-actions";
      const preview = document.createElement("button");
      preview.type = "button";
      preview.textContent = "Preview";
      preview.setAttribute("aria-label", `Preview ${entry.file.name} in a new tab`);
      preview.onclick = () => {
        if (!entry.url) entry.url = URL.createObjectURL(entry.file);
        window.open(entry.url, "_blank", "noopener,noreferrer");
      };
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.className = "remove-file";
      remove.setAttribute("aria-label", `Remove ${entry.file.name}`);
      remove.onclick = () => {
        if (busy || job) return;
        const index = selectedFiles.findIndex((item) => item.id === entry.id);
        if (index !== -1) selectedFiles.splice(index, 1);
        if (entry.url) URL.revokeObjectURL(entry.url);
        requireReview();
        renderFiles();
      };
      actions.append(preview, remove);
      row.append(details, actions);
      list.append(row);
    }
    updateSubmission();
  }
  function addFiles(files) {
    if (busy || job) return;
    const rejected = [];
    let added = false;
    for (const file of files) {
      if (!/\.(pdf|jpe?g|png|webp)$/i.test(file.name) || !file.size) {
        rejected.push(file.name);
        continue;
      }
      selectedFiles.push({id: nextFileId++, file, url: null});
      added = true;
    }
    if (added) requireReview();
    renderFiles();
    message(notice, rejected.length ? `Unsupported or empty files: ${rejected.join(", ")}. Use PDF, JPG, PNG, or WebP.` : "Preview every file, check your settings, and accept responsibility to continue.", Boolean(rejected.length));
  }
  $("pdf-upload").onchange = (event) => {
    addFiles(event.target.files);
    event.target.value = "";
  };
  const dropZone = document.querySelector('label[for="pdf-upload"]');
  dropZone.addEventListener("dragover", (event) => event.preventDefault());
  dropZone.addEventListener("drop", (event) => {
    event.preventDefault();
    addFiles(event.dataTransfer.files);
  });
  async function poll() {
    try {
      const status = await api(`/api/status/${job.job_id}`);
      if (status.status === "PAID") {
        pay.hidden = true;
        verified.hidden = false;
        $("release-pin").textContent = status.pin.split("").join(" ");
        $("paid-amount").textContent = `${money(status.amount)} Paid`;
        const paid = new Date(status.paid_at.replace(" ", "T") + "Z");
        $("paid-timestamp").textContent = `Paid: ${paid.toLocaleString()} • #${status.job_code}`;
        message(notice, "Payment verified. Your PIN is ready.");
        verified.scrollIntoView({behavior: "smooth", block: "center"});
        return;
      }
      if (status.status === "EXPIRED" || status.status === "PRINTED") {
        pay.hidden = true;
        message(notice, status.status === "EXPIRED" ? "This payment request expired. Reload to upload again." : "Your print was submitted and the uploaded PDF was deleted.", status.status === "EXPIRED");
        return;
      }
      message(notice, "Waiting for payment verification…");
    } catch (error) {
      message(notice, `Status check failed: ${error.message} Retrying…`, true);
    }
    pollTimer = setTimeout(poll, 2000);
  }
  proceed.onclick = async () => {
    if (busy || job) return;
    if (!selectedFiles.length || !acceptance.checked) return message(notice, "Add files and accept responsibility before proceeding.", true);
    busy = true;
    const data = new FormData();
    selectedFiles.forEach((entry) => data.append("files", entry.file));
    data.append("copies", copies);
    data.append("page_range", $("page-range-input").value.trim() || "all");
    data.append("duplex", String(duplex));
    configure.querySelectorAll("button, input").forEach((element) => { element.disabled = true; });
    configure.setAttribute("aria-busy", "true");
    message(notice, "Uploading files and calculating your combined total…");
    try {
      job = await api("/api/upload", {method: "POST", body: data});
      $("file-info").textContent = `${job.selected_pages} selected page sides • ${copies} copies`;
      $("price-summary").textContent = `${job.selected_pages} sides × ${copies} • Total: ${money(job.amount)}`;
      $("upi-locked-amount").textContent = money(job.amount);
      $("payment-job-code").textContent = `Job #${job.job_code}`;
      $("upi-address").textContent = `UPI ID: ${new URL(job.upi_uri).searchParams.get("pa")}`;
      $("waiting-message").textContent = `Job #${job.job_code} — ${job.verification_mode === "MANUAL" ? "Ask the attendant to verify your payment" : "Waiting for Payment Verification…"}`;
      const qrUrl = `/api/qr/${job.job_id}`;
      $("payment-qr").src = qrUrl;
      $("download-qr-btn").href = qrUrl;
      pay.hidden = false;
      proceed.textContent = "Payment request created";
      pay.scrollIntoView({behavior: "smooth", block: "center"});
      poll();
    } catch (error) {
      message(notice, error.message, true);
      configure.querySelectorAll("button, input").forEach((element) => { element.disabled = false; });
    } finally {
      busy = false;
      configure.setAttribute("aria-busy", "false");
      updateSubmission();
    }
  };
  renderFiles();
  window.addEventListener("pagehide", () => {
    clearTimeout(pollTimer);
    selectedFiles.forEach((entry) => { if (entry.url) URL.revokeObjectURL(entry.url); });
  });
})();
