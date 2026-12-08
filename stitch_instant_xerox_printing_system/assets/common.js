"use strict";
window.ix = {
  byId: (id) => document.getElementById(id),
  money: (amount) => `₹${Number(amount).toFixed(2)}`,
  async api(path, options = {}) {
    const response = await fetch(path, {cache: "no-store", ...options});
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(typeof data.detail === "string" ? data.detail : "Please check the submitted fields.");
      error.status = response.status;
      throw error;
    }
    return data;
  },
  json: (payload) => ({method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)}),
  message(element, text, error = false) {
    element.textContent = text;
    element.classList.toggle("request-error", error);
  }
};
