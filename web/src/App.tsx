import { useCallback, useEffect, useState } from 'react'
import { ago, api, byPriority, newestFirst, priorityLevel, type Event, type RejectReason, type Size, type Stats, type Ticket } from './api'
import MapView from './MapView'

type Tab = 'queue' | 'map' | 'tickets'
type Toast = { id: number; text: string }

const fmtTime = (ts: string) => new Date(ts).toLocaleString()

export default function App() {
  const [tab, setTab] = useState<Tab>('queue')
  const [events, setEvents] = useState<Event[] | null>(null)
  const [stats, setStats] = useState<Stats | null>(null)
  const [down, setDown] = useState(false)
  const [toasts, setToasts] = useState<Toast[]>([])
  const [reviewer, setReviewer] = useState(() => localStorage.getItem('flytrap.reviewer') ?? '')
  const [idx, setIdx] = useState(0)
  const [sizes, setSizes] = useState<Record<string, Size>>({}) // corrections to the automatic size, by event

  const toast = useCallback((text: string) => {
    const id = Date.now() + Math.random()
    setToasts((t) => [...t, { id, text }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000)
  }, [])

  const poll = useCallback(async () => {
    try {
      const [ev, st] = await Promise.all([api.events('pending'), api.stats()])
      setEvents(ev.sort(newestFirst))
      setStats(st)
      setDown(false)
    } catch {
      setDown(true)
    }
  }, [])

  useEffect(() => {
    poll()
    const t = setInterval(poll, 5000)
    return () => clearInterval(t)
  }, [poll])

  const list = events ?? []
  const cur = Math.min(idx, Math.max(list.length - 1, 0))

  const decide = useCallback(
    async (ev: Event, reason?: RejectReason) => {
      setEvents((l) => l && l.filter((e) => e.id !== ev.id)) // optimistic
      try {
        if (reason) await api.reject(ev.id, reviewer, reason)
        else await api.approve(ev.id, reviewer, sizes[ev.id] ?? ev.size_estimate)
        toast(reason ? `Rejected (${reason.replace('_', ' ')}): ${ev.camera_name}` : `Approved, ticket created: ${ev.camera_name}`)
      } catch (e) {
        setEvents((l) => (l && !l.some((x) => x.id === ev.id) ? [...l, ev].sort(newestFirst) : l))
        toast(`Could not save decision for ${ev.camera_name}: ${(e as Error).message}`)
      }
    },
    [reviewer, sizes, toast],
  )

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (tab !== 'queue' || !reviewer || e.ctrlKey || e.metaKey || e.altKey) return
      if ((e.target as HTMLElement).closest('input, select, textarea')) return
      const ev = list[cur]
      const k = e.key.toLowerCase()
      if (k === 'j') setIdx(Math.min(cur + 1, list.length - 1))
      else if (k === 'k') setIdx(Math.max(cur - 1, 0))
      else if (k === 'a' && ev) decide(ev)
      else if (k === 'r' && ev) decide(ev, 'not_dumping')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [tab, reviewer, list, cur, decide])

  return (
    <>
      <header className="top">
        <h1>FlyTrap <span>review console</span></h1>
        <nav aria-label="Views">
          {(['queue', 'map', 'tickets'] as Tab[]).map((t) => (
            <button key={t} className="tab" aria-current={tab === t ? 'page' : undefined} onClick={() => setTab(t)}>
              {t === 'queue' ? `Review queue${events ? ` (${events.length})` : ''}` : t[0].toUpperCase() + t.slice(1)}
            </button>
          ))}
        </nav>
        {reviewer && (
          <p className="who">
            Reviewer: <strong>{reviewer}</strong>{' '}
            <button className="link" onClick={() => { localStorage.removeItem('flytrap.reviewer'); setReviewer('') }}>change</button>
          </p>
        )}
      </header>

      <StatsBar stats={stats} />
      {down && <p className="banner" role="alert">API unreachable. Retrying every 5 seconds.</p>}

      <main>
        {tab === 'queue' && (
          !reviewer ? <ReviewerForm onSave={(n) => { localStorage.setItem('flytrap.reviewer', n); setReviewer(n) }} />
          : events === null ? <p className="empty">{down ? 'Waiting for the API…' : 'Loading…'}</p>
          : list.length === 0 ? <p className="empty">No pending events. New detections will appear here automatically.</p>
          : (
            <>
              <p className="keys">Keys: <kbd>A</kbd> approve · <kbd>R</kbd> reject (not dumping) · <kbd>J</kbd>/<kbd>K</kbd> next/previous</p>
              <ol className="queue">
                {list.map((ev, i) => (
                  <Card key={ev.id} ev={ev} active={i === cur} onFocus={() => setIdx(i)} onDecide={decide}
                    size={sizes[ev.id] ?? ev.size_estimate} onSize={(s) => setSizes((m) => ({ ...m, [ev.id]: s }))} />
                ))}
              </ol>
            </>
          )
        )}
        {tab === 'map' && <MapView />}
        {tab === 'tickets' && <Tickets toast={toast} reviewer={reviewer} />}
      </main>

      <div className="toasts" aria-live="polite" role="status">
        {toasts.map((t) => <p key={t.id} className="toast">{t.text}</p>)}
      </div>
    </>
  )
}

function StatsBar({ stats }: { stats: Stats | null }) {
  const m = stats?.median_minutes_dump_to_ticket
  const items: [string, string | number][] = [
    ['Pending', stats?.pending ?? '–'],
    ['Approved', stats?.approved ?? '–'],
    ['Rejected', stats?.rejected ?? '–'],
    ['Open tickets', stats?.open_tickets ?? '–'],
    ['Median dump → ticket', m == null ? '–' : `${Math.round(m)} min`],
  ]
  return (
    <dl className="stats">
      {items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
    </dl>
  )
}

function ReviewerForm({ onSave }: { onSave: (name: string) => void }) {
  const [name, setName] = useState('')
  return (
    <form className="reviewer" onSubmit={(e) => { e.preventDefault(); if (name.trim()) onSave(name.trim()) }}>
      <label htmlFor="rv">Your name (recorded with every decision)</label>
      <input id="rv" value={name} onChange={(e) => setName(e.target.value)} autoFocus required />
      <button className="primary" type="submit">Start reviewing</button>
    </form>
  )
}

function Card({ ev, active, size, onFocus, onSize, onDecide }: {
  ev: Event; active: boolean; size: Size; onFocus: () => void; onSize: (s: Size) => void; onDecide: (ev: Event, reason?: RejectReason) => void
}) {
  const [reason, setReason] = useState<RejectReason>('not_dumping')
  return (
    <li
      className={`card${active ? ' active' : ''}`}
      onFocusCapture={onFocus}
      ref={(el) => { if (active && el) el.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }}
      aria-current={active || undefined}
    >
      <video src={ev.clip_url} poster={ev.still_url} autoPlay muted loop playsInline controls
        aria-label={`Blurred clip from ${ev.camera_name}`} />
      <div className="meta">
        <h2>{ev.camera_name}</h2>
        <dl>
          <div><dt>Onset</dt><dd>{fmtTime(ev.onset_ts)}</dd></div>
          <div><dt>Confidence</dt><dd>{Math.round(ev.confidence * 100)}%</dd></div>
          <div>
            <dt><label htmlFor={`s-${ev.id}`}>Size (correct if wrong)</label></dt>
            <dd>
              <select id={`s-${ev.id}`} value={size} onChange={(e) => onSize(e.target.value as Size)}>
                <option value="small">Small</option>
                <option value="medium">Medium</option>
                <option value="large">Large</option>
              </select>
            </dd>
          </div>
          <div><dt>Type</dt><dd>{ev.dump_type}</dd></div>
        </dl>
        <div className="actions">
          <button className="primary" onClick={() => onDecide(ev)}>Approve</button>
          <label className="sr" htmlFor={`r-${ev.id}`}>Reject reason</label>
          <select id={`r-${ev.id}`} value={reason} onChange={(e) => setReason(e.target.value as RejectReason)}>
            <option value="not_dumping">Not dumping</option>
            <option value="duplicate">Duplicate</option>
            <option value="other">Other</option>
          </select>
          <button className="secondary" onClick={() => onDecide(ev, reason)}>Reject</button>
        </div>
      </div>
    </li>
  )
}

function Tickets({ toast, reviewer }: { toast: (t: string) => void; reviewer: string }) {
  const [tickets, setTickets] = useState<Ticket[] | null>(null)
  const [err, setErr] = useState(false)

  useEffect(() => {
    const load = () => api.tickets('open').then((t) => { setTickets(t); setErr(false) }, () => setErr(true))
    load()
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [])

  const close = async (t: Ticket) => {
    setTickets((l) => l && l.filter((x) => x.id !== t.id))
    try {
      await api.closeTicket(t.id, reviewer)
      toast(`Ticket closed: ${t.camera_name}`)
    } catch (e) {
      setTickets((l) => (l ? [...l, t] : [t]))
      toast(`Could not close ticket for ${t.camera_name}: ${(e as Error).message}`)
    }
  }

  if (tickets === null) return <p className="empty">{err ? 'Could not load tickets.' : 'Loading…'}</p>
  if (tickets.length === 0) return <p className="empty">No open tickets. Approve a clip in the review queue to create one.</p>
  return (
    <table className="tickets">
      <caption>Open cleanup tickets, highest priority first</caption>
      <thead><tr><th scope="col">Pile</th><th scope="col">Camera</th><th scope="col">Size</th><th scope="col">Priority</th><th scope="col">Created</th><th scope="col"><span className="sr">Action</span></th></tr></thead>
      <tbody>
        {[...tickets].sort(byPriority).map((t) => (
          <tr key={t.id}>
            <td><img src={t.still_url} alt={`Blurred still of dumped waste at ${t.camera_name}`} /></td>
            <td>{t.camera_name}</td>
            <td>{t.size_estimate}</td>
            <td><span className={`badge ${priorityLevel(t.priority)}`}>{priorityLevel(t.priority)}</span> {t.priority.toFixed(1)}</td>
            <td title={fmtTime(t.created_at)}>{ago(t.created_at)}</td>
            <td><button className="secondary" disabled={!reviewer} title={reviewer ? undefined : 'Enter your name in the review queue first'} onClick={() => close(t)}>Mark cleaned up</button></td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
