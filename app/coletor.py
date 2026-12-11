from datetime import date, datetime, timedelta
import os
from pathlib import Path
import sqlite3
import requests
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
_DADOS_DB = BASE_DIR / "dados" / "weather.db"
_RAIZ_DB = BASE_DIR / "weather.db"
DEFAULT_DB_PATH = _DADOS_DB if _DADOS_DB.exists() or not _RAIZ_DB.exists() else _RAIZ_DB

DB_PATH = os.getenv("WEATHER_DB_PATH", str(DEFAULT_DB_PATH))
API_KEY = os.getenv("VISUAL_CROSSING_API_KEY", "")
DEFAULT_START_DATE = "2026-11-01"
FORECAST_DAYS_AHEAD = 7


def get_connection(db_path: str) -> sqlite3.Connection:
    resolved = Path(db_path)
    if not resolved.exists():
        raise FileNotFoundError(
            f"Banco não encontrado em: {resolved}. "
            "Verifique WEATHER_DB_PATH no .env para apontar para o seu .db existente."
        )
    conn = sqlite3.connect(str(resolved))
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def get_last_date_for_location(conn: sqlite3.Connection, location_id: int) -> str | None:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT MAX(last_dt) FROM (
            SELECT MAX(date) AS last_dt FROM weather_daily_forecast WHERE location_id = ?
            UNION ALL
            SELECT MAX(date) AS last_dt FROM weather_hourly_forecast WHERE location_id = ?
        )
        """,
        (location_id, location_id),
    )
    row = cur.fetchone()
    return row[0][:10] if row and row[0] else None


def fetch_visual_crossing(query_loc: str, start_date: str, end_date: str, api_key: str) -> dict:
    url = (
        "https://weather.visualcrossing.com/VisualCrossingWebServices/rest/"
        f"services/timeline/{requests.utils.quote(query_loc)}/{start_date}/{end_date}"
    )
    params = {
        "key": api_key,
        "unitGroup": "metric",
        "lang": "pt",
        "include": "days,hours,current,alerts",
        "contentType": "json",
    }
    resp = requests.get(url, params=params, timeout=60)
    resp.raise_for_status()
    return resp.json()


def upsert_location_metadata(conn: sqlite3.Connection, location_id: int, payload: dict) -> None:
    conn.execute(
        """
        UPDATE weather_locations
        SET resolved_address = COALESCE(?, resolved_address),
            timezone = COALESCE(?, timezone),
            tz_offset = COALESCE(?, tz_offset)
        WHERE id = ?
        """,
        (
            payload.get("resolvedAddress"),
            payload.get("timezone"),
            payload.get("tzoffset"),
            location_id,
        ),
    )


def save_weather_data(conn: sqlite3.Connection, location_id: int, payload: dict) -> None:
    cur = conn.cursor()

    for day in payload.get("days", []):
        cur.execute(
            """
            INSERT INTO weather_daily_forecast (
                location_id, date, tempmax, tempmin, temp,
                feelslikemax, feelslikemin, feelslike, humidity,
                precip, precipprob, snowdepth, windgust, windspeed, winddir,
                pressure, cloudcover, visibility, conditions, icon
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(location_id, date) DO UPDATE SET
                tempmax = excluded.tempmax,
                tempmin = excluded.tempmin,
                temp = excluded.temp,
                feelslikemax = excluded.feelslikemax,
                feelslikemin = excluded.feelslikemin,
                feelslike = excluded.feelslike,
                humidity = excluded.humidity,
                precip = excluded.precip,
                precipprob = excluded.precipprob,
                snowdepth = excluded.snowdepth,
                windgust = excluded.windgust,
                windspeed = excluded.windspeed,
                winddir = excluded.winddir,
                pressure = excluded.pressure,
                cloudcover = excluded.cloudcover,
                visibility = excluded.visibility,
                conditions = excluded.conditions,
                icon = excluded.icon
            """,
            (
                location_id,
                day.get("datetime"),
                day.get("tempmax"),
                day.get("tempmin"),
                day.get("temp"),
                day.get("feelslikemax"),
                day.get("feelslikemin"),
                day.get("feelslike"),
                day.get("humidity"),
                day.get("precip"),
                day.get("precipprob"),
                day.get("snowdepth"),
                day.get("windgust"),
                day.get("windspeed"),
                day.get("winddir"),
                day.get("pressure"),
                day.get("cloudcover"),
                day.get("visibility"),
                day.get("conditions"),
                day.get("icon"),
            ),
        )

        day_date = day.get("datetime")
        for hour in day.get("hours", []):
            cur.execute(
                """
                INSERT INTO weather_hourly_forecast (
                    location_id, date, time, temp, feelslike, humidity,
                    precip, precipprob, snowdepth, windgust, windspeed, winddir,
                    pressure, visibility, cloudcover, conditions, icon
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(location_id, date, time) DO UPDATE SET
                    temp = excluded.temp,
                    feelslike = excluded.feelslike,
                    humidity = excluded.humidity,
                    precip = excluded.precip,
                    precipprob = excluded.precipprob,
                    snowdepth = excluded.snowdepth,
                    windgust = excluded.windgust,
                    windspeed = excluded.windspeed,
                    winddir = excluded.winddir,
                    pressure = excluded.pressure,
                    visibility = excluded.visibility,
                    cloudcover = excluded.cloudcover,
                    conditions = excluded.conditions,
                    icon = excluded.icon
                """,
                (
                    location_id,
                    day_date,
                    hour.get("datetime"),
                    hour.get("temp"),
                    hour.get("feelslike"),
                    hour.get("humidity"),
                    hour.get("precip"),
                    hour.get("precipprob"),
                    hour.get("snowdepth"),
                    hour.get("windgust"),
                    hour.get("windspeed"),
                    hour.get("winddir"),
                    hour.get("pressure"),
                    hour.get("visibility"),
                    hour.get("cloudcover"),
                    hour.get("conditions"),
                    hour.get("icon"),
                ),
            )

    current = payload.get("currentConditions")
    if current:
        observed_at = (
            current.get("datetimeEpoch")
            and datetime.fromtimestamp(current["datetimeEpoch"]).strftime("%Y-%m-%d %H:%M:%S")
        ) or current.get("datetime")

        if observed_at:
            cur.execute(
                """
                INSERT INTO weather_current_conditions (
                    location_id, observed_at, temp, feelslike, humidity,
                    precip, precipprob, snowdepth, windgust, windspeed, winddir,
                    pressure, visibility, cloudcover, conditions, icon
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(location_id, observed_at) DO UPDATE SET
                    temp = excluded.temp,
                    feelslike = excluded.feelslike,
                    humidity = excluded.humidity,
                    precip = excluded.precip,
                    precipprob = excluded.precipprob,
                    snowdepth = excluded.snowdepth,
                    windgust = excluded.windgust,
                    windspeed = excluded.windspeed,
                    winddir = excluded.winddir,
                    pressure = excluded.pressure,
                    visibility = excluded.visibility,
                    cloudcover = excluded.cloudcover,
                    conditions = excluded.conditions,
                    icon = excluded.icon
                """,
                (
                    location_id,
                    observed_at,
                    current.get("temp"),
                    current.get("feelslike"),
                    current.get("humidity"),
                    current.get("precip"),
                    current.get("precipprob"),
                    current.get("snowdepth"),
                    current.get("windgust"),
                    current.get("windspeed"),
                    current.get("winddir"),
                    current.get("pressure"),
                    current.get("visibility"),
                    current.get("cloudcover"),
                    current.get("conditions"),
                    current.get("icon"),
                ),
            )

    for alert in payload.get("alerts", []):
        alert_id = alert.get("id") or f"{location_id}_{alert.get('onsetEpoch')}_{alert.get('event')}"
        cur.execute(
            """
            INSERT INTO weather_alerts (
                id, location_id, event, headline, description,
                link, language, onset, ends, onsetEpoch, endsEpoch
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                location_id = excluded.location_id,
                event = excluded.event,
                headline = excluded.headline,
                description = excluded.description,
                link = excluded.link,
                language = excluded.language,
                onset = excluded.onset,
                ends = excluded.ends,
                onsetEpoch = excluded.onsetEpoch,
                endsEpoch = excluded.endsEpoch
            """,
            (
                alert_id,
                location_id,
                alert.get("event"),
                alert.get("headline"),
                alert.get("description"),
                alert.get("link"),
                alert.get("language"),
                alert.get("onset"),
                alert.get("ends"),
                alert.get("onsetEpoch"),
                alert.get("endsEpoch"),
            ),
        )


def run_incremental_sync(
    db_path: str = DB_PATH,
    api_key: str = API_KEY,
    days_ahead: int = FORECAST_DAYS_AHEAD,
) -> None:
    if not api_key:
        raise ValueError("Defina VISUAL_CROSSING_API_KEY no ambiente ou no .env")

    today = date.today()
    today_str = today.isoformat()
    end_str = (today + timedelta(days=days_ahead)).isoformat()

    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, resolved_address, address, latitude, longitude FROM weather_locations ORDER BY id"
        )
        locations = cur.fetchall()

        for loc_id, resolved_addr, addr, lat, lon in locations:
            last_dt = get_last_date_for_location(conn, loc_id)
            start_dt = min(last_dt, today_str) if last_dt else DEFAULT_START_DATE

            query_loc = (
                f"{lat},{lon}"
                if (lat is not None and lon is not None)
                else (addr or resolved_addr)
            )
            print(f"[{resolved_addr or query_loc}] Atualizando de {start_dt} até {end_str}...")

            payload = fetch_visual_crossing(query_loc, start_dt, end_str, api_key)
            upsert_location_metadata(conn, loc_id, payload)
            save_weather_data(conn, loc_id, payload)
            conn.commit()

        print("Sincronização concluída.")
    finally:
        conn.close()


if __name__ == "__main__":
    run_incremental_sync()