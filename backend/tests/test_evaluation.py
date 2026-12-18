"""Logic tests for the offline evaluator using a tiny SYNTHETIC dataset (not MovieLens, not a result)."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "evaluate_movielens.py"
spec = importlib.util.spec_from_file_location("evaluate_movielens", SCRIPT)
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)


def test_ndcg_known_values():
    assert ev.ndcg_at_k([1, 2, 3], {1}, 10) == pytest.approx(1.0)
    assert ev.ndcg_at_k([9, 1], {1}, 10) == pytest.approx(1 / np.log2(3))
    assert ev.ndcg_at_k([9, 8], {1}, 10) == 0.0


def synthetic():
    movies = pd.DataFrame(
        {
            "movieId": [1, 2, 3, 4, 5, 6],
            "title": list("abcdef"),
            "genres": ["Sci-Fi", "Sci-Fi", "Romance", "Romance", "Sci-Fi|Action", "Romance"],
        }
    )
    rows = []
    t = 0
    # Training period: users 1-3 like sci-fi, user 4 likes romance, movie 6 popular among all.
    for u, liked in ((1, [1, 2]), (2, [1, 2]), (3, [1, 2]), (4, [3, 4])):
        for m in liked:
            t += 1
            rows.append((u, m, 5.0, t))
    for u in (1, 2, 3, 4):
        t += 1
        rows.append((u, 6, 3.0, t))
    t += 1
    rows.append((5, 5, 5.0, t))  # movie 5 exists in training thanks to user 5
    # Test period (latest): user 1 later likes sci-fi movie 5.
    t += 1
    rows.append((1, 5, 5.0, t))
    return pd.DataFrame(rows, columns=["userId", "movieId", "rating", "timestamp"]), movies


def test_split_is_strictly_temporal():
    ratings, _ = synthetic()
    train, test = ev.temporal_split(ratings, 0.1)
    assert train["timestamp"].max() < test["timestamp"].min()


def test_content_model_beats_popularity_on_synthetic_signal_and_excludes_seen():
    ratings, movies = synthetic()
    result = ev.evaluate(ratings, movies, k=3, test_fraction=0.05)
    assert result["evaluated_users"] == 1 and result["users_without_train_positives"] == 0
    m = result["metrics"]
    assert m["content_based"]["Recall@3"] == 1.0
    assert m["content_based"]["NDCG@3"] >= m["popularity"]["NDCG@3"]
