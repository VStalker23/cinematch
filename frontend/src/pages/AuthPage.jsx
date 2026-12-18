import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'

export default function AuthPage({ mode }) {
  const isRegister = mode === 'register'
  const { login, register } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [form, setForm] = useState({ email: '', password: '', display_name: '' })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      if (isRegister) await register(form)
      else await login({ email: form.email, password: form.password })
      navigate(location.state?.from || '/', { replace: true })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="panel form narrow" onSubmit={submit}>
      <h1>{isRegister ? 'Create your account' : 'Sign in'}</h1>
      {isRegister && (
        <label>
          Display name
          <input required maxLength={60} value={form.display_name} onChange={set('display_name')} autoComplete="nickname" />
        </label>
      )}
      <label>
        Email
        <input type="email" required value={form.email} onChange={set('email')} autoComplete="email" />
      </label>
      <label>
        Password
        <input
          type="password"
          required
          minLength={isRegister ? 10 : 1}
          maxLength={128}
          value={form.password}
          onChange={set('password')}
          autoComplete={isRegister ? 'new-password' : 'current-password'}
          aria-describedby={isRegister ? 'pw-help' : undefined}
        />
      </label>
      {isRegister && <p id="pw-help" className="muted">At least 10 characters.</p>}
      {error && <p className="state state-error" role="alert">{error}</p>}
      <button className="btn" disabled={busy}>{busy ? 'Please wait…' : isRegister ? 'Create account' : 'Sign in'}</button>
      <p className="muted">
        {isRegister ? <>Already a member? <Link to="/login">Sign in</Link></> : <>New here? <Link to="/register">Create an account</Link></>}
      </p>
    </form>
  )
}
