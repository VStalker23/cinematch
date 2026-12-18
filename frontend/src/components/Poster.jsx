import { assetUrl } from '../api'

// Deterministic original placeholder art generated from the title; no external images.
const hash = (s) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7)

export default function Poster({ movie, className = '' }) {
  const posterSrc = movie.poster_url || assetUrl(movie.poster_path)
  if (posterSrc) {
    return <img className={`poster ${className}`} src={posterSrc} alt={`Poster for ${movie.title}`} loading="lazy" />
  }
  const h = hash(movie.title)
  const hue = h % 360
  const hue2 = (hue + 50 + (h % 60)) % 360
  const initials = movie.title
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join('')
  const id = `g${h}`
  return (
    <svg className={`poster ${className}`} viewBox="0 0 200 300" role="img" aria-label={`Placeholder artwork for ${movie.title}`}>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={`hsl(${hue} 55% 28%)`} />
          <stop offset="1" stopColor={`hsl(${hue2} 60% 14%)`} />
        </linearGradient>
      </defs>
      <rect width="200" height="300" fill={`url(#${id})`} />
      <circle cx={40 + (h % 120)} cy={70 + (h % 50)} r={50 + (h % 30)} fill={`hsl(${hue2} 70% 55% / .18)`} />
      <path d={`M0 ${220 - (h % 40)} Q100 ${170 + (h % 50)} 200 ${230 - (h % 30)} V300 H0Z`} fill="rgb(0 0 0 / .35)" />
      <text x="100" y="150" textAnchor="middle" fontSize="54" fontWeight="700" fill="rgb(255 255 255 / .9)" fontFamily="Georgia, serif">
        {initials}
      </text>
    </svg>
  )
}
