from app.models import Movie


def test_pagination_search_and_genre_filter(api, db_session):
    db_session.add_all(
        [Movie(title=f"Film {i:02d}", synopsis="alpha beta", genres=["drama" if i % 2 else "comedy"], release_year=2000 + i) for i in range(25)]
        + [Movie(title="100% Real_Title", synopsis="percent", genres=["drama"]), Movie(title="Hidden", is_active=False)]
    )
    db_session.commit()

    page1 = api.get("/api/movies?page_size=10").json()
    assert page1["total"] == 26 and len(page1["items"]) == 10  # inactive excluded
    page3 = api.get("/api/movies?page_size=10&page=3").json()
    assert len(page3["items"]) == 6
    assert api.get("/api/movies?page_size=500").status_code == 422

    assert api.get("/api/movies?q=film 07").json()["total"] == 1
    assert api.get("/api/movies?genre=Comedy").json()["total"] == 13
    # Wildcards in user input are treated literally.
    assert api.get("/api/movies?q=%25").json()["total"] == 1
    assert api.get("/api/movies?q=_").json()["total"] == 1


def test_genres_list(api, movies):
    assert "sci-fi" in api.get("/api/genres").json()


def test_empty_catalog_and_recommendations(api):
    catalog = api.get("/api/movies").json()
    assert catalog["total"] == 0 and catalog["items"] == []
    assert api.get("/api/genres").json() == []
    recommendations = api.get("/api/recommendations").json()
    assert recommendations["items"] == [] and recommendations["personalized"] is False
