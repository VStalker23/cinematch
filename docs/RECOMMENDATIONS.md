# Recommendations

## In the app (content-based, explainable)

- TF-IDF over synopsis + genre tokens (genres weighted higher) of **active** catalog movies; cosine similarity.
- Similar Movies: nearest neighbours with reasons (shared genres, overlapping synopsis terms).
- Personalized: profile = weighted average of vectors for movies the user rated 4–5 (5 counts double). Already
  rated movies (any score) are excluded. Reason: "Because you rated X n/5".
- Fallbacks, labelled honestly with a `mode`: favorite genres chosen by the user → most-rated movies (real counts,
  not personalized) → newest titles (editorial, not personalized).
- The index is cached with a fingerprint of the catalog (id, title, synopsis, genres, year) and rebuilt when it changes;
  admin edits also invalidate it. Movies with empty or stop-word-only text get no text similarity.

Recommendation quality depends on available metadata and ratings and has not been evaluated on real data.

## Offline MovieLens evaluation (optional, separate from the application catalog)

`backend/scripts/evaluate_movielens.py` evaluates on MovieLens ratings. There is **no ID mapping** between MovieLens and the
application catalog, and none is invented.

Protocol: global temporal 80/20 split by timestamp. Relevant = test ratings ≥ 4 on movies seen in training. Candidates =
movies seen in training minus the user's own training items. TF-IDF is fitted on candidate genre metadata only (no test
information). Models: popularity baseline, content-based, hybrid (popularity fallback for users without a positive
training rating — the cold-start handling). Metrics: Recall@10, NDCG@10.

Run (after downloading a dataset yourself and reading its README):

```powershell
cd backend
.\.venv\Scripts\python scripts\evaluate_movielens.py --help
```

**License / attribution:** MovieLens is provided by GroupLens (University of Minnesota) for research use; to my knowledge
it may not be redistributed, and commercial use needs permission. Cite F. Maxwell Harper and Joseph A. Konstan, "The
MovieLens Datasets: History and Context", ACM TiiS 5(4), 2015. **Verify these terms against the README inside the zip you
download.** Do not commit the data.

**Results:** none yet. The author's environment could not validate the GroupLens TLS certificate chain, and TLS verification
was not bypassed. The script's logic is tested only on small synthetic data (`tests/test_evaluation.py`), which says nothing about
real performance. Add real numbers here only after running it.
