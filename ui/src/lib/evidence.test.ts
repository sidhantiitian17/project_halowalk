import { describe, expect, it } from "vitest"
import { claim, evidence, fmt } from "./evidence"

describe("evidence ledger", () => {
  it("contains required Case Study 3 S1, S2X, and G5 claims", () => {
    expect(claim("s1_halo").value).toBeTypeOf("number")
    expect(claim("s2x_bulk_halo").value).toBeTypeOf("number")
    expect(claim("g5_min").value).toBeTypeOf("number")
  })

  it("includes all 134 requirements in the verification ledger", () => {
    expect(evidence.requirements.rows.length).toBe(134)
  })

  it("formats missing values as n/a", () => {
    expect(fmt(null)).toBe("n/a")
    expect(fmt(undefined)).toBe("n/a")
    expect(fmt(12.345, 2)).toBe("12.35")
  })
})
