"""External movie ratings via OMDb's documented API.

The parser deliberately uses the provider API instead of scraping page HTML:
HTML scraping is brittle, often blocked, and may violate site terms. OMDb returns
IMDb and (when available) Rotten Tomatoes ratings in a stable structured format.
"""
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import json
import unicodedata
from datetime import datetime, timezone


class RatingProviderError(Exception):
    pass


def _normalise_title(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9а-я]+", "", without_marks)


def fetch_external_rating(title: str, year: int | None = None) -> dict | None:
    api_key = os.getenv("OMDB_API_KEY", "").strip()
    if not api_key:
        raise RatingProviderError("Не задан OMDB_API_KEY")
    params = {"apikey": api_key, "t": title, "type": "movie", "plot": "short"}
    if year:
        params["y"] = str(year)
    url = "https://www.omdbapi.com/?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MovieLibrary/1.0 (external rating lookup)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            if response.status != 200:
                raise RatingProviderError(f"OMDb вернул HTTP {response.status}")
            payload = json.loads(response.read(1_000_000).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RatingProviderError("Не удалось получить данные от OMDb") from exc

    if not isinstance(payload, dict) or payload.get("Response") != "True":
        return None
    returned_title = str(payload.get("Title", ""))
    if _normalise_title(returned_title) != _normalise_title(title):
        # Do not silently attach a rating for a different film with a similar name.
        return None

    ratings = payload.get("Ratings") or []
    imdb = payload.get("imdbRating")
    if imdb and imdb != "N/A":
        try:
            score = float(imdb)
            if 0 <= score <= 10:
                return {
                    "rating": round(score, 1),
                    "source": "IMDb",
                    "url": f"https://www.imdb.com/title/{payload.get('imdbID', '')}/" if payload.get("imdbID") else "https://www.imdb.com/",
                    "votes": payload.get("imdbVotes") if payload.get("imdbVotes") != "N/A" else None,
                    "updated_at": datetime.now(timezone.utc),
                }
        except (TypeError, ValueError):
            pass

    for item in ratings if isinstance(ratings, list) else []:
        if not isinstance(item, dict) or item.get("Source") != "Rotten Tomatoes":
            continue
        if item.get("Source") == "Rotten Tomatoes":
            match = re.search(r"(\d+)%", str(item.get("Value", "")))
            if match:
                return {
                    "rating": round(int(match.group(1)) / 10, 1),
                    "source": "Rotten Tomatoes",
                    "url": "https://www.rottentomatoes.com/",
                    "votes": None,
                    "updated_at": datetime.now(timezone.utc),
                }
    return None
