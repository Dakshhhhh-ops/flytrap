import { useEffect, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { api, priorityLevel, type Level } from './api'

maplibregl.setWorkerUrl(workerUrl) // the bundler does not emit MapLibre's worker by itself

// OpenFreeMap: OSM data, free for app use, no key (tile.openstreetmap.org blocks apps)
const style = 'https://tiles.openfreemap.org/styles/positron'

const COLOUR: Record<Level, string> = { high: '#b91c1c', medium: '#ea580c', low: '#ca8a04' }

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)

export default function MapView() {
  const el = useRef<HTMLDivElement>(null)
  const [err, setErr] = useState(false)

  useEffect(() => {
    const map = new maplibregl.Map({ container: el.current!, style, center: [0, 20], zoom: 1 })
    map.addControl(new maplibregl.NavigationControl(), 'top-right')
    let dead = false
    const loaded = new Promise((done) => map.once('load', done))

    // pins and position do not wait for the map tiles, which can be slow or blocked
    const start = async () => {
      try {
        const [hsAll, tsAll] = await Promise.all([api.hotspots(), api.tickets('open')])
        // cameras missing from cameras.json have no coordinates
        const hs = hsAll.filter((h) => h.lat != null && h.lon != null) as (typeof hsAll[number] & { lat: number; lon: number })[]
        const ts = tsAll.filter((t) => t.lat != null && t.lon != null) as (typeof tsAll[number] & { lat: number; lon: number })[]
        if (dead) return
        const addHotspots = () => {
          map.addSource('hot', {
            type: 'geojson',
            data: {
              type: 'FeatureCollection',
              features: hs.map((h) => ({
                type: 'Feature',
                geometry: { type: 'Point', coordinates: [h.lon, h.lat] },
                properties: { ...h },
              })),
            },
          })
          map.addLayer({
            id: 'hot', type: 'circle', source: 'hot',
            paint: {
              'circle-radius': ['interpolate', ['linear'], ['get', 'approved_count'], 0, 8, 20, 40],
              'circle-color': '#c2410c', 'circle-opacity': 0.35,
              'circle-stroke-color': '#7c2d12', 'circle-stroke-width': 2,
            },
          })
          map.on('click', 'hot', (e) => {
            const p = e.features![0].properties as Record<string, string | number>
            new maplibregl.Popup().setLngLat(e.lngLat)
              .setHTML(`<strong>${esc(String(p.name))}</strong><br>${p.approved_count} approved · ${p.open_tickets} open`)
              .addTo(map)
          })
          map.on('mouseenter', 'hot', () => (map.getCanvas().style.cursor = 'pointer'))
          map.on('mouseleave', 'hot', () => (map.getCanvas().style.cursor = ''))
        }
        loaded.then(() => { if (!dead) addHotspots() })

        for (const t of ts) {
          const popup = new maplibregl.Popup({ offset: 25 }).setHTML(
            `<strong>${esc(t.camera_name)}</strong><br>${esc(t.size_estimate)} pile · priority ${t.priority.toFixed(1)}` +
            `<img class="popup-still" src="${esc(t.still_url)}" alt="Blurred still of dumped waste at ${esc(t.camera_name)}">`,
          )
          const m = new maplibregl.Marker({ color: COLOUR[priorityLevel(t.priority)] }).setLngLat([t.lon, t.lat]).setPopup(popup).addTo(map)
          m.getElement().setAttribute('aria-label', `Open ticket at ${t.camera_name}, priority ${t.priority.toFixed(1)}`)
        }

        const pts = [...hs, ...ts]
        if (pts.length) {
          const b = new maplibregl.LngLatBounds()
          pts.forEach((p) => b.extend([p.lon, p.lat]))
          map.fitBounds(b, { padding: 60, maxZoom: 15, duration: 0 })
        }
      } catch {
        if (!dead) setErr(true)
      }
    }
    start()
    return () => { dead = true; map.remove() }
  }, [])

  return (
    <section aria-label="Hotspot map">
      {err && <p className="banner" role="alert">Could not load hotspots or tickets.</p>}
      <p className="legend">Circles: hotspots sized by approved dumps. Pins: open tickets, <span style={{ color: COLOUR.high }}>■</span> high, <span style={{ color: COLOUR.medium }}>■</span> medium, <span style={{ color: COLOUR.low }}>■</span> low priority.</p>
      <div ref={el} className="map" />
    </section>
  )
}
