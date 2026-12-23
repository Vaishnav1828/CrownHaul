import { useState } from 'react'
import { api } from './api/client'

const DEMO_ACCOUNTS = [
  ['Customer', 'customer3@example.com'],
  ['Vendor', 'vendor5@example.com'],
  // The hosted site has a private admin password, so only local development offers this login.
  ...(import.meta.env.DEV ? [['Admin', 'admin@crownhaul.example']] : []),
]

export default function Login({ onLogin, reason }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const submit = async (event) => {
    event.preventDefault(); setError(''); setLoading(true)
    try { onLogin(await api.login(email, password)) } catch (err) { setError(err.message) } finally { setLoading(false) }
  }
  return <main className="page login-page"><section className="login-card">
    <h1>Log in to CrownHaul</h1>
    {reason && <p className="notice">{reason}</p>}
    <form className="checkout-form" onSubmit={submit}>
      <label>Email<input type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
      <label>Password<input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label>
      {error && <div className="notice error">{error}</div>}
      <button className="button wide" disabled={loading}>{loading ? 'Logging in…' : 'Log in'}</button>
    </form>
    <div className="demo-accounts"><p className="muted">Try a demo account. Each uses the password <code>CrownHaul@2026</code>.</p>
      <div className="demo-list">{DEMO_ACCOUNTS.map(([role, address]) => <button key={address} type="button" className="demo-account" onClick={() => { setEmail(address); setPassword('CrownHaul@2026') }}><strong>{role}</strong><span>{address}</span></button>)}</div>
    </div>
  </section></main>
}
