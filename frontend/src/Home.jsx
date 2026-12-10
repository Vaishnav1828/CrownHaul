import { useEffect, useMemo, useState } from 'react'
import { api } from './api/client'
import { CategoryIcon } from './icons'
import { cheapestPath, pathTotals } from './mapGeo'
import RouteMap, { MapKey, useNetwork } from './RouteMap'

// Sample trips for the hero map: warehouse city -> customer city, by location id.
const DEMO_TRIPS = [[1, 12], [8, 18], [5, 13], [2, 17], [9, 11]]
const reducedMotion = () => globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches

const cityOf = (network, id) => network.locations.find((l) => l.location_id === id)?.city || `Location ${id}`

export default function Home({ onBrowse }) {
  const network = useNetwork()
  const [categories, setCategories] = useState([])
  const [tripIndex, setTripIndex] = useState(0)
  useEffect(() => { api.categories().then(setCategories).catch(() => {}) }, [])
  useEffect(() => {
    if (reducedMotion()) return undefined
    const timer = setInterval(() => setTripIndex((i) => (i + 1) % DEMO_TRIPS.length), 4200)
    return () => clearInterval(timer)
  }, [])

  const trip = useMemo(() => {
    if (!network) return null
    const [from, to] = DEMO_TRIPS[tripIndex]
    const ids = cheapestPath(network.routes, from, to)
    return ids && { ids, from: cityOf(network, from), to: cityOf(network, to), ...pathTotals(network.routes, ids) }
  }, [network, tripIndex])
  const productCount = categories.reduce((sum, c) => sum + c.product_count, 0)

  return <main className="home">
    <section className="home-hero">
      <div className="hero-copy">
        <h1>Every order takes the cheapest road.</h1>
        <p className="lede">CrownHaul compares every seller's price, rating and stock, routes each shipment over the lowest-cost roads between {network ? network.locations.length : 18} Indian cities, and splits your cart across warehouses when that costs less.</p>
        <div className="actions"><button className="button" onClick={() => onBrowse(null)}>Browse the catalog</button><a className="button ghost" href="#how">How an order moves</a></div>
        {trip && <div className="trip-caption" aria-live="polite">
          <strong>{trip.from} warehouse to {trip.to}</strong>
          <span>{trip.legs} {trip.legs === 1 ? 'road' : 'roads'}, {trip.km.toLocaleString('en-IN')} km: the lowest shipping cost on the network</span>
        </div>}
      </div>
      <div className="hero-map">
        <RouteMap network={network} paths={trip ? [{ ids: trip.ids, tone: 'pick' }] : []} label={trip ? `Cheapest route from ${trip.from} to ${trip.to}` : undefined} />
        <MapKey />
      </div>
    </section>

    <section className="home-section">
      <div className="section-head"><h2>Shop by category</h2>{productCount > 0 && <p className="muted">{productCount} products, each sold by several vendors.</p>}</div>
      <div className="category-strip">{categories.map((c) => <button key={c.category_id} className="category-tile" onClick={() => onBrowse(c.category_id)}>
        <CategoryIcon name={c.category_name} size={28} /><span>{c.category_name}</span><small>{c.product_count} products</small>
      </button>)}</div>
    </section>

    <section className="home-section" id="how">
      <div className="section-head"><h2>How an order moves</h2></div>
      <ol className="steps">
        <li><h3>Compare sellers</h3><p>Every vendor warehouse with enough stock is scored on price, seller rating, stock depth and shipping cost.</p></li>
        <li><h3>Find the road</h3><p>Dijkstra's algorithm runs over the road network to price the trip from each warehouse to your city.</p></li>
        <li><h3>Split and commit</h3><p>A whole cart can be split across warehouses when that is cheaper. Stock is locked and the order is written in one Oracle transaction, so it goes through completely or not at all.</p></li>
      </ol>
    </section>
  </main>
}
