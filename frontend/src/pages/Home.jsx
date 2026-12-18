import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { useAsync } from '../hooks'
import MovieCard from '../components/MovieCard'
import { Empty, ErrorMessage, Loading, MovieGrid } from '../components/States'

function GenrePicker({ onSaved }) {
  const { setUser } = useAuth()
  const genres = useAsync(() => api.genres(), [])
  const [picked, setPicked] = useState([])
  const [error, setError] = useState(null)

  const toggle = (g) => setPicked((p) => (p.includes(g) ? p.filter((x) => x !== g) : [...p, g]))
  const save = async () => {
    try {
      setUser(await api.setPreferences(picked))
      onSaved()
    } catch (e) {
      setError(e)
    }
  }
  if (!genres.data?.length) return null
  return (
    <section className="panel" aria-labelledby="pick-genres">
      <h2 id="pick-genres">Tell us what you like</h2>
      <p className="muted">Pick favorite genres so we can suggest titles before you rate anything.</p>
      <div className="chips" role="group" aria-label="Favorite genres">
        {genres.data.map((g) => (
          <button key={g} className={picked.includes(g) ? 'chip on' : 'chip'} aria-pressed={picked.includes(g)} onClick={() => toggle(g)}>
            {g}
          </button>
        ))}
      </div>
      {error && <ErrorMessage error={error} />}
      <button className="btn" disabled={!picked.length} onClick={save}>Save favorites</button>
    </section>
  )
}

function Row({ title, subtitle, children }) {
  return (
    <section className="row" aria-label={title}>
      <h2>{title}</h2>
      {subtitle && <p className="muted">{subtitle}</p>}
      {children}
    </section>
  )
}

export default function Home() {
  const { user } = useAuth()
  const recs = useAsync(() => api.recommendations(), [user?.id, user?.favorite_genres?.join()])
  const cont = useAsync(() => (user ? api.continueWatching() : Promise.resolve([])), [user?.id])
  const latest = useAsync(() => api.movies({ page_size: 12 }), [])
  const [dismissed, setDismissed] = useState(false)

  const needsPrefs = user && !dismissed && recs.data && !recs.data.personalized

  return (
    <>
      <section className="hero">
        <div>
          <p className="eyebrow">Discover CineMatch</p>
          <h1>Find your next favorite film.</h1>
          <p>
            CineMatch suggests movies from real catalog metadata and your own ratings, and tells you why.
            Titles only show a Watch button when a video is actually available.
          </p>
          <Link to="/browse" className="btn">Browse the catalog</Link>
        </div>
      </section>

      {needsPrefs && <GenrePicker onSaved={() => setDismissed(true)} />}

      {user && cont.data?.length > 0 && (
        <Row title="Continue Watching">
          <MovieGrid>
            {cont.data.map((c) => (
              <MovieCard key={c.movie.id} movie={c.movie} progress={c.progress} />
            ))}
          </MovieGrid>
        </Row>
      )}

      <Row
        title={recs.data?.personalized ? 'Recommended for you' : 'Suggestions'}
        subtitle={recs.data && (recs.data.personalized ? recs.data.label : recs.data.label)}
      >
        {recs.loading && <Loading />}
        {recs.error && <ErrorMessage error={recs.error} onRetry={recs.reload} />}
        {recs.data && recs.data.items.length === 0 && <Empty title="Nothing to suggest yet">The catalog has no eligible titles.</Empty>}
        {recs.data && (
          <MovieGrid>
            {recs.data.items.map((r) => (
              <MovieCard key={r.movie.id} movie={r.movie} note={r.reasons[0]} />
            ))}
          </MovieGrid>
        )}
      </Row>

      <Row title="Newest in the catalog">
        {latest.loading && <Loading />}
        {latest.error && <ErrorMessage error={latest.error} onRetry={latest.reload} />}
        {latest.data && latest.data.items.length === 0 && (
          <Empty title="The catalog is empty">
            {user?.is_admin ? <>Add movies through <Link to="/admin">Admin</Link> to get started.</> : 'There are no movies here yet. Please check back soon.'}
          </Empty>
        )}
        {latest.data && (
          <MovieGrid>
            {latest.data.items.map((m) => (
              <MovieCard key={m.id} movie={m} />
            ))}
          </MovieGrid>
        )}
      </Row>
    </>
  )
}
