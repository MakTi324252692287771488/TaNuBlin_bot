import json
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import aiohttp
import edge_tts

from tools import TOOL_FUNCS, TOOLS, TZ

VOICE = "uk-UA-OstapNeural"

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
HEADERS = {"Authorization": f"Bearer {GROQ_API_KEY}"}

STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"

WEEKDAYS = [
    "понеділок",
    "вівторок",
    "середа",
    "четвер",
    "п'ятниця",
    "субота",
    "неділя",
]

dialogs: dict[int, list[dict]] = {}


def _current_time() -> datetime:
    tz = TZ if isinstance(TZ, ZoneInfo) else ZoneInfo(str(TZ))
    return datetime.now(tz)


def system_prompt() -> str:
    now = _current_time()
    return (
        "Ти голосовий помічник який завжди відповідає вголос. "
        "Ти не використовуєш смайлики та символи які тяжко вимовляти вголос. "
        "Ти потужний Український бот який відповідає максимально просто та у кінець завжди кажеш ЄШКЕРЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄЄ "
        f"Зараз {now:%Y-%m-%d %H:%M}, {WEEKDAYS[now.weekday()]}"
    )


async def run_tool(name: str, raw_args: str, ctx: dict) -> str:
    func = TOOL_FUNCS.get(name)
    if func is None:
        return f"Помилка: інструмента {name} нема"
    try:
        args = json.loads(raw_args or "{}")
        return await func(ctx, **args)
    except Exception as e:
        return f"Помилка в {name}: {e}"


async def speech_to_text(audio: bytes) -> str:
    form = aiohttp.FormData()
    form.add_field("file", audio, filename="voice.ogg", content_type="audio/ogg")
    form.add_field("model", "whisper-large-v3-turbo")
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(STT_URL, headers=HEADERS, data=form) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Whisper: {await resp.text()}")
            data = await resp.json()
    return data["text"].strip()


async def call_groq(messages: list[dict]) -> dict:
    payload = {"model": GROQ_MODEL, "messages": messages, "tools": TOOLS}
    timeout = aiohttp.ClientTimeout(total=45)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(CHAT_URL, headers=HEADERS, json=payload) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Groq: {await resp.text()}")
            data = await resp.json()
    return data["choices"][0]["message"]


async def ask_llm(user_id: int, text: str) -> tuple[str, list[str]]:
    history = dialogs.setdefault(user_id, [])
    history.append({"role": "user", "content": text})
    dialogs[user_id] = history[-20:]
    history = dialogs[user_id]

    messages = [{"role": "system", "content": system_prompt()}] + history[-18:]
    ctx = {"user_id": user_id, "links": []}

    for _ in range(5):
        msg = await call_groq(messages)
        calls = msg.get("tool_calls")

        if not calls:
            answer = msg.get("content") or "Не вийшло відповісти."
            history.append({"role": "assistant", "content": answer})
            return answer, ctx["links"]

        messages.append(
            {
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": calls,
            }
        )

        for call in calls:
            name = call["function"]["name"]
            result = await run_tool(name, call["function"]["arguments"], ctx)
            logging.info("%s %s", name, result)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": result,
                }
            )

    return "Не вийшло виконати запит.", ctx["links"]


async def text_to_speech(text: str) -> bytes:
    communicate = edge_tts.Communicate(text, VOICE)
    audio = b""
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
    return audio