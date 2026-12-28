import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, setAuthToken, setUnauthorizedHandler } from './api/client'
import { buildCartItem, buildOrderRequest, defaultSelection, optionKey, selectOption } from './fulfillmentSelection'
import { groupOrders, hasOrderHistory } from './orderHistory'
import { canOpen, clearSession, homeFor, loadSession, navFor, saveSession } from './session'
import { money } from './format'
import Login from './Login'
import Home from './Home'
import { AdminDashboard, VendorDashboard } from './Dashboards'
import { buildMultiOrderRequest, groupPlanByWarehouse, routesForGroups, validateCartForPlanning } from './cartCheckout'
import { defaultLocationId, locationLabel, locationName, sortLocations } from './locations'
import { CategoryIcon } from './icons'
import RouteMap, { useNetwork } from './RouteMap'


let locationsRequest = null
function useLocations() {
  const [locations, setLocations] = useState([])
  useEffect(() => {
    let cancelled = false
    locationsRequest = locationsRequest || api.locations().catch((error) => { locationsRequest = null; throw error })
    locationsRequest.then((value) => !cancelled && setLocations(sortLocations(value))).catch(() => {})
    return () => { cancelled = true }
  }, [])
  return locations
}

let categoriesRequest = null
function useCategories() {
  const [categories, setCategories] = useState([])
  useEffect(() => {
    let cancelled = false
    categoriesRequest = categoriesRequest || api.categories().catch((error) => { categoriesRequest = null; throw error })
    categoriesRequest.then((value) => !cancelled && setCategories(value)).catch(() => {})
    return () => { cancelled = true }
  }, [])
  return categories
}

function LocationSelect({ value, onChange, label = 'Deliver to' }) {
  const locations = useLocations()
  useEffect(() => { if (value == null && locations.length) onChange(defaultLocationId(locations)) }, [value, locations, onChange])
  return <label>{label}<select value={value ?? ''} onChange={(event) => onChange(Number(event.target.value))}>{locations.length === 0 && <option value={value ?? ''}>Loading cities…</option>}{locations.map((location) => <option key={location.location_id} value={location.location_id}>{locationLabel(location)}</option>)}</select></label>
}

function PaymentSelect({ value, onChange }) {
  return <label>Payment<select value={value} onChange={(event) => onChange(event.target.value)}><option value="UPI">UPI</option><option value="CARD">Card</option><option value="NET_BANKING">Net banking</option><option value="COD">Cash on delivery</option></select></label>
}

function Loading({ label = 'Loading…' }) { return <div className="loading">{label}</div> }
function ErrorNotice({ message }) { return message ? <div className="notice error" role="alert">{message}</div> : null }
function Back({ to, label, onNavigate }) { return <button className="back" onClick={() => onNavigate(to)}>{label}</button> }

function ScoreBar({ label, value, strong = false }) {
  return <div className={`score-row${strong ? ' score-final' : ''}`}><span>{label}</span><div className="score-track"><i style={{ width: `${Math.max(0, Math.min(value, 100))}%` }} /></div><strong>{Number(value).toFixed(1)}</strong></div>
}

// A free host stops the API when it is idle; say so while it starts up again.
function WakingNotice() {
  const [waking, setWaking] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setWaking(true), 4000)
    const done = () => { clearTimeout(timer); setWaking(false) }
    api.health().then(done, done)
    return () => clearTimeout(timer)
  }, [])
  return waking ? <div className="notice waking" role="status">Starting the server. After a quiet period this can take about a minute.</div> : null
}

function BrandMark() {
  return <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" className="brand-mark"><path d="M3 18 7 8l5 6 5-6 4 10" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" /><circle cx="7" cy="8" r="1.8" /><circle cx="17" cy="8" r="1.8" /></svg>
}

function Header({ user, view, cartCount, onNavigate, onLogout }) {
  const items = navFor(user?.role)
  return <header className="header">
    <button className="brand" onClick={() => onNavigate(homeFor(user?.role))}><BrandMark />CrownHaul</button>
    <nav>
      {items.map(([target, label]) => <button key={target} className={view === target ? 'active' : ''} aria-current={view === target ? 'page' : undefined} onClick={() => onNavigate(target)}>{label}{target === 'cart' && cartCount > 0 && <em>{cartCount}</em>}</button>)}
      {user ? <><span className="who">{user.name}{user.role !== 'CUSTOMER' && <small>{user.role.toLowerCase()}</small>}</span><button onClick={onLogout}>Log out</button></> : <button className="nav-login" onClick={() => onNavigate('login')}>Log in</button>}
    </nav>
  </header>
}

function ProductCard({ product, onSelect }) {
  return <button className="product-card" onClick={() => onSelect(product.product_id)}>
    <span className="product-icon"><CategoryIcon name={product.category_name} size={26} /></span>
    <span className="product-category">{product.category_name}</span>
    <strong className="product-name">{product.product_name}</strong>
    <span className="muted">{product.brand || 'Multiple brands'}</span>
    <span className="product-offer">{product.min_price != null ? <><b>from {money(product.min_price)}</b><small>{product.seller_count} {product.seller_count === 1 ? 'seller' : 'sellers'}</small></> : <small>Currently out of stock</small>}</span>
  </button>
}

function Catalog({ initialCategory, onSelect }) {
  const categories = useCategories()
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState(initialCategory ?? null)
  const [page, setPage] = useState(1)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true); setError('')
    api.products({ search, category: category ?? '', page }).then((result) => {
      if (!cancelled) setData(result)
    }).catch((err) => !cancelled && setError(err.message)).finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [search, category, page])

  const pick = (id) => { setCategory(id); setPage(1) }
  const totalPages = Math.max(1, Math.ceil((data?.total || 0) / (data?.page_size || 12)))
  const current = categories.find((c) => c.category_id === category)
  return <main className="page">
    <section className="catalog-head">
      <h1>{current ? current.category_name : 'Catalog'}</h1>
      <input className="search" type="search" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1) }} placeholder="Search products or brands" aria-label="Search products or brands" />
    </section>
    <div className="chips" role="group" aria-label="Filter by category">
      <button className={category == null ? 'chip active' : 'chip'} aria-pressed={category == null} onClick={() => pick(null)}>All</button>
      {categories.map((c) => <button key={c.category_id} className={category === c.category_id ? 'chip active' : 'chip'} aria-pressed={category === c.category_id} onClick={() => pick(c.category_id)}><CategoryIcon name={c.category_name} size={16} />{c.category_name}</button>)}
    </div>
    <ErrorNotice message={error} />
    {loading && !data ? <Loading label="Loading products…" /> : data ? <>
      <p className="results-line">{data.total} {data.total === 1 ? 'product' : 'products'}{search && ` matching “${search}”`}</p>
      {data.items.length === 0 ? <section className="empty"><h2>No products match</h2><p>Try a shorter search or another category.</p></section>
        : <div className={`product-grid${loading ? ' is-loading' : ''}`}>{data.items.map((product) => <ProductCard key={product.product_id} product={product} onSelect={onSelect} />)}</div>}
      {totalPages > 1 && <div className="pagination"><button className="button ghost small" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {totalPages}</span><button className="button ghost small" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>Next</button></div>}
    </> : <div className="empty">The catalog is unavailable until the API can reach Oracle.</div>}
  </main>
}

function ProductDetails({ productId, onAdd, onNavigate }) {
  const [data, setData] = useState(null); const [error, setError] = useState(''); const [loading, setLoading] = useState(true)
  const [quantity, setQuantity] = useState(1); const [locationId, setLocationId] = useState(null)
  const [recommendation, setRecommendation] = useState(null); const [selectedOption, setSelectedOption] = useState(null); const [recommendLoading, setRecommendLoading] = useState(false); const [recommendError, setRecommendError] = useState('')
  useEffect(() => { let cancelled = false; setLoading(true); api.product(productId).then((value) => !cancelled && setData(value)).catch((err) => !cancelled && setError(err.message)).finally(() => !cancelled && setLoading(false)); return () => { cancelled = true } }, [productId])
  useEffect(() => { setRecommendation(null); setSelectedOption(null) }, [locationId, quantity])
  const calculate = async () => { setRecommendLoading(true); setRecommendError(''); setRecommendation(null); setSelectedOption(null); try { const result = await api.recommend({ product_id: productId, customer_location_id: Number(locationId), quantity: Number(quantity) }); setRecommendation(result); setSelectedOption(defaultSelection(result)) } catch (err) { setRecommendError(err.message) } finally { setRecommendLoading(false) } }
  if (loading) return <main className="page"><Loading label="Loading product…" /></main>
  if (error) return <main className="page"><ErrorNotice message={error} /><button className="button" onClick={() => onNavigate('catalog')}>Back to catalog</button></main>
  const product = data.product
  const listings = data.vendor_listings
  const lowest = listings.length ? Math.min(...listings.map((l) => l.price)) : null
  return <main className="page">
    <Back to="catalog" label="Back to catalog" onNavigate={onNavigate} />
    <section className="detail-header">
      <span className="detail-mark"><CategoryIcon name={product.category_name} size={44} /></span>
      <div>
        <p className="kicker">{product.category_name}{product.brand && ` · ${product.brand}`}</p>
        <h1>{product.product_name}</h1>
        {product.description && <p className="lede">{product.description}</p>}
        {lowest != null && <p className="price-line">from <b>{money(lowest)}</b> across {listings.length} {listings.length === 1 ? 'warehouse' : 'warehouses'}</p>}
      </div>
    </section>

    <section className="panel">
      <div className="section-title"><h2>Sellers</h2><span className="muted">Every vendor warehouse that stocks this product</span></div>
      <div className="table-wrap"><table><thead><tr><th>Vendor</th><th>Warehouse</th><th className="num">Price</th><th className="num">Rating</th><th className="num">Stock</th></tr></thead><tbody>{listings.map((item) => <tr key={`${item.vendor_id}-${item.warehouse_id}`}><td>{item.vendor_name}</td><td>{item.warehouse_name}</td><td className="num">{money(item.price)}{item.price === lowest && <span className="tag-low">lowest</span>}</td><td className="num">{item.seller_rating ?? '—'}</td><td className="num">{item.available_stock}</td></tr>)}</tbody></table></div>
    </section>

    <section className="panel deliver-panel">
      <div><h2>Where should it go?</h2><p className="muted">CrownHaul scores every warehouse on price, seller rating, stock and the cost of the road to your city, then picks the best.</p></div>
      <div className="fulfillment-form"><LocationSelect value={locationId} onChange={setLocationId} /><label>Quantity<input type="number" min="1" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></label><button className="button" disabled={recommendLoading || locationId == null} onClick={calculate}>{recommendLoading ? 'Comparing…' : 'Find the best option'}</button></div>
    </section>
    <ErrorNotice message={recommendError} />
    {recommendation && selectedOption && <Recommendation result={recommendation} selectedOption={selectedOption} onChoose={setSelectedOption} onAdd={() => onAdd(buildCartItem({ product, quantity: Number(quantity), customerLocationId: Number(locationId), selectedOption, recommendedOption: recommendation.recommended_option }))} />}
  </main>
}

function Recommendation({ result, selectedOption, onChoose, onAdd }) {
  const network = useNetwork()
  const best = result.recommended_option
  const usingRecommendation = optionKey(selectedOption) === optionKey(best)
  const shown = result.options.find((o) => optionKey(o) === optionKey(selectedOption)) || best
  const paths = [
    ...result.options.filter((o) => optionKey(o) !== optionKey(shown)).map((o) => ({ ids: o.route.location_ids, tone: 'alt' })),
    { ids: shown.route.location_ids, tone: 'pick' },
  ]
  const r = shown.route
  return <section className="recommendation">
    <div className="recommend-card">
      <p className="kicker pick">{usingRecommendation ? 'CrownHaul pick' : 'Your choice'}</p>
      <h2>{shown.vendor_name}</h2>
      <p className="muted">{shown.warehouse_name}</p>
      <dl className="metrics">
        <div><dt>Price</dt><dd>{money(shown.price)}</dd></div>
        <div><dt>Shipping</dt><dd>{money(shown.shipping_cost)}</dd></div>
        <div><dt>Seller rating</dt><dd>{shown.rating}</dd></div>
        <div><dt>In stock</dt><dd>{shown.stock}</dd></div>
      </dl>
      <div className="scores">
        <ScoreBar label="Price" value={shown.scores.price_score} />
        <ScoreBar label="Rating" value={shown.scores.rating_score} />
        <ScoreBar label="Stock" value={shown.scores.stock_score} />
        <ScoreBar label="Shipping" value={shown.scores.shipping_score} />
        <ScoreBar label="Overall" value={shown.scores.final_score} strong />
      </div>
      {!usingRecommendation && <button className="text-button" onClick={() => onChoose(best)}>Switch back to the CrownHaul pick ({best.vendor_name})</button>}
      <button className="button wide" onClick={onAdd}>Add to cart</button>
    </div>
    <div className="route-card">
      <RouteMap network={network} paths={paths} fit label={`Route ${r.location_names.join(' to ')}`} />
      <p className="route-line">{r.location_names.map((name) => name.replace(/ Central$/, '')).join(' – ')}</p>
      <p className="muted">{Math.round(r.total_distance_km).toLocaleString('en-IN')} km over {r.location_ids.length - 1} {r.location_ids.length === 2 ? 'road' : 'roads'}, the cheapest way from this warehouse to you.{paths.length > 1 && ' Dotted lines are the routes from the other warehouses.'}</p>
    </div>
    {result.options.length > 1 && <div className="alternatives">
      <h3>Other options</h3>
      {result.options.filter((o) => optionKey(o) !== optionKey(shown)).map((option) => <article key={`${option.vendor_id}-${option.warehouse_id}`}>
        <div><strong>{option.vendor_name}</strong><span className="muted">{option.warehouse_name}</span></div>
        <span className="alt-cost">{money(option.price)} <small>+ {money(option.shipping_cost)} shipping</small></span>
        <span className="alt-score">{option.scores.final_score.toFixed(1)}</span>
        <button className="button ghost small" onClick={() => onChoose(selectOption(result, option.vendor_id, option.warehouse_id))}>Choose</button>
      </article>)}
    </div>}
  </section>
}

function Cart({ cart, onUpdate, onRemove, onCheckout, onNavigate, onPlaced, user, onLoginRequired }) {
  const locations = useLocations()
  return <main className="page">
    <Back to="catalog" label="Keep shopping" onNavigate={onNavigate} />
    <h1>Your cart</h1>
    {cart.length === 0 ? <section className="empty"><h2>Your cart is empty</h2><p>Products you add appear here, with the warehouse chosen for each.</p><button className="button" onClick={() => onNavigate('catalog')}>Browse the catalog</button></section>
      : <section className="cart-list">{cart.map((item) => <article className="cart-item" key={item.product.product_id}>
        <span className="product-icon"><CategoryIcon name={item.product.category_name} size={24} /></span>
        <div className="cart-info"><h3>{item.product.product_name}</h3><p className="muted">{item.isRecommendedSelection ? 'CrownHaul pick' : 'Your choice'}: {item.selectedOption.vendor_name}, {item.selectedOption.warehouse_name}</p><p className="muted">Deliver to {locationName(locations, item.customerLocationId)}</p></div>
        <label className="qty">Quantity<input type="number" min="1" value={item.quantity} onChange={(event) => onUpdate(item.product.product_id, Number(event.target.value))} /></label>
        <div className="cart-actions"><button className="button ghost small" onClick={() => onCheckout(item)}>Buy only this</button><button className="text-button" onClick={() => onRemove(item.product.product_id)}>Remove</button></div>
      </article>)}</section>}
    {cart.length > 0 && <WholeCartCheckout cart={cart} onPlaced={onPlaced} user={user} onLoginRequired={onLoginRequired} />}
  </main>
}

function WholeCartCheckout({ cart, onPlaced, user, onLoginRequired }) {
  const network = useNetwork()
  const [locationId, setLocationId] = useState(cart[0]?.customerLocationId ?? null); const [paymentMethod, setPaymentMethod] = useState('UPI')
  const [plan, setPlan] = useState(null); const [planning, setPlanning] = useState(false); const [placing, setPlacing] = useState(false); const [error, setError] = useState('')
  const cartSignature = JSON.stringify(cart.map((item) => [item.product.product_id, item.quantity]))
  useEffect(() => { setPlan(null) }, [cartSignature, locationId])
  const optimize = async () => {
    setError(''); setPlan(null); setPlanning(true)
    try { setPlan(await api.planMultiItem({ items: validateCartForPlanning(cart), customer_location_id: Number(locationId) })) } catch (err) { setError(err.message) } finally { setPlanning(false) }
  }
  const place = async () => {
    setError(''); setPlacing(true)
    try { const result = await api.placeMultiOrder(buildMultiOrderRequest(cart, { customerLocationId: locationId, paymentMethod })); onPlaced(result) } catch (err) { setError(err.message); setPlan(null) } finally { setPlacing(false) }
  }
  const groups = plan ? groupPlanByWarehouse(plan) : []
  const paths = plan ? routesForGroups(plan, groups).map((ids) => ({ ids, tone: 'pick' })) : []
  return <section className="panel whole-cart">
    <div className="whole-cart-head"><div><h2>Check out the whole cart</h2><p className="muted">CrownHaul finds the lowest total cost for everything in your cart, splitting it across warehouses when that is cheaper, and places it as one order.</p></div>
      <div className="fulfillment-form"><LocationSelect value={locationId} onChange={setLocationId} /><PaymentSelect value={paymentMethod} onChange={setPaymentMethod} /><button className="button" disabled={planning || locationId == null} onClick={optimize}>{planning ? 'Planning…' : 'Plan delivery'}</button></div></div>
    <ErrorNotice message={error} />
    {plan && <div className="plan">
      <div className="plan-list">
        <p className="plan-summary">{groups.length > 1 ? `Split into ${groups.length} shipments: that is the cheapest way to deliver all ${plan.assignments.length} items.` : `One shipment carries all ${plan.assignments.length} ${plan.assignments.length === 1 ? 'item' : 'items'}.`}</p>
        {groups.map((group, index) => <article className="plan-group" key={`${group.vendorName}-${group.warehouseName}`}>
          <header><span className="shipment-no">Shipment {index + 1}</span><strong>{group.vendorName}</strong><span className="muted">{group.warehouseName}</span></header>
          <ul>{group.lines.map((line) => <li key={line.line_id}><span>{line.product_name} × {line.allocated_quantity}</span><span>{money(line.product_cost)}</span></li>)}<li className="ship-line"><span>Shipping</span><span>{money(group.shippingCost)}</span></li></ul>
        </article>)}
        <dl className="totals"><div><dt>Products</dt><dd>{money(plan.total_product_cost)}</dd></div><div><dt>Shipping</dt><dd>{money(plan.total_shipping_cost)}</dd></div><div className="grand"><dt>Total</dt><dd>{money(plan.total_cost)}</dd></div></dl>
        {user?.role === 'CUSTOMER' ? <button className="button wide" disabled={placing} onClick={place}>{placing ? 'Placing order…' : `Place order for ${money(plan.total_cost)}`}</button> : <button className="button wide" onClick={onLoginRequired}>Log in as a customer to place this order</button>}
        <p className="muted small-print">Stock in every warehouse is checked and locked again before the order is written, so it goes through completely or not at all.</p>
      </div>
      <div className="route-card"><RouteMap network={network} paths={paths} fit label="Routes for each shipment" /></div>
    </div>}
  </section>
}

function MultiOrderSuccess({ order, onViewOrder, onNavigate }) {
  return <main className="page"><section className="success">
    <p className="kicker pick">Order placed</p><h1>Order #{order.order_id} is confirmed</h1><p className="lede">{order.message}</p>
    <dl className="metrics"><div><dt>Products</dt><dd>{money(order.product_amount)}</dd></div><div><dt>Shipping</dt><dd>{money(order.shipping_cost)}</dd></div><div><dt>Total</dt><dd>{money(order.total_amount)}</dd></div></dl>
    {order.shipments.map((shipment) => <section className="tracking" key={shipment.shipment_id}><strong>{shipment.warehouse_name}</strong><span>{order.lines.filter((line) => line.warehouse_id === shipment.warehouse_id).map((line) => `${line.product_name} × ${line.quantity}`).join(', ')}</span><span className="muted">Tracking {shipment.tracking_number}, about {shipment.estimated_days} {shipment.estimated_days === 1 ? 'day' : 'days'}</span></section>)}
    <div className="actions"><button className="button" onClick={() => onViewOrder(order.order_id)}>View order</button><button className="button ghost" onClick={() => onNavigate('catalog')}>Keep shopping</button></div>
  </section></main>
}

function Checkout({ item, onSuccess, onNavigate }) {
  const [locationId, setLocationId] = useState(item?.customerLocationId ?? null); const [paymentMethod, setPaymentMethod] = useState('UPI'); const [loading, setLoading] = useState(false); const [error, setError] = useState('')
  if (!item) return <main className="page"><section className="empty"><h2>Pick a cart item first</h2><button className="button" onClick={() => onNavigate('cart')}>Open cart</button></section></main>
  const submit = async (event) => { event.preventDefault(); setLoading(true); setError(''); try { const result = await api.placeOrder(buildOrderRequest(item, { customerLocationId: locationId, paymentMethod })); onSuccess(result) } catch (err) { setError(err.message) } finally { setLoading(false) } }
  return <main className="page"><Back to="cart" label="Back to cart" onNavigate={onNavigate} /><section className="checkout">
    <div><h1>Confirm your order</h1><article className="summary-card"><span className="product-icon"><CategoryIcon name={item.product.category_name} size={24} /></span><div><strong>{item.product.product_name}</strong><span className="muted">Quantity {item.quantity}</span><span className="muted">{item.isRecommendedSelection ? 'CrownHaul pick' : 'Your choice'}: {item.selectedOption.vendor_name}, {item.selectedOption.warehouse_name}</span></div></article><p className="muted">Price and stock are checked again when you place the order.</p></div>
    <form className="checkout-form panel" onSubmit={submit}><LocationSelect value={locationId} onChange={setLocationId} /><PaymentSelect value={paymentMethod} onChange={setPaymentMethod} /><ErrorNotice message={error} /><button className="button wide" disabled={loading}>{loading ? 'Placing order…' : 'Place order'}</button></form>
  </section></main>
}

const STATUS_WORD = { CREATED: 'Waiting to ship', IN_TRANSIT: 'In transit', DELIVERED: 'Delivered', PENDING: 'Pending', CONFIRMED: 'Confirmed', SHIPPED: 'Shipped', CANCELLED: 'Cancelled' }
const statusWord = (status) => STATUS_WORD[status] || (status ? status.charAt(0) + status.slice(1).toLowerCase().replace(/_/g, ' ') : '—')

function OrderHistory({ onViewOrder }) {
  const [data, setData] = useState(null); const [loading, setLoading] = useState(true); const [error, setError] = useState('')
  useEffect(() => { api.myOrders().then(setData).catch((err) => setError(err.message)).finally(() => setLoading(false)) }, [])
  return <main className="page"><h1>My orders</h1><ErrorNotice message={error} />{loading && <Loading label="Loading your orders…" />}
    {data && !hasOrderHistory(data.orders) && <section className="empty"><h2>No orders yet</h2><p>Orders you place will appear here, newest first.</p></section>}
    {data && hasOrderHistory(data.orders) && <section className="history-list">{groupOrders(data.orders).map((order) => <button className="history-row" key={order.order_id} onClick={() => onViewOrder(order.order_id)}>
      <span className="history-id">#{order.order_id}<small>{String(order.order_date).slice(0, 10)}</small></span>
      <span className="history-product"><strong>{order.products[0]}{order.products.length > 1 && ` and ${order.products.length - 1} more`}</strong><small>{order.warehouses.length > 1 ? `${order.warehouses.length} shipments` : order.warehouses[0] || '—'}</small></span>
      <span className="num">{order.units} {order.units === 1 ? 'unit' : 'units'}</span>
      <span className="num">{money(order.total_amount)}</span>
      <span className={`status status-${String(order.shipment_status || order.status).toLowerCase()}`}>{statusWord(order.shipment_status || order.status)}</span>
    </button>)}</section>}
  </main>
}

function OrderSuccess({ order, onViewOrder, onNavigate }) {
  return <main className="page"><section className="success">
    <p className="kicker pick">Order placed</p><h1>Order #{order.order_id} is confirmed</h1><p className="lede">{order.product_name}, quantity {order.quantity}</p>
    <dl className="metrics"><div><dt>Vendor</dt><dd>{order.vendor_name}</dd></div><div><dt>Warehouse</dt><dd>{order.warehouse_name}</dd></div><div><dt>Shipping</dt><dd>{money(order.shipping_cost)}</dd></div><div><dt>Total</dt><dd>{money(order.total_amount)}</dd></div></dl>
    <section className="tracking"><strong>{statusWord(order.shipment.status)}</strong><span className="muted">Tracking {order.shipment.tracking_number}</span></section>
    <div className="actions"><button className="button" onClick={() => onViewOrder(order.order_id)}>View order</button><button className="button ghost" onClick={() => onNavigate('catalog')}>Keep shopping</button></div>
  </section></main>
}

function OrderDetails({ orderId, onNavigate, backTo }) {
  const [data, setData] = useState(null); const [error, setError] = useState(''); const [loading, setLoading] = useState(true)
  useEffect(() => { setLoading(true); setError(''); api.order(orderId).then(setData).catch((err) => setError(err.message)).finally(() => setLoading(false)) }, [orderId])
  if (loading) return <main className="page"><Loading label="Loading order…" /></main>
  if (error) return <main className="page"><ErrorNotice message={error} /></main>
  return <main className="page"><Back to={backTo} label={backTo === 'orders' ? 'Back to my orders' : 'Back to catalog'} onNavigate={onNavigate} />
    <h1>Order #{data.order.order_id}</h1>
    <dl className="metrics order-metrics"><div><dt>Status</dt><dd>{statusWord(data.order.status)}</dd></div><div><dt>Total</dt><dd>{money(data.order.total_amount)}</dd></div><div><dt>Placed</dt><dd>{String(data.order.order_date).slice(0, 10)}</dd></div><div><dt>Payment</dt><dd>{data.payment ? `${data.payment.payment_method.replace('_', ' ').toLowerCase()}, ${data.payment.status.toLowerCase()}` : '—'}</dd></div></dl>
    <section className="panel"><h2>Items</h2><ul className="line-list">{data.items.map((item) => <li key={item.order_item_id}><span>{item.product_name} × {item.quantity}</span><span>{money(item.subtotal)}</span></li>)}</ul></section>
    <section className="panel"><h2>Shipments</h2><ul className="line-list">{data.fulfillment.map((item) => <li key={item.fulfillment_id}><span>{item.vendor_name}, {item.warehouse_name}</span><span>{statusWord(item.status)}</span></li>)}{data.shipments.map((shipment) => <li key={shipment.shipment_id}><span className="muted">Tracking {shipment.tracking_number}</span><span>{statusWord(shipment.status)}</span></li>)}</ul></section>
  </main>
}

export default function App() {
  const [session, setSession] = useState(() => loadSession())
  const user = session?.user || null
  const [view, setView] = useState(() => homeFor(loadSession()?.user?.role)); const [loginReason, setLoginReason] = useState('')
  const [productId, setProductId] = useState(null); const [cart, setCart] = useState([]); const [checkoutItem, setCheckoutItem] = useState(null)
  const [order, setOrder] = useState(null); const [orderId, setOrderId] = useState(null); const [multiOrder, setMultiOrder] = useState(null)
  const [catalogCategory, setCatalogCategory] = useState(null); const [catalogKey, setCatalogKey] = useState(0)
  setAuthToken(session?.token || null)

  const logout = useCallback((reason = '') => { clearSession(); setSession(null); setAuthToken(null); setLoginReason(reason); setView(reason ? 'login' : 'home') }, [])
  useEffect(() => { setUnauthorizedHandler(() => logout('Your session has ended. Please log in again.')) }, [logout])
  useEffect(() => { globalThis.scrollTo?.(0, 0) }, [view, productId])
  const login = (result) => { const next = { token: result.token, user: result.user }; saveSession(next); setAuthToken(next.token); setSession(next); setLoginReason(''); setView(result.user.role === 'CUSTOMER' && cart.length ? 'cart' : homeFor(result.user.role)) }
  const navigate = (next) => setView(canOpen(user?.role, next) ? next : (user ? homeFor(user.role) : 'login'))
  const browse = (categoryId) => { setCatalogCategory(categoryId); setCatalogKey((k) => k + 1); navigate('catalog') }
  const requireLogin = () => { setLoginReason('Log in with a customer account to place orders.'); setView('login') }

  const cartCount = useMemo(() => cart.reduce((total, item) => total + item.quantity, 0), [cart])
  const addToCart = (item) => { setCart((current) => { const existing = current.find((value) => value.product.product_id === item.product.product_id); return existing ? current.map((value) => value.product.product_id === item.product.product_id ? { ...value, quantity: value.quantity + item.quantity, customerLocationId: item.customerLocationId, selectedOption: item.selectedOption, isRecommendedSelection: item.isRecommendedSelection } : value) : [...current, item] }); setView('cart') }
  const updateCart = (id, quantity) => setCart((current) => current.map((item) => item.product.product_id === id ? { ...item, quantity: Math.max(1, quantity || 1) } : item))
  const removeCart = (id) => setCart((current) => current.filter((item) => item.product.product_id !== id))
  const checkout = (item) => { if (user?.role !== 'CUSTOMER') { requireLogin(); return } setCheckoutItem(item); setView('checkout') }
  const [orderBack, setOrderBack] = useState('catalog')
  const viewOrder = (id) => { setOrderBack(view === 'orders' ? 'orders' : 'catalog'); setOrderId(id); setView('order') }
  const success = (result) => { setOrder(result); setCart((current) => current.filter((item) => item.product.product_id !== checkoutItem.product.product_id)); setView('success') }
  const multiPlaced = (result) => { setMultiOrder(result); setCart([]); setView('multi-success') }
  const shown = canOpen(user?.role, view) ? view : (user ? homeFor(user.role) : 'login')

  return <><Header user={user} view={shown} cartCount={cartCount} onNavigate={navigate} onLogout={() => logout()} /><WakingNotice />
    {shown === 'home' && <Home onBrowse={browse} />}
    {shown === 'login' && <Login onLogin={login} reason={loginReason} />}
    {shown === 'catalog' && <Catalog key={catalogKey} initialCategory={catalogCategory} onSelect={(id) => { setProductId(id); setView('details') }} />}
    {shown === 'details' && <ProductDetails productId={productId} onAdd={addToCart} onNavigate={navigate} />}
    {shown === 'cart' && <Cart cart={cart} onUpdate={updateCart} onRemove={removeCart} onCheckout={checkout} onNavigate={navigate} onPlaced={multiPlaced} user={user} onLoginRequired={requireLogin} />}
    {shown === 'checkout' && <Checkout item={checkoutItem} onSuccess={success} onNavigate={navigate} />}
    {shown === 'orders' && <OrderHistory onViewOrder={viewOrder} />}
    {shown === 'success' && <OrderSuccess order={order} onViewOrder={viewOrder} onNavigate={navigate} />}
    {shown === 'multi-success' && <MultiOrderSuccess order={multiOrder} onViewOrder={viewOrder} onNavigate={navigate} />}
    {shown === 'order' && <OrderDetails orderId={orderId} onNavigate={navigate} backTo={orderBack} />}
    {shown === 'vendor' && <VendorDashboard user={user} />}
    {shown === 'admin' && <AdminDashboard />}
  </>
}
