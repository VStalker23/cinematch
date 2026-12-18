import { api } from '../api'
import { useAsync } from '../hooks'
import MovieCard from '../components/MovieCard'
import { Empty, ErrorMessage, Loading, MovieGrid } from '../components/States'

export default function MyList() {
  const list = useAsync(() => api.watchlist(), [])
  const cont = useAsync(() => api.continueWatching(), [])

  return (
    <>
      <h1>My List</h1>
      <section className="row" aria-label="Continue watching">
        <h2>Continue Watching</h2>
        {cont.loading && <Loading />}
        {cont.error && <ErrorMessage error={cont.error} onRetry={cont.reload} />}
        {cont.data?.length === 0 && <Empty title="Nothing in progress">Movies you start watching will appear here.</Empty>}
        {cont.data?.length > 0 && (
          <MovieGrid>
            {cont.data.map((c) => (
              <MovieCard key={c.movie.id} movie={c.movie} progress={c.progress} />
            ))}
          </MovieGrid>
        )}
      </section>
      <section className="row" aria-label="Saved movies">
        <h2>Saved movies</h2>
        {list.loading && <Loading />}
        {list.error && <ErrorMessage error={list.error} onRetry={list.reload} />}
        {list.data?.length === 0 && <Empty title="Your list is empty">Use “+ My List” on any movie page to save it.</Empty>}
        {list.data?.length > 0 && (
          <MovieGrid>
            {list.data.map((m) => (
              <MovieCard key={m.id} movie={m} />
            ))}
          </MovieGrid>
        )}
      </section>
    </>
  )
}
