import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, assetUrl } from '../api'
import { formatTime, useAsync } from '../hooks'
import { Empty, ErrorMessage, Loading } from '../components/States'

const SAVE_EVERY_MS = 10000
const SEEK_DEBOUNCE_MS = 1000

const MEDIA_ERRORS = {
  1: 'Playback was aborted.',
  2: 'A network error interrupted the video. Check your connection and try again.',
  3: 'The video file could not be decoded. It may be corrupted.',
  4: 'This video could not be loaded. The file may be missing, the host may block it, or the format is not supported by your browser.',
}

function Player({ movie }) {
  const videoRef = useRef(null)
  const ready = useRef(false)
  const lastSave = useRef(0)
  const seekTimer = useRef(null)
  const [error, setError] = useState(null)
  const [resumedAt, setResumedAt] = useState(null)
  const src = movie.video_path ? assetUrl(movie.video_path) : movie.video_url
  const subtitleSrc = movie.subtitle_url || assetUrl(movie.subtitle_path)

  // Progress is best effort: failures never interrupt playback.
  const save = useCallback(
    (opts = {}) => {
      const v = videoRef.current
      if (!v || !ready.current || !Number.isFinite(v.currentTime)) return
      lastSave.current = Date.now()
      const body = { position_seconds: v.currentTime, ended: v.ended }
      if (Number.isFinite(v.duration) && v.duration > 0) body.duration_seconds = v.duration
      api.saveProgress(movie.id, body, opts).catch(() => {})
    },
    [movie.id],
  )

  useEffect(() => {
    const flush = () => save({ keepalive: true })
    window.addEventListener('pagehide', flush)
    return () => {
      window.removeEventListener('pagehide', flush)
      clearTimeout(seekTimer.current)
      flush()
    }
  }, [save])

  const onLoadedMetadata = () => {
    const v = videoRef.current
    ready.current = true
    const p = movie.progress
    if (p && !p.completed && p.position_seconds > 0 && p.position_seconds < v.duration - 1) {
      v.currentTime = p.position_seconds
      setResumedAt(p.position_seconds)
    }
  }

  const retry = () => {
    setError(null)
    ready.current = false
    videoRef.current?.load()
  }

  return (
    <div className="player-wrap">
      {error && (
        <div className="state state-error" role="alert">
          <p>{error}</p>
          <button className="btn btn-small" onClick={retry}>Retry</button>
        </div>
      )}
      <video
        ref={videoRef}
        key={src}
        className="player"
        controls
        playsInline
        preload="metadata"
        src={src}
        crossOrigin={subtitleSrc ? 'anonymous' : undefined}
        aria-label={`Video player: ${movie.title}`}
        onLoadedMetadata={onLoadedMetadata}
        onPlaying={() => setError(null)}
        onTimeUpdate={() => Date.now() - lastSave.current > SAVE_EVERY_MS && save()}
        onPause={() => save()}
        onEnded={() => save()}
        onSeeked={() => {
          clearTimeout(seekTimer.current)
          seekTimer.current = setTimeout(() => save(), SEEK_DEBOUNCE_MS)
        }}
        onError={(e) => setError(MEDIA_ERRORS[e.currentTarget.error?.code] || MEDIA_ERRORS[4])}
      >
        {subtitleSrc && (
          <track kind="subtitles" src={subtitleSrc} srcLang={movie.language} label="Subtitles" />
        )}
      </video>
      {resumedAt !== null && <p className="muted">Resumed from {formatTime(resumedAt)}.</p>}
      {subtitleSrc && <p className="muted">Subtitles are available from the player’s captions menu.</p>}
    </div>
  )
}

export default function Watch() {
  const { id } = useParams()
  const movie = useAsync(() => api.movie(id), [id])

  if (movie.loading) return <Loading />
  if (movie.error) return <ErrorMessage error={movie.error} onRetry={movie.reload} />
  const m = movie.data
  return (
    <>
      <p><Link to={`/movies/${m.id}`}>← {m.title}</Link></p>
      <h1>{m.title}</h1>
      {m.availability.playable ? (
        <Player movie={m} />
      ) : (
        <Empty title="This video is not available">
          {m.availability.reason} Administrators can add an authorized video file by following the media instructions in the README.
        </Empty>
      )}
    </>
  )
}
