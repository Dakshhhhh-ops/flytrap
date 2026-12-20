// Typed client for the FlyTrap API (docs/CONTRACT.md, API section).
export type Size = 'small' | 'medium' | 'large'
export const WASTE = ['mixed', 'mattress', 'furniture', 'e-waste', 'cardboard', 'paper', 'wood', 'construction', 'tyre', 'container', 'cups'] as const
export type Waste = typeof WASTE[number]
const WASTE_NAME: Partial<Record<Waste, string>> = { container: 'container or bucket', cups: 'plastic or thermocol cups', furniture: 'broken furniture' }
export const wasteName = (w: Waste) => WASTE_NAME[w] ?? w

/** kg CO2e avoided per kg recycled instead of landfilled: US EPA WARM v16 (Dec 2023), Exhibit 1-1, converted from
 *  tonnes per short ton: cardboard (3.14 + 0.18) / 0.907, mixed paper (3.55 + 0.07) / 0.907. Other waste: no figure. */
const CO2E: Partial<Record<Waste, number>> = { cardboard: 3.66, paper: 3.99 }
export function co2Note(w: Waste, recycledKg: number | null): string | null {
  const f = CO2E[w]
  return f && recycledKg ? `≈ ${(recycledKg * f).toFixed(1)} kg CO2e avoided (US EPA WARM v16, Dec 2023, indicative)` : null
}
export type RejectReason = 'not_dumping' | 'duplicate' | 'other'

export interface Event {
  id: string
  camera_id: string
  camera_name: string
  lat: number | null
  lon: number | null
  onset_ts: string
  dump_type: 'static' | 'dynamic' | 'unknown'
  confidence: number
  source: 'file' | 'rtsp' | 'manual'
  size_estimate: Size
  status: 'pending' | 'approved' | 'rejected'
  clip_url: string | null // null once old media is deleted
  still_url: string | null
  created_at: string
  reviewed_at: string | null
}

export interface Ticket {
  id: string
  event_id: string
  camera_id: string
  camera_name: string
  lat: number | null
  lon: number | null
  size_estimate: Size
  still_url: string
  status: 'open' | 'closed'
  created_at: string
  closed_at: string | null
  onset_ts: string
  waste_type: Waste
  destination: 'recycle' | 'reuse' | 'landfill'
  after_url: string | null
  weight_kg: number | null
  recovered_kg: number | null
  priority: number
  keep_dry: boolean
  holds_water: boolean // mosquito breeding risk
  open311: 'sent' | 'not sent' | null // null: not set up
  open311_id: string | null
  earlier_dumps: number
  dumped_again: boolean
  clean_days: number | null
}

export interface Hotspot {
  camera_id: string
  name: string
  lat: number | null
  lon: number | null
  approved_count: number
  open_tickets: number
  last_event_ts: string | null
}

export interface Stats {
  pending: number
  approved: number
  rejected: number
  open_tickets: number
  median_minutes_dump_to_ticket: number | null
  kg_removed: number
  kg_recovered: number
  median_hours_dump_to_clean: number | null
  cleanups: number
  still_clean: number
  silent_cameras: { camera_id: string; name: string; last_seen_ts: string }[]
}

/** The public demo (`npm run build:demo`): no server, see demo.ts. */
export const DEMO = import.meta.env.MODE === 'demo'

export class Locked extends Error {}

async function send(path: string, body?: unknown): Promise<Response> {
  const code = sessionStorage.getItem('flytrap.code') // kept for this tab only
  const auth: Record<string, string> = code ? { Authorization: `Bearer ${code}` } : {}
  const res = await fetch(path, body === undefined ? { headers: auth } : {
    method: 'POST',
    ...(body instanceof FormData ? { headers: auth, body } : { headers: { ...auth, 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  })
  if (res.status === 401) throw new Locked('wrong or missing access code')
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res
}

async function req<T>(path: string, body?: unknown): Promise<T> {
  if (DEMO) return (await import('./demo')).answer(path, body) as T
  return (await send(path, body)).json()
}

export const api = {
  login: () => req<unknown>('/api/login', {}), // lets <video> and <img> load the clips
  events: (status: Event['status']) => req<Event[]>(`/api/events?status=${status}`),
  approve: (id: string, reviewer: string, size: Size, waste_type: Waste) =>
    req<Ticket>(`/api/events/${encodeURIComponent(id)}/approve`, { reviewer, size, waste_type }),
  reject: (id: string, reviewer: string, reason: RejectReason, note = '') =>
    req<unknown>(`/api/events/${encodeURIComponent(id)}/reject`, { reviewer, reason, note }),
  undo: (id: string, reviewer: string) => req<Event>(`/api/events/${encodeURIComponent(id)}/undo`, { reviewer }),
  ticketsCsv: () => send('/api/tickets.csv').then((r) => r.blob()),
  tickets: (status?: Ticket['status']) => req<Ticket[]>(`/api/tickets${status ? `?status=${status}` : ''}`),
  closeTicket: (id: string, reviewer: string, after: Blob, weightKg: number, recoveredKg: number) => {
    const f = new FormData()
    f.set('reviewer', reviewer)
    f.set('after', after, 'after.jpg')
    f.set('weight_kg', String(weightKg))
    f.set('recovered_kg', String(recoveredKg))
    return req<Ticket>(`/api/tickets/${encodeURIComponent(id)}/close`, f)
  },
  hotspots: () => req<Hotspot[]>('/api/hotspots'),
  stats: () => req<Stats>('/api/stats'),
}

export const byPriority = (a: Ticket, b: Ticket) => b.priority - a.priority
export const newestFirst = (a: Event, b: Event) => b.onset_ts.localeCompare(a.onset_ts)

// Shared by the tickets list and the map pins so both show the same level.
export type Level = 'high' | 'medium' | 'low'
// Priority is (hours waiting + 2) x size weight (1 to 3): a large pile starts at medium and is high after 6 h.
export const priorityLevel = (p: number): Level => (p >= 24 ? 'high' : p >= 6 ? 'medium' : 'low')

export const days = (d: number): string => (d < 2 ? `${(d * 24).toFixed(1)} h` : `${d.toFixed(1)} days`)

export function duration(from: string, to: string): string {
  const h = Math.max(0, (Date.parse(to) - Date.parse(from)) / 3_600_000)
  return h < 1 ? `${Math.round(h * 60)} min` : h < 48 ? `${h.toFixed(1)} h` : `${(h / 24).toFixed(1)} days`
}

// Share of spots reported again 8 to 90 days later, by days with a report in the 90 days before (index 5 = 6 or more):
// median, lowest and highest of 12 cities in 11 countries, from docs/world-dumping.json. Public reports, not FlyTrap's results.
export const REFILL = { median: [31, 50, 64, 72, 80, 93], low: [13, 31, 47, 47, 73, 83], high: [61, 77, 86, 91, 94, 99] }

export function refillOdds(earlierDumps: number): string {
  const i = Math.min(earlierDumps, 5)
  return `Public reports from 12 cities in 11 countries: spots like this were reported again within 90 days ${REFILL.median[i]}% of the time (${REFILL.low[i]}% to ${REFILL.high[i]}% by city)`
}

/** Shrinks a phone photo and re-encodes it as JPEG, which also drops its GPS position and other metadata. */
export async function cleanPhoto(file: File, max = 1280): Promise<Blob> {
  const img = await createImageBitmap(file)
  const k = Math.min(1, max / Math.max(img.width, img.height))
  const c = document.createElement('canvas')
  c.width = Math.round(img.width * k)
  c.height = Math.round(img.height * k)
  c.getContext('2d')!.drawImage(img, 0, 0, c.width, c.height)
  return new Promise((ok, fail) => c.toBlob((b) => (b ? ok(b) : fail(new Error('could not read the photo'))), 'image/jpeg', 0.85))
}

export function ago(ts: string, now = Date.now()): string {
  const m = Math.max(0, Math.round((now - new Date(ts).getTime()) / 60000))
  if (m < 1) return 'just now'
  if (m < 60) return `${m} min ago`
  const h = Math.round(m / 60)
  return h < 48 ? `${h} h ago` : `${Math.round(h / 24)} days ago`
}
