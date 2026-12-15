/** Escape special characters (\ ; , : ") in WIFI QR URI fields per the ZXing convention. */
export function escapeWifiQrField(value: string): string {
  return value.replace(/([\\;,:"])/g, "\\$1")
}

/** Encode a WPA/WPA2 Wi-Fi network payload for QR scanning. */
export function wifiQrPayload(ssid: string, passphrase: string): string {
  return `WIFI:T:WPA;S:${escapeWifiQrField(ssid)};P:${escapeWifiQrField(passphrase)};;`
}
