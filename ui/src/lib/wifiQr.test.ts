import { describe, expect, it } from "vitest"
import { escapeWifiQrField, wifiQrPayload } from "./wifiQr"

describe("wifiQr escaping", () => {
  it("keeps ordinary characters and spaces unchanged", () => {
    expect(escapeWifiQrField("HALO-Walk-WiFi")).toBe("HALO-Walk-WiFi")
    expect(escapeWifiQrField("My Home 5G")).toBe("My Home 5G")
  })

  it('escapes \\ ; , : " characters', () => {
    expect(escapeWifiQrField(`a\\b;c,d:e"f`)).toBe(`a\\\\b\\;c\\,d\\:e\\"f`)
  })

  it("formats a complete WIFI WPA URI", () => {
    expect(wifiQrPayload("Cafe: Guest", `p;a,s"s\\1`)).toBe(
      `WIFI:T:WPA;S:Cafe\\: Guest;P:p\\;a\\,s\\"s\\\\1;;`,
    )
  })
})
