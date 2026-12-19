// Typed client for the FlyTrap API (docs/CONTRACT.md, API section).
export type Size = 'small' | 'medium' | 'large'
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
  size_estimate: Size
  status: 'pending' | 'approved' | 'rejected'
  clip_url: string
  still_url: string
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
  priority: number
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
}

async function req<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, body === undefined ? undefined : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json()
}

export const api = {
  events: (status: Event['status']) => req<Event[]>(`/api/events?status=${status}`),
  approve: (id: string, reviewer: string, size: Size) =>
    req<Ticket>(`/api/events/${encodeURIComponent(id)}/approve`, { reviewer, size }),
  reject: (id: string, reviewer: string, reason: RejectReason, note = '') =>
    req<unknown>(`/api/events/${encodeURIComponent(id)}/reject`, { reviewer, reason, note }),
  tickets: (status: Ticket['status']) => req<Ticket[]>(`/api/tickets?status=${status}`),
  closeTicket: (id: string, reviewer: string) => req<unknown>(`/api/tickets/${encodeURIComponent(id)}/close`, { reviewer }),
  hotspots: () => req<Hotspot[]>('/api/hotspots'),
  stats: () => req<Stats>('/api/stats'),
}

export const byPriority = (a: Ticket, b: Ticket) => b.priority - a.priority
export const newestFirst = (a: Event, b: Event) => b.onset_ts.localeCompare(a.onset_ts)

// Shared by the tickets list and the map pins so both show the same level.
export type Level = 'high' | 'medium' | 'low'
// Priority is (hours waiting + 2) x size weight (1 to 3): a large pile starts at medium and is high after 6 h.
export const priorityLevel = (p: number): Level => (p >= 24 ? 'high' : p >= 6 ? 'medium' : 'low')

export function ago(ts: string, now = Date.now()): string {
  const m = Math.max(0, Math.round((now - new Date(ts).getTime()) / 60000))
  if (m < 1) return 'just now'
  if (m < 60) return `${m} min ago`
  const h = Math.round(m / 60)
  return h < 48 ? `${h} h ago` : `${Math.round(h / 24)} days ago`
}
