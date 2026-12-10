import { useState } from 'react'
import { api } from './api/client'

const DEMO_ACCOUNTS = [
  ['Customer', 'customer3@example.com'],
  ['Vendor', 'vendor5@example.com'],
  ['Admin', 'admin@crownhaul.example'],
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
  return <main className="page"><section className="login-card">
    <p className="eyebrow">SIGN IN</p>
    <h1>Welcome to CrownHaul</h1>
    {reason && <p className="notice">{reason}</p>}
    <form className="checkout-form" onSubmit={submit}>
      <label>Email<input type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
      <label>Password<input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label>
      {error && <div className="notice error">{error}</div>}
      <button className="button" disabled={loading}>{loading ? 'Signing in…' : 'Sign in'}</button>
    </form>
    <div className="demo-accounts"><p className="muted">Demo accounts (password <code>CrownHaul@2026</code>):</p>
      {DEMO_ACCOUNTS.map(([role, address]) => <button key={address} type="button" className="text-button" onClick={() => setEmail(address)}>{role}: {address}</button>)}
    </div>
  </section></main>
}
