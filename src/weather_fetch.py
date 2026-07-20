#!/usr/bin/env python3

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUTPUT = Path("/home/howard/ledpi/status/weather.json")
LOCATION = "Borehamwood"
USER_AGENT = "LEDPI/1.0"


def fetch_json(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT},
    )

    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def weather_description(code):
    descriptions = {
        0: "CLEAR",
        1: "MAINLY CLEAR",
        2: "PARTLY CLOUDY",
        3: "OVERCAST",
        45: "FOG",
        48: "FOG",
        51: "LIGHT DRIZZLE",
        53: "DRIZZLE",
        55: "HEAVY DRIZZLE",
        61: "LIGHT RAIN",
        63: "RAIN",
        65: "HEAVY RAIN",
        71: "LIGHT SNOW",
        73: "SNOW",
        75: "HEAVY SNOW",
        80: "RAIN SHOWERS",
        81: "RAIN SHOWERS",
        82: "HEAVY SHOWERS",
        85: "SNOW SHOWERS",
        86: "HEAVY SNOW",
        95: "THUNDERSTORM",
        96: "THUNDERSTORM",
        99: "THUNDERSTORM",
    }

    return descriptions.get(int(code), "WEATHER")


def main():
    query = urllib.parse.urlencode({
        "name": LOCATION,
        "count": 1,
        "language": "en",
        "format": "json",
    })

    places = fetch_json(
        "https://geocoding-api.open-meteo.com/v1/search?" + query
    )

    result = places["results"][0]
    latitude = result["latitude"]
    longitude = result["longitude"]

    forecast_query = urllib.parse.urlencode({
        "latitude": latitude,
        "longitude": longitude,
        "current": (
            "temperature_2m,apparent_temperature,"
            "weather_code,wind_speed_10m"
        ),
        "hourly": "precipitation_probability",
        "daily": (
            "temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max"
        ),
        "temperature_unit": "celsius",
        "wind_speed_unit": "mph",
        "timezone": "Europe/London",
        "forecast_days": 2,
    })

    forecast = fetch_json(
        "https://api.open-meteo.com/v1/forecast?" + forecast_query
    )

    current = forecast["current"]
    hourly = forecast["hourly"]
    daily = forecast["daily"]

    current_hour = current["time"][:13] + ":00"

    try:
        hour_index = hourly["time"].index(current_hour)
        rain_now = hourly["precipitation_probability"][hour_index]
    except (ValueError, IndexError):
        rain_now = daily["precipitation_probability_max"][0]

    output = {
        "location": "BOREHAMWOOD",
        "temperature": round(current["temperature_2m"]),
        "feels_like": round(current["apparent_temperature"]),
        "condition": weather_description(current["weather_code"]),
        "wind_mph": round(current["wind_speed_10m"]),
        "rain_percent": int(rain_now or 0),
        "high": round(daily["temperature_2m_max"][0]),
        "low": round(daily["temperature_2m_min"][0]),
        "updated": int(time.time()),
    }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(output, indent=2))
    temporary.replace(OUTPUT)

    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
