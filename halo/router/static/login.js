"use strict";
const MESSAGES = {
  wrong_password: "That password is not right. Try again.",
  too_many_attempts_wait_a_minute: "Too many attempts. Wait a minute, then try again.",
  router_login_service_unavailable: "The router's sign-in service is not answering. Check that LuCI works, then try again.",
};
document.getElementById("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  const error = document.getElementById("error");
  const go = document.getElementById("go");
  error.classList.remove("show");
  go.disabled = true;
  try {
    const r = await fetch("/v1/router/login", {
      method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin",
      body: JSON.stringify({ password: document.getElementById("password").value }),
    });
    if (r.ok) { window.location.replace("/"); return; }
    const body = await r.json().catch(() => ({}));
    error.textContent = MESSAGES[body.detail] || "Sign-in failed (" + r.status + ").";
  } catch {
    error.textContent = "Could not reach Halo on this router.";
  }
  error.classList.add("show");
  go.disabled = false;
});
