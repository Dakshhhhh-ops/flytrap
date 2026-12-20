// The live demo's stand-in for api/main.py: same paths, same rules, kept in this tab only.
import cameras from '../../api/cameras.json'
import { byPriority, type Event, type Hotspot, type Size, type Stats, type Ticket, type Waste } from './api'

const HOUR = 3_600_000
const WEIGHT: Record<Size, number> = { small: 1, medium: 2, large: 3 }
const DESTINATION: Record<Waste, Ticket['destination']> = {
  mattress: 'recycle', 'e-waste': 'recycle', cardboard: 'recycle', paper: 'recycle', wood: 'recycle', construction: 'recycle', furniture: 'reuse', mixed: 'landfill',
  tyre: 'recycle', container: 'recycle', cups: 'landfill',
}
const ago = (h: number) => new Date(Date.now() - h * HOUR).toISOString()
const hours = (from: string, to = new Date().toISOString()) => Math.max(0, (Date.parse(to) - Date.parse(from)) / HOUR)
const median = (x: number[]) => {
  const s = [...x].sort((a, b) => a - b)
  return s.length ? (s[(s.length - 1) >> 1] + s[s.length >> 1]) / 2 : null
}

type Row = Event & { after: string; ticket?: { waste: Waste; created: string; closed?: string; kg?: number; recovered?: number; earlier: number } }

// names starting with "photo" are real photos, shown as reports from a person; credits in demo/PHOTOS.md
const row = (name: string, cam: number, hoursAgo: number, size: Size, confidence: number, ticket?: Row['ticket']): Row => {
  const c = cameras[cam], dir = `${import.meta.env.BASE_URL}events/${name}`
  return {
    id: `demo-${name}`, camera_id: c.camera_id, camera_name: c.name, lat: c.lat, lon: c.lon, onset_ts: ago(hoursAgo), dump_type: 'static',
    confidence, source: name.startsWith('photo') ? 'manual' : 'file', size_estimate: size, status: ticket ? 'approved' : 'pending', clip_url: `${dir}/clip.mp4`,
    still_url: `${dir}/still.jpg`, after: `${dir}/after.jpg`, created_at: ago(hoursAgo), reviewed_at: ticket?.created ?? null, ticket,
  }
}

const rows: Row[] = [
  row('synthetic0', 0, 1, 'small', 0.9),
  row('synthetic1', 1, 4, 'medium', 0.8),
  row('synthetic2', 2, 7, 'large', 0.7),
  row('photo-tv', 1, 0.5, 'small', 1),
  row('photo-bulky', 1, 6, 'large', 1),
  row('photo-mattress', 0, 5, 'medium', 1, { waste: 'mattress', created: ago(4.8), earlier: 0 }),
  row('photo-litter', 2, 9, 'large', 1, { waste: 'mixed', created: ago(8.7), earlier: 2 }),
]

const ticket = (r: Row): Ticket => {
  const t = r.ticket!
  const dry = (['mattress', 'cardboard', 'paper', 'wood'] as Waste[]).includes(t.waste) // KEEP_DRY in api/main.py
  return {
    id: r.id, event_id: r.id, camera_id: r.camera_id, camera_name: r.camera_name, lat: r.lat, lon: r.lon, size_estimate: r.size_estimate,
    still_url: r.still_url!, status: t.closed ? 'closed' : 'open', created_at: t.created, closed_at: t.closed ?? null, onset_ts: r.onset_ts,
    waste_type: t.waste, destination: DESTINATION[t.waste], after_url: t.closed ? r.after : null, weight_kg: t.kg ?? null,
    recovered_kg: t.recovered ?? null, priority: (hours(r.onset_ts, t.closed) + 2) * WEIGHT[r.size_estimate] * (dry ? 2 : 1),
    keep_dry: dry, holds_water: (['tyre', 'container', 'cups', 'furniture'] as Waste[]).includes(t.waste), open311: null, open311_id: null,
    earlier_dumps: t.earlier, dumped_again: false, clean_days: t.closed ? hours(t.closed) / 24 : null,
  }
}

const tickets = () => rows.filter((r) => r.ticket).map(ticket).sort(byPriority)

export function answer(path: string, body?: unknown): unknown {
  const url = new URL(path, 'http://demo')
  const [, , kind, id, action] = url.pathname.split('/')
  const status = url.searchParams.get('status')
  if (action) {
    const r = rows.find((x) => x.id === decodeURIComponent(id))!
    if (action === 'undo') return Object.assign(r, { status: 'pending', ticket: undefined })
    if (action === 'reject') return Object.assign(r, { status: 'rejected' })
    if (action === 'approve') {
      const b = body as { size: Size; waste_type: Waste }
      const earlier = rows.filter((x) => x.camera_id === r.camera_id && x.ticket && x.onset_ts < r.onset_ts).reduce((n, x) => Math.max(n, x.ticket!.earlier + 1), 0)
      Object.assign(r, { status: 'approved', size_estimate: b.size, ticket: { waste: b.waste_type, created: ago(0), earlier } })
    } else {
      const f = body as FormData
      Object.assign(r.ticket!, { closed: ago(0), kg: Number(f.get('weight_kg')), recovered: Number(f.get('recovered_kg')) })
    }
    return ticket(r)
  }
  if (kind === 'events') return rows.filter((r) => r.status === status)
  if (kind === 'tickets') return tickets().filter((t) => !status || t.status === status)
  if (kind === 'hotspots') {
    return cameras.map((c): Hotspot => {
      const own = rows.filter((r) => r.camera_id === c.camera_id && r.ticket)
      return { ...c, approved_count: own.reduce((n, r) => Math.max(n, r.ticket!.earlier + 1), 0), open_tickets: own.filter((r) => !r.ticket!.closed).length, last_event_ts: null }
    })
  }
  const done = tickets().filter((t) => t.closed_at)
  const n = (s: Event['status']) => rows.filter((r) => r.status === s).length
  const s: Stats = {
    pending: n('pending'), approved: n('approved'), rejected: n('rejected'), open_tickets: tickets().length - done.length,
    median_minutes_dump_to_ticket: median(tickets().map((t) => hours(t.onset_ts, t.created_at) * 60)),
    kg_removed: done.reduce((a, t) => a + t.weight_kg!, 0), kg_recovered: done.reduce((a, t) => a + t.recovered_kg!, 0),
    median_hours_dump_to_clean: median(done.map((t) => hours(t.onset_ts, t.closed_at!))), cleanups: done.length, still_clean: done.length, silent_cameras: [],
  }
  return s
}
