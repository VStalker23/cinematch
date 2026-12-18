// All backend access goes through this module. Auth lives in an HttpOnly cookie;
// only the CSRF token is kept (in memory, never in localStorage).
export const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000/api').replace(/\/$/, '')

let csrfToken = null
export const setCsrfToken = (token) => {
  csrfToken = token
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

const describe = (detail, fallback) => {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    return detail.map((d) => `${(d.loc || []).slice(1).join('.') || 'input'}: ${String(d.msg).replace(/^Value error, /, '')}`).join('; ')
  }
  return fallback
}

export async function request(path, { method = 'GET', body, keepalive = false } = {}) {
  const headers = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET' && csrfToken) headers['X-CSRF-Token'] = csrfToken
  let response
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      credentials: 'include',
      body: body === undefined ? undefined : JSON.stringify(body),
      keepalive,
    })
  } catch {
    throw new ApiError(0, 'Cannot reach the CineMatch server. Is the backend running?')
  }
  if (response.status === 204) return null
  let data = null
  try {
    data = await response.json()
  } catch {
    /* non-JSON body */
  }
  if (!response.ok) {
    throw new ApiError(response.status, describe(data?.detail, `Request failed (${response.status})`))
  }
  return data
}

// Uploads use XHR (not fetch) because only XHR reports upload progress. The raw file is the body.
export function uploadMedia(id, kind, file, { onProgress } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', `${API_URL}/admin/movies/${id}/media/${kind}?filename=${encodeURIComponent(file.name)}`)
    xhr.withCredentials = true
    if (csrfToken) xhr.setRequestHeader('X-CSRF-Token', csrfToken)
    xhr.setRequestHeader('Content-Type', file.type || 'application/octet-stream')
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100))
    }
    xhr.onerror = () =>
      reject(new ApiError(0, 'The upload failed before the server replied. Check that the backend is running and the file is within the size limit.'))
    xhr.onabort = () => reject(new ApiError(0, 'The upload was cancelled.'))
    xhr.onload = () => {
      let data = null
      try {
        data = JSON.parse(xhr.responseText)
      } catch {
        /* non-JSON body */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data)
      else reject(new ApiError(xhr.status, describe(data?.detail, `Upload failed (${xhr.status})`)))
    }
    xhr.send(file)
  })
}

export const assetUrl = (path) => (path ? `${API_URL}${path}` : null)

const qs = (params) => {
  const sp = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => v !== undefined && v !== '' && v !== null && sp.set(k, v))
  const s = sp.toString()
  return s ? `?${s}` : ''
}

export const api = {
  me: () => request('/auth/me'),
  register: (body) => request('/auth/register', { method: 'POST', body }),
  login: (body) => request('/auth/login', { method: 'POST', body }),
  logout: () => request('/auth/logout', { method: 'POST' }),
  setPreferences: (favorite_genres) => request('/auth/preferences', { method: 'PUT', body: { favorite_genres } }),

  movies: (params) => request(`/movies${qs(params)}`),
  genres: () => request('/genres'),
  movie: (id) => request(`/movies/${id}`),
  similar: (id) => request(`/movies/${id}/similar`),
  recommendations: () => request('/recommendations'),

  watchlist: () => request('/me/watchlist'),
  addToWatchlist: (id) => request(`/me/watchlist/${id}`, { method: 'PUT' }),
  removeFromWatchlist: (id) => request(`/me/watchlist/${id}`, { method: 'DELETE' }),
  rate: (id, value) => request(`/me/ratings/${id}`, { method: 'PUT', body: { value } }),
  removeRating: (id) => request(`/me/ratings/${id}`, { method: 'DELETE' }),
  continueWatching: () => request('/me/continue-watching'),
  saveProgress: (id, body, opts = {}) => request(`/me/progress/${id}`, { method: 'PUT', body, ...opts }),

  adminMovies: () => request('/admin/movies'),
  uploadConfig: () => request('/admin/upload-config'),
  adminCreate: (body) => request('/admin/movies', { method: 'POST', body }),
  adminUpdate: (id, body) => request(`/admin/movies/${id}`, { method: 'PUT', body }),
}
