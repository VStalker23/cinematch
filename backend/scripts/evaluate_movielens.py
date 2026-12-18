"""Offline MovieLens evaluation (optional, separate from the playable demo catalog).

Usage (from backend/, after downloading and extracting ml-latest-small yourself):

    python scripts/evaluate_movielens.py --data-dir C:\\data\\ml-latest-small --output ..\\docs\\EVALUATION_RESULTS.md

Protocol (all documented in docs/RECOMMENDATIONS.md):
  * Global temporal split: ratings sorted by timestamp; the first (1 - test_fraction) are TRAIN,
    the rest are TEST. No test rating is used to fit anything.
  * Relevant items: a user's TEST ratings >= 4 on movies that have at least one TRAIN rating.
  * Evaluated users: users with >= 1 TRAIN positive (rating >= 4) and >= 1 relevant TEST item.
  * Candidates: every movie with >= 1 TRAIN rating, minus the movies the user rated in TRAIN.
  * TF-IDF is fitted on the candidate movies' genre metadata only (MovieLens has no synopses).
  * Models: popularity baseline (TRAIN rating count) and the content-based profile used by CineMatch.
    Users without TRAIN positives cannot get a profile; the hybrid falls back to popularity for them.
  * Metrics: Recall@K and NDCG@K (binary relevance), averaged over evaluated users.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.services.recommender import build_index  # noqa: E402  same TF-IDF pipeline as the app

POSITIVE = 4


def load_movielens(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    ratings = pd.read_csv(data_dir / "ratings.csv")
    movies = pd.read_csv(data_dir / "movies.csv")
    return ratings, movies


def _genres(raw: str) -> list[str]:
    if not isinstance(raw, str) or raw == "(no genres listed)":
        return []
    return [g.strip().lower() for g in raw.split("|") if g.strip()]


def temporal_split(ratings: pd.DataFrame, test_fraction: float = 0.2):
    ordered = ratings.sort_values(["timestamp", "userId", "movieId"], kind="stable")
    cut = int(len(ordered) * (1 - test_fraction))
    return ordered.iloc[:cut], ordered.iloc[cut:]


def ndcg_at_k(ranked: list[int], relevant: set[int], k: int) -> float:
    dcg = sum(1.0 / np.log2(i + 2) for i, m in enumerate(ranked[:k]) if m in relevant)
    ideal = sum(1.0 / np.log2(i + 2) for i in range(min(len(relevant), k)))
    return dcg / ideal if ideal else 0.0


def evaluate(ratings: pd.DataFrame, movies: pd.DataFrame, k: int = 10, test_fraction: float = 0.2) -> dict:
    train, test = temporal_split(ratings, test_fraction)
    candidates = sorted(train["movieId"].unique())
    cand_set = set(candidates)

    meta = movies.set_index("movieId")
    rows = [(m, str(meta.at[m, "title"]) if m in meta.index else "", "", _genres(meta.at[m, "genres"]) if m in meta.index else [], None) for m in candidates]
    index = build_index(rows)
    pos = {m: i for i, m in enumerate(index.ids)}

    popularity = train.groupby("movieId").size().reindex(candidates).to_numpy(dtype=float)
    train_by_user = {u: g for u, g in train.groupby("userId")}

    relevant_by_user = {
        u: set(g.loc[(g["rating"] >= POSITIVE) & g["movieId"].isin(cand_set), "movieId"])
        for u, g in test.groupby("userId")
    }
    users = [u for u, rel in relevant_by_user.items() if rel and u in train_by_user]

    totals = {name: {"recall": [], "ndcg": []} for name in ("popularity", "content_based", "hybrid")}
    cold_users = 0
    ids = np.array(index.ids)
    for u in users:
        history = train_by_user[u]
        seen = np.array([pos[m] for m in history["movieId"] if m in pos])
        liked = history[history["rating"] >= POSITIVE]
        mask = np.ones(len(ids), dtype=bool)
        mask[seen] = False  # exclusion: already-rated items

        pop_scores = np.where(mask, popularity, -np.inf)
        rankings = {"popularity": _rank(pop_scores, ids, k)}

        if len(liked) and index.matrix is not None:
            weights = np.where(liked["rating"].to_numpy() == 5, 2.0, 1.0)
            rows_idx = [pos[m] for m in liked["movieId"]]
            profile = sparse.csr_matrix(sum(w * index.matrix[r] for w, r in zip(weights, rows_idx)))
            sims = (index.matrix @ profile.T).toarray().ravel()
            content_scores = np.where(mask, sims, -np.inf)
            rankings["content_based"] = _rank(content_scores, ids, k, tie_break=pop_scores)
            rankings["hybrid"] = rankings["content_based"]
        else:
            cold_users += 1
            rankings["content_based"] = []  # no profile: counts as a miss for pure content-based
            rankings["hybrid"] = rankings["popularity"]

        rel = relevant_by_user[u]
        for name, ranked in rankings.items():
            totals[name]["recall"].append(len(set(ranked) & rel) / len(rel))
            totals[name]["ndcg"].append(ndcg_at_k(ranked, rel, k))

    return {
        "k": k,
        "train_ratings": len(train),
        "test_ratings": len(test),
        "candidate_movies": len(candidates),
        "evaluated_users": len(users),
        "users_without_train_positives": cold_users,
        "test_positives_on_unseen_movies_excluded": int(
            ((test["rating"] >= POSITIVE) & ~test["movieId"].isin(cand_set)).sum()
        ),
        "metrics": {
            name: {
                f"Recall@{k}": float(np.mean(v["recall"])) if v["recall"] else float("nan"),
                f"NDCG@{k}": float(np.mean(v["ndcg"])) if v["ndcg"] else float("nan"),
            }
            for name, v in totals.items()
        },
    }


def _rank(scores: np.ndarray, ids: np.ndarray, k: int, tie_break: np.ndarray | None = None) -> list[int]:
    secondary = tie_break if tie_break is not None else np.zeros_like(scores)
    secondary = np.where(np.isfinite(scores), secondary, -np.inf)
    order = np.lexsort((ids, -secondary, -scores))  # primary: score desc, then popularity, then id
    return [int(ids[i]) for i in order[:k] if np.isfinite(scores[i]) and scores[i] > -np.inf]


def render(result: dict, data_dir: str) -> str:
    k = result["k"]
    lines = [
        "# MovieLens offline evaluation results",
        "",
        f"Dataset directory: `{data_dir}` (MovieLens, GroupLens Research; see docs/RECOMMENDATIONS.md for license and attribution).",
        "",
        f"- Train ratings: {result['train_ratings']}, test ratings: {result['test_ratings']}",
        f"- Candidate movies (>= 1 train rating): {result['candidate_movies']}",
        f"- Evaluated users: {result['evaluated_users']} "
        f"(of which {result['users_without_train_positives']} had no train positives)",
        f"- Test positives excluded because the movie has no train rating: {result['test_positives_on_unseen_movies_excluded']}",
        "",
        f"| Model | Recall@{k} | NDCG@{k} |",
        "|---|---|---|",
    ]
    for name, m in result["metrics"].items():
        lines.append(f"| {name} | {m[f'Recall@{k}']:.4f} | {m[f'NDCG@{k}']:.4f} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", required=True, type=Path, help="Folder with ratings.csv and movies.csv")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--test-fraction", type=float, default=0.2)
    parser.add_argument("--output", type=Path, help="Optional markdown file to write")
    args = parser.parse_args()
    for name in ("ratings.csv", "movies.csv"):
        if not (args.data_dir / name).is_file():
            print(f"Missing {args.data_dir / name}. Download MovieLens yourself and extract it first.", file=sys.stderr)
            return 2
    ratings, movies = load_movielens(args.data_dir)
    report = render(evaluate(ratings, movies, args.k, args.test_fraction), str(args.data_dir))
    print(report)
    if args.output:
        args.output.write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
