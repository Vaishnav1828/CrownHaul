import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, setAuthToken, setUnauthorizedHandler } from './api/client'
import { buildCartItem, buildOrderRequest, defaultSelection, optionKey, selectOption } from './fulfillmentSelection'
import { hasOrderHistory } from './orderHistory'
import { canOpen, clearSession, homeFor, loadSession, navFor, saveSession } from './session'
import { money } from './format'
import Login from './Login'
import { AdminDashboard, VendorDashboard } from './Dashboards'
import { buildMultiOrderRequest, groupPlanByWarehouse, validateCartForPlanning } from './cartCheckout'
import { defaultLocationId, locationLabel, locationName, sortLocations } from './locations'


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

function LocationSelect({ value, onChange, label = 'Deliver to' }) {
  const locations = useLocations()
  useEffect(() => { if (value == null && locations.length) onChange(defaultLocationId(locations)) }, [value, locations, onChange])
  return <label>{label}<select value={value ?? ''} onChange={(event) => onChange(Number(event.target.value))}>{locations.length === 0 && <option value={value ?? ''}>Loading cities…</option>}{locations.map((location) => <option key={location.location_id} value={location.location_id}>{locationLabel(location)}</option>)}</select></label>
}

function Loading({ label = 'Loading…' }) { return <div className="loading">{label}</div> }
function ErrorNotice({ message }) { return message ? <div className="notice error">{message}</div> : null }

function ScoreBar({ label, value }) {
  return <div className="score-row"><span>{label}</span><div className="score-track"><i style={{ width: `${Math.max(0, Math.min(value, 100))}%` }} /></div><strong>{Number(value).toFixed(1)}</strong></div>
}

function Route({ route }) {
  return <div className="route">{route.location_names.map((name, index) => <span key={`${name}-${index}`}>{index > 0 && <b>↓</b>}{name}</span>)}</div>
}

function Header({ user, cartCount, onNavigate, onLogout }) {
  const items = navFor(user?.role)
  return <header className="header"><button className="brand" onClick={() => onNavigate(homeFor(user?.role))}><span>◆</span> CrownHaul</button><nav>{items.map(([view, label]) => <button key={view} onClick={() => onNavigate(view)}>{label}{view === 'cart' && <em>{cartCount}</em>}</button>)}{user ? <><span className="who">{user.name}{user.role !== 'CUSTOMER' && <small> · {user.role.toLowerCase()}</small>}</span><button onClick={onLogout}>Log out</button></> : <button onClick={() => onNavigate('login')}>Log in</button>}</nav></header>
}

function Catalog({ onSelect }) {
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')
  const [page, setPage] = useState(1)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true); setError('')
    api.products({ search, category, page }).then((result) => {
      if (!cancelled) setData(result)
    }).catch((err) => !cancelled && setError(err.message)).finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [search, category, page])

  const totalPages = Math.max(1, Math.ceil((data?.total || 0) / (data?.page_size || 12)))
  const catalogContent = loading ? <Loading label="Loading real CrownHaul products…" /> : data ? <><div className="results-line"><span>{data.total} products found</span><span>Real-time vendor comparison available</span></div><div className="product-grid">{data.items.map((product) => <article className="product-card" key={product.product_id}><div className="product-icon">{product.product_name.slice(0, 1)}</div><p className="tag">{product.category_name}</p><h3>{product.product_name}</h3><p className="muted">{product.brand || 'Multi-vendor listing'}</p><p className="availability">Available through verified vendor warehouses</p><button className="button secondary" onClick={() => onSelect(product.product_id)}>View details →</button></article>)}</div><div className="pagination"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>← Previous</button><span>Page {page} of {totalPages}</span><button disabled={page >= totalPages} onClick={() => setPage(page + 1)}>Next →</button></div></> : <div className="empty">The catalog is unavailable until the API can reach Oracle.</div>
  return <main className="page"><section className="hero"><p className="eyebrow">INTELLIGENT MULTI-VENDOR COMMERCE</p><h1>Smart fulfillment.<br /><i>Smarter shopping.</i></h1><p>Compare sellers, validate inventory, and see the delivery reasoning before you buy.</p></section><section className="toolbar"><input value={search} onChange={(event) => { setSearch(event.target.value); setPage(1) }} placeholder="Search products or brands" /><input className="category-input" type="number" min="1" value={category} onChange={(event) => { setCategory(event.target.value); setPage(1) }} placeholder="Category ID" /></section><ErrorNotice message={error} />{catalogContent}</main>
}

function ProductDetails({ productId, onAdd, onNavigate }) {
  const [data, setData] = useState(null); const [error, setError] = useState(''); const [loading, setLoading] = useState(true)
  const [quantity, setQuantity] = useState(1); const [locationId, setLocationId] = useState(null)
  const [recommendation, setRecommendation] = useState(null); const [selectedOption, setSelectedOption] = useState(null); const [recommendLoading, setRecommendLoading] = useState(false); const [recommendError, setRecommendError] = useState('')
  useEffect(() => { let cancelled = false; setLoading(true); api.product(productId).then((value) => !cancelled && setData(value)).catch((err) => !cancelled && setError(err.message)).finally(() => !cancelled && setLoading(false)); return () => { cancelled = true } }, [productId])
  const calculate = async () => { setRecommendLoading(true); setRecommendError(''); setRecommendation(null); setSelectedOption(null); try { const result = await api.recommend({ product_id: productId, customer_location_id: Number(locationId), quantity: Number(quantity) }); setRecommendation(result); setSelectedOption(defaultSelection(result)) } catch (err) { setRecommendError(err.message) } finally { setRecommendLoading(false) } }
  if (loading) return <main className="page"><Loading label="Loading product and vendor data…" /></main>
  if (error) return <main className="page"><ErrorNotice message={error} /><button className="button" onClick={() => onNavigate('catalog')}>Back to catalog</button></main>
  const product = data.product
  return <main className="page"><button className="back" onClick={() => onNavigate('catalog')}>← Catalog</button><section className="detail-header"><div><p className="eyebrow">{product.category_name}</p><h1>{product.product_name}</h1><p>{product.description || 'Compare available sellers and let CrownHaul optimize fulfillment.'}</p><p className="muted">Brand: {product.brand || 'Not specified'}</p></div><div className="detail-mark">{product.product_name.slice(0, 1)}</div></section><section className="panel"><div className="section-title"><div><p className="eyebrow">SELLER COMPARISON</p><h2>Available vendor warehouses</h2></div><span className="pill">{data.vendor_listings.length} options</span></div><div className="table-wrap"><table><thead><tr><th>Vendor</th><th>Warehouse</th><th>Price</th><th>Rating</th><th>Stock</th></tr></thead><tbody>{data.vendor_listings.map((item) => <tr key={`${item.vendor_id}-${item.warehouse_id}`}><td>{item.vendor_name}</td><td>{item.warehouse_name}</td><td>{money(item.price)}</td><td>★ {item.seller_rating ?? '—'}</td><td><span className="stock">{item.available_stock}</span></td></tr>)}</tbody></table></div></section><section className="panel smart-panel"><div><p className="eyebrow">🧠 SMART FULFILLMENT</p><h2>Let CrownHaul choose the best path</h2><p>Backend-driven scoring compares price, seller quality, inventory, and Dijkstra route cost.</p></div><div className="fulfillment-form"><LocationSelect value={locationId} onChange={setLocationId} /><label>Quantity<input type="number" min="1" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></label><button className="button" disabled={recommendLoading || locationId == null} onClick={calculate}>{recommendLoading ? 'Calculating…' : 'Calculate recommendation'}</button></div></section><ErrorNotice message={recommendError} />{recommendation && selectedOption && <Recommendation result={recommendation} selectedOption={selectedOption} onChoose={setSelectedOption} onAdd={() => onAdd(buildCartItem({ product, quantity: Number(quantity), customerLocationId: Number(locationId), selectedOption, recommendedOption: recommendation.recommended_option }))} />}</main>
}

function Recommendation({ result, selectedOption, onChoose, onAdd }) {
  const best = result.recommended_option
  const usingRecommendation = optionKey(selectedOption) === optionKey(best)
  return <section className="recommendation"><div className="recommend-card"><p className="eyebrow">🏆 CROWNHAUL RECOMMENDED</p><h2>{best.vendor_name}</h2><p className="warehouse">{best.warehouse_name}</p>{usingRecommendation && <p className="selection-label">Your Selection</p>}<div className="metrics"><span><small>Product price</small>{money(best.price)}</span><span><small>Seller rating</small>★ {best.rating}</span><span><small>Available stock</small>{best.stock}</span><span><small>Shipping cost</small>{money(best.shipping_cost)}</span></div><p className="why">Recommended because it provides the best overall fulfillment score based on price, seller rating, inventory availability and shipping cost.</p><Route route={best.route} /><div className="scores"><ScoreBar label="Price score" value={best.scores.price_score} /><ScoreBar label="Rating score" value={best.scores.rating_score} /><ScoreBar label="Stock score" value={best.scores.stock_score} /><ScoreBar label="Shipping score" value={best.scores.shipping_score} /><ScoreBar label="Final score" value={best.scores.final_score} /></div><button className="button" onClick={onAdd}>Add to cart</button></div><div className="alternatives"><p className="eyebrow">ALTERNATIVES</p>{result.options.slice(1).map((option) => { const isSelected = optionKey(selectedOption) === optionKey(option); return <article className={isSelected ? 'selected-alternative' : ''} key={`${option.vendor_id}-${option.warehouse_id}`}><strong>{option.vendor_name}</strong><span>{option.warehouse_name}</span><span>{money(option.price)} + {money(option.shipping_cost)} shipping</span><b>Score {option.scores.final_score.toFixed(1)}</b>{isSelected ? <span className="selection-label">Your Selection</span> : <button className="button secondary choose-option" onClick={() => onChoose(selectOption(result, option.vendor_id, option.warehouse_id))}>Choose this option</button>}</article> })}{result.options.length === 1 && <p className="muted">No alternative eligible options returned for this quantity.</p>}</div></section>
}

function Cart({ cart, onUpdate, onRemove, onCheckout, onNavigate, onPlaced, user, onLoginRequired }) {
  const locations = useLocations()
  return <main className="page"><button className="back" onClick={() => onNavigate('catalog')}>← Catalog</button><h1>Your cart</h1><p className="muted">Cart state stays in your browser. Oracle is only updated after you explicitly place an order.</p>{cart.length === 0 ? <section className="empty"><h2>Your cart is empty</h2><button className="button" onClick={() => onNavigate('catalog')}>Browse catalog</button></section> : <section className="cart-list">{cart.map((item) => <article className="cart-item" key={item.product.product_id}><div><p className="tag">{item.product.category_name}</p><h3>{item.product.product_name}</h3><p>Deliver to: {locationName(locations, item.customerLocationId)}</p><p className="muted">{item.isRecommendedSelection ? 'CrownHaul Recommended' : 'Your Selection'}: {item.selectedOption.vendor_name} · {item.selectedOption.warehouse_name}</p></div><label>Quantity<input type="number" min="1" value={item.quantity} onChange={(event) => onUpdate(item.product.product_id, Number(event.target.value))} /></label><button className="text-button" onClick={() => onRemove(item.product.product_id)}>Remove</button><button className="button" onClick={() => onCheckout(item)}>Checkout this item</button></article>)}</section>}{cart.length > 0 && <WholeCartCheckout cart={cart} onPlaced={onPlaced} user={user} onLoginRequired={onLoginRequired} />}</main>
}

function WholeCartCheckout({ cart, onPlaced, user, onLoginRequired }) {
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
  return <section className="panel smart-panel whole-cart">
    <div><p className="eyebrow">SMART SPLIT ORDER</p><h2>Optimize and check out the whole cart</h2><p>CrownHaul finds the lowest-cost way to fulfil every item, splitting the cart across vendor warehouses when that is cheaper, then places it as one order in a single database transaction.</p></div>
    <div className="fulfillment-form"><LocationSelect value={locationId} onChange={setLocationId} /><label>Payment method<select value={paymentMethod} onChange={(event) => setPaymentMethod(event.target.value)}><option>UPI</option><option>CARD</option><option>NET_BANKING</option><option>COD</option></select></label><button className="button" disabled={planning || locationId == null} onClick={optimize}>{planning ? 'Optimizing…' : 'Optimize cart'}</button></div>
    <ErrorNotice message={error} />
    {plan && <div className="plan">
      <p className="results-line"><span>{plan.assignments.length} item(s) from {groups.length} warehouse(s)</span><span>{groups.length > 1 ? `Split across ${groups.length} warehouses for the lowest total cost` : 'One warehouse, one shipment'}</span></p>
      {groups.map((group) => <article className="plan-group" key={`${group.vendorName}-${group.warehouseName}`}><div><strong>{group.vendorName}</strong><span className="muted"> · {group.warehouseName}</span></div>{group.lines.map((line) => <p key={line.line_id}>{line.product_name} × {line.allocated_quantity} — {money(line.product_cost)}</p>)}<p className="muted">Shipping from this warehouse: {money(group.shippingCost)}</p></article>)}
      <div className="metrics"><span><small>Products</small>{money(plan.total_product_cost)}</span><span><small>Shipping</small>{money(plan.total_shipping_cost)}</span><span><small>Total</small>{money(plan.total_cost)}</span></div>
      {user?.role === 'CUSTOMER' ? <button className="button" disabled={placing} onClick={place}>{placing ? 'Placing order…' : `Place order · ${money(plan.total_cost)}`}</button> : <button className="button" onClick={onLoginRequired}>Log in as a customer to place this order</button>}
      <p className="muted">The backend re-checks and locks every warehouse's stock before committing, so the order either goes through completely or not at all.</p>
    </div>}
  </section>
}

function MultiOrderSuccess({ order, onViewOrder, onNavigate }) {
  return <main className="page"><section className="success"><p className="eyebrow">🎉 SPLIT ORDER PLACED</p><h1>Order #{order.order_id} is confirmed</h1><p>{order.message}</p><div className="metrics"><span><small>Products</small>{money(order.product_amount)}</span><span><small>Shipping</small>{money(order.shipping_cost)}</span><span><small>Total amount</small>{money(order.total_amount)}</span></div>{order.shipments.map((shipment) => <section className="tracking" key={shipment.shipment_id}><strong>{shipment.warehouse_name} · {shipment.status}</strong><span>{order.lines.filter((line) => line.warehouse_id === shipment.warehouse_id).map((line) => `${line.product_name} × ${line.quantity}`).join(', ')}</span><span>Tracking number: {shipment.tracking_number} · about {shipment.estimated_days} day(s)</span></section>)}<div className="actions"><button className="button" onClick={() => onViewOrder(order.order_id)}>View order</button><button className="button secondary" onClick={() => onNavigate('catalog')}>Continue shopping</button></div></section></main>
}

function Checkout({ item, onSuccess, onNavigate }) {
  const [locationId, setLocationId] = useState(item?.customerLocationId ?? null); const [paymentMethod, setPaymentMethod] = useState('CARD'); const [loading, setLoading] = useState(false); const [error, setError] = useState('')
  if (!item) return <main className="page"><section className="empty"><h2>Select a cart item first</h2><button className="button" onClick={() => onNavigate('cart')}>Open cart</button></section></main>
  const submit = async (event) => { event.preventDefault(); setLoading(true); setError(''); try { const result = await api.placeOrder(buildOrderRequest(item, { customerLocationId: locationId, paymentMethod })); onSuccess(result) } catch (err) { setError(err.message) } finally { setLoading(false) } }
  return <main className="page"><button className="back" onClick={() => onNavigate('cart')}>← Cart</button><section className="checkout"><div><p className="eyebrow">SECURE PROTOTYPE CHECKOUT</p><h1>Confirm your CrownHaul order</h1><article className="summary-card"><strong>{item.product.product_name}</strong><span>Quantity: {item.quantity}</span><span>{item.isRecommendedSelection ? 'CrownHaul Recommended' : 'Your Selection'}: {item.selectedOption.vendor_name} · {item.selectedOption.warehouse_name}</span><span>Backend will revalidate the selected feasible option and inventory before committing.</span></article></div><form className="checkout-form" onSubmit={submit}><LocationSelect value={locationId} onChange={setLocationId} /><label>Payment method<select value={paymentMethod} onChange={(event) => setPaymentMethod(event.target.value)}><option>UPI</option><option>CARD</option><option>NET_BANKING</option><option>COD</option></select></label><ErrorNotice message={error} /><button className="button" disabled={loading}>{loading ? 'Placing order…' : 'Place order'}</button><p className="muted">The existing FastAPI transaction handles payment simulation, inventory locking, and shipment creation.</p></form></section></main>
}

function OrderHistory({ onViewOrder }) {
  const [data, setData] = useState(null); const [loading, setLoading] = useState(true); const [error, setError] = useState('')
  useEffect(() => { api.myOrders().then(setData).catch((err) => setError(err.message)).finally(() => setLoading(false)) }, [])
  return <main className="page"><section className="section-intro"><p className="eyebrow">ORDER HISTORY</p><h1>My Orders</h1><p>Your previous CrownHaul orders, newest first.</p></section><ErrorNotice message={error} />{loading && <Loading label="Loading order history…" />}{data && !hasOrderHistory(data.orders) && <section className="empty"><h2>No orders yet</h2><p>Orders you place will appear here.</p></section>}{data && hasOrderHistory(data.orders) && <section className="history-list">{data.orders.map((order, index) => <article className="history-card" key={`${order.order_id}-${index}`}><div><p className="eyebrow">ORDER #{order.order_id}</p><h2>{order.product_name}</h2><p className="muted">{order.order_date}</p></div><div className="history-meta"><span>Quantity <b>{order.quantity}</b></span><span>Total <b>{money(order.total_amount)}</b></span><span>Order <b>{order.status}</b></span><span>Vendor <b>{order.vendor_name || '—'}</b></span><span>Warehouse <b>{order.warehouse_name || '—'}</b></span><span>Shipment <b>{order.shipment_status || '—'}</b></span><span>Tracking <b>{order.tracking_number || '—'}</b></span></div><button className="button secondary" onClick={() => onViewOrder(order.order_id)}>View details</button></article>)}</section>}</main>
}

function OrderSuccess({ order, onViewOrder, onNavigate }) {
  return <main className="page"><section className="success"><p className="eyebrow">🎉 ORDER PLACED SUCCESSFULLY</p><h1>Order #{order.order_id} is confirmed</h1><p>{order.product_name} · Quantity {order.quantity}</p><div className="metrics"><span><small>Vendor</small>{order.vendor_name}</span><span><small>Warehouse</small>{order.warehouse_name}</span><span><small>Total amount</small>{money(order.total_amount)}</span><span><small>Shipping</small>{money(order.shipping_cost)}</span></div><section className="tracking"><strong>{order.shipment.status}</strong><span>Tracking number: {order.shipment.tracking_number}</span></section><div className="actions"><button className="button" onClick={() => onViewOrder(order.order_id)}>View order</button><button className="button secondary" onClick={() => onNavigate('catalog')}>Continue shopping</button></div></section></main>
}

function OrderDetails({ orderId, onNavigate }) {
  const [data, setData] = useState(null); const [error, setError] = useState(''); const [loading, setLoading] = useState(true)
  useEffect(() => { setLoading(true); setError(''); api.order(orderId).then(setData).catch((err) => setError(err.message)).finally(() => setLoading(false)) }, [orderId])
  if (loading) return <main className="page"><Loading label="Loading order details…" /></main>
  if (error) return <main className="page"><ErrorNotice message={error} /></main>
  return <main className="page"><button className="back" onClick={() => onNavigate('catalog')}>← Catalog</button><h1>Order #{data.order.order_id}</h1><section className="order-grid"><article className="panel"><h2>Order</h2><p>Status: <b>{data.order.status}</b></p><p>Total: <b>{money(data.order.total_amount)}</b></p><p>Date: {data.order.order_date}</p></article><article className="panel"><h2>Payment</h2><p>{data.payment?.payment_method || '—'} · {data.payment?.status || '—'}</p><p>{data.payment?.transaction_ref || '—'}</p></article></section><section className="panel"><h2>Items</h2>{data.items.map((item) => <p key={item.order_item_id}>{item.product_name} × {item.quantity} — {money(item.subtotal)}</p>)}</section><section className="panel"><h2>Fulfillment & shipment</h2>{data.fulfillment.map((item) => <p key={item.fulfillment_id}>{item.vendor_name} · {item.warehouse_name} · {item.status}</p>)}{data.shipments.map((shipment) => <p key={shipment.shipment_id}><b>{shipment.status}</b> — {shipment.tracking_number}</p>)}</section></main>
}

export default function App() {
  const [session, setSession] = useState(() => loadSession())
  const user = session?.user || null
  const [view, setView] = useState(() => homeFor(loadSession()?.user?.role)); const [loginReason, setLoginReason] = useState('')
  const [productId, setProductId] = useState(null); const [cart, setCart] = useState([]); const [checkoutItem, setCheckoutItem] = useState(null)
  const [order, setOrder] = useState(null); const [orderId, setOrderId] = useState(null); const [multiOrder, setMultiOrder] = useState(null)
  setAuthToken(session?.token || null)

  const logout = useCallback((reason = '') => { clearSession(); setSession(null); setAuthToken(null); setLoginReason(reason); setView(reason ? 'login' : 'catalog') }, [])
  useEffect(() => { setUnauthorizedHandler(() => logout('Your session has ended. Please log in again.')) }, [logout])
  const login = (result) => { const next = { token: result.token, user: result.user }; saveSession(next); setAuthToken(next.token); setSession(next); setLoginReason(''); setView(result.user.role === 'CUSTOMER' && cart.length ? 'cart' : homeFor(result.user.role)) }
  const navigate = (next) => setView(canOpen(user?.role, next) ? next : (user ? homeFor(user.role) : 'login'))
  const requireLogin = () => { setLoginReason('Log in with a customer account to place orders.'); setView('login') }

  const cartCount = useMemo(() => cart.reduce((total, item) => total + item.quantity, 0), [cart])
  const addToCart = (item) => { setCart((current) => { const existing = current.find((value) => value.product.product_id === item.product.product_id); return existing ? current.map((value) => value.product.product_id === item.product.product_id ? { ...value, quantity: value.quantity + item.quantity, customerLocationId: item.customerLocationId, selectedOption: item.selectedOption, isRecommendedSelection: item.isRecommendedSelection } : value) : [...current, item] }); setView('cart') }
  const updateCart = (id, quantity) => setCart((current) => current.map((item) => item.product.product_id === id ? { ...item, quantity: Math.max(1, quantity || 1) } : item))
  const removeCart = (id) => setCart((current) => current.filter((item) => item.product.product_id !== id))
  const checkout = (item) => { if (user?.role !== 'CUSTOMER') { requireLogin(); return } setCheckoutItem(item); setView('checkout') }
  const viewOrder = (id) => { setOrderId(id); setView('order') }
  const success = (result) => { setOrder(result); setCart((current) => current.filter((item) => item.product.product_id !== checkoutItem.product.product_id)); setView('success') }
  const multiPlaced = (result) => { setMultiOrder(result); setCart([]); setView('multi-success') }
  const shown = canOpen(user?.role, view) ? view : (user ? homeFor(user.role) : 'login')

  return <><Header user={user} cartCount={cartCount} onNavigate={navigate} onLogout={() => logout()} />
    {shown === 'login' && <Login onLogin={login} reason={loginReason} />}
    {shown === 'catalog' && <Catalog onSelect={(id) => { setProductId(id); setView('details') }} />}
    {shown === 'details' && <ProductDetails productId={productId} onAdd={addToCart} onNavigate={navigate} />}
    {shown === 'cart' && <Cart cart={cart} onUpdate={updateCart} onRemove={removeCart} onCheckout={checkout} onNavigate={navigate} onPlaced={multiPlaced} user={user} onLoginRequired={requireLogin} />}
    {shown === 'checkout' && <Checkout item={checkoutItem} onSuccess={success} onNavigate={navigate} />}
    {shown === 'orders' && <OrderHistory onViewOrder={viewOrder} />}
    {shown === 'success' && <OrderSuccess order={order} onViewOrder={viewOrder} onNavigate={navigate} />}
    {shown === 'multi-success' && <MultiOrderSuccess order={multiOrder} onViewOrder={viewOrder} onNavigate={navigate} />}
    {shown === 'order' && <OrderDetails orderId={orderId} onNavigate={navigate} />}
    {shown === 'vendor' && <VendorDashboard user={user} />}
    {shown === 'admin' && <AdminDashboard />}
  </>
}
