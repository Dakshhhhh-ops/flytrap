import { afterEach, expect, test, vi } from 'vitest'
import { api, byPriority, type Ticket } from './api'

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
