"""Content-based, explainable recommendations.

Features: TF-IDF over synopsis text plus genre tokens (genres are repeated so they weigh in).
Similarity: cosine similarity between L2-normalised TF-IDF rows.
User profile: rating-weighted sum of liked movie vectors (4 stars -> weight 1, 5 stars -> weight 2).
The index is cached and rebuilt whenever a content fingerprint of the active catalog changes.
"""

from dataclasses import dataclass
from hashlib import sha256
from threading import Lock

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Movie, Rating, User

LIKE_THRESHOLD = 4
MAX_TERMS = 3


@dataclass
class MovieMeta:
    id: int
    title: str
    genres: list[str]
    release_year: int | None


@dataclass
class CatalogIndex:
    fingerprint: str
    ids: list[int]
    meta: dict[int, MovieMeta]
    matrix: sparse.csr_matrix | None  # None when no movie has usable metadata
    terms: np.ndarray

    def row(self, movie_id: int) -> int | None:
        try:
            return self.ids.index(movie_id)
        except ValueError:
            return None


def _document(synopsis: str, genres: list[str]) -> str:
    tokens = " ".join("genre_" + g.replace(" ", "_").replace("-", "_") for g in genres)
    return f"{synopsis or ''} {tokens} {tokens}".strip()


def build_index(rows: list[Movie] | list[tuple]) -> CatalogIndex:
    """rows: (id, title, synopsis, genres, release_year) tuples, ordered by id."""
    ids = [r[0] for r in rows]
    meta = {r[0]: MovieMeta(r[0], r[1], list(r[3] or []), r[4]) for r in rows}
    docs = [_document(r[2], list(r[3] or [])) for r in rows]
    fingerprint = fingerprint_rows(rows)
    matrix = None
    terms = np.array([])
    if any(d.strip() for d in docs):
        vec = TfidfVectorizer(stop_words="english", sublinear_tf=True, ngram_range=(1, 2))
        try:
            matrix = vec.fit_transform(docs).tocsr()
            terms = vec.get_feature_names_out()
        except ValueError:  # vocabulary empty, e.g. only stop words
            matrix = None
    return CatalogIndex(fingerprint, ids, meta, matrix, terms)


def fingerprint_rows(rows) -> str:
    h = sha256()
    for r in rows:
        h.update(repr((r[0], r[1], r[2], list(r[3] or []), r[4])).encode())
    return h.hexdigest()


_cache: CatalogIndex | None = None
_lock = Lock()


def _active_rows(db: Session):
    return db.execute(
        select(Movie.id, Movie.title, Movie.synopsis, Movie.genres, Movie.release_year)
        .where(Movie.is_active.is_(True))
        .order_by(Movie.id)
    ).all()


def get_index(db: Session) -> CatalogIndex:
    """Return the cached index, rebuilding it if catalog metadata changed since the last build."""
    global _cache
    rows = _active_rows(db)
    fp = fingerprint_rows(rows)
    with _lock:
        if _cache is None or _cache.fingerprint != fp:
            _cache = build_index(rows)
        return _cache


def invalidate_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def _shared_terms(index: CatalogIndex, vec_a, vec_b) -> list[str]:
    if index.matrix is None:
        return []
    prod = sparse.csr_matrix(vec_a).multiply(sparse.csr_matrix(vec_b)).tocoo()
    pairs = sorted(zip(prod.data, prod.col), reverse=True)
    out: list[str] = []
    for _, col in pairs:
        term = str(index.terms[col])
        if term.startswith("genre_") or " " in term and term.split()[0].startswith("genre_"):
            continue
        if any(term in o or o in term for o in out):
            continue
        out.append(term)
        if len(out) == MAX_TERMS:
            break
    return out


def _genre_reason(shared: list[str], prefix: str) -> str | None:
    return f"{prefix}: {', '.join(shared)}" if shared else None


def similar_movies(index: CatalogIndex, movie_id: int, limit: int = 6):
    """Returns [(movie_id, score, reasons)] ranked by cosine similarity, excluding the movie itself."""
    row = index.row(movie_id)
    if row is None or index.matrix is None:
        return []
    source = index.matrix[row]
    scores = (index.matrix @ source.T).toarray().ravel()
    order = sorted(range(len(index.ids)), key=lambda i: (-scores[i], index.ids[i]))
    results = []
    src_genres = set(index.meta[movie_id].genres)
    for i in order:
        if i == row or scores[i] <= 0:
            continue
        cand = index.meta[index.ids[i]]
        reasons = []
        if g := _genre_reason(sorted(src_genres & set(cand.genres)), "Shared genres"):
            reasons.append(g)
        if t := _genre_reason(_shared_terms(index, source, index.matrix[i]), "Similar synopsis themes"):
            reasons.append(t)
        results.append((cand.id, float(scores[i]), reasons or ["Similar overall metadata"]))
        if len(results) == limit:
            break
    return results


@dataclass
class RecResult:
    mode: str
    personalized: bool
    label: str
    items: list[tuple[int, float | None, list[str]]]


def recommend(db: Session, user: User | None, limit: int = 12) -> RecResult:
    index = get_index(db)
    rated: dict[int, int] = {}
    if user is not None:
        rated = dict(db.execute(select(Rating.movie_id, Rating.value).where(Rating.user_id == user.id)).all())

    if user is not None and index.matrix is not None:
        liked = [(mid, v) for mid, v in rated.items() if v >= LIKE_THRESHOLD and index.row(mid) is not None]
        if liked:
            items = _from_ratings(index, liked, set(rated), limit)
            if items:
                return RecResult(
                    "personalized_ratings",
                    True,
                    "Recommended from your ratings",
                    items,
                )

    if user is not None and user.favorite_genres:
        items = _from_genres(db, index, user.favorite_genres, set(rated), limit)
        if items:
            return RecResult("personalized_genres", True, "Based on your favorite genres", items)

    counts = _most_rated(db, set(rated), limit)
    if counts:
        return RecResult(
            "popular",
            False,
            "Most rated by CineMatch members (not personalized)",
            [(mid, None, [f"Rated by {n} member{'s' if n != 1 else ''}, average {avg:.1f}/5"]) for mid, n, avg in counts],
        )

    editorial = sorted(
        (m for m in index.meta.values() if m.id not in rated),
        key=lambda m: (-(m.release_year or 0), m.id),
    )[:limit]
    return RecResult(
        "editorial",
        False,
        "Editor's picks: newest titles in the catalog (not personalized)",
        [(m.id, None, ["Recently released title in the catalog"]) for m in editorial],
    )


def _from_ratings(index: CatalogIndex, liked, rated_ids: set[int], limit: int):
    assert index.matrix is not None
    weights = {mid: (2.0 if v == 5 else 1.0) for mid, v in liked}
    rows = [index.row(mid) for mid, _ in liked]
    profile = sparse.csr_matrix(
        sum(weights[mid] * index.matrix[r] for (mid, _), r in zip(liked, rows))
    )
    scores = (index.matrix @ profile.T).toarray().ravel()
    liked_sims = {mid: (index.matrix @ index.matrix[r].T).toarray().ravel() for (mid, _), r in zip(liked, rows)}
    liked_genres: dict[str, int] = {}
    for mid, _ in liked:
        for g in index.meta[mid].genres:
            liked_genres[g] = liked_genres.get(g, 0) + 1

    order = sorted(range(len(index.ids)), key=lambda i: (-scores[i], index.ids[i]))
    items = []
    for i in order:
        mid = index.ids[i]
        if mid in rated_ids or scores[i] <= 0:
            continue
        best = max(liked, key=lambda lv: weights[lv[0]] * liked_sims[lv[0]][i])
        reasons = []
        if liked_sims[best[0]][i] > 0:
            reasons.append(f"Because you rated {index.meta[best[0]].title} {best[1]}/5")
        shared = sorted(set(index.meta[mid].genres) & set(liked_genres))
        if g := _genre_reason(shared, "Shares genres you rated highly"):
            reasons.append(g)
        terms = _shared_terms(index, profile, index.matrix[i])
        if t := _genre_reason(terms, "Overlapping themes"):
            reasons.append(t)
        items.append((mid, float(scores[i]), reasons))
        if len(items) == limit:
            break
    return items


def _from_genres(db: Session, index: CatalogIndex, favorites: list[str], rated_ids: set[int], limit: int):
    fav = {g.lower() for g in favorites}
    popularity = dict(db.execute(select(Rating.movie_id, func.count()).group_by(Rating.movie_id)).all())
    scored = []
    for meta in index.meta.values():
        if meta.id in rated_ids:
            continue
        shared = sorted(fav & set(meta.genres))
        if shared:
            scored.append((len(shared) / len(fav), popularity.get(meta.id, 0), meta, shared))
    scored.sort(key=lambda s: (-s[0], -s[1], s[2].id))
    return [
        (m.id, float(score), [f"Matches your favorite genres: {', '.join(shared)}"])
        for score, _, m, shared in scored[:limit]
    ]


def _most_rated(db: Session, exclude: set[int], limit: int):
    rows = db.execute(
        select(Rating.movie_id, func.count().label("n"), func.avg(Rating.value).label("avg"))
        .join(Movie, Movie.id == Rating.movie_id)
        .where(Movie.is_active.is_(True))
        .group_by(Rating.movie_id)
        .order_by(func.count().desc(), func.avg(Rating.value).desc(), Rating.movie_id)
    ).all()
    return [(m, n, float(a)) for m, n, a in rows if m not in exclude][:limit]
