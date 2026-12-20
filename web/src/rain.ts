// Rain clock: the hourly forecast at a ticket's spot, fetched by the browser from Open-Meteo (free, no key).
// Same code in the console and the live demo. Any failure means no note at all, never a made-up one.
const HOUR = 3_600_000
const URL_ = 'https://api.open-meteo.com/v1/forecast'
export const LIKELY = { chance: 60, mm: 1 } // red: this chance and this much in one hour
export const POSSIBLE = 30 // yellow: this chance in some hour
export const WINDY = 30 // km/h at 10 m: light waste can blow about
export const LIGHT = ['cardboard', 'paper'] // waste the wind note is for

type Series = (number | null)[]
export interface Forecast {
  utc_offset_seconds: number
  hourly: { time: number[]; precipitation: Series; precipitation_probability: Series; wind_speed_10m?: Series }
}
export type Level = 'likely' | 'possible' | 'dry'
/** at: start of the first hour that set the level (ms); time: that moment on the spot's clock; chance in %. */
export interface Weather { level: Level; at: number; time: string; chance: number; wind?: { kmh: number; time: string } }

const pad = (n: number) => String(n).padStart(2, '0')

/** The next 24 h at one spot. Throws on a malformed response. */
export function outlook(f: Forecast, now = Date.now()): Weather {
  const h = f?.hourly, ok = (s: unknown) => Array.isArray(s) && s.length === h.time.length
  if (!h || !Array.isArray(h.time) || !ok(h.precipitation) || !ok(h.precipitation_probability) || !Number.isFinite(f.utc_offset_seconds)) {
    throw new Error('unexpected forecast')
  }
  const clock = (ms: number) => { const d = new Date(ms + f.utc_offset_seconds * 1000); return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}` }
  // Open-Meteo's hourly value at `time` describes the hour before it
  const hours = h.time.map((t, i) => ({ start: t * 1000 - HOUR, i })).filter(({ start }) => start + HOUR > now && start < now + 24 * HOUR)
  if (!hours.length) throw new Error('forecast does not cover the next 24 h')
  const chance = (i: number) => h.precipitation_probability[i] ?? 0
  const likely = hours.find(({ i }) => chance(i) >= LIKELY.chance && (h.precipitation[i] ?? 0) >= LIKELY.mm)
  const possible = hours.find(({ i }) => chance(i) >= POSSIBLE)
  const top = hours.reduce((a, b) => (chance(b.i) > chance(a.i) ? b : a))
  const pick = likely ?? possible ?? top
  const w: Weather = { level: likely ? 'likely' : possible ? 'possible' : 'dry', at: pick.start, time: clock(pick.start), chance: Math.round(chance(pick.i)) }
  const windy = h.wind_speed_10m && hours.find(({ i }) => (h.wind_speed_10m![i] ?? 0) >= WINDY)
  if (windy) w.wind = { kmh: Math.round(h.wind_speed_10m![windy.i]!), time: clock(windy.start + HOUR) } // wind is a reading at `time`, not a sum
  return w
}

export function weatherText(w: Weather): string {
  if (w.level === 'likely') return `Rain likely from ${w.time} (${w.chance}%)`
  if (w.level === 'possible') return `Rain possible from ${w.time} (${w.chance}%)`
  return 'Dry next 24 h'
}

const cache = new Map<string, { until: number; w: Promise<Weather | null> }>()

/** The outlook at a spot, or null when the forecast cannot be had. Cached 30 min per ~1 km. */
export function weatherAt(lat: number, lon: number): Promise<Weather | null> {
  const key = `${lat.toFixed(2)},${lon.toFixed(2)}`, hit = cache.get(key)
  if (hit && hit.until > Date.now()) return hit.w
  const q = new URLSearchParams({ latitude: String(lat), longitude: String(lon), hourly: 'precipitation,precipitation_probability,wind_speed_10m',
    forecast_days: '2', timezone: 'auto', timeformat: 'unixtime' })
  const w = fetch(`${URL_}?${q}`, { signal: AbortSignal.timeout(8000) })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
    .then((f: Forecast) => outlook(f))
    .catch(() => {
      cache.set(key, { until: Date.now() + 5 * 60_000, w: Promise.resolve(null) }) // try again in 5 min
      return null
    })
  cache.set(key, { until: Date.now() + 30 * 60_000, w })
  return w
}

/** Worklist order. Waste that holds water (mosquito risk) goes to the top when rain is likely or possible. Then
 *  keep-dry waste with rain likely, soonest first; rain possible moves keep-dry waste up one priority level.
 *  Everything else keeps its order by priority. `level` maps a priority to 0 (high) .. 2 (low). */
export const worklist = (weather: Record<string, Weather | undefined>, level: (p: number) => number) =>
  (a: { id: string; keep_dry: boolean; holds_water: boolean; priority: number }, b: typeof a) => {
    const key = (t: typeof a) => {
      const rain = weather[t.id]
      if (t.holds_water && rain && rain.level !== 'dry') return [rain.level === 'likely' ? 0 : 1, rain.at]
      const w = t.keep_dry ? rain : undefined
      if (w?.level === 'likely') return [2, w.at]
      return [3, Math.max(0, level(t.priority) - (w?.level === 'possible' ? 1 : 0))]
    }
    const [x, y] = [key(a), key(b)]
    return x[0] - y[0] || x[1] - y[1] || b.priority - a.priority
  }
