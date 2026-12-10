import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api/client'
import { MAP_HEIGHT, MAP_WIDTH, fitBox, outlinePath, placeLabels, project } from './mapGeo'

let networkRequest = null
export function useNetwork() {
  const [network, setNetwork] = useState(null)
  useEffect(() => {
    let cancelled = false
    networkRequest = networkRequest || api.network().catch((error) => { networkRequest = null; throw error })
    networkRequest.then((value) => !cancelled && setNetwork(value)).catch(() => {})
    return () => { cancelled = true }
  }, [])
  return network
}

const OUTLINE = outlinePath()
const shortCity = (location) => location.city || location.location_name.replace(/ Central$/, '')

// India road network with highlighted paths.
//   paths: [{ ids: [location ids in travel order], tone: 'pick' | 'alt' }]
//   The first 'pick' path flows from its first stop (warehouse) to its last (customer).
// Rendered size of an element (callback ref), so map text and dots keep a fixed on-screen size.
function useSize() {
  const [size, setSize] = useState([0, 0]); const observer = useRef(null)
  const ref = useCallback((node) => {
    observer.current?.disconnect(); observer.current = null
    if (!node || typeof ResizeObserver === 'undefined') return
    observer.current = new ResizeObserver(([entry]) => setSize([entry.contentRect.width, entry.contentRect.height]))
    observer.current.observe(node)
  }, [])
  return [ref, size]
}

export default function RouteMap({ network, paths = [], className = '', label, fit = false }) {
  const [svgRef, [renderedWidth, renderedHeight]] = useSize()
  if (!network) return <div className={`route-map route-map-empty ${className}`} aria-hidden="true" />
  const byId = new Map(network.locations.filter((l) => l.latitude != null).map((l) => [l.location_id, l]))
  const point = (id) => { const l = byId.get(id); return l ? project(l.latitude, l.longitude) : null }
  const line = (ids) => ids.map(point).filter(Boolean).map((p, i) => `${i ? 'L' : 'M'}${p.join(',')}`).join(' ')
  // Endpoints of the chosen ('pick') paths are highlighted; every other stop is a plain labelled 'via'.
  const onPath = new Map()
  for (const path of paths) path.ids.forEach((id, index) => {
    const end = index === path.ids.length - 1 ? 'end' : index === 0 ? 'start' : 'via'
    const role = path.tone === 'pick' ? end : 'via'
    if (!onPath.has(id) || onPath.get(id) === 'via') onPath.set(id, role)
  })
  const ordered = [...paths].sort((a, b) => (a.tone === 'pick') - (b.tone === 'pick'))
  const full = [-10, -10, MAP_WIDTH + 20, MAP_HEIGHT + 20]
  const box = (fit && fitBox(paths.flatMap((p) => p.ids.map(point).filter(Boolean)), { pad: 60, padX: 125, minSize: 280 })) || full
  const k = renderedWidth && renderedHeight ? Math.max(box[2] / renderedWidth, box[3] / renderedHeight) : 1   // SVG units per screen pixel
  const labelled = [...byId.values()].filter((l) => onPath.has(l.location_id))
    .sort((a, b) => (onPath.get(a.location_id) === 'via') - (onPath.get(b.location_id) === 'via'))
    .map((l) => { const [x, y] = project(l.latitude, l.longitude); return { id: l.location_id, x, y, text: shortCity(l) } })
  const spots = placeLabels(labelled, { charWidth: 8 * k, height: 16 * k, gap: 9 * k })
  return <figure className={`route-map ${fit ? 'route-map-fit' : ''} ${className}`}>
    <svg ref={svgRef} viewBox={box.join(' ')} role="img" aria-label={label || 'Map of the CrownHaul delivery network across India'}>
      <path d={OUTLINE} className="land" />
      {network.routes.map((r) => { const a = point(r.source_location_id); const b = point(r.destination_location_id); return a && b ? <line key={r.route_id} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} className="road" /> : null })}
      {ordered.map((path, index) => <g key={`${path.ids.join('-')}-${index}`} className={`trip trip-${path.tone}`}>
        <path d={line(path.ids)} className="trip-base" />
        {path.tone === 'pick' && <path d={line(path.ids)} className="trip-flow" />}
      </g>)}
      {[...byId.values()].map((l) => {
        const [x, y] = project(l.latitude, l.longitude); const role = onPath.get(l.location_id); const spot = spots.get(l.location_id)
        const size = (role === 'start' || role === 'end' ? 5 : 3.6) * k
        return <g key={l.location_id} className={`city city-${l.location_type.toLowerCase()} ${role ? `city-${role}` : ''}`}>
          {l.location_type === 'WAREHOUSE' ? <rect x={x - size} y={y - size} width={size * 2} height={size * 2} rx={1.5 * k} /> : <circle cx={x} cy={y} r={l.location_type === 'HUB' ? size * 0.85 : size} />}
          {spot && <text x={spot.x} y={spot.y} textAnchor={spot.anchor} style={{ fontSize: `${(role === 'via' ? 12.5 : 14.5) * k}px` }}>{shortCity(l)}</text>}
        </g>
      })}
    </svg>
  </figure>
}

export function MapKey() {
  return <ul className="map-key">
    <li><i className="key-warehouse" />Warehouse</li>
    <li><i className="key-hub" />Hub</li>
    <li><i className="key-zone" />Customer zone</li>
    <li><i className="key-road" />Road</li>
  </ul>
}
