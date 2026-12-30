
import os
import threading
import tempfile
import telebot
import yt_dlp

from flask import Flask

TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is not configured")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

user_choices = {}

VIDEO_QUALITIES = [144, 240, 360, 480, 720, 1080, 1440, 2160]
AUDIO_QUALITIES = [128, 192, 256, 320]


@app.get("/")
def home():
    return "YouTube Bot is running!"


@bot.message_handler(commands=["start"])
def start(message):
    bot.send_message(
        message.chat.id,
        "سلام! 🎬 به دانلودر یوتیوب خوش آمدی.\n\n"
        "لینک ویدیوی موردنظرت را بفرست."
    )


@bot.message_handler(commands=["help"])
def help_command(message):
    bot.send_message(
        message.chat.id,
        "لینک ویدیو را ارسال کن و سپس نوع فایل و کیفیت را انتخاب کن."
    )


@bot.message_handler(func=lambda m: bool(m.text) and
                     ("youtube.com/" in m.text or "youtu.be/" in m.text))
def get_link(message):
    url = message.text.strip()
    markup = telebot.types.InlineKeyboardMarkup()
    markup.row(
        telebot.types.InlineKeyboardButton(
            "🎬 ویدیویی MP4", callback_data="video"
        ),
        telebot.types.InlineKeyboardButton(
            "🎵 صوتی MP3", callback_data="audio"
        )
    )
    bot.send_message(
        message.chat.id,
        "نوع دانلود را انتخاب کن:",
        reply_markup=markup
    )
    user_choices[message.chat.id] = {"url": url}


@bot.callback_query_handler(func=lambda c: c.data in ["video", "audio"])
def choose_type(call):
    chat_id = call.message.chat.id

    if chat_id not in user_choices:
        bot.answer_callback_query(call.id, "لطفاً لینک را دوباره بفرست.")
        return

    kind = call.data
    user_choices[chat_id]["kind"] = kind

    qualities = VIDEO_QUALITIES if kind == "video" else AUDIO_QUALITIES
    markup = telebot.types.InlineKeyboardMarkup(row_width=2)

    for q in qualities:
        label = f"{q}p" if kind == "video" else f"{q} kbps"
        markup.add(
            telebot.types.InlineKeyboardButton(
                label, callback_data=f"quality:{q}"
            )
        )

    bot.edit_message_text(
        "کیفیت دلخواهت را انتخاب کن:",
        chat_id,
        call.message.message_id,
        reply_markup=markup
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("quality:"))
def download(call):
    chat_id = call.message.chat.id
    choice = user_choices.get(chat_id)

    if not choice:
        bot.answer_callback_query(call.id, "لینک منقضی شده؛ دوباره ارسال کن.")
        return

    quality = int(call.data.split(":")[1])
    kind = choice["kind"]
    url = choice["url"]

    bot.answer_callback_query(call.id, "در حال آماده‌سازی...")
    status = bot.send_message(chat_id, "⏳ در حال دریافت اطلاعات و دانلود...")

    try:
        with tempfile.TemporaryDirectory() as folder:
            output = os.path.join(folder, "%(title).100s.%(ext)s")

            if kind == "video":
                fmt = (
                    f"bestvideo[height<={quality}][ext=mp4]+bestaudio[ext=m4a]"
                    f"/best[height<={quality}][ext=mp4]"
                    f"/best[height<={quality}]"
                )
                options = {
                    "format": fmt,
                    "outtmpl": output,
                    "merge_output_format": "mp4",
                    "noplaylist": True,
                    "quiet": True,
                }
            else:
                options = {
                    "format": "bestaudio/best",
                    "outtmpl": output,
                    "noplaylist": True,
                    "quiet": True,
                    "postprocessors": [{
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": str(quality),
                    }],
                }

            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=True)
                filename = ydl.prepare_filename(info)

            if kind == "audio":
                filename = os.path.splitext(filename)[0] + ".mp3"
            elif not os.path.exists(filename):
                filename = os.path.splitext(filename)[0] + ".mp4"

            if not os.path.exists(filename):
                raise FileNotFoundError("فایل خروجی ساخته نشد.")

            size = os.path.getsize(filename)

            if size > 49 * 1024 * 1024:
                raise ValueError(
                    "حجم فایل بیشتر از ظرفیت ارسال مستقیم ربات تلگرام است."
                )

            with open(filename, "rb") as file:
                bot.send_document(
                    chat_id,
                    file,
                    caption=f"✅ {info.get('title', 'فایل آماده شد')}"
                )

        bot.delete_message(chat_id, status.message_id)
        user_choices.pop(chat_id, None)

    except Exception as error:
        bot.edit_message_text(
            "❌ دانلود انجام نشد.\n"
            f"علت: {str(error)[:700]}",
            chat_id,
            status.message_id
        )


def run_bot():
    bot.infinity_polling(
        timeout=30,
        long_polling_timeout=30,
        skip_pending=True
    )


if __name__ == "__main__":
    threading.Thread(target=run_bot, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 10000)))
