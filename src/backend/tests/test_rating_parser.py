import json
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
import pytest

from app.rating_parser import fetch_external_rating, RatingProviderError
from app.schemas import MovieCreate


class FakeResponse:
    status = 200
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, size):
        return json.dumps(self.payload).encode()


def test_fetches_imdb_rating_for_exact_title(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"The Matrix","imdbRating":"8.7",
               "imdbVotes":"2,100,000","imdbID":"tt0133093","Year":"1999",
               "Poster":"https://example.test/matrix.jpg","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        result = fetch_external_rating("The Matrix", 1999)
    assert result["rating"] == 8.7
    assert result["source"] == "IMDb"
    assert result["votes"] == "2,100,000"
    assert result["poster_url"] == "https://example.test/matrix.jpg"


def test_resolves_seeded_russian_title_to_its_original_title(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"The Matrix","Year":"1999",
               "imdbRating":"8.7","imdbID":"tt0133093","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)) as open_url:
        result = fetch_external_rating("Матрица1", 1998)
    assert result["rating"] == 8.7
    requested_url = open_url.call_args.args[0].full_url
    assert "i=tt0133093" in requested_url


def test_resolves_odyssey_russian_title_to_omdb_imdb_id(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"The Odyssey","Year":"2026",
               "imdbRating":"8.4","imdbID":"tt33764258","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)) as open_url:
        result = fetch_external_rating("Одиссея", 2026)
    assert result["rating"] == 8.4
    requested_url = open_url.call_args.args[0].full_url
    assert "i=tt33764258" in requested_url


def test_uses_custom_original_title_for_omdb_lookup(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"The Odyssey","Year":"2026",
               "imdbRating":"8.4","imdbID":"tt33764258","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)) as open_url:
        result = fetch_external_rating("Одиссея", 2026, "The Odyssey")
    assert result["rating"] == 8.4
    requested_url = open_url.call_args.args[0].full_url
    assert "t=The+Odyssey" in requested_url
    assert "y=2026" in requested_url


def test_uses_custom_imdb_id_for_localized_title(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"The Odyssey","Year":"2026",
               "imdbRating":"8.4","imdbID":"tt33764258","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)) as open_url:
        result = fetch_external_rating("Одиссея", 2026, "tt33764258")
    assert result["rating"] == 8.4
    requested_url = open_url.call_args.args[0].full_url
    assert "i=tt33764258" in requested_url
    assert "t" not in parse_qs(urlsplit(requested_url).query)


def test_normalizes_optional_omdb_lookup_value():
    assert MovieCreate(title="Film", omdb_lookup=" The Odyssey ").omdb_lookup == "The Odyssey"
    assert MovieCreate(title="Film", omdb_lookup="   ").omdb_lookup is None


def test_rejects_wrong_title(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"Matrix Reloaded","imdbRating":"7.2","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        assert fetch_external_rating("The Matrix", 1999) is None


def test_rotten_tomatoes_fallback(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"Some Film","imdbRating":"N/A",
               "Ratings":[{"Source":"Rotten Tomatoes","Value":"84%"}]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        result = fetch_external_rating("Some Film")
    assert result["rating"] == 84
    assert result["source"] == "Rotten Tomatoes"
    assert result["poster_url"] is None


def test_rejects_same_title_from_a_different_year(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"The Thing","Year":"1982",
               "imdbRating":"8.2","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        assert fetch_external_rating("The Thing", 2011) is None


def test_rejects_unsafe_poster_urls(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"Some Film","Year":"2020",
               "imdbRating":"7.1","Poster":"javascript:alert(1)","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        result = fetch_external_rating("Some Film", 2020)
    assert result["poster_url"] is None


def test_returns_poster_even_when_provider_has_no_rating(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"True","Title":"Some Film","Year":"2020",
               "imdbRating":"N/A","Poster":"https://example.test/poster.jpg",
               "Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        result = fetch_external_rating("Some Film", 2020)
    assert result["rating"] is None
    assert result["poster_url"] == "https://example.test/poster.jpg"


def test_reports_invalid_omdb_key(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"False","Error":"Invalid API key!"}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        with pytest.raises(RatingProviderError, match="OMDb отклонил API-ключ"):
            fetch_external_rating("Some Film")


def test_reports_omdb_request_limit_instead_of_claiming_movie_is_missing(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"False","Error":"Request limit reached!"}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        with pytest.raises(RatingProviderError, match="лимит запросов OMDb") as error:
            fetch_external_rating("Some Film")
    assert error.value.fatal is True


def test_provider_movie_not_found_is_a_normal_no_match(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    payload = {"Response":"False","Error":"Movie not found!"}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        assert fetch_external_rating("Some Film") is None


def test_retry_configuration_is_bounded(monkeypatch):
    monkeypatch.setenv("OMDB_API_KEY", "test-key")
    monkeypatch.setenv("OMDB_RETRIES", "not-a-number")
    monkeypatch.setenv("OMDB_TIMEOUT", "not-a-number")
    payload = {"Response":"True","Title":"Some Film","Year":"2020","imdbRating":"7.1","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        result = fetch_external_rating("Some Film", 2020)
    assert result["rating"] == 7.1
