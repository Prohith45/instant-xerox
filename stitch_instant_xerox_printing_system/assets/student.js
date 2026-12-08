"use strict";
(() => {
  const {byId: $, api, money, message} = ix;
  const configure = $("configure-card"), pay = $("step-2-card"), verified = $("step-3-card");
  const notice = $("student-message"), proceed = $("proceed-pay-btn");
  let copies = 1, duplex = false, selectedFile = null, job = null, pollTimer;
  $("copies-dec").onclick = () => { copies = Math.max(1, copies - 1); $("copies-value").textContent = copies; };
  $("copies-inc").onclick = () => { copies = Math.min(99, copies + 1); $("copies-value").textContent = copies; };
  function setSide(value) {
    duplex = value;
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
  function selectFile(file) {
    selectedFile = file;
    $("selected-filename").textContent = file ? file.name : "Choose a PDF to print";
    $("file-info").textContent = file ? `${(file.size / 1024 / 1024).toFixed(2)} MB • Page count checked after upload` : "Page count checked after upload";
  }
  $("pdf-upload").onchange = (event) => selectFile(event.target.files[0]);
  const dropZone = document.querySelector('label[for="pdf-upload"]');
  dropZone.addEventListener("dragover", (event) => event.preventDefault());
  dropZone.addEventListener("drop", (event) => {
    event.preventDefault();
    if (!job && !proceed.disabled) selectFile(event.dataTransfer.files[0]);
  });
  $("open-upi-btn").onclick = () => { if (job) window.location.href = job.upi_uri; };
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
    if (!selectedFile) return message(notice, "Choose a PDF first.", true);
    const data = new FormData();
    data.append("file", selectedFile);
    data.append("copies", copies);
    data.append("page_range", $("page-range-input").value.trim() || "all");
    data.append("duplex", String(duplex));
    configure.querySelectorAll("button, input").forEach((element) => { element.disabled = true; });
    configure.setAttribute("aria-busy", "true");
    message(notice, "Uploading PDF and calculating your exact total…");
    try {
      job = await api("/api/upload", {method: "POST", body: data});
      $("file-info").textContent = `${job.selected_pages} selected page sides • ${copies} copies`;
      $("price-summary").textContent = `${job.selected_pages} sides × ${copies} • Total: ${money(job.amount)}`;
      $("upi-locked-amount").textContent = money(job.amount);
      $("payment-job-code").textContent = `Job #${job.job_code}`;
      $("upi-address").textContent = `UPI ID: ${new URL(job.upi_uri).searchParams.get("pa")}`;
      $("waiting-message").textContent = `Job #${job.job_code} — ${job.verification_mode === "MANUAL" ? "Ask the attendant to verify your payment" : "Waiting for Payment Verification…"}`;
      $("payment-qr").src = `/api/qr/${job.job_id}`;
      pay.hidden = false;
      proceed.textContent = "Payment request created";
      pay.scrollIntoView({behavior: "smooth", block: "center"});
      poll();
    } catch (error) {
      message(notice, error.message, true);
      configure.querySelectorAll("button, input").forEach((element) => { element.disabled = false; });
    } finally {
      configure.setAttribute("aria-busy", "false");
    }
  };
  window.addEventListener("pagehide", () => clearTimeout(pollTimer));
})();
