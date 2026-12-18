import { Link } from 'react-router-dom'
import Poster from './Poster'
import { formatTime } from '../hooks'

export function AvailabilityBadge({ availability }) {
  return availability.playable ? (
    <span className="badge badge-ok">Available to watch</span>
  ) : (
    <span className="badge badge-off" title={availability.reason}>Video unavailable</span>
  )
}

export default function MovieCard({ movie, note, progress }) {
  const pct =
    progress && progress.duration_seconds ? Math.min(100, (progress.position_seconds / progress.duration_seconds) * 100) : null
  return (
    <article className="card">
      <Link to={`/movies/${movie.id}`} className="card-link">
        <Poster movie={movie} />
        <div className="card-body">
          <h3>{movie.title}</h3>
          <p className="meta">
            {[movie.release_year, movie.genres.slice(0, 2).join(' · ')].filter(Boolean).join(' · ')}
          </p>
          <AvailabilityBadge availability={movie.availability} />
          {progress && (
            <p className="meta">
              Resume at {formatTime(progress.position_seconds)}
            </p>
          )}
        </div>
        {pct !== null && (
          <div className="progress" role="progressbar" aria-label="Watched" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
            <span style={{ width: `${pct}%` }} />
          </div>
        )}
      </Link>
      {note && <p className="why">{note}</p>}
    </article>
  )
}
