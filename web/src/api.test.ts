import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { ago, api, byPriority, co2Note, duration, priorityLevel, REFILL, refillOdds, type Ticket } from './api'
import world from '../../docs/world-dumping.json'

const session = new Map<string, string>()
beforeEach(() => {
  session.clear()
  vi.stubGlobal('sessionStorage', { getItem: (k: string) => session.get(k) ?? null })
})
afterEach(() => vi.unstubAllGlobals())

test('the access code goes with every decision, and a wrong one is explained', async () => {
  session.set('flytrap.code', 's3cret')
  const fetch = vi.fn().mockResolvedValue({ ok: false, status: 401, statusText: 'Unauthorized' })
  vi.stubGlobal('fetch', fetch)
  await expect(api.reject('e1', 'ana', 'other')).rejects.toThrow('access code')
  await expect(api.closeTicket('t1', 'ana', new Blob(), 2, 1)).rejects.toThrow('access code')
  expect(fetch.mock.calls.map(([, init]) => init.headers.Authorization)).toEqual(['Bearer s3cret', 'Bearer s3cret'])
})

test('reject posts reviewer and reason as JSON', async () => {
  const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({}) })
  vi.stubGlobal('fetch', fetch)
  await api.reject('e1', 'ana', 'duplicate')
  const [url, init] = fetch.mock.calls[0]
  expect(url).toBe('/api/events/e1/reject')
  expect(init.method).toBe('POST')
  expect(JSON.parse(init.body)).toEqual({ reviewer: 'ana', reason: 'duplicate', note: '' })
})

test('non-2xx throws', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 500, statusText: 'err' }))
  await expect(api.stats()).rejects.toThrow('500')
})

test('tickets sort by priority desc', () => {
  const t = [{ priority: 1 }, { priority: 9 }, { priority: 4 }] as Ticket[]
  expect(t.sort(byPriority).map((x) => x.priority)).toEqual([9, 4, 1])
})

test('priority level does not depend on the other tickets', () => {
  expect([24, 6, 1.3].map(priorityLevel)).toEqual(['high', 'medium', 'low'])
})

test('duration switches from minutes to hours to days', () => {
  const t = '2026-12-10T00:00:00Z'
  expect(['2026-12-10T00:30:00Z', '2026-12-10T05:30:00Z', '2026-12-15T00:00:00Z'].map((e) => duration(t, e))).toEqual(['30 min', '5.5 h', '5.0 days'])
})

test('refill odds match the published data and stop at 6 or more', () => {
  const pct = (x: number) => Math.round(x * 100)
  const range = Object.values(world.range_by_report_days)
  expect(REFILL.median).toEqual(Object.values(world.median_by_report_days).map(pct))
  expect(REFILL.low).toEqual(range.map((r) => pct(r[0])))
  expect(REFILL.high).toEqual(range.map((r) => pct(r[1])))
  expect(refillOdds(2)).toContain('64% of the time (47% to 86%')
  expect(refillOdds(40)).toBe(refillOdds(5))
})

test('ago formats minutes, hours and days', () => {
  const now = Date.parse('2026-12-10T12:00:00Z')
  expect(ago('2026-12-10T11:59:50Z', now)).toBe('just now')
  expect(ago('2026-12-10T11:15:00Z', now)).toBe('45 min ago')
  expect(ago('2026-12-10T09:00:00Z', now)).toBe('3 h ago')
  expect(ago('2026-12-07T12:00:00Z', now)).toBe('3 days ago')
})

test('CO2e is shown for recycled cardboard and paper only', () => {
  expect(co2Note('cardboard', 10)).toBe('≈ 36.6 kg CO2e avoided (US EPA WARM v16, Dec 2023, indicative)')
  expect(co2Note('paper', 10)).toContain('39.9 kg')
  expect([co2Note('mattress', 10), co2Note('cardboard', 0), co2Note('paper', null)]).toEqual([null, null, null])
})
