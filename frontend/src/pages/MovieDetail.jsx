import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { useAsync } from '../hooks'
import Poster from '../components/Poster'
import MovieCard, { AvailabilityBadge } from '../components/MovieCard'
import RatingStars from '../components/RatingStars'
import { Empty, ErrorMessage, Loading, MovieGrid } from '../components/States'

export default function MovieDetail() {
  const { id } = useParams()
  const { user } = useAuth()
  const movie = useAsync(() => api.movie(id), [id, user?.id])
  const similar = useAsync(() => api.similar(id), [id])
  const [actionError, setActionError] = useState(null)

  const run = async (fn) => {
    setActionError(null)
    try {
      await fn()
      movie.reload()
    } catch (e) {
      setActionError(e)
    }
  }

  if (movie.loading && !movie.data) return <Loading />
  if (movie.error) {
    return movie.error.status === 404 ? (
      <Empty title="Movie not found"><Link to="/browse">Back to the catalog</Link></Empty>
    ) : (
      <ErrorMessage error={movie.error} onRetry={movie.reload} />
    )
  }
  const m = movie.data
  const resumable = m.progress && !m.progress.completed && m.progress.position_seconds >= 5

  return (
    <>
      <article className="detail">
        <Poster movie={m} className="detail-poster" />
        <div className="detail-main">
          <h1>{m.title}</h1>
          <p className="meta">
            {[m.release_year, m.language.toUpperCase(), m.genres.join(', ')].filter(Boolean).join(' · ')}
          </p>
          <p className="synopsis">{m.synopsis || 'No synopsis has been provided for this title.'}</p>

          <div className="availability">
            <AvailabilityBadge availability={m.availability} />
            <span className="muted"> {m.availability.reason}</span>
          </div>

          <div className="actions">
            {m.availability.playable ? (
              <Link className="btn" to={`/watch/${m.id}`}>{resumable ? 'Resume' : 'Watch'}</Link>
            ) : (
              <button className="btn" disabled aria-disabled="true">Watch unavailable</button>
            )}
            {user ? (
              <button className="btn btn-ghost" onClick={() => run(() => (m.in_watchlist ? api.removeFromWatchlist(m.id) : api.addToWatchlist(m.id)))}>
                {m.in_watchlist ? '✓ In My List' : '+ My List'}
              </button>
            ) : (
              <Link className="btn btn-ghost" to="/login" state={{ from: `/movies/${m.id}` }}>Sign in to save</Link>
            )}
          </div>

          <div className="rating-box">
            <p>
              {m.rating_count > 0
                ? <><strong>{m.average_rating.toFixed(1)}</strong> / 5 from {m.rating_count} member rating{m.rating_count === 1 ? '' : 's'}</>
                : 'No ratings yet.'}
            </p>
            {user ? (
              <>
                <p className="muted">Your rating</p>
                <RatingStars value={m.my_rating} onChange={(v) => run(() => api.rate(m.id, v))} />
                {m.my_rating && <button className="link-btn" onClick={() => run(() => api.removeRating(m.id))}>Remove my rating</button>}
              </>
            ) : (
              <p className="muted"><Link to="/login" state={{ from: `/movies/${m.id}` }}>Sign in</Link> to rate this movie.</p>
            )}
          </div>
          {actionError && <ErrorMessage error={actionError} />}
          <details className="rights">
            <summary>Content rights and source</summary>
            <p>{m.rights_source || 'No rights information has been recorded.'}</p>
          </details>
        </div>
      </article>

      <section className="row" aria-label="Similar movies">
        <h2>Similar movies</h2>
        {similar.loading && <Loading />}
        {similar.error && <ErrorMessage error={similar.error} onRetry={similar.reload} />}
        {similar.data?.length === 0 && <Empty title="No similar titles found">There is not enough catalog metadata to compare this movie.</Empty>}
        {similar.data?.length > 0 && (
          <MovieGrid>
            {similar.data.map((s) => (
              <MovieCard key={s.movie.id} movie={s.movie} note={s.reasons[0]} />
            ))}
          </MovieGrid>
        )}
      </section>
    </>
  )
}
