import { describe, expect, it } from 'vitest'

import {
  autonomyTagType,
  formatMoney,
  formatTime,
  maskSensitive,
  prettyJson,
  relativeTime,
  riskTagType,
  severityTagType,
  shortId,
  stateTagType,
  truncate,
} from '@/utils/format'

describe('format.ts', () => {
  describe('money + time', () => {
    it('formats CNY with 2 decimals', () => {
      expect(formatMoney(12.5)).toBe('¥12.50')
      expect(formatMoney('8')).toBe('¥8.00')
      expect(formatMoney(null)).toBe('—')
      expect(formatMoney(NaN)).toBe('—')
    })

    it('formats timestamps and tolerates null', () => {
      expect(formatTime(null)).toBe('—')
      const s = formatTime('2026-01-02T03:04:05Z')
      expect(s).toMatch(/2026-01-02/)
      expect(relativeTime(null)).toBe('—')
      expect(relativeTime(new Date().toISOString())).toBe('刚刚')
    })

    it('truncates and shortens ids', () => {
      expect(truncate('a'.repeat(100), 10)).toContain('…')
      expect(truncate(null)).toBe('—')
      expect(shortId('abcdefghijklmnop')).toBe('abcdef…mnop')
      expect(shortId('short')).toBe('short')
    })
  })

  describe('state colour mapping', () => {
    it('maps known happy states to success', () => {
      expect(stateTagType('ACTIVE')).toBe('success')
      expect(stateTagType('RESOLVED')).toBe('success')
      expect(stateTagType('APPROVED')).toBe('success')
    })
    it('maps warn states to warning', () => {
      expect(stateTagType('PAUSED')).toBe('warning')
      expect(stateTagType('PENDING')).toBe('warning')
    })
    it('maps bad states to danger', () => {
      expect(stateTagType('FAILED')).toBe('danger')
      expect(stateTagType('OPEN')).toBe('danger')
      expect(stateTagType('BANNED')).toBe('danger')
    })
    it('falls back to info for unknown', () => {
      expect(stateTagType('TOTALLY_UNKNOWN')).toBe('info')
      expect(stateTagType(null)).toBe('info')
    })
  })

  describe('severity / risk / autonomy', () => {
    it('severity P0/P1 danger, P2 warning, P3/P4 info', () => {
      expect(severityTagType('P0')).toBe('danger')
      expect(severityTagType('P1')).toBe('danger')
      expect(severityTagType('P2')).toBe('warning')
      expect(severityTagType('P3')).toBe('info')
      expect(severityTagType('p3')).toBe('info')
    })
    it('risk class R0/R1 safe, R4/R5 danger', () => {
      expect(riskTagType('R0')).toBe('success')
      expect(riskTagType('R2')).toBe('warning')
      expect(riskTagType('R4')).toBe('danger')
      expect(riskTagType('R5')).toBe('danger')
    })
    it('autonomy L0/L1 safe, L4/L5 danger', () => {
      expect(autonomyTagType('L0')).toBe('success')
      expect(autonomyTagType('L1')).toBe('success')
      expect(autonomyTagType('L3')).toBe('warning')
      expect(autonomyTagType('L5')).toBe('danger')
    })
  })

  describe('sensitive masking', () => {
    const payload = {
      cookie: 'secret-cookie',
      token: 'abc',
      nested: { password: 'hunter2', ok: 1 },
      list: [{ authorization: 'bearer-x' }, { safe: true }],
    }

    it('masks known secret keys by default', () => {
      const out = maskSensitive(payload) as Record<string, unknown>
      expect(out.cookie).toBe('***MASKED***')
      expect((out.nested as Record<string, unknown>).password).toBe('***MASKED***')
      expect((out.list as Record<string, unknown>[])[0].authorization).toBe('***MASKED***')
      // non-secret values preserved
      expect((out.nested as Record<string, unknown>).ok).toBe(1)
      expect((out.list as Record<string, unknown>[])[1].safe).toBe(true)
    })

    it('prettyJson masks and is valid JSON', () => {
      const s = prettyJson(payload)
      expect(s).toContain('***MASKED***')
      expect(() => JSON.parse(s)).not.toThrow()
    })

    it('prettyJson can reveal when mask=false', () => {
      const s = prettyJson(payload, false)
      expect(s).toContain('secret-cookie')
    })

    it('handles null/undefined values', () => {
      expect(prettyJson(null)).toBe('—')
      expect(maskSensitive(null)).toBe(null)
    })
  })
})
