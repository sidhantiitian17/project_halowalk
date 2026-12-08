export const REASON_TEXT: Record<string, string>
export function plainReason(code: string): string
export function formatDuration(total: number): string
export function parseDuration(
  hours: string,
  minutes: string,
  seconds: string,
  max: number,
): { ok: true; seconds: number } | { ok: false; error: string }
export function remainingSeconds(expiresAt: number, serverTime: number, elapsedMs: number): number
