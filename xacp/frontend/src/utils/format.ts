/** Shared formatting + state → colour mapping helpers. */

export type TagType = 'success' | 'warning' | 'danger' | 'info' | 'primary'

/** Chinese market convention: 涨=红 / 跌=绿 (spec-agnostic, used for amounts). */
export function formatMoney(value: number | string | null | undefined, currency = 'CNY'): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = typeof value === 'string' ? Number(value) : value
  if (Number.isNaN(n)) return '—'
  const symbol = currency === 'CNY' ? '¥' : ''
  return `${symbol}${n.toFixed(2)}`
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  const pad = (x: number) => String(x).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(
    d.getMinutes(),
  )}:${pad(d.getSeconds())}`
}

export function relativeTime(value: string | null | undefined): string {
  if (!value) return '—'
  const then = new Date(value).getTime()
  if (Number.isNaN(then)) return '—'
  const diff = Date.now() - then
  if (diff < 0) return '刚刚'
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return '刚刚'
  if (mins < 60) return `${mins} 分钟前`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours} 小时前`
  return `${Math.floor(hours / 24)} 天前`
}

export function truncate(text: string | null | undefined, max = 60): string {
  if (!text) return '—'
  return text.length > max ? `${text.slice(0, max)}…` : text
}

export function shortId(id: string | null | undefined): string {
  if (!id) return '—'
  return id.length > 10 ? `${id.slice(0, 6)}…${id.slice(-4)}` : id
}

// --- state colouring -------------------------------------------------
const OK = new Set([
  'ACTIVE',
  'HEALTHY',
  'PUBLISHED',
  'COMPLETED',
  'FULFILLED',
  'DELIVERED',
  'SUCCEEDED',
  'SUCCESS',
  'CLOSED',
  'RESOLVED',
  'PASSED',
  'GRANTED',
  'APPROVED',
  'PROMOTED',
  'SENT',
  'AI_ACTIVE',
])
const WARN = new Set([
  'DEGRADED',
  'READ_ONLY',
  'PAUSED',
  'PENDING',
  'PENDING_PAYMENT',
  'PENDING_FULFILLMENT',
  'FULFILLING',
  'HALF_OPEN',
  'AWAITING_APPROVAL',
  'CANARY',
  'REFUND_REQUESTED',
  'REFUNDING',
  'ACKNOWLEDGED',
  'HUMAN_ACTIVE',
  'DRAFT',
  'RUNNING',
  'SOFT_FAIL',
])
const BAD = new Set([
  'DISABLED',
  'BANNED',
  'RISK_CONTROLLED',
  'FAILED',
  'ERROR',
  'OPEN',
  'REJECTED',
  'CANCELLED',
  'ROLLED_BACK',
  'HARD_FAIL',
  'BLOCKED',
  'EXPIRED',
  'REVOKED',
  'DEAD_LETTER',
])

export function stateTagType(state: string | null | undefined): TagType {
  if (!state) return 'info'
  const s = state.toUpperCase()
  if (OK.has(s)) return 'success'
  if (WARN.has(s)) return 'warning'
  if (BAD.has(s)) return 'danger'
  return 'info'
}

const SEVERITY_TYPE: Record<string, TagType> = {
  P0: 'danger',
  P1: 'danger',
  P2: 'warning',
  P3: 'info',
  P4: 'info',
}

export function severityTagType(severity: string | null | undefined): TagType {
  return SEVERITY_TYPE[(severity ?? '').toUpperCase()] ?? 'info'
}

const RISK_TYPE: Record<string, TagType> = {
  R0: 'success',
  R1: 'success',
  R2: 'warning',
  R3: 'warning',
  R4: 'danger',
  R5: 'danger',
}

export function riskTagType(tier: string | null | undefined): TagType {
  return RISK_TYPE[(tier ?? '').toUpperCase()] ?? 'info'
}

/** Autonomy level L0..L5 → colour (higher = more dangerous). */
export function autonomyTagType(level: string | null | undefined): TagType {
  const n = Number((level ?? 'L0').replace('L', ''))
  if (n <= 1) return 'success'
  if (n <= 3) return 'warning'
  return 'danger'
}

/** Mask secrets before rendering raw payloads (spec §10.10 脱敏). */
const SENSITIVE_KEY = /(cookie|token|secret|password|passwd|credential|authorization|session|phone|mobile|id_card)/i

export function maskSensitive(value: unknown, depth = 0): unknown {
  if (depth > 6) return '…'
  if (Array.isArray(value)) return value.map((v) => maskSensitive(v, depth + 1))
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      out[k] = SENSITIVE_KEY.test(k) ? '***MASKED***' : maskSensitive(v, depth + 1)
    }
    return out
  }
  return value
}

export function prettyJson(value: unknown, mask = true): string {
  if (value === null || value === undefined) return '—'
  try {
    return JSON.stringify(mask ? maskSensitive(value) : value, null, 2)
  } catch {
    return String(value)
  }
}

export function downloadJson(filename: string, value: unknown, mask = true): void {
  const blob = new Blob([prettyJson(value, mask)], { type: 'application/json' })
  triggerDownload(filename, blob)
}

export function downloadCsv(filename: string, rows: Record<string, unknown>[]): void {
  if (!rows.length) return
  const cols = Object.keys(rows[0])
  const escape = (v: unknown) => {
    const s = v === null || v === undefined ? '' : String(v)
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  const csv = [cols.join(','), ...rows.map((r) => cols.map((c) => escape(r[c])).join(','))].join('\n')
  triggerDownload(filename, new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' }))
}

function triggerDownload(filename: string, blob: Blob): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
