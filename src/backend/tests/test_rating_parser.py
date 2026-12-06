import json
from unittest.mock import patch
from app.rating_parser import fetch_external_rating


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
               "imdbVotes":"2,100,000","imdbID":"tt0133093","Ratings":[]}
    with patch("app.rating_parser.urllib.request.urlopen", return_value=FakeResponse(payload)):
        result = fetch_external_rating("The Matrix", 1999)
    assert result["rating"] == 8.7
    assert result["source"] == "IMDb"
    assert result["votes"] == "2,100,000"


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
    assert result["rating"] == 8.4
    assert result["source"] == "Rotten Tomatoes"
