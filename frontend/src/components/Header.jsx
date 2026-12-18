import { Link, NavLink, useNavigate, useSearchParams } from 'react-router-dom'
import { useState } from 'react'
import { useAuth } from '../auth'

export default function Header() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [q, setQ] = useState(params.get('q') || '')

  const submit = (e) => {
    e.preventDefault()
    navigate(`/browse${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ''}`)
  }

  return (
    <header className="site-header">
      <Link to="/" className="brand" aria-label="CineMatch home">
        <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
          <defs>
            <linearGradient id="brand-grad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stopColor="#8b7cff" />
              <stop offset="1" stopColor="#2fd4f2" />
            </linearGradient>
          </defs>
          <rect x="1" y="1" width="30" height="30" rx="9" fill="url(#brand-grad)" />
          <path d="M12 9.5v13l11-6.5z" fill="#060616" />
        </svg>
        <span className="brand-text">Cine<span>Match</span></span>
      </Link>
      <nav aria-label="Main" className="main-nav">
        <NavLink to="/" end>Home</NavLink>
        <NavLink to="/browse">Browse</NavLink>
        {user && <NavLink to="/my-list">My List</NavLink>}
        {user?.is_admin && <NavLink to="/admin">Admin</NavLink>}
      </nav>
      <form role="search" className="search" onSubmit={submit}>
        <label htmlFor="global-search" className="sr-only">Search movies</label>
        <input
          id="global-search"
          type="search"
          placeholder="Search titles or plots"
          value={q}
          maxLength={100}
          onChange={(e) => setQ(e.target.value)}
        />
        <button type="submit" className="btn btn-small">Search</button>
      </form>
      <div className="account">
        {user ? (
          <>
            <span className="who" title={user.email}>{user.display_name}</span>
            <button className="btn btn-ghost btn-small" onClick={() => logout().then(() => navigate('/'))}>
              Sign out
            </button>
          </>
        ) : (
          <>
            <Link className="btn btn-ghost btn-small" to="/login">Sign in</Link>
            <Link className="btn btn-small" to="/register">Join</Link>
          </>
        )}
      </div>
    </header>
  )
}
