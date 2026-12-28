"""Weather fetches and day/night (sunrise/sunset) logic."""

import requests
import datetime
import time
from config import WEATHER_API_KEY, WEATHER_CITY

from radio.logs import _log_recovered, _log_throttled, _net_error_text
import themes.base as theme_base

try:
    # Optional: exact coordinates for the weather lookup. OpenWeatherMap has
    # deprecated looking places up by city name (it still works, but they no
    # longer maintain it), so coordinates are the durable way to ask. Falls
    # back to WEATHER_CITY when these aren't in config.py, so an older
    # config.py keeps working exactly as before.
    from config import WEATHER_LAT, WEATHER_LON
except ImportError:
    WEATHER_LAT = None
    WEATHER_LON = None

TWILIGHT_BUFFER_MINUTES = 15  # applied symmetrically after both sunrise and sunset,
# (temperature, condition, sunrise, sunset) from the last SUCCESSFUL fetch. A
# failed fetch leaves these alone - it used to wipe them, and no sunrise meant
# "daytime", so one weather hiccup at night flipped the face to the day theme.
_weather_snapshot = (None, None, None, None)
# The extra bits the screen's live weather uses (radio/weatherfx.py): the
# condition's code (how hard it's raining, fog vs. mist...) and the wind, mph.
_weather_extra = {}
_forecast_snapshot = None
# For the health screen: when each fetch last worked, and why the last one failed.
_last_weather_ok_ts = 0.0
_last_forecast_ok_ts = 0.0
_last_weather_error = ""
                                  # detent used to jump a full theme, which felt too
                                  # sensitive; now it takes a deliberate twist
# The network worker keeps these current on every successful weather fetch,
# so the encoder's background thread always has a recent sunrise/sunset to
# time a theme preview against without needing to touch the network itself.
_last_sunrise_time = None
_last_sunset_time = None


def _weather_params():
    """Coordinates when config.py has them, otherwise the city name (see the
    WEATHER_LAT/WEATHER_LON import near the top of this section)."""
    params = {"appid": WEATHER_API_KEY, "units": "imperial"}
    from radio import settings          # a location set from the phone app wins
    lat, lon = settings.get("weather_lat"), settings.get("weather_lon")
    if lat is None or lon is None:
        lat, lon = WEATHER_LAT, WEATHER_LON
    if lat is not None and lon is not None:
        params["lat"] = lat
        params["lon"] = lon
    else:
        params["q"] = WEATHER_CITY
    return params


def get_weather():
    try:
        r = requests.get("https://api.openweathermap.org/data/2.5/weather",
                         params=_weather_params(), timeout=5)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        data = r.json()
        temp = data['main']['temp']
        condition = data['weather'][0]['main']
        sunrise = datetime.datetime.fromtimestamp(data['sys']['sunrise'])
        sunset = datetime.datetime.fromtimestamp(data['sys']['sunset'])
        global _weather_extra
        wind = data.get('wind') or {}
        _weather_extra = {"id": data['weather'][0].get('id'), "wind": wind.get('speed') or 0.0,
                          "gust": wind.get('gust') or 0.0, "temp": temp}
        _log_recovered("weather", "Weather fetch working again.")
        return temp, condition, sunrise, sunset
    except Exception as e:
        global _last_weather_error
        _last_weather_error = _net_error_text(e)
        _log_throttled("weather", f"Weather fetch failed: {_net_error_text(e)}")
        return None, None, None, None


FORECAST_POLL_SECONDS = 3600  # forecast changes slowly - no reason to poll as
                              # often as current conditions


def get_forecast():
    """5 day / 3-hour-step forecast - same free API key as get_weather(),
    just a different endpoint (confirmed: OpenWeatherMap's free tier
    includes both, no separate subscription). Bucketed down to one
    high/low/condition per calendar day for the next 5 days.

    Deliberately the OLD v2.5 forecast endpoint, not the newer "One Call"
    API - One Call 3.0 requires its own paid subscription even on an
    otherwise-free account; this one doesn't."""
    try:
        r = requests.get("https://api.openweathermap.org/data/2.5/forecast",
                         params=_weather_params(), timeout=6)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        data = r.json()
        by_day = {}
        for entry in data['list']:
            dt = datetime.datetime.fromtimestamp(entry['dt'])
            day = dt.date()
            temp = entry['main']['temp']
            cond = entry['weather'][0]['main']
            if day not in by_day:
                by_day[day] = {'high': temp, 'low': temp, 'conditions': []}
            by_day[day]['high'] = max(by_day[day]['high'], temp)
            by_day[day]['low'] = min(by_day[day]['low'], temp)
            # Prefer the mid-afternoon reading for "the" condition icon -
            # more representative of the day than a 3am entry would be.
            by_day[day]['conditions'].append((abs(dt.hour - 14), cond))

        # Today now included as the first column (used to be excluded).
        # Worth knowing: the forecast API only returns 3-hour slots from
        # now forward, so "today" here reflects only the remaining part of
        # the day, not the morning that's already passed - if it's evening
        # and this morning had the day's actual low, today's low here
        # could read a bit warmer than what already happened. Same
        # limitation most weather apps have for "today" specifically.
        days = sorted(by_day.keys())[:5]
        result = []
        for d in days:
            info = by_day[d]
            info['conditions'].sort(key=lambda c: c[0])
            result.append({
                'label': d.strftime("%a").upper(),
                'high': round(info['high']),
                'low': round(info['low']),
                'condition': info['conditions'][0][1],
            })
        _log_recovered("forecast", "Forecast fetch working again.")
        return result
    except Exception as e:
        _log_throttled("forecast", f"Forecast fetch failed: {_net_error_text(e)}")
        return None


def _on_today(moment, now=None):
    """The same time of day as `moment`, moved onto today's date. Sunrise and
    sunset only drift a minute or two a day, so the last good reading keeps
    day/night right for days if the weather service goes quiet - the raw
    datetime went stale after one day and would have left the face stuck on
    night."""
    now = now or datetime.datetime.now()
    return datetime.datetime.combine(now.date(), moment.time())


def is_night_mode(sunrise_time, sunset_time):
    """Night is everything outside [sunrise+buffer, sunset+buffer) - real
    sunrise, not a guess. The old version never fetched sunrise at all and
    used a hardcoded 'before 6am = still night' cutoff instead, which is
    just wrong most of the year - e.g. a 6:45am sunrise meant the screen
    switched to day mode a real 45 minutes before the sun was actually up.
    This is now symmetric: the same buffer applies on both ends instead of
    a 30-minute sunset buffer paired with an unrelated fixed morning hour.

    A manual theme preview (encoder hold+twist) can force day or night
    outright, e.g. to show off a theme's night-glow look without waiting
    for it to actually get dark - that override takes priority here."""
    # A theme can have a day and night of its own (race day: whichever it is at the track, and that's how it's
    # painted, whatever was picked for the face before it came on), or be night-only (Flyers game day: the
    # skyline, the bridge lights and the goal chase are all a night look - and a 7pm Eastern puck drop is
    # mid-afternoon in California).
    always = False
    try:
        import themes
        theme = themes.look_theme()
        always = getattr(theme, "ALWAYS_NIGHT", False)
        own = getattr(theme, "is_night", None)
        if own is not None:
            it_is = own()
            if it_is is not None:
                return it_is
    except Exception:
        pass
    if theme_base._night_override is not None:
        return theme_base._night_override
    if always:
        return True
    if sunrise_time is None or sunset_time is None:
        return False
    now = datetime.datetime.now()
    day_start = _on_today(sunrise_time, now) + datetime.timedelta(minutes=TWILIGHT_BUFFER_MINUTES)
    night_start = _on_today(sunset_time, now) + datetime.timedelta(minutes=TWILIGHT_BUFFER_MINUTES)
    return now < day_start or now >= night_start


# ======================================================================
# Background network worker - the one thread that talks to the internet on
# a schedule. It publishes snapshots (see "Shared network state" above) and
# never draws anything itself.
# ======================================================================


def weather_extra():
    """{'id': condition code, 'wind': mph, 'gust': mph} from the last good fetch."""
    return dict(_weather_extra)


def _net_update_weather():
    """Fetch current weather. On success publish it; on failure leave the
    last good reading in place - the old inline fetch overwrote everything
    with None, which is_night_mode() reads as daytime."""
    global _weather_snapshot, _last_sunrise_time, _last_sunset_time
    temp, condition, sunrise, sunset = get_weather()
    if temp is None or sunrise is None or sunset is None:
        return False
    _weather_snapshot = (temp, condition, sunrise, sunset)
    _last_sunrise_time, _last_sunset_time = sunrise, sunset
    global _last_weather_ok_ts
    _last_weather_ok_ts = time.time()
    return True
