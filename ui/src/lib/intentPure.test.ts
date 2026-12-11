import { describe, expect, it } from "vitest"
import { formatDuration, parseDuration, plainReason, remainingSeconds } from "./intentPure.js"

describe("intentPure helpers", () => {
  it("parses hours/minutes/seconds into bounded result", () => {
    expect(parseDuration("0", "45", "0", 7200)).toEqual({ ok: true, seconds: 2700 })
    expect(parseDuration("1", "0", "0", 7200)).toEqual({ ok: true, seconds: 3600 })
    expect(parseDuration("3", "0", "0", 7200).ok).toBe(false)
  })

  it("formats durations cleanly", () => {
    expect(formatDuration(3600)).toBe("1 h")
    expect(formatDuration(2700)).toBe("45 min")
  })

  it("computes remaining seconds bounded at zero", () => {
    expect(remainingSeconds(1000, 900, 10000)).toBe(90)
    expect(remainingSeconds(1000, 1050, 0)).toBe(0)
  })

  it("translates backend reason codes into user-friendly text", () => {
    expect(plainReason("owner_required").length).toBeGreaterThan(5)
  })
})
