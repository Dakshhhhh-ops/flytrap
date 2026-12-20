import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import { LIGHT, weatherAt, weatherText, worklist, type Weather } from './rain'
import { ago, api, byPriority, cleanPhoto, co2Note, days, DEMO, duration, Locked, newestFirst, priorityLevel, refillOdds, WASTE, wasteName, type Event, type RejectReason, type Size, type Stats, type Ticket, type Waste } from './api'
import MapView from './MapView'

type Tab = 'queue' | 'map' | 'tickets'
type Toast = { id: number; text: string; close: () => void; undo?: () => void }

const fmtTime = (ts: string) => new Date(ts).toLocaleString()

export default function App() {
  const [tab, setTab] = useState<Tab>('queue')
  const [events, setEvents] = useState<Event[] | null>(null)
  const [stats, setStats] = useState<Stats | null>(null)
  const [down, setDown] = useState(false)
  const [undone, setUndone] = useState(0) // makes the ticket list load again
  const [locked, setLocked] = useState(false) // the server wants an access code we do not have
  const [toasts, setToasts] = useState<Toast[]>([])
  const [reviewer, setReviewer] = useState(() => localStorage.getItem('flytrap.reviewer') ?? (DEMO ? 'Demo visitor' : ''))
  const [active, setActive] = useState({ id: '', idx: 0 }) // by id: a new arrival moves every index, and A must not hit another clip
  const [sizes, setSizes] = useState<Record<string, Size>>({}) // corrections to the automatic size, by event
  const [wastes, setWastes] = useState<Record<string, Waste>>({})

  const byKey = useRef(false) // scroll to the active card only once J or K is used, not when the page opens
  const decided = useRef(new Set<string>()) // a poll that began before a decision must not bring the card back

  const toast = useCallback((text: string, undo?: () => void) => {
    const id = Date.now() + Math.random()
    const close = () => setToasts((t) => t.filter((x) => x.id !== id))
    setToasts((t) => [...t, { id, text, close, undo: undo && (() => { close(); undo() }) }])
  }, [])

  const poll = useCallback(async () => {
    try {
      const [ev, st] = await Promise.all([api.events('pending'), api.stats()])
      setEvents(ev.filter((e) => !decided.current.has(e.id)).sort(newestFirst))
      setStats(st)
      setDown(false)
      setLocked(false)
    } catch (e) {
      setLocked(e instanceof Locked)
      setDown(!(e instanceof Locked))
    }
  }, [])

  useEffect(() => {
    poll()
    const t = setInterval(poll, 5000)
    return () => clearInterval(t)
  }, [poll])

  const list = events ?? []
  const at = list.findIndex((e) => e.id === active.id)
  const cur = at >= 0 ? at : Math.min(active.idx, Math.max(list.length - 1, 0)) // decided or gone: the one that took its place
  const curId = list[cur]?.id ?? ''
  useEffect(() => setActive({ id: curId, idx: cur }), [curId, cur])
  const go = (i: number) => list[i] && setActive({ id: list[i].id, idx: i })

  const decide = useCallback(
    async (ev: Event, reason?: RejectReason) => {
      decided.current.add(ev.id)
      setEvents((l) => l && l.filter((e) => e.id !== ev.id)) // optimistic
      try {
        if (reason) await api.reject(ev.id, reviewer, reason)
        else await api.approve(ev.id, reviewer, sizes[ev.id] ?? ev.size_estimate, wastes[ev.id] ?? 'mixed')
        poll() // the totals change now, not at the next poll
        toast(reason ? `Rejected (${reason.replace('_', ' ')}): ${ev.camera_name}` : `Approved, ticket created: ${ev.camera_name}`, async () => {
          try {
            await api.undo(ev.id, reviewer)
            toast(`Back in the queue: ${ev.camera_name}`)
          } catch (e) {
            toast(`Could not undo ${ev.camera_name}: ${(e as Error).message}`)
          }
          decided.current.delete(ev.id) // also after an error: the reply may be lost although the undo worked
          setUndone((n) => n + 1)
          poll()
        })
      } catch (e) {
        decided.current.delete(ev.id)
        setEvents((l) => (l && !l.some((x) => x.id === ev.id) ? [...l, ev].sort(newestFirst) : l))
        toast(`Could not save decision for ${ev.camera_name}: ${(e as Error).message}`)
      }
    },
    [reviewer, sizes, wastes, toast, poll],
  )

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (tab !== 'queue' || !reviewer || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return // a held A must not approve the whole queue
      if ((e.target as HTMLElement).closest('input, select, textarea')) return
      const ev = list[cur]
      const k = e.key.toLowerCase()
      if (k === 'j' || k === 'k') byKey.current = true
      if (k === 'j') go(cur + 1)
      else if (k === 'k') go(cur - 1)
      else if (k === 'a' && ev) decide(ev)
      else if (k === 'r' && ev) decide(ev, 'not_dumping')
      else if (k === 'u') toasts.filter((t) => t.undo).at(-1)?.undo?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [tab, reviewer, list, cur, decide, toasts])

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

      {DEMO && <p className="demo">Try it: approve a clip, open Tickets, then mark it cleaned up. The clips are drawn scenes, not real detections. The photos are real but only examples: they were taken elsewhere and nobody reported them to FlyTrap (<a href="https://github.com/Dakshhhhh-ops/flytrap/blob/main/demo/PHOTOS.md">credits</a>). Your clicks stay in this tab; reload to start over. <a href="https://github.com/Dakshhhhh-ops/flytrap">Code and results</a></p>}
      <StatsBar stats={stats} />
      {down && <p className="banner" role="alert">API unreachable. Retrying every 5 seconds.</p>}

      {!!stats?.silent_cameras?.length && (
        <p className="banner" role="alert">
          Not watching: {stats.silent_cameras.map((c) => `${c.name} (last seen ${fmtTime(c.last_seen_ts)})`).join(', ')}. Check the camera and its worker.
        </p>
      )}

      {/* before main, so that Undo is a few Tab presses away and not behind every card */}
      <div className="toasts" aria-live="polite" role="status">
        {toasts.map((t) => <ToastLine key={t.id} toast={t} />)}
      </div>

      <main>
        {(locked || (tab === 'queue' && !reviewer)) && <ReviewerForm name0={reviewer} locked={locked} onSave={async (n) => {
          if (!DEMO) await api.login()
          localStorage.setItem('flytrap.reviewer', n)
          setReviewer(n)
          poll()
        }} />}
        {!locked && tab === 'queue' && (
          !reviewer ? null
          : events === null ? <p className="empty">{down ? 'Waiting for the API…' : 'Loading…'}</p>
          : list.length === 0 ? <p className="empty">No pending events. New detections will appear here automatically.</p>
          : (
            <>
              <p className="keys">Keys: <kbd>A</kbd> approve · <kbd>R</kbd> reject (not dumping) · <kbd>J</kbd>/<kbd>K</kbd> next/previous · <kbd>U</kbd> undo</p>
              <ol className="queue">
                {list.map((ev, i) => (
                  <Card key={ev.id} ev={ev} active={i === cur} follow={byKey.current} onFocus={() => go(i)} onDecide={decide}
                    size={sizes[ev.id] ?? ev.size_estimate} onSize={(s) => setSizes((m) => ({ ...m, [ev.id]: s }))}
                    waste={wastes[ev.id] ?? 'mixed'} onWaste={(w) => setWastes((m) => ({ ...m, [ev.id]: w }))} />
                ))}
              </ol>
            </>
          )
        )}
        {!locked && tab === 'map' && <MapView />}
        {!locked && tab === 'tickets' && <Tickets reload={undone} toast={toast} reviewer={reviewer} onChange={poll} />}
      </main>
    </>
  )
}

function ToastLine({ toast: { text, close, undo } }: { toast: Toast }) {
  const [held, setHeld] = useState(false) // stays while the mouse or the focus is on it
  useEffect(() => {
    if (held) return
    const t = setTimeout(close, undo ? 12000 : 5000) // long enough to notice a mistake
    return () => clearTimeout(t)
  }, [held]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <p className="toast" onMouseEnter={() => setHeld(true)} onMouseLeave={() => setHeld(false)} onFocus={() => setHeld(true)} onBlur={() => setHeld(false)}>
      {text}{undo && <> <button className="link" onClick={undo}>Undo</button></>}
    </p>
  )
}

function StatsBar({ stats }: { stats: Stats | null }) {
  const h = stats?.median_hours_dump_to_clean
  const items: [string, string | number][] = [
    ['Pending', stats?.pending ?? '–'],
    ['Open tickets', stats?.open_tickets ?? '–'],
    ['Waste removed', stats ? `${stats.kg_removed} kg` : '–'],
    ['Recycled or reused', stats ? `${stats.kg_recovered} kg` : '–'],
    ['Median dump → clean', h == null ? '–' : h < 48 ? `${h.toFixed(1)} h` : `${(h / 24).toFixed(1)} days`],
    ['Cleaned spots still clean', stats?.cleanups ? `${stats.still_clean} of ${stats.cleanups}` : '–'],
  ]
  return (
    <dl className="stats">
      {items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
    </dl>
  )
}

function ReviewerForm({ name0, locked, onSave }: { name0: string; locked: boolean; onSave: (name: string) => Promise<void> }) {
  const [name, setName] = useState(name0)
  const [error, setError] = useState('')
  const [code, setCode] = useState('')
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return
    if (code) sessionStorage.setItem('flytrap.code', code)
    else sessionStorage.removeItem('flytrap.code')
    try {
      await onSave(name.trim())
    } catch (x) {
      setError(x instanceof Locked ? 'That access code is not right.' : `Could not sign in: ${(x as Error).message}`)
    }
  }
  return (
    <form className="reviewer" onSubmit={submit}>
      <label htmlFor="rv">Your name (recorded with every decision)</label>
      <input id="rv" value={name} onChange={(e) => setName(e.target.value)} autoFocus required />
      {!DEMO && <>
        <label htmlFor="rc">{locked ? 'Access code' : 'Access code (only if your team set one)'}</label>
        <input id="rc" type="password" autoComplete="current-password" value={code} onChange={(e) => setCode(e.target.value)} />
      </>}
      <button className="primary" type="submit">Start reviewing</button>
      {error && <p role="alert">{error}</p>}
    </form>
  )
}

function Card({ ev, active, follow, size, waste, onFocus, onSize, onWaste, onDecide }: {
  ev: Event; active: boolean; follow: boolean; size: Size; onFocus: () => void; onSize: (s: Size) => void; waste: Waste; onWaste: (w: Waste) => void; onDecide: (ev: Event, reason?: RejectReason) => void
}) {
  const [reason, setReason] = useState<RejectReason>('not_dumping')
  const el = useRef<HTMLLIElement>(null)
  useEffect(() => { if (active && follow) el.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }, [active, follow])
  return (
    <li
      className={`card${active ? ' active' : ''}`}
      onFocusCapture={onFocus}
      ref={el}
      aria-current={active || undefined}
    >
      <video src={ev.clip_url ?? undefined} poster={ev.still_url ?? undefined} autoPlay muted loop playsInline controls
        aria-label={`Blurred clip from ${ev.camera_name}`} />
      <div className="meta">
        <h2>{ev.camera_name}</h2>
        <dl>
          <div><dt>Onset</dt><dd>{fmtTime(ev.onset_ts)}</dd></div>
          {ev.source === 'manual'
            ? <div><dt>Reported by</dt><dd>A person, from a photo</dd></div>
            : <div><dt>Confidence</dt><dd>{Math.round(ev.confidence * 100)}%</dd></div>}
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
          <div>
            <dt><label htmlFor={`w-${ev.id}`}>Waste type</label></dt>
            <dd>
              <select id={`w-${ev.id}`} value={waste} onChange={(e) => onWaste(e.target.value as Waste)}>
                {WASTE.map((w) => <option key={w} value={w}>{wasteName(w)[0].toUpperCase() + wasteName(w).slice(1)}</option>)}
              </select>
            </dd>
          </div>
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

function Tickets({ toast, reviewer, onChange, reload }: { reload: number; toast: (t: string) => void; reviewer: string; onChange: () => void }) {
  const [tickets, setTickets] = useState<Ticket[] | null>(null)
  const [err, setErr] = useState(false)
  const [closing, setClosing] = useState<string | null>(null)
  const [weather, setWeather] = useState<Record<string, Weather>>({})

  const load = useCallback(() => api.tickets().then((t) => { setTickets(t); setErr(false) }, () => setErr(true)), [])
  useEffect(() => {
    load()
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [load, reload])

  // rain clock: the forecast at each open ticket's spot (cached per spot); a failed forecast shows nothing
  useEffect(() => {
    for (const t of tickets ?? []) {
      if (t.status !== 'open' || t.lat == null || t.lon == null) continue
      weatherAt(t.lat, t.lon).then((w) => setWeather((m) => {
        if (JSON.stringify(m[t.id]) === JSON.stringify(w ?? undefined)) return m
        const { [t.id]: _, ...rest } = m
        return w ? { ...rest, [t.id]: w } : rest
      }))
    }
  }, [tickets])

  if (tickets === null) return <p className="empty">{err ? 'Could not load tickets.' : 'Loading…'}</p>
  if (tickets.length === 0) return <p className="empty">No tickets yet. Approve a clip in the review queue to create one.</p>
  const open = tickets.filter((t) => t.status === 'open').sort(byPriority).sort(worklist(weather, (p) => ['high', 'medium', 'low'].indexOf(priorityLevel(p))))
  const done = tickets.filter((t) => t.status === 'closed').sort((a, b) => b.closed_at!.localeCompare(a.closed_at!))
  const download = async () => {
    const url = URL.createObjectURL(await api.ticketsCsv())
    Object.assign(document.createElement('a'), { href: url, download: 'flytrap-tickets.csv' }).click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return (
    <>
      {!DEMO && <button className="secondary export" onClick={() => download().catch((e) => toast(`Could not export: ${(e as Error).message}`))}>Export all as CSV</button>}
      {open.length === 0 ? <p>No open tickets.</p> : (
        <table className="tickets">
          <caption>Open cleanup tickets: when rain is coming, waste that holds water and then recyclables first, then highest priority</caption>
          <thead><tr><th scope="col">Pile</th><th scope="col">Camera</th><th scope="col">Size</th><th scope="col">Waste</th><th scope="col">Priority</th><th scope="col">Created</th><th scope="col"><span className="sr">Action</span></th></tr></thead>
          <tbody>
            {open.map((t) => (
              <Fragment key={t.id}>
                <tr>
                  <td><img src={t.still_url} alt={`Blurred still of dumped waste at ${t.camera_name}`} /></td>
                  <td>{t.camera_name}{t.earlier_dumps > 0 && <span className="note">Repeat spot: {t.earlier_dumps + 1} dumps in 90 days. {refillOdds(t.earlier_dumps)}</span>}</td>
                  <td data-label="Size">{t.size_estimate}</td>
                  <td data-label="Waste">{wasteName(t.waste_type)} → <strong>{t.destination}</strong>{t.holds_water && <span className="note"><span className="badge high" style={{ textTransform: 'none' }}>Holds water: mosquito risk</span></span>}{t.keep_dry && <span className="note dry">Collect before rain: recyclers can refuse it wet</span>}
                    {weather[t.id] && <span className={`note weather w-${weather[t.id].level}`}><span className="dot" aria-hidden="true" />{weatherText(weather[t.id])}{t.holds_water && weather[t.id].level !== 'dry' && ': moved to the top'}{t.keep_dry && weather[t.id].level === 'likely' && ': moved up'}{t.keep_dry && weather[t.id].level === 'possible' && priorityLevel(t.priority) !== 'high' && ': moved up one level'}</span>}
                    {weather[t.id]?.wind && LIGHT.includes(t.waste_type) && <span className="note weather w-possible"><span className="dot" aria-hidden="true" />Wind up to {weather[t.id].wind!.kmh} km/h from {weather[t.id].wind!.time}: light waste can blow away</span>}
                    {t.open311 && <span className="note">Open311: {t.open311 === 'sent' ? `sent, request ${t.open311_id}` : 'not sent'}</span>}</td>
                  <td data-label="Priority"><span className={`badge ${priorityLevel(t.priority)}`}>{priorityLevel(t.priority)}</span> {t.priority.toFixed(1)}</td>
                  <td data-label="Created" title={fmtTime(t.created_at)}>{ago(t.created_at)}</td>
                  <td><button className="secondary" aria-expanded={closing === t.id} disabled={!reviewer} title={reviewer ? undefined : 'Enter your name in the review queue first'} onClick={() => setClosing(closing === t.id ? null : t.id)}>Mark cleaned up</button></td>
                </tr>
                {closing === t.id && (
                  <tr><td colSpan={7}>
                    <CloseForm ticket={t} onSave={async (photo, kg, recovered) => {
                      const r = await api.closeTicket(t.id, reviewer, photo, kg, recovered)
                      setTickets((l) => l && l.map((x) => (x.id === r.id ? r : x)))
                      setClosing(null)
                      onChange()
                      toast(`Cleaned up: ${kg} kg removed at ${t.camera_name}`)
                    }} />
                  </td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      )}
      {done.length > 0 && (
        <table className="tickets done">
          <caption>Cleaned up</caption>
          <thead><tr><th scope="col">Before</th><th scope="col">After</th><th scope="col">Camera</th><th scope="col">Waste</th><th scope="col">Removed</th><th scope="col">Recycled or reused</th><th scope="col">Dump to clean</th><th scope="col">Ticket to clean</th><th scope="col">Since cleanup</th></tr></thead>
          <tbody>
            {done.map((t) => (
              <tr key={t.id}>
                <td data-label="Before"><img src={t.still_url} alt={`Waste at ${t.camera_name} before cleanup`} /></td>
                <td data-label="After">{t.after_url ? <img src={t.after_url} alt={`${t.camera_name} after cleanup`} /> : '–'}</td>
                <td>{t.camera_name}</td>
                <td data-label="Waste">{wasteName(t.waste_type)}</td>
                <td data-label="Removed">{t.weight_kg == null ? '–' : `${t.weight_kg} kg`}</td>
                <td data-label="Recycled or reused">{t.recovered_kg == null ? '–' : `${t.recovered_kg} kg`}{co2Note(t.waste_type, t.recovered_kg) && <span className="note">{co2Note(t.waste_type, t.recovered_kg)}</span>}</td>
                <td data-label="Dump to clean">{duration(t.onset_ts, t.closed_at!)}</td>
                <td data-label="Ticket to clean">{duration(t.created_at, t.closed_at!)}</td>
                <td data-label="Since cleanup">{t.dumped_again ? <strong>Dumped again after {days(t.clean_days!)}</strong> : <>No new dump for {days(t.clean_days!)}{t.clean_days! < 90 && <span className="note">{refillOdds(t.earlier_dumps)}</span>}</>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}

function CloseForm({ ticket, onSave }: { ticket: Ticket; onSave: (photo: Blob, kg: number, recovered: number) => Promise<void> }) {
  const [photo, setPhoto] = useState<File | null>(null)
  const [kg, setKg] = useState('')
  const [recovered, setRecovered] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await onSave(DEMO ? new Blob() : await cleanPhoto(photo!), Number(kg), Number(recovered))
    } catch (x) {
      setError(`Could not save: ${(x as Error).message}`)
      setBusy(false)
    }
  }

  return (
    <form className="close" onSubmit={submit}>
      <p>Suggested destination for {wasteName(ticket.waste_type)}: <strong>{ticket.destination}</strong>. Keep people and number plates out of the photo, it is not blurred.</p>
      {ticket.earlier_dumps > 0 && <p>This spot was dumped on {ticket.earlier_dumps + 1} times in 90 days. Once it is clear, leave a sign or a free bulky-pickup notice, so that it does not refill.</p>}
      {DEMO ? <p>Demo: a stand-in picture is used, nothing is uploaded.</p>
        : <label>After photo <input type="file" accept="image/*" required onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} /></label>}
      <label>Weight removed (kg) <input type="number" min="0.1" max="20000" step="any" required value={kg} onChange={(e) => setKg(e.target.value)} /></label>
      <label>Of that, recycled or reused (kg) <input type="number" min="0" max={kg || undefined} step="any" required value={recovered} onChange={(e) => setRecovered(e.target.value)} /></label>
      <button className="primary" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save cleanup'}</button>
      {error && <p role="alert">{error}</p>}
    </form>
  )
}
