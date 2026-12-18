import { useState } from 'react'
import { api } from '../api'
import { useAsync } from '../hooks'
import { ErrorMessage, Loading } from '../components/States'
import MovieForm, { blank } from './MovieForm'

export default function Admin() {
  const movies = useAsync(() => api.adminMovies(), [])
  const [editing, setEditing] = useState(null)

  if (editing) {
    return (
      <MovieForm
        initial={editing}
        onCancel={() => setEditing(null)}
        onSaved={() => {
          setEditing(null)
          movies.reload()
        }}
      />
    )
  }
  return (
    <>
      <div className="split">
        <h1>Catalog management</h1>
        <button className="btn" onClick={() => setEditing(blank)}>+ New movie</button>
      </div>
      {movies.loading && <Loading />}
      {movies.error && <ErrorMessage error={movies.error} onRetry={movies.reload} />}
      {movies.data && (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">All catalog movies</caption>
            <thead>
              <tr><th>Title</th><th>Year</th><th>Status</th><th>Video</th><th><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {movies.data.map((m) => (
                <tr key={m.id}>
                  <td>{m.title}</td>
                  <td>{m.release_year ?? '—'}</td>
                  <td>{m.is_active ? 'Active' : 'Hidden'}</td>
                  <td>{m.availability?.playable ? 'Playable' : `Unavailable: ${m.availability?.reason}`}</td>
                  <td><button className="btn btn-ghost btn-small" onClick={() => setEditing(m)}>Edit</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
