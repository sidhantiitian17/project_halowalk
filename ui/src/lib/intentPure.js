// Pure helpers for the intent (lease) panel. Plain JavaScript on purpose: tests_halo/test_intent_layer_api.py
// lifts the block between the markers and runs it with node, so the plain-word table stays in step with the server.

// BEGIN PURE
const REASON_TEXT = {
  owner_quota: "You already have a priority running. Only one per person at a time.",
  max_concurrent_leases: "The network already has the maximum number of priorities running.",
  only_interactive_boost: "Only calls and gaming can be prioritised. Downloads and video cannot.",
  ttl_out_of_bounds: "The time must be between 1 second and the maximum shown.",
  ttl_invalid: "The time must be between 1 second and the maximum shown.",
  priority_budget_dl: "Not enough protected download bandwidth is left for another priority.",
  priority_budget_ul: "Not enough protected upload bandwidth is left for another priority.",
  priority_rate_unavailable_dl: "The gateway cannot read the download rate, so it cannot admit a priority.",
  priority_rate_unavailable_ul: "The gateway cannot read the upload rate, so it cannot admit a priority.",
  device_already_leased: "Someone else already has a priority on this device.",
  override_owned_by_another_principal: "Another person has corrected this device. Wait for that to end.",
  auto_suppressed_by_user: "Automatic priority is paused for this device because you cancelled it.",
  auto_hourly_ceiling: "Automatic priority has used its limit for this device this hour.",
  device_not_found_on_lan: "The gateway cannot see this device on the network right now.",
  not_lease_owner: "This priority belongs to someone else.",
  lease_not_found: "There is no active priority on this device.",
  enforcement_failed: "The gateway could not apply the change. Nothing was changed.",
  registry_write_failed: "The gateway could not record the change and undid it.",
  admin_required: "Only an administrator can do this.",
};

function plainReason(code) {
  const key = String(code).split(/[(:]/)[0];
  return REASON_TEXT[key] ?? `Refused by the safety rules (${String(code).slice(0, 80)}).`;
}

function formatDuration(total) {
  const s = Math.max(0, Math.round(total));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  const parts = [h ? `${h} h` : "", m ? `${m} min` : "", sec || !s ? `${sec} s` : ""];
  return parts.filter(Boolean).join(" ");
}

function parseDuration(hours, minutes, seconds, max) {
  const fields = [hours, minutes, seconds].map(v => String(v ?? "").trim());
  if (fields.some(v => v !== "" && !/^\d{1,6}$/.test(v))) return {ok: false, error: "Use whole numbers for hours, minutes and seconds."};
  const [h, m, s] = fields.map(v => (v === "" ? 0 : Number(v)));
  const total = h * 3600 + m * 60 + s;
  if (total < 1) return {ok: false, error: "Enter at least 1 second."};
  if (total > max) return {ok: false, error: `The longest timer is ${formatDuration(max)}.`};
  return {ok: true, seconds: total};
}

// The countdown is always the server's expires_at minus the server clock, advanced by the time since it was received.
function remainingSeconds(expiresAt, serverTime, elapsedMs) {
  return Math.max(0, Math.ceil(expiresAt - (serverTime + elapsedMs / 1000)));
}
// END PURE

export { REASON_TEXT, plainReason, formatDuration, parseDuration, remainingSeconds };
