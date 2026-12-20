import { afterEach, expect, test, vi } from 'vitest'
import { outlook, weatherAt, weatherText, worklist, type Forecast } from './rain'

// A fixed Open-Meteo answer for a spot in India (UTC+5:30), hourly values from 10:00 UTC; now is 10:30 UTC.
const now = Date.parse('2026-12-21T10:30:00Z')
const t0 = Date.parse('2026-12-21T10:00:00Z') / 1000
const forecast = (chance: number[], mm: number[], wind?: number[]): Forecast => ({
  utc_offset_seconds: 19800,
  hourly: { time: chance.map((_, i) => t0 + i * 3600), precipitation_probability: chance, precipitation: mm, wind_speed_10m: wind },
})

afterEach(() => vi.unstubAllGlobals())

test('rain likely: first hour with 60% and 1 mm, on the spot clock', () => {
  // value at 13:00 UTC covers 12:00-13:00 UTC, which is 17:30 in India
  const w = outlook(forecast([0, 20, 45, 70, 90], [0, 0, 0.4, 1.6, 3]), now)
  expect(w).toMatchObject({ level: 'likely', time: '17:30', chance: 70 })
  expect(weatherText(w)).toBe('Rain likely from 17:30 (70%)')
})

test('a high chance of drizzle is only possible, under 30% is dry, wind is noted', () => {
  expect(outlook(forecast([0, 80, 10], [0, 0.3, 0]), now)).toMatchObject({ level: 'possible', chance: 80 })
  const dry = outlook(forecast([0, 10, 25], [0, 0, 0], [5, 12, 34]), now)
  expect(weatherText(dry)).toBe('Dry next 24 h')
  expect(dry.wind).toEqual({ kmh: 34, time: '17:30' })
})

test('rain more than 24 h away does not count', () => {
  const chance = Array.from({ length: 30 }, (_, i) => (i === 27 ? 95 : 0))
  expect(outlook(forecast(chance, chance.map((c) => c / 10)), now).level).toBe('dry')
})

test('a failed or malformed forecast shows nothing', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ hourly: {} }) }))
  expect(await weatherAt(1.11, 2.22)).toBeNull()
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
  expect(await weatherAt(3.33, 4.44)).toBeNull()
})

test('worklist: rain likely on to the top, rain possible up one level, other waste unchanged', () => {
  const level = (p: number) => (p >= 24 ? 0 : p >= 6 ? 1 : 2)
  const t = [
    { id: 'big', keep_dry: false, priority: 30 },
    { id: 'wet-card', keep_dry: true, priority: 2 },
    { id: 'maybe-mattress', keep_dry: true, priority: 7 },
    { id: 'rain-on-mixed', keep_dry: false, priority: 8 },
  ]
  const w = { 'wet-card': { level: 'likely', at: 1, time: '', chance: 90 }, 'maybe-mattress': { level: 'possible', at: 1, time: '', chance: 40 },
    'rain-on-mixed': { level: 'likely', at: 1, time: '', chance: 90 } } as const
  expect(t.sort(worklist(w, level)).map((x) => x.id)).toEqual(['wet-card', 'big', 'maybe-mattress', 'rain-on-mixed'])
})
