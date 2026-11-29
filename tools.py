import asyncio
import html
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import aiohttp
from google.oauth2 import service_account
from googleapiclient.discovery import build
import json

SCOPES = ["https://www.googleaps.com/auth/calendar"]
creads_json = os.getenv("GOOGLE_CREDENTIALS")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")
YOUTUBE_URL = "https://www.googleapis.com/youtube/v3/search"

TZ_NAME = os.getenv("TIMEZONE")
TZ = ZoneInfo(TZ_NAME)
CALENDAR_ID = os.getenv("CALENDAR_ID")
SERVICE_ACCOUNT_FILE = os.getenv("SERVICE_ACCOUNT_FILE", "service_account.json")

if creads_json:
    creds = service_account.Credentials.from_service_account_info(json.loads(creads_json), scopes=SCOPES)
else:
    creds = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE,
        scopes=["https://www.googleapis.com/auth/calendar"],
    )
calendar = build("calendar", "v3", credentials=creds)



async def search_youtube(ctx: dict, query: str) -> str:
    ctx.setdefault("links", [])
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": 3,
        "key": YOUTUBE_API_KEY,
    }
    async with aiohttp.ClientSession() as session:
        async with session.get(YOUTUBE_URL, params=params) as resp:
            if resp.status != 200:
                return f"Помилка YouTube: {await resp.text()}"
            data = await resp.json()

    titles = []
    for item in data.get("items", []):
        video_id = item.get("id", {}).get("videoId")
        if not video_id:
            continue
        title = html.unescape(item["snippet"]["title"])
        url = f"https://www.youtube.com/watch?v={video_id}"
        ctx["links"].append(f"▶ {title}\n{url}")
        titles.append(title)

    if not titles:
        return "Нічого не знайдено"
    return "Відео знайшов, посилання бот надішле сам: " + "; ".join(titles)


def _normalize_dt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def _insert_event(title: str, start: datetime, end: datetime) -> dict:
    body = {
        "summary": title,
        "start": {"dateTime": start.isoformat(), "timeZone": TZ_NAME},
        "end": {"dateTime": end.isoformat(), "timeZone": TZ_NAME},
    }
    return calendar.events().insert(calendarId=CALENDAR_ID, body=body).execute()


async def add_event(ctx: dict, title: str, start: str, duration_minutes: int = 60) -> str:
    start_dt = _normalize_dt(datetime.fromisoformat(start))
    end_dt = start_dt + timedelta(minutes=duration_minutes)
    await asyncio.to_thread(_insert_event, title, start_dt, end_dt)
    return f"Івент «{title}» створено: {start_dt:%d.%m %H:%M}-{end_dt:%H:%M}"


def _list_events(day_start: datetime, day_end: datetime) -> list:
    result = (
        calendar.events()
        .list(
            calendarId=CALENDAR_ID,
            timeMin=day_start.isoformat(),
            timeMax=day_end.isoformat(),
            singleEvents=True,
            orderBy="startTime",
        )
        .execute()
    )
    return result.get("items", [])


async def list_events(ctx: dict, date: str) -> str:
    parsed = datetime.fromisoformat(date)
    day_start = datetime(parsed.year, parsed.month, parsed.day, 0, 0, 0, tzinfo=TZ)
    day_end = day_start + timedelta(days=1)
    events = await asyncio.to_thread(_list_events, day_start, day_end)

    if not events:
        return f"На {day_start:%d.%m} івентів нема"

    lines = []
    for event in events:
        start = event.get("start", {}).get("dateTime")
        end = event.get("end", {}).get("dateTime")
        time_str = f"{start[11:16]}-{end[11:16]}" if start and end else "весь день"
        summary = event.get("summary", "Без назви")
        lines.append(f"{time_str} {summary}")

    return f"Івенти на {day_start:%d.%m}: " + "; ".join(lines)


def tool(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties or {},
                "required": required or [],
            },
        },
    }


TOOLS = [
    tool(
        name="search_youtube",
        description="Шукає до 3 відео на YouTube за запитом і додає посилання у контекст.",
        properties={
            "query": {
                "type": "string",
                "description": "Пошуковий запит для YouTube",
            }
        },
        required=["query"],
    ),
    tool(
        name="add_event",
        description="Додає подію в Google Календар.",
        properties={
            "title": {
                "type": "string",
                "description": "Назва події",
            },
            "start": {
                "type": "string",
                "description": "Дата і час початку у форматі ISO 8601, наприклад 2026-11-22T15:00:00",
            },
            "duration_minutes": {
                "type": "integer",
                "description": "Тривалість події у хвилинах (за замовчуванням 60)",
                "default": 60,
            },
        },
        required=["title", "start"],
    ),
    tool(
        name="list_events",
        description="Повертає список подій з Google Календаря за конкретний день.",
        properties={
            "date": {
                "type": "string",
                "description": "Дата у форматі YYYY-MM-DD, наприклад 2026-11-22",
            }
        },
        required=["date"],
    ),
]

TOOL_FUNCS = {
    "search_youtube": search_youtube,
    "add_event": add_event,
    "list_events": list_events,
}