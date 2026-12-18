import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, assetUrl, uploadMedia } from '../api'
import { useAsync } from '../hooks'
import { ErrorMessage } from '../components/States'
import Poster from '../components/Poster'

export const blank = {
  title: '', synopsis: '', release_year: '', genres: '', language: 'en',
  poster_ref: '', video_ref: '', subtitle_ref: '', duration_seconds: '', rights_source: '', is_active: true,
}

const toForm = (m) => ({
  ...blank, ...m,
  release_year: m.release_year ?? '',
  genres: (m.genres || []).join(', '),
  poster_ref: m.poster_ref ?? '', video_ref: m.video_ref ?? '', subtitle_ref: m.subtitle_ref ?? '',
  duration_seconds: m.duration_seconds ?? '',
})

const toPayload = (f) => ({
  title: f.title,
  synopsis: f.synopsis,
  release_year: f.release_year === '' ? null : Number(f.release_year),
  genres: f.genres.split(',').map((g) => g.trim()).filter(Boolean),
  language: f.language,
  poster_ref: f.poster_ref || null,
  video_ref: f.video_ref || null,
  subtitle_ref: f.subtitle_ref || null,
  duration_seconds: f.duration_seconds === '' ? null : Number(f.duration_seconds),
  rights_source: f.rights_source,
  is_active: f.is_active,
})

const KINDS = [
  { kind: 'poster', label: 'Poster image', hint: 'PNG, JPEG or WebP' },
  { kind: 'video', label: 'Video', hint: 'MP4 (H.264 video + AAC audio plays in most browsers)' },
  { kind: 'subtitle', label: 'Subtitles (optional)', hint: 'WebVTT (.vtt)' },
]

const formatSize = (n) => {
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(1)} GB`
  if (n >= 1024 ** 2) return `${(n / 1024 ** 2).toFixed(1)} MB`
  return `${Math.max(1, Math.round(n / 1024))} KB`
}

const extensionOf = (name) => {
  const i = name.lastIndexOf('.')
  return i < 0 ? '' : name.slice(i).toLowerCase()
}

function UploadRow({ spec, limit, file, state, disabled, onPick, currentRef }) {
  const inputId = `upload-${spec.kind}`
  return (
    <div className="upload-row">
      <label htmlFor={inputId}>{spec.label}</label>
      <input
        id={inputId}
        type="file"
        disabled={disabled}
        accept={limit ? limit.extensions.join(',') : undefined}
        onChange={(e) => onPick(spec.kind, e.target.files[0] || null)}
      />
      <p className="muted upload-hint">
        {spec.hint}
        {limit && <> · max {formatSize(limit.max_bytes)} · {limit.extensions.join(', ')}</>}
      </p>
      {currentRef && <p className="muted upload-hint">Current: <code>{currentRef}</code></p>}
      {file && <p className="upload-file">Selected: <strong>{file.name}</strong> ({formatSize(file.size)})</p>}
      {state?.status === 'uploading' && (
        <div className="progress" role="progressbar" aria-label={`${spec.label} upload progress`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={state.percent}>
          <div className="progress-bar" style={{ width: `${state.percent}%` }} />
          <span>{state.percent}%</span>
        </div>
      )}
      {state?.status === 'done' && <p className="upload-ok" role="status">{state.message}</p>}
      {state?.status === 'error' && <p className="upload-err" role="alert">{state.message}</p>}
    </div>
  )
}

function Preview({ movieId, version }) {
  const detail = useAsync(() => api.movie(movieId), [movieId, version])
  if (detail.loading) return <p className="muted">Loading preview…</p>
  if (detail.error) {
    return (
      <p className="muted">
        Preview unavailable: public pages only show active movies. Tick “Active” and save to preview and test playback.
      </p>
    )
  }
  const m = detail.data
  const videoSrc = m.video_path ? assetUrl(m.video_path) : m.video_url
  const subtitleSrc = m.subtitle_url || assetUrl(m.subtitle_path)
  return (
    <section className="preview" aria-label="Saved media preview">
      <h3>Preview</h3>
      <div className="preview-grid">
        <Poster movie={m} className="preview-poster" />
        <div>
          {videoSrc ? (
            <video className="preview-video" controls preload="metadata" src={videoSrc} crossOrigin={subtitleSrc ? 'anonymous' : undefined} key={videoSrc}>
              {subtitleSrc && <track kind="subtitles" src={subtitleSrc} srcLang={m.language} label="Subtitles" />}
            </video>
          ) : (
            <p className="muted">No playable video yet: {m.availability?.reason}</p>
          )}
          {m.availability?.playable && <p><Link to={`/watch/${m.id}`}>Open the real watch page →</Link></p>}
        </div>
      </div>
    </section>
  )
}

export default function MovieForm({ initial, onSaved, onCancel }) {
  const [movieId, setMovieId] = useState(initial.id ?? null)
  const [title, setTitle] = useState(initial.title)
  const [form, setForm] = useState(toForm(initial))
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [busy, setBusy] = useState(false)
  const [files, setFiles] = useState({})
  const [uploads, setUploads] = useState({})
  const [version, setVersion] = useState(0)
  const busyRef = useRef(false)
  const inputs = useRef(null)
  const config = useAsync(() => api.uploadConfig(), [])
  const limits = Object.fromEntries((config.data?.limits || []).map((l) => [l.kind, l]))
  const minRights = config.data?.min_rights_length ?? 5

  useEffect(() => () => { busyRef.current = false }, [])

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  const patchUpload = (kind, value) => setUploads((u) => ({ ...u, [kind]: value }))

  const pick = (kind, file) => {
    setFiles((f) => ({ ...f, [kind]: file || undefined }))
    patchUpload(kind, undefined)
    if (!file) return
    const limit = limits[kind]
    if (limit && !limit.extensions.includes(extensionOf(file.name))) {
      patchUpload(kind, { status: 'error', message: `${file.name}: must end with ${limit.extensions.join(' or ')}.` })
    } else if (limit && file.size > limit.max_bytes) {
      patchUpload(kind, { status: 'error', message: `${file.name} is ${formatSize(file.size)}; the limit is ${formatSize(limit.max_bytes)}.` })
    } else if (file.size === 0) {
      patchUpload(kind, { status: 'error', message: `${file.name} is empty.` })
    }
  }

  const submit = async (e) => {
    e.preventDefault()
    if (busyRef.current) return // guards against double submits before React re-renders
    const chosen = KINDS.filter(({ kind }) => files[kind])
    if (chosen.some(({ kind }) => uploads[kind]?.status === 'error')) {
      setError(new Error('Fix or remove the files marked with errors before saving.'))
      return
    }
    if (chosen.length && form.rights_source.trim().length < minRights) {
      setError(new Error(`Enter the real rights/source information (at least ${minRights} characters) before uploading media.`))
      return
    }
    busyRef.current = true
    setBusy(true)
    setError(null)
    setNotice(null)
    let id = movieId
    try {
      const saved = id ? await api.adminUpdate(id, toPayload(form)) : await api.adminCreate(toPayload(form))
      id = saved.id
      setMovieId(id)
      setTitle(saved.title)
    } catch (err) {
      setError(err)
      busyRef.current = false
      setBusy(false)
      return
    }

    let failed = false
    for (const { kind, label } of chosen) {
      patchUpload(kind, { status: 'uploading', percent: 0 })
      try {
        const result = await uploadMedia(id, kind, files[kind], { onProgress: (percent) => patchUpload(kind, { status: 'uploading', percent }) })
        const m = result.movie
        // Refresh refs and duration from the server so a later save never resubmits stale references.
        setForm((f) => ({ ...f, poster_ref: m.poster_ref ?? '', video_ref: m.video_ref ?? '', subtitle_ref: m.subtitle_ref ?? '', duration_seconds: m.duration_seconds ?? '' }))
        patchUpload(kind, { status: 'done', message: `${label} uploaded and saved.${result.warnings.length ? ` ${result.warnings.join(' ')}` : ''}` })
        setFiles((f) => ({ ...f, [kind]: undefined }))
      } catch (err) {
        failed = true
        patchUpload(kind, { status: 'error', message: err.message })
      }
    }
    if (inputs.current) inputs.current.querySelectorAll('input[type=file]').forEach((i) => { i.value = '' })
    setVersion((v) => v + 1)
    setNotice(failed ? 'Details saved, but some uploads failed (shown above). Existing media was kept.' : chosen.length ? 'Saved. All selected files were uploaded.' : 'Saved.')
    busyRef.current = false
    setBusy(false)
    if (!chosen.length) onSaved()
  }

  return (
    <form className="panel form" onSubmit={submit} aria-label={movieId ? `Edit ${title}` : 'New movie'}>
      <h2>{movieId ? `Edit “${title}”` : 'New movie'}</h2>
      <p className="muted">All text is stored and displayed as plain text. Upload files below, or type a reference to a file already in the server’s media directory (or an https URL on a trusted origin).</p>
      <fieldset className="form" disabled={busy}>
        <label>Title<input required maxLength={200} value={form.title} onChange={set('title')} /></label>
        <label>Synopsis<textarea rows={4} maxLength={4000} value={form.synopsis} onChange={set('synopsis')} /></label>
        <div className="form-row">
          <label>Release year<input type="number" min={1888} max={2100} value={form.release_year} onChange={set('release_year')} /></label>
          <label>Language<input required minLength={2} maxLength={10} value={form.language} onChange={set('language')} /></label>
          <label>Duration (seconds)<input type="number" min={1} step="any" value={form.duration_seconds} onChange={set('duration_seconds')} /></label>
        </div>
        <label>Genres (comma separated)<input value={form.genres} onChange={set('genres')} /></label>
        <label>Content rights / source attribution<textarea rows={2} maxLength={1000} value={form.rights_source} onChange={set('rights_source')} placeholder="Who owns or licenses this media, and under what terms" /></label>

        <div className="uploads" ref={inputs}>
          <h3>Media files</h3>
          <p className="muted">Only upload media you own or are licensed or verified public-domain. Rights information above is required for uploads. Saving uploads the selected files; the current file stays until the new one is fully validated.</p>
          {config.error && <ErrorMessage error={config.error} onRetry={config.reload} />}
          {KINDS.map((spec) => (
            <UploadRow
              key={spec.kind}
              spec={spec}
              limit={limits[spec.kind]}
              file={files[spec.kind]}
              state={uploads[spec.kind]}
              disabled={busy}
              onPick={pick}
              currentRef={form[`${spec.kind}_ref`]}
            />
          ))}
        </div>

        <details>
          <summary>Advanced: edit media references manually</summary>
          <label>Video reference<input value={form.video_ref} placeholder="films/my-film.mp4" onChange={set('video_ref')} /></label>
          <label>Subtitle reference (.vtt)<input value={form.subtitle_ref} placeholder="films/my-film.vtt" onChange={set('subtitle_ref')} /></label>
          <label>Poster reference<input value={form.poster_ref} placeholder="posters/my-film.png" onChange={set('poster_ref')} /></label>
        </details>
        <label className="check"><input type="checkbox" checked={form.is_active} onChange={set('is_active')} /> Active in the public catalog</label>
      </fieldset>
      {error && <ErrorMessage error={error} />}
      {notice && <p className={`notice ${notice.includes('failed') ? 'upload-err' : 'upload-ok'}`} role="status">{notice}</p>}
      <div className="actions">
        <button className="btn" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
        <button type="button" className="btn btn-ghost" disabled={busy} onClick={movieId ? onSaved : onCancel}>{movieId ? 'Done' : 'Cancel'}</button>
      </div>
      {movieId && <Preview movieId={movieId} version={version} />}
    </form>
  )
}
