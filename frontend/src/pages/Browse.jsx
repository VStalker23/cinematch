import { useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { useAsync } from '../hooks'
import MovieCard from '../components/MovieCard'
import { Empty, ErrorMessage, Loading, MovieGrid } from '../components/States'

const PAGE_SIZE = 12

export default function Browse() {
  const [params, setParams] = useSearchParams()
  const q = params.get('q') || ''
  const genre = params.get('genre') || ''
  const page = Math.max(1, Number(params.get('page')) || 1)

  const genres = useAsync(() => api.genres(), [])
  const result = useAsync(() => api.movies({ q, genre, page, page_size: PAGE_SIZE }), [q, genre, page])

  const update = (changes) => {
    const next = new URLSearchParams(params)
    Object.entries({ page: 1, ...changes }).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)))
    setParams(next)
  }
  const pages = result.data ? Math.max(1, Math.ceil(result.data.total / PAGE_SIZE)) : 1

  return (
    <>
      <h1>Browse</h1>
      <div className="chips" role="group" aria-label="Filter by genre">
        <button className={!genre ? 'chip on' : 'chip'} aria-pressed={!genre} onClick={() => update({ genre: '' })}>All</button>
        {genres.data?.map((g) => (
          <button key={g} className={genre === g ? 'chip on' : 'chip'} aria-pressed={genre === g} onClick={() => update({ genre: g })}>
            {g}
          </button>
        ))}
      </div>
      {q && (
        <p className="muted">
          Results for “{q}” <button className="link-btn" onClick={() => update({ q: '' })}>clear</button>
        </p>
      )}
      {result.loading && <Loading />}
      {result.error && <ErrorMessage error={result.error} onRetry={result.reload} />}
      {result.data && result.data.items.length === 0 && (
        <Empty title="No movies match">Try a different search or genre.</Empty>
      )}
      {result.data && result.data.items.length > 0 && (
        <>
          <p className="muted" aria-live="polite">{result.data.total} title{result.data.total === 1 ? '' : 's'}</p>
          <MovieGrid>
            {result.data.items.map((m) => (
              <MovieCard key={m.id} movie={m} />
            ))}
          </MovieGrid>
          <nav className="pager" aria-label="Pagination">
            <button className="btn btn-ghost btn-small" disabled={page <= 1} onClick={() => update({ page: page - 1 })}>Previous</button>
            <span>Page {page} of {pages}</span>
            <button className="btn btn-ghost btn-small" disabled={page >= pages} onClick={() => update({ page: page + 1 })}>Next</button>
          </nav>
        </>
      )}
    </>
  )
}
