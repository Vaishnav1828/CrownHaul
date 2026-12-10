// Map geometry for the India route map (pure, unit-tested).

// Approximate outline of mainland India as [latitude, longitude] points,
// clockwise from Kashmir.  Hand-simplified (about 70 points): good for a faint
// silhouette behind the network, not for measuring anything.
export const INDIA_OUTLINE = [
  [35.6, 76.8], [35.5, 77.8], [34.6, 78.9], [33.2, 79.3], [32.5, 79.0], [31.3, 79.5], [30.3, 80.2],
  [29.0, 80.3], [28.4, 81.1], [27.5, 82.8], [27.3, 83.9], [26.6, 85.2], [26.4, 86.9], [26.5, 88.1],
  [27.4, 88.1], [28.1, 88.8], [27.2, 88.9], [26.8, 89.8], [26.8, 91.6], [27.0, 92.2], [27.8, 92.0],
  [28.2, 93.4], [28.7, 94.7], [29.4, 95.6], [28.4, 96.7], [27.3, 97.1], [26.6, 95.9], [25.6, 95.0],
  [24.4, 94.3], [23.7, 93.4], [22.2, 93.2], [21.9, 92.6], [23.0, 91.8], [23.9, 91.6], [24.4, 92.2],
  [25.1, 92.4], [25.2, 90.3], [25.6, 89.9], [26.2, 89.7], [25.3, 88.5], [24.3, 88.6], [23.2, 88.8],
  [22.4, 89.0], [21.6, 89.1], [21.6, 88.1], [21.5, 87.2], [20.3, 86.6], [19.6, 85.4], [18.6, 84.3],
  [17.7, 83.3], [16.6, 82.2], [15.8, 80.9], [15.1, 80.1], [13.6, 80.3], [12.2, 80.0], [10.8, 79.8],
  [10.3, 79.3], [9.3, 79.0], [8.1, 77.5], [8.6, 76.9], [10.0, 76.2], [11.3, 75.7], [12.9, 74.8],
  [14.8, 74.1], [15.6, 73.7], [17.2, 73.2], [18.9, 72.8], [20.3, 72.8], [21.1, 72.6], [22.2, 72.6],
  [21.6, 72.1], [20.8, 71.0], [21.4, 69.7], [22.3, 69.1], [22.6, 70.3], [23.0, 68.6], [23.7, 68.2],
  [24.3, 68.8], [24.6, 71.0], [26.0, 70.2], [27.8, 70.5], [28.9, 72.2], [30.0, 73.4], [31.0, 74.5],
  [32.4, 74.7], [33.4, 74.0], [34.4, 73.9], [35.0, 75.4],
]

const WEST = 67.5; const EAST = 98.0; const NORTH = 37.0; const SOUTH = 6.0
const LON_SCALE = Math.cos((21.5 * Math.PI) / 180)   // equirectangular, true at mid-India
export const MAP_SCALE = 20
export const MAP_WIDTH = Math.round((EAST - WEST) * LON_SCALE * MAP_SCALE)
export const MAP_HEIGHT = Math.round((NORTH - SOUTH) * MAP_SCALE)

export function project(lat, lon) {
  return [Number(((lon - WEST) * LON_SCALE * MAP_SCALE).toFixed(1)), Number(((NORTH - lat) * MAP_SCALE).toFixed(1))]
}

export function outlinePath() {
  return INDIA_OUTLINE.map(([lat, lon], i) => `${i ? 'L' : 'M'}${project(lat, lon).join(',')}`).join(' ') + ' Z'
}

// Cheapest route by shipping cost over the (undirected) road network: the same
// rule the API's Dijkstra uses, so the map draws what the backend would choose.
export function cheapestPath(routes, from, to) {
  if (from === to) return [from]
  const adjacent = new Map()
  for (const r of routes) {
    for (const [a, b] of [[r.source_location_id, r.destination_location_id], [r.destination_location_id, r.source_location_id]]) {
      if (!adjacent.has(a)) adjacent.set(a, [])
      adjacent.get(a).push([b, r.shipping_cost])
    }
  }
  const cost = new Map([[from, 0]]); const previous = new Map(); const done = new Set()
  while (true) {
    let current = null
    for (const [node, value] of cost) if (!done.has(node) && (current === null || value < cost.get(current))) current = node
    if (current === null) return null
    if (current === to) break
    done.add(current)
    for (const [next, weight] of adjacent.get(current) || []) {
      const candidate = cost.get(current) + weight
      if (!cost.has(next) || candidate < cost.get(next)) { cost.set(next, candidate); previous.set(next, current) }
    }
  }
  const path = [to]
  while (path[0] !== from) path.unshift(previous.get(path[0]))
  return path
}

// Find a location id by its display name (route responses carry names).
export function idsForNames(locations, names) {
  const byName = new Map(locations.map((l) => [l.location_name, l.location_id]))
  return names.map((name) => byName.get(name)).filter((id) => id !== undefined)
}

// Total distance and shipping cost along consecutive stops of a path.
export function pathTotals(routes, ids) {
  let km = 0; let cost = 0
  for (let i = 1; i < ids.length; i += 1) {
    const edge = routes.find((r) => (r.source_location_id === ids[i - 1] && r.destination_location_id === ids[i])
      || (r.source_location_id === ids[i] && r.destination_location_id === ids[i - 1]))
    if (!edge) return null
    km += edge.distance_km; cost += edge.shipping_cost
  }
  return { km: Math.round(km), cost: Math.round(cost * 100) / 100, legs: ids.length - 1 }
}

// Place city labels to the right, left, above or below their dot, taking the
// first spot that does not overlap a label already placed. Returns, per id,
// { x, y, anchor } for an SVG <text>. Widths are estimated from the text length.
export function placeLabels(items, { charWidth = 8.6, height = 16, gap = 10 } = {}) {
  const placed = []; const result = new Map()
  const overlaps = (box) => placed.some((b) => box.x1 < b.x2 && box.x2 > b.x1 && box.y1 < b.y2 && box.y2 > b.y1)
  for (const { id, x, y, text } of items) {
    const w = text.length * charWidth
    const options = [
      { x: x + gap, y: y + 5, anchor: 'start', box: { x1: x + gap, x2: x + gap + w, y1: y - height / 2, y2: y + height / 2 } },
      { x: x - gap, y: y + 5, anchor: 'end', box: { x1: x - gap - w, x2: x - gap, y1: y - height / 2, y2: y + height / 2 } },
      { x, y: y - gap - 2, anchor: 'middle', box: { x1: x - w / 2, x2: x + w / 2, y1: y - gap - height, y2: y - gap } },
      { x, y: y + gap + height - 2, anchor: 'middle', box: { x1: x - w / 2, x2: x + w / 2, y1: y + gap, y2: y + gap + height } },
    ]
    const choice = options.find((o) => !overlaps(o.box)) || options[0]
    placed.push(choice.box); placed.push({ x1: x - 6, x2: x + 6, y1: y - 6, y2: y + 6 })
    result.set(id, { x: choice.x, y: choice.y, anchor: choice.anchor })
  }
  return result
}

// A viewBox around the given points with padding, never smaller than minSize.
export function fitBox(points, { pad = 60, padX = pad, minSize = 240 } = {}) {
  if (!points.length) return null
  let x1 = Math.min(...points.map((p) => p[0])) - padX; let x2 = Math.max(...points.map((p) => p[0])) + padX
  let y1 = Math.min(...points.map((p) => p[1])) - pad; let y2 = Math.max(...points.map((p) => p[1])) + pad
  if (x2 - x1 < minSize) { const c = (x1 + x2) / 2; x1 = c - minSize / 2; x2 = c + minSize / 2 }
  if (y2 - y1 < minSize) { const c = (y1 + y2) / 2; y1 = c - minSize / 2; y2 = c + minSize / 2 }
  return [x1, y1, x2 - x1, y2 - y1].map((v) => Math.round(v))
}
