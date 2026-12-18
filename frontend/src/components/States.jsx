import { Link, Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../auth'

export function Loading({ label = 'Loading…' }) {
  return (
    <p className="state" role="status">
      <span className="spinner" aria-hidden="true" /> {label}
    </p>
  )
}

export function ErrorMessage({ error, onRetry }) {
  return (
    <div className="state state-error" role="alert">
      <p>{error?.message || 'Something went wrong.'}</p>
      {onRetry && (
        <button className="btn btn-small" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}

export function Empty({ title, children }) {
  return (
    <div className="state state-empty">
      <h3>{title}</h3>
      {children && <p>{children}</p>}
    </div>
  )
}

export function RequireAuth({ children, admin = false }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <Loading />
  if (!user) return <Navigate to="/login" state={{ from: location.pathname + location.search }} replace />
  if (admin && !user.is_admin) {
    return (
      <Empty title="Administrators only">
        Your account cannot manage the catalog. <Link to="/">Back home</Link>
      </Empty>
    )
  }
  return children
}

export function MovieGrid({ children }) {
  return <div className="grid">{children}</div>
}
