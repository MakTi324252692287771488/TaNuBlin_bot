import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import BufferedInputFile
from aiogram.utils.chat_action import ChatActionSender

from ai import ask_llm, speech_to_text, text_to_speech

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


@dp.message(CommandStart())
async def start(message: types.Message):
    await message.answer("Привіт! Надішли мені голосове повідомлення.")


@dp.message(F.voice)
async def on_voice(message: types.Message):
    try:
        async with ChatActionSender.record_voice(bot=bot, chat_id=message.chat.id):
            file = await bot.download(message.voice)
            question = await speech_to_text(file.read())

            if not question:
                await message.reply("Не розчув. Спробуй ще.")
                return

            user_id = message.from_user.id if message.from_user else message.chat.id
            answer, links = await ask_llm(user_id, question)
            audio = await text_to_speech(answer)

        if links:
            await message.answer("\n\n".join(links))

        caption = f"🗣 {question}\n\n💭 {answer}"[:1024]
        await message.answer_audio(
            BufferedInputFile(audio, filename="answer.mp3"),
            caption=caption,
        )

    except Exception as e:
        logging.exception("Помилка під час обробки голосового повідомлення")
        await message.reply(f"⚠ Помилка: {e}")


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())