"use strict";
(() => {
  const {byId: $, api, json} = ix;
  let pin = "", busy = false, resetTimer;
  const success = $("overlay-success"), failure = $("overlay-error");
  const printButtons = [$("keypad-print"), $("print-now-btn")];
  const boxes = [...document.querySelectorAll(".pin-box")];
  function render() { boxes.forEach((box, index) => { box.textContent = pin[index] || ""; }); }
  function reset() {
    clearTimeout(resetTimer);
    success.classList.add("hidden");
    failure.classList.add("hidden");
    pin = "";
    render();
    $("keypad-clear").focus();
  }
  function showError(text) {
    $("error-overlay-title").textContent = text;
    failure.classList.remove("hidden");
    $("close-error-btn").focus();
  }
  function digit(value) {
    if (busy || !success.classList.contains("hidden") || !failure.classList.contains("hidden")) return;
    if (pin.length < 4) pin += value;
    render();
  }
  async function submit() {
    if (busy || !success.classList.contains("hidden")) return;
    if (pin.length !== 4) return showError("Enter all four PIN digits");
    busy = true;
    printButtons.forEach((button) => { button.disabled = true; });
    $("print-now-btn").setAttribute("aria-busy", "true");
    try {
      const result = await api("/api/kiosk/release", json({pin}));
      failure.classList.add("hidden");
      $("success-overlay-title").textContent = `Printing ${result.selected_pages * result.copies} pages… File Deleted Automatically. Thank You!`;
      success.classList.remove("hidden");
      $("close-success-btn").focus();
      resetTimer = setTimeout(reset, 4000);
    } catch (error) {
      showError(error.message);
    } finally {
      busy = false;
      printButtons.forEach((button) => { button.disabled = false; });
      $("print-now-btn").setAttribute("aria-busy", "false");
    }
  }
  document.querySelectorAll(".keypad-num").forEach((button) => { button.onclick = () => digit(button.dataset.key); });
  $("keypad-clear").onclick = () => { if (!busy) { pin = ""; render(); } };
  printButtons.forEach((button) => { button.onclick = submit; });
  $("close-success-btn").onclick = reset;
  $("close-error-btn").onclick = reset;
  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    if (/^[0-9]$/.test(event.key)) { event.preventDefault(); digit(event.key); }
    if (event.key === "Backspace") {
      event.preventDefault();
      if (!busy && success.classList.contains("hidden") && failure.classList.contains("hidden")) { pin = pin.slice(0, -1); render(); }
    }
    if (event.key === "Enter") {
      event.preventDefault();
      if (!failure.classList.contains("hidden")) reset();
      else if (success.classList.contains("hidden")) submit();
    }
    if (event.key === "Escape" && !busy) reset();
  });
  render();
})();
