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
import logging
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit


logger = logging.getLogger(__name__)


class RatingProviderError(Exception):
    def __init__(self, message: str, *, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal


def _normalise_title(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9а-я]+", "", without_marks)


_OMDB_TITLE_ALIASES = {
    "матрица": ("The Matrix", 1999, "tt0133093"),
    "матрица1": ("The Matrix", 1999, "tt0133093"),
    "одиссея": ("The Odyssey", 2026, "tt33764258"),
    "начало": ("Inception", 2010, "tt1375666"),
    "11": ("The Intouchables", 2011, "tt1675434"),
    "интерстеллар": ("Interstellar", 2014, "tt0816692"),
    "оно": ("It", 2017, "tt1396484"),
    "темныйрыцарь": ("The Dark Knight", 2008, "tt0468569"),
    "паразиты": ("Parasite", 2019, "tt6751668"),
    "дюна": ("Dune", 2021, "tt1160419"),
    "джокер": ("Joker", 2019, "tt7286456"),
    "побегизшоушенка": ("The Shawshank Redemption", 1994, "tt0111161"),
    "крестныйотец": ("The Godfather", 1972, "tt0068646"),
    "форрестгамп": ("Forrest Gump", 1994, "tt0109830"),
    "властелинколецбратствокольца": ("The Lord of the Rings: The Fellowship of the Ring", 2001, "tt0120737"),
    "гладиатор": ("Gladiator", 2000, "tt0172495"),
    "зеленаямиля": ("The Green Mile", 1999, "tt0120689"),
}


def _poster_url(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip() or value == "N/A":
        return None
    parsed = urlsplit(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return value.strip()


def fetch_external_rating(
    title: str,
    year: int | None = None,
    omdb_lookup: str | None = None,
) -> dict | None:
    api_key = os.getenv("OMDB_API_KEY", "").strip()
    if not api_key:
        raise RatingProviderError("Не задан OMDB_API_KEY", fatal=True)
    lookup = (omdb_lookup or "").strip()
    if lookup and re.fullmatch(r"tt\d+", lookup, re.IGNORECASE):
        search_title, search_year, imdb_id = title, year, lookup.casefold()
        expected_title = None
    elif lookup:
        search_title, search_year, imdb_id = lookup, year, None
        expected_title = search_title
    else:
        search_title, search_year, imdb_id = _OMDB_TITLE_ALIASES.get(
            _normalise_title(title),
            (title, year, None),
        )
        expected_title = search_title
    params = {"apikey": api_key, "type": "movie", "plot": "short"}
    if imdb_id:
        params["i"] = imdb_id
    else:
        params["t"] = search_title
    if search_year and not imdb_id:
        params["y"] = str(search_year)
    url = "https://www.omdbapi.com/?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MovieLibrary/1.0 (external rating lookup)"},
    )
    try:
        retries = max(0, min(int(os.getenv("OMDB_RETRIES", "2")), 5))
    except (TypeError, ValueError):
        retries = 2
    try:
        timeout = max(2, min(float(os.getenv("OMDB_TIMEOUT", "8")), 30))
    except (TypeError, ValueError):
        timeout = 8
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                if response.status != 200:
                    raise RatingProviderError(f"OMDb вернул HTTP {response.status}")
                payload = json.loads(response.read(1_000_000).decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in {401, 403}:
                raise RatingProviderError("OMDb отклонил API-ключ", fatal=True) from exc
            logger.warning("OMDb HTTP %s for title %r (attempt %s)", exc.code, title, attempt + 1)
            if attempt < retries:
                time.sleep(0.25 * (attempt + 1))
                continue
            raise RatingProviderError("Не удалось получить данные от OMDb") from exc
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            last_error = exc
            logger.warning("OMDb request failed for title %r (attempt %s): %s", title, attempt + 1, exc)
            if attempt < retries:
                time.sleep(0.25 * (attempt + 1))
                continue
            raise RatingProviderError("Не удалось получить данные от OMDb") from exc
    else:
        raise RatingProviderError("Не удалось получить данные от OMDb") from last_error

    if not isinstance(payload, dict):
        return None
    if payload.get("Response") != "True":
        error = str(payload.get("Error", "")).casefold()
        if "api key" in error or "apikey" in error or "key" in error:
            raise RatingProviderError("OMDb отклонил API-ключ", fatal=True)
        if "request limit" in error or "limit reached" in error:
            raise RatingProviderError("Достигнут лимит запросов OMDb API", fatal=True)
        if error in {"movie not found!", "incorrect imdb id."}:
            return None
        raise RatingProviderError("OMDb вернул ошибку при поиске фильма")
    returned_title = str(payload.get("Title", ""))
    if expected_title and _normalise_title(returned_title) != _normalise_title(expected_title):
        # Do not silently attach a rating for a different film with a similar name.
        return None
    if imdb_id and str(payload.get("imdbID", "")).casefold() != imdb_id.casefold():
        return None
    returned_year = re.match(r"\d{4}", str(payload.get("Year", "")))
    if search_year and returned_year and int(returned_year.group()) != search_year:
        return None

    poster_url = _poster_url(payload.get("Poster"))
    ratings = payload.get("Ratings") or []
    imdb = payload.get("imdbRating")
    if imdb and imdb != "N/A":
        try:
            score = float(imdb)
            if 0 <= score <= 10:
                return {
                    "rating": round(score, 1),
                    "source": "IMDb",
                    "url": f"https://www.imdb.com/title/{payload['imdbID']}/" if re.fullmatch(r"tt\d+", str(payload.get("imdbID", ""))) else "https://www.imdb.com/",
                    "votes": payload.get("imdbVotes") if payload.get("imdbVotes") != "N/A" else None,
                    "updated_at": datetime.now(timezone.utc),
                    "poster_url": poster_url,
                }
        except (TypeError, ValueError):
            pass

    for item in ratings if isinstance(ratings, list) else []:
        if not isinstance(item, dict) or item.get("Source") != "Rotten Tomatoes":
            continue
        match = re.search(r"(\d+)%", str(item.get("Value", "")))
        if match:
            return {
                "rating": int(match.group(1)),
                "source": "Rotten Tomatoes",
                "url": "https://www.rottentomatoes.com/",
                "votes": None,
                "updated_at": datetime.now(timezone.utc),
                "poster_url": poster_url,
            }
    if poster_url:
        return {
            "rating": None,
            "source": None,
            "url": None,
            "votes": None,
            "updated_at": datetime.now(timezone.utc),
            "poster_url": poster_url,
        }
    return None
