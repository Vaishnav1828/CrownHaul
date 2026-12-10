import { useCallback, useEffect, useState } from 'react'
import { api } from './api/client'
import { crore, money, shortDate } from './format'
import { isPartialMonth, monthLabel, niceTicks } from './charts'

const STATUS_LABEL = { OK: 'In stock', LOW: 'Low', OUT_OF_STOCK: 'Out of stock' }

function Tile({ label, value, note }) {
  return <div className="tile"><small>{label}</small><strong>{value}</strong>{note && <span className="muted">{note}</span>}</div>
}

function StockBadge({ status }) {
  return <span className={`badge badge-${status.toLowerCase()}`}>{status === 'OK' ? '●' : '▲'} {STATUS_LABEL[status] || status}</span>
}

// ---------------------------------------------------------------- vendor
export function VendorDashboard({ user }) {
  const [data, setData] = useState(null); const [error, setError] = useState(''); const [busy, setBusy] = useState(null)
  const [restock, setRestock] = useState({})
  const load = useCallback(() => api.vendorDashboard().then(setData).catch((err) => setError(err.message)), [])
  useEffect(() => { load() }, [load])
  const act = async (key, action) => {
    setBusy(key); setError('')
    try { await action(); await load() } catch (err) { setError(err.message) } finally { setBusy(null) }
  }
  if (!data) return <main className="page">{error ? <div className="notice error">{error}</div> : <div className="loading">Loading your dashboard…</div>}</main>
  const p = data.performance; const counts = data.shipment_counts
  return <main className="page dashboard">
    <section className="section-intro"><p className="eyebrow">VENDOR DASHBOARD</p><h1>{user.vendor_name || p.vendor_name}</h1>
      <p>Your sales, the shipments waiting to leave your warehouses, and your stock. You only see and change your own warehouses.</p></section>
    {error && <div className="notice error">{error}</div>}
    <div className="tiles">
      <Tile label="Revenue" value={crore(p.revenue)} note={`${p.revenue_share_pct}% of marketplace`} />
      <Tile label="Revenue rank" value={`#${p.revenue_rank}`} note="among all vendors" />
      <Tile label="Units sold" value={Number(p.units_sold).toLocaleString('en-IN')} note={`${Number(p.orders_fulfilled).toLocaleString('en-IN')} orders`} />
      <Tile label="To dispatch" value={(counts.CREATED || 0).toLocaleString('en-IN')} note={`${(counts.IN_TRANSIT || 0).toLocaleString('en-IN')} in transit · ${(counts.DELIVERED || 0).toLocaleString('en-IN')} delivered`} />
    </div>

    <section className="panel"><div className="section-title"><div><p className="eyebrow">DISPATCH QUEUE</p><h2>Shipments to move</h2></div><span className="pill">most urgent 15 waiting · 15 in transit</span></div>
      {data.dispatch_queue.length === 0 ? <p className="muted">Nothing waiting. All shipments are delivered.</p> :
      <div className="table-wrap"><table><thead><tr><th>Shipment</th><th>Order</th><th>Items</th><th>From</th><th>To</th><th>Due</th><th>Status</th><th></th></tr></thead><tbody>
        {data.dispatch_queue.map((s) => { const next = s.shipment_status === 'CREATED' ? 'IN_TRANSIT' : 'DELIVERED'; return <tr key={s.shipment_id}>
          <td>#{s.shipment_id}</td><td>#{s.order_id}</td><td className="items-cell">{s.items}</td><td>{s.warehouse_name}</td><td>{s.destination_city}</td><td>{shortDate(s.estimated_delivery_date)}</td>
          <td><span className="pill">{s.shipment_status === 'CREATED' ? 'Waiting' : 'In transit'}</span></td>
          <td><button className="button secondary small" disabled={busy === `s${s.shipment_id}`} onClick={() => act(`s${s.shipment_id}`, () => api.vendorShipmentStatus(s.shipment_id, next))}>{next === 'IN_TRANSIT' ? 'Mark in transit' : 'Mark delivered'}</button></td>
        </tr> })}
      </tbody></table></div>}
    </section>

    <section className="panel"><div className="section-title"><div><p className="eyebrow">STOCK</p><h2>Your inventory</h2></div><span className="pill">{data.open_reorders.length} open reorder request(s)</span></div>
      <div className="table-wrap"><table><thead><tr><th>Product</th><th>Warehouse</th><th>Quantity</th><th>Reorder level</th><th>Status</th><th>Restock</th></tr></thead><tbody>
        {data.inventory.map((i) => <tr key={i.inventory_id}>
          <td>{i.product_name}</td><td>{i.warehouse_name}</td><td>{i.quantity}</td><td>{i.reorder_level}</td>
          <td><StockBadge status={i.stock_status} />{i.reorder_open === 'Y' && <span className="muted"> · reorder raised</span>}</td>
          <td className="restock-cell"><input type="number" min="1" placeholder="Qty" value={restock[i.inventory_id] || ''} onChange={(event) => setRestock({ ...restock, [i.inventory_id]: event.target.value })} />
            <button className="button secondary small" disabled={!Number(restock[i.inventory_id]) || busy === `i${i.inventory_id}`} onClick={() => act(`i${i.inventory_id}`, async () => { await api.vendorRestock(i.inventory_id, Number(restock[i.inventory_id])); setRestock({ ...restock, [i.inventory_id]: '' }) })}>Add</button></td>
        </tr>)}
      </tbody></table></div>
    </section>
  </main>
}

// ---------------------------------------------------------------- admin
function RevenueChart({ months }) {
  const [hover, setHover] = useState(null)
  const width = 680; const height = 250; const left = 56; const right = 12; const top = 14; const bottom = 30
  const ticks = niceTicks(Math.max(...months.map((m) => m.revenue)) / 1e7)
  const max = ticks[ticks.length - 1] || 1
  const slot = (width - left - right) / months.length; const barWidth = Math.min(46, slot - 2)
  const y = (valueCrore) => top + (height - top - bottom) * (1 - valueCrore / max)
  const partial = months.filter((m, index) => isPartialMonth(months, index))
  return <div className="chart">
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Bar chart of monthly revenue in rupees crore">
      {ticks.map((t) => <g key={t}><line x1={left} x2={width - right} y1={y(t)} y2={y(t)} className="grid" /><text x={left - 8} y={y(t) + 4} textAnchor="end" className="axis">{t}</text></g>)}
      {months.map((m, index) => {
        const value = m.revenue / 1e7; const x = left + slot * index + (slot - barWidth) / 2; const yTop = y(value); const base = y(0)
        const r = Math.min(4, (base - yTop) / 2)
        const path = `M${x},${base} V${yTop + r} Q${x},${yTop} ${x + r},${yTop} H${x + barWidth - r} Q${x + barWidth},${yTop} ${x + barWidth},${yTop + r} V${base} Z`
        return <g key={m.month_start} onMouseEnter={() => setHover(index)} onMouseLeave={() => setHover(null)}>
          <rect x={left + slot * index} y={top} width={slot} height={height - top - bottom} fill="transparent" />
          <path d={path} className={isPartialMonth(months, index) ? 'bar partial' : 'bar'} />
          <text x={x + barWidth / 2} y={height - 10} textAnchor="middle" className="axis">{monthLabel(m.month_start)}</text>
        </g>
      })}
    </svg>
    {hover !== null && <div className="chart-tooltip" style={{ left: `${((left + slot * hover + slot / 2) / width) * 100}%` }}>
      <strong>{monthLabel(months[hover].month_start, true)}</strong>
      <span>Revenue {money(months[hover].revenue)}</span><span>{months[hover].orders.toLocaleString('en-IN')} orders · avg {money(months[hover].avg_order_value)}</span>
      {months[hover].growth_pct !== null && <span>{months[hover].growth_pct > 0 ? '+' : ''}{months[hover].growth_pct}% vs previous month</span>}
    </div>}
    <p className="chart-note">Rs. crore per month, cancelled orders excluded.{partial.length > 0 && ` Lighter bars are part-months with far fewer orders (${partial.map((m) => monthLabel(m.month_start, true)).join(', ')}).`}</p>
    <details><summary>Show as table</summary><div className="table-wrap"><table><thead><tr><th>Month</th><th>Orders</th><th>Revenue</th><th>Running total</th><th>Growth</th></tr></thead><tbody>
      {months.map((m) => <tr key={m.month_start}><td>{monthLabel(m.month_start, true)}</td><td>{m.orders}</td><td>{money(m.revenue)}</td><td>{money(m.running_revenue)}</td><td>{m.growth_pct === null ? '—' : `${m.growth_pct}%`}</td></tr>)}
    </tbody></table></div></details>
  </div>
}

export function AdminDashboard() {
  const [months, setMonths] = useState(null); const [vendors, setVendors] = useState([]); const [low, setLow] = useState([]); const [reorders, setReorders] = useState([])
  const [error, setError] = useState(''); const [refreshing, setRefreshing] = useState(false)
  const load = useCallback(() => Promise.all([api.adminMonthlyRevenue(), api.adminVendorPerformance(), api.adminInventory(), api.adminReorders()])
    .then(([m, v, i, r]) => { setMonths(m); setVendors(v); setLow(i.filter((row) => row.stock_status !== 'OK')); setReorders(r) })
    .catch((err) => setError(err.message)), [])
  useEffect(() => { load() }, [load])
  const refresh = async () => { setRefreshing(true); try { await api.adminRefreshReports(); await load() } catch (err) { setError(err.message) } finally { setRefreshing(false) } }
  if (!months) return <main className="page">{error ? <div className="notice error">{error}</div> : <div className="loading">Loading analytics…</div>}</main>
  const revenue = months.reduce((sum, m) => sum + m.revenue, 0); const orders = months.reduce((sum, m) => sum + m.orders, 0)
  return <main className="page dashboard">
    <section className="section-intro"><p className="eyebrow">ADMIN ANALYTICS</p><h1>Marketplace overview</h1>
      <p>Built on the Oracle reporting objects: <code>mv_monthly_revenue</code>, <code>v_vendor_performance</code> and <code>v_inventory_status</code>.</p></section>
    {error && <div className="notice error">{error}</div>}
    <div className="tiles">
      <Tile label="Revenue" value={crore(revenue)} note="all months" />
      <Tile label="Orders" value={orders.toLocaleString('en-IN')} note={`avg ${money(revenue / orders)}`} />
      <Tile label="Top vendor" value={vendors[0]?.vendor_name || '—'} note={vendors[0] ? `${vendors[0].revenue_share_pct}% of revenue` : ''} />
      <Tile label="Stock alerts" value={low.length} note={`${reorders.length} open reorder request(s)`} />
    </div>
    <section className="panel"><div className="section-title"><div><p className="eyebrow">REVENUE</p><h2>Monthly revenue</h2></div>
      <button className="button secondary small" disabled={refreshing} onClick={refresh}>{refreshing ? 'Refreshing…' : 'Refresh report'}</button></div>
      <RevenueChart months={months} />
    </section>
    <section className="panel"><div className="section-title"><div><p className="eyebrow">VENDORS</p><h2>Leaderboard</h2></div><span className="pill">RANK() · RATIO_TO_REPORT()</span></div>
      <div className="table-wrap"><table><thead><tr><th>Rank</th><th>Vendor</th><th>Revenue</th><th>Share</th><th>Units</th><th>Orders</th><th>Avg review</th></tr></thead><tbody>
        {vendors.filter((v) => v.revenue > 0).slice(0, 10).map((v) => <tr key={v.vendor_id}><td>#{v.revenue_rank}</td><td>{v.vendor_name}</td><td>{crore(v.revenue)}</td><td>{v.revenue_share_pct}%</td><td>{Number(v.units_sold).toLocaleString('en-IN')}</td><td>{Number(v.orders_fulfilled).toLocaleString('en-IN')}</td><td>{v.avg_review_rating ?? '—'}</td></tr>)}
      </tbody></table></div>
    </section>
    <section className="panel"><div className="section-title"><div><p className="eyebrow">STOCK ALERTS</p><h2>Low and out-of-stock items</h2></div></div>
      {low.length === 0 ? <p className="muted">All stock is above its reorder level.</p> :
      <div className="table-wrap"><table><thead><tr><th>Product</th><th>Warehouse</th><th>Vendor</th><th>Quantity</th><th>Reorder level</th><th>Status</th></tr></thead><tbody>
        {low.map((i) => <tr key={i.inventory_id}><td>{i.product_name}</td><td>{i.warehouse_name}</td><td>{i.vendor_name}</td><td>{i.quantity}</td><td>{i.reorder_level}</td><td><StockBadge status={i.stock_status} />{i.reorder_open === 'Y' && <span className="muted"> · reorder raised</span>}</td></tr>)}
      </tbody></table></div>}
    </section>
  </main>
}
