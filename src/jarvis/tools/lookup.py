"""Quick facts from free public services that need no account: weather by city, and word meanings.

Only the city or the word leaves the computer, over https, with a generic client name.
"""
import re

GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
DICTIONARY = "https://api.dictionaryapi.dev/api/v2/entries/en/"
CURRENT = "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m"
HEADERS = {"User-Agent": "local-assistant/1.0"}
TIMEOUT_SECONDS = 10
CODES = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
         51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
         71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "rain showers",
         82: "heavy showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


def _get(url: str, **params):
    import requests
    reply = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT_SECONDS)
    if reply.status_code == 404:
        return None
    reply.raise_for_status()
    return reply.json()


def weather(city: str):
    """The weather now in a named city."""
    city = re.sub(r"\s+", " ", city).strip()
    if not city or len(city) > 60:
        raise ValueError("Tell me which city")
    found = (_get(GEOCODE, name=city, count=1, language="en", format="json") or {}).get("results") or []
    if not found:
        raise ValueError(f"I could not find a city called {city}")
    place = found[0]
    now = _get(FORECAST, latitude=place["latitude"], longitude=place["longitude"], timezone="auto",
               current=CURRENT)["current"]
    sky = CODES.get(now["weather_code"], "mixed")
    where = ", ".join(x for x in (place["name"], place.get("country")) if x)
    feels = f"feels like {now['apparent_temperature']:.0f}"
    return {"say": f"{where}: {sky}, {now['temperature_2m']:.0f} degrees ({feels}), "
                   f"wind {now['wind_speed_10m']:.0f} km/h, humidity {now['relative_humidity_2m']}%.",
            "verified": True}


def define(word: str):
    """What a word means, from the free dictionary service."""
    word = word.strip().lower()
    if not re.fullmatch(r"[a-z][a-z' -]{0,30}", word):
        raise ValueError("Say a single word to define")
    entries = _get(DICTIONARY + word.replace(" ", "%20"))
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"I find no definition of {word}")
    lines = []
    for meaning in entries[0].get("meanings", [])[:3]:
        first = (meaning.get("definitions") or [{}])[0].get("definition")
        if first:
            lines.append(f"{meaning.get('partOfSpeech', '')}: {first}")
    if not lines:
        raise ValueError(f"I find no definition of {word}")
    return {"say": f"{word}. " + " ".join(lines), "verified": True}
