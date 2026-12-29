"""The dice: what twelve airports report about their weather. python exam/dice.py 2026-12-29T03:50 > exam/weather.txt

For each airport the first report with a text in the ten minutes from then on, exactly as api.weather.gov (US National Weather Service) hands it out. An airport
without one is left out; with fewer than eight the ten minutes an hour later count. The seed is SHA-256 of these lines. Weather reports are kept in several
public archives, so anybody can look them up again."""

import datetime
import hashlib
import json
import sys
import urllib.request

AIRPORTS = "KJFK KBOS KORD KATL KMIA KDFW KDEN KSEA KLAX PANC PHNL KMSP".split()


def report(airport, begin):
    t = datetime.datetime.fromisoformat(begin + ":00+00:00")
    end = t + datetime.timedelta(minutes=9, seconds=59)
    url = f"https://api.weather.gov/stations/{airport}/observations?start={t:%Y-%m-%dT%H:%M:%SZ}&end={end:%Y-%m-%dT%H:%M:%SZ}"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "weather-dice"}), timeout=30) as f:
        found = json.load(f)["features"]
    texts = sorted((x["properties"]["timestamp"], x["properties"]["rawMessage"]) for x in found if x["properties"]["rawMessage"])
    texts = [m.strip() for when, m in texts if t <= datetime.datetime.fromisoformat(when) <= end]
    return texts[0] if texts else None


def seed(lines):
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


if __name__ == "__main__":
    lines = [x for x in (report(a, sys.argv[1]) for a in AIRPORTS) if x]
    if len(lines) < 8:
        sys.exit("fewer than eight reports: take the ten minutes an hour later")
    print("\n".join(lines))
