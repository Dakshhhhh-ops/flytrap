import { afterEach, expect, test, vi } from 'vitest'
import { ago, api, byPriority, priorityLevel, type Ticket } from './api'

afterEach(() => vi.unstubAllGlobals())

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

test('priority level is relative to the highest open ticket', () => {
  expect([9, 4, 1].map((p) => priorityLevel(p, 9))).toEqual(['high', 'medium', 'low'])
})

test('ago formats minutes, hours and days', () => {
  const now = Date.parse('2026-12-10T12:00:00Z')
  expect(ago('2026-12-10T11:59:50Z', now)).toBe('just now')
  expect(ago('2026-12-10T11:15:00Z', now)).toBe('45 min ago')
  expect(ago('2026-12-10T09:00:00Z', now)).toBe('3 h ago')
  expect(ago('2026-12-07T12:00:00Z', now)).toBe('3 days ago')
})
