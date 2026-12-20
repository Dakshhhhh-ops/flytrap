import { expect, test } from 'vitest'
import type { Event, Stats, Ticket } from './api'
import { answer } from './demo'

test('the demo follows one event from the queue to a closed ticket', () => {
  const [ev] = answer('/api/events?status=pending') as Event[]
  const tickets = (answer('/api/tickets') as Ticket[]).length
  answer(`/api/events/${ev.id}/approve`, { reviewer: 'a', size: 'small', waste_type: 'mixed' })
  answer(`/api/events/${ev.id}/undo`, { reviewer: 'a' })
  expect((answer('/api/tickets') as Ticket[]).length).toBe(tickets)
  const t = answer(`/api/events/${ev.id}/approve`, { reviewer: 'a', size: 'large', waste_type: 'cardboard' }) as Ticket
  expect([t.status, t.destination, t.keep_dry, t.size_estimate]).toEqual(['open', 'recycle', true, 'large'])
  expect((answer('/api/events?status=pending') as Event[]).some((e) => e.id === ev.id)).toBe(false)
  const f = new FormData()
  f.set('weight_kg', '12')
  f.set('recovered_kg', '9')
  expect((answer(`/api/tickets/${t.id}/close`, f) as Ticket).after_url).toContain('after.jpg')
  const s = answer('/api/stats') as Stats
  expect([s.kg_removed, s.kg_recovered, s.cleanups, s.pending]).toEqual([12, 9, 1, 4])
})
