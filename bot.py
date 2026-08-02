import logging
import json
import re
import os
import zipfile
from typing import Dict, List, Optional

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    CallbackQueryHandler,
    MessageHandler,
    filters,
)

from scraper import QfilmScraper, VideoResult

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

CONFIG_PATH = "config.json"


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔍 بحث عن فيلم أو مسلسل", callback_data="cmd_search")],
            [InlineKeyboardButton("❓ مساعدة", callback_data="cmd_help")],
        ]
    )


def _back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("⬅️ رجوع للبحث", callback_data="cmd_back_search")],
            [InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="cmd_home")],
        ]
    )


def _video_back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 رابط مشاهدة مباشر", callback_data="get_direct_link")],
        [InlineKeyboardButton("🔗 جميع الروابط", callback_data="get_all_links")],
        [InlineKeyboardButton("📋 تفاصيل الفيديو", callback_data="more_info")],
        [InlineKeyboardButton("🎬 الحلقات", callback_data="get_episodes")],
        [InlineKeyboardButton("⬅️ رجوع للبحث", callback_data="cmd_back_search")],
        [InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="cmd_home")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    welcome = (
        f"👋 مرحباً {user.first_name}!\n\n"
        "🤖 أهلاً بك في بوت كيو فيلم 🎬\n\n"
        "🎬 يمكنني مساعدتك في البحث عن أفلام ومسلسلات\n"
        "📺 ومشاهدتها عبر روابط مباشرة\n\n"
        "📌 طريقة الاستخدام:\n"
        "• أرسل اسم الفيلم أو المسلسل أو كلمة مفتاحية\n"
        "• مثال: spider man أو شمس الأصيل\n"
        "• بعد البحث، اختر من القائمة\n"
        "• سيتم إرسال رابط المشاهدة المباشرة\n\n"
        "🔍 ابدأ البحث الآن بإرسال اسم الفيلم:"
    )
    await update.message.reply_text(welcome, reply_markup=_main_keyboard())


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = (
        "📖 *دليل مستخدم بوت كيو فيلم*\n\n"
        "🔍 *كيفية البحث:*\n"
        "أرسل اسم الفيلم أو المسلسل للبحث\n"
        "مثال: `spider` أو `hope` أو `شمس الأصيل`\n\n"
        "📽️ *بعد البحث:*\n"
        "سظهر قائمة بالنتائج، اختر الفيلم أو المسلسل\n\n"
        "🎬 *للمسلسلات:*\n"
        "سيظهر لك قائمة بالحلقات المتاحة\n\n"
        "🔗 *روابط المشاهدة:*\n"
        "سيتم إرسال روابط مباشرة للمشاهدة\n\n"
        "📲 *الأوامر:*\n"
        "/start - البدء\n"
        "/help - المساعدة\n"
        "/search - بحث جديد\n"
        "/files - تنزيل ملفات المشروع"
    )
    await update.message.reply_text(help_text, parse_mode="Markdown")


async def search_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "🔍 أرسل اسم الفيلم أو المسلسل الذي تبحث عنه:",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="cmd_home")]]),
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.message.text.strip()
    if not query:
        return
    await _perform_search(update, context, query)


async def _perform_search(update_or_query, context: ContextTypes.DEFAULT_TYPE, query: str):
    scraper: QfilmScraper = context.application.bot_data.get("scraper")
    if scraper is None:
        scraper = QfilmScraper(CONFIG_PATH)
        context.application.bot_data["scraper"] = scraper

    chat_id = update_or_query.effective_chat.id

    if hasattr(update_or_query, "message") and update_or_query.message:
        msg = await update_or_query.message.reply_text("⏳ جاري البحث...")
    else:
        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
        msg = None

    try:
        results = scraper.search_all(query)
    except Exception as e:
        logger.error(f"Search error: {e}")
        await _safe_send_message(context, chat_id, "❌ حدث خطأ أثناء البحث. يرجى المحاولة مرة أخرى لاحقًا.", msg=msg)
        return

    if msg:
        try:
            await msg.edit_text(f"🔎 نتائج البحث عن: <b>{query}</b>", parse_mode="HTML")
        except Exception:
            pass
    else:
        await context.bot.send_message(chat_id=chat_id, text=f"🔎 نتائج البحث عن: <b>{query}</b>", parse_mode="HTML")

    if not results:
        await context.bot.send_message(
            chat_id=chat_id,
            text="❌ لم يتم العثور على نتائج. جرّب بكلمة أخرى.",
            reply_markup=_back_keyboard(),
        )
        return

    context.user_data["search_results"] = [
        {
            "vid": r.vid,
            "title": r.title,
            "thumb_url": r.thumb_url,
            "duration": r.duration,
            "labels": r.labels,
            "watch_url": r.watch_url,
        }
        for r in results
    ]
    context.user_data["current_query"] = query

    for i, r in enumerate(results):
        callback_data = json.dumps({"action": "select", "index": i})
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"🎬 {r.title[:50]}..." if len(r.title) > 50 else f"🎬 {r.title}", callback_data=callback_data)]
        ])
        caption = _format_search_result(r)
        try:
            if r.thumb_url and r.thumb_url.startswith("http"):
                await context.bot.send_photo(
                    chat_id=chat_id,
                    photo=r.thumb_url,
                    caption=caption,
                    reply_markup=keyboard,
                    parse_mode="HTML",
                )
            else:
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=caption,
                    reply_markup=keyboard,
                    parse_mode="HTML",
                )
        except Exception:
            await context.bot.send_message(
                chat_id=chat_id,
                text=caption,
                reply_markup=keyboard,
                parse_mode="HTML",
            )

    await context.bot.send_message(
        chat_id=chat_id,
        text=f"📌 اختر من القائمة أعلاه ({len(results)} نتائج):",
        reply_markup=_back_keyboard(),
    )


def _format_search_result(r: VideoResult) -> str:
    labels_str = " | ".join(r.labels) if r.labels else ""
    text = f"<b>{r.title}</b>\n"
    if r.duration:
        text += f"⏱️ المدة: {r.duration}\n"
    if labels_str:
        text += f"🏷️ {labels_str}\n"
    text += f"🆔 vid: <code>{r.vid}</code>"
    return text


async def _safe_send_message(context, chat_id, text, reply_markup=None, msg=None, parse_mode="HTML"):
    if msg:
        try:
            await msg.edit_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
            return
        except Exception:
            pass
    await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup, parse_mode=parse_mode)


def _resolve_base_url(watch_url: str) -> str:
    if "q-drama.com" in watch_url:
        return "https://a.q-drama.com"
    return "https://a.qfilm.tv"


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    chat_id = query.message.chat_id

    if data == "cmd_search":
        await query.message.reply_text(
            "🔍 أرسل اسم الفيلم أو المسلسل الذي تبحث عنه:",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="cmd_home")]]),
        )
        return

    if data == "cmd_help":
        await query.message.reply_text(
            "📖 *دليل مستخدم بوت كيو فيلم*\n\n"
            "🔍 أرسل اسم الفيلم أو المسلسل للبحث\n"
            "مثال: `spider` أو `شمس الأصيل`\n\n"
            "📽️ اختر من النتائج\n"
            "🔗 سيتم إرسال روابط المشاهدة المباشرة\n\n"
            "📲 /start | /help | /search | /files",
            parse_mode="Markdown",
        )
        return

    if data == "cmd_home" or data == "cmd_back_search":
        context.user_data.clear()
        await query.message.reply_text("🏠 القائمة الرئيسية", reply_markup=_main_keyboard())
        return

    if data == "get_direct_link":
        await query.message.reply_text("⏳ جاري استخراج رابط المشاهدة المباشر...")
        await _handle_get_direct_link(query, context)
        return

    if data == "get_all_links":
        await query.message.reply_text("⏳ جاري استخراج جميع الروابط...")
        await _handle_get_all_links(query, context)
        return

    if data == "more_info":
        await query.message.reply_text("⏳ جاري تحميل التفاصيل...")
        await _handle_more_info(query, context)
        return

    if data == "get_episodes":
        await query.message.reply_text("⏳ جاري تحميل قائمة الحلقات...")
        await _handle_get_episodes(query, context)
        return

    try:
        payload = json.loads(data)
        if payload.get("action") == "select":
            await _handle_video_select(query, context, payload["index"])
        elif payload.get("action") == "select_episode":
            await _handle_episode_select(query, context, payload["index"])
    except (json.JSONDecodeError, KeyError):
        pass


async def _handle_video_select(query, context, index: int):
    results = context.user_data.get("search_results", [])
    if not results or index >= len(results):
        await query.message.reply_text("❌ حدث خطأ. يرجى البحث مرة أخرى.")
        return

    r_data = results[index]
    context.user_data["selected_video"] = r_data

    scraper: QfilmScraper = context.application.bot_data.get("scraper")
    if scraper is None:
        scraper = QfilmScraper(CONFIG_PATH)
        context.application.bot_data["scraper"] = scraper

    await context.bot.send_chat_action(query.message.chat_id, ChatAction.TYPING)

    base_url = _resolve_base_url(r_data.get("watch_url", ""))

    try:
        details = scraper.get_video_details(r_data["vid"], base_url=base_url)
    except Exception as e:
        logger.error(f"Details error: {e}")
        await query.message.reply_text(
            "❌ حدث خطأ أثناء تحميل التفاصيل.",
            reply_markup=_video_back_keyboard(),
        )
        return

    context.user_data["video_details"] = {
        "vid": details.vid,
        "title": details.title,
        "description": details.description,
        "categories": details.categories,
        "duration": details.duration,
        "views": details.views,
        "quality": details.quality,
        "thumb_url": details.thumb_url,
        "is_series": details.is_series,
        "direct_links": details.direct_links,
        "base_url": base_url,
        "watch_url": details.watch_url,
    }
    context.user_data["current_vid"] = details.vid
    context.user_data["current_base_url"] = base_url

    await _send_video_details(query, context, details)


async def _send_video_details(query, context, details: VideoResult):
    title = details.title or "غير معروف"
    desc = details.description or "لا يوجد وصف متاح."
    if len(desc) > 500:
        desc = desc[:497] + "..."
    cats = " | ".join(details.categories) if details.categories else "غير مصنف"
    dur = f"⏱️ المدة: {details.duration}" if details.duration else ""
    views = f"👁️ المشاهدات: {details.views}" if details.views else ""
    quality = f"📺 الجودة: {details.quality}" if details.quality else ""
    series_tag = "📺 <b>مسلسل</b>" if details.is_series else "🎬 <b>فيلم</b>"

    text = (
        f"{series_tag}\n"
        f"<b>{title}</b>\n\n"
        f"📂 الفئة: {cats}\n"
        f"{dur}\n"
        f"{views}\n"
        f"{quality}\n\n"
        f"📝 {desc}\n\n"
        f"🔗 اختر من الخيارات أدناه:"
    )

    thumb = details.thumb_url or context.user_data.get("selected_video", {}).get("thumb_url", "")
    keyboard = _video_back_keyboard()

    try:
        if thumb and thumb.startswith("http"):
            await context.bot.send_photo(
                chat_id=query.message.chat_id,
                photo=thumb,
                caption=text,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
        else:
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=text,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
    except Exception:
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=text,
            reply_markup=keyboard,
            parse_mode="HTML",
        )


async def _handle_get_direct_link(query, context):
    details = context.user_data.get("video_details")
    if not details:
        await query.message.reply_text("❌ لا توجد فيديو محدد. يرجى البحث مرة أخرى.")
        return

    if details.get("direct_links"):
        best = details["direct_links"][0]
        link_url = best["url"]
        quality = best.get("quality", "")
        vid = details.get("vid", "")
        base_url = details.get("base_url", "https://a.qfilm.tv")
        watch_url = f"{base_url}/watch.php?vid={vid}"
        play_url = f"{base_url}/play.php?vid={vid}"

        text = (
            f"🎬 <b>{details.get('title', '')}</b>\n\n"
            f"🔗 <b>رابط المشاهدة المباشر:</b>\n"
            f"<code>{link_url}</code>\n\n"
            f"📺 الجودة: {quality}\n\n"
            f"🌐 روابط الموقع:\n"
            f"مشاهدة: {watch_url}\n"
            f"مشغل: {play_url}"
        )
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=text,
            reply_markup=_video_back_keyboard(),
            parse_mode="HTML",
        )
    else:
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="❌ لم يتم العثرة على رابط مباشر. جرب 'جميع الروابط'.",
            reply_markup=_video_back_keyboard(),
        )


async def _handle_get_all_links(query, context):
    details = context.user_data.get("video_details")
    if not details:
        await query.message.reply_text("❌ لا توجد فيديو محدد. يرجى البحث مرة أخرى.")
        return

    links = details.get("direct_links", [])
    if not links:
        vid = details.get("vid", "")
        base_url = details.get("base_url", "https://a.qfilm.tv")
        scraper: QfilmScraper = context.application.bot_data.get("scraper")
        if scraper:
            links = scraper._get_direct_links(vid, base_url)

    if not links:
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="❌ لم يتم العثرة على روابط. الفيديو ربما غير متاح أو تم حذفه.",
            reply_markup=_video_back_keyboard(),
        )
        return

    text = f"🎬 <b>{details.get('title', '')}</b>\n\n📺 <b>جميع روابط المشاهدة المتاحة:</b>\n\n"
    for i, link in enumerate(links, 1):
        text += (
            f"{i}. <b>{link.get('quality', 'Unknown')}</b> "
            f"[{link.get('type', '').upper()}]\n"
            f"<code>{link['url']}</code>\n\n"
        )

    vid = details.get("vid", "")
    base_url = details.get("base_url", "https://a.qfilm.tv")
    text += (
        f"🌐 روابط الموقع:\n"
        f"مشاهدة: {base_url}/watch.php?vid={vid}\n"
        f"مشغل: {base_url}/play.php?vid={vid}\n"
        f"embed: {base_url}/embed.php?vid={vid}"
    )
    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text=text,
        reply_markup=_video_back_keyboard(),
        parse_mode="HTML",
    )


async def _handle_more_info(query, context):
    details = context.user_data.get("video_details")
    if not details:
        await query.message.reply_text("❌ لا توجد فيديو محدد. يرجى البحث مرة أخرى.")
        return

    vid = details.get("vid", "")
    base_url = details.get("base_url", "https://a.qfilm.tv")
    text = (
        f"📋 <b>معلومات إضافية</b>\n\n"
        f"<b>العنوان:</b> {details.get('title', '')}\n"
        f"<b>المعرف:</b> <code>{vid}</code>\n"
        f"<b>المدة:</b> {details.get('duration', 'غير متاح')}\n"
        f"<b>المشاهدات:</b> {details.get('views', 'غير متاح')}\n"
        f"<b>الجودة:</b> {details.get('quality', 'غير متاح')}\n"
        f"<b>نوع المحتوى:</b> {'مسلسل' if details.get('is_series') else 'فيلم'}\n"
        f"<b>الفئات:</b> {', '.join(details.get('categories', []))}\n\n"
        f"<b>الروابط:</b>\n"
        f"مشاهدة: {base_url}/watch.php?vid={vid}\n"
        f"مشغل: {base_url}/play.php?vid={vid}\n"
        f"embed: {base_url}/embed.php?vid={vid}"
    )
    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text=text,
        reply_markup=_video_back_keyboard(),
        parse_mode="HTML",
    )


async def _handle_get_episodes(query, context):
    details = context.user_data.get("video_details")
    if not details:
        await query.message.reply_text("❌ لا توجد فيديو محدد. يرجى البحث مرة أخرى.")
        return

    if not details.get("is_series"):
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="❌ هذا الفيلم وليس مسلسلاً، لا توجد حلقات.",
            reply_markup=_video_back_keyboard(),
        )
        return

    scraper: QfilmScraper = context.application.bot_data.get("scraper")
    if scraper is None:
        scraper = QfilmScraper(CONFIG_PATH)
        context.application.bot_data["scraper"] = scraper

    vid = details.get("vid", "")
    base_url = details.get("base_url", "https://a.q-drama.com")
    watch_url = details.get("watch_url", f"{base_url}/watch.php?vid={vid}")

    await context.bot.send_chat_action(query.message.chat_id, ChatAction.TYPING)

    try:
        episodes = scraper.get_series_episodes(watch_url)
    except Exception as e:
        logger.error(f"Episodes error: {e}")
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="❌ حدث خطأ أثناء تحميل الحلقات.",
            reply_markup=_video_back_keyboard(),
        )
        return

    if not episodes:
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="❌ لم يتم العثرة على حلقات لهذا المسلسل.",
            reply_markup=_video_back_keyboard(),
        )
        return

    context.user_data["episodes"] = [
        {
            "vid": e.vid,
            "title": e.title,
            "watch_url": e.watch_url,
            "duration": e.duration,
        }
        for e in episodes
    ]

    text = f"📺 <b>حلقات {details.get('title', '')}</b>\n\n📋 اختر الحلقة:"
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton(f"الحلقة {i+1}", callback_data=json.dumps({"action": "select_episode", "index": i}))]
         for i in range(len(episodes))]
    )
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton(f"{e.title}", callback_data=json.dumps({"action": "select_episode", "index": i}))]
         for i, e in enumerate(episodes)]
    )

    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text=text,
        reply_markup=keyboard,
        parse_mode="HTML",
    )


async def _handle_episode_select(query, context, index: int):
    episodes = context.user_data.get("episodes", [])
    if not episodes or index >= len(episodes):
        await query.message.reply_text("❌ حدث خطأ. يرجى المحاولة مرة أخرى.")
        return

    ep = episodes[index]
    scraper: QfilmScraper = context.application.bot_data.get("scraper")
    if scraper is None:
        scraper = QfilmScraper(CONFIG_PATH)
        context.application.bot_data["scraper"] = scraper

    await context.bot.send_chat_action(query.message.chat_id, ChatAction.TYPING)

    base_url = _resolve_base_url(ep.get("watch_url", ""))

    try:
        details = scraper.get_video_details(ep["vid"], base_url=base_url)
    except Exception as e:
        logger.error(f"Episode details error: {e}")
        await query.message.reply_text("❌ حدث خطأ أثناء تحميل الحلقة.")
        return

    context.user_data["video_details"] = {
        "vid": details.vid,
        "title": details.title,
        "description": details.description,
        "categories": details.categories,
        "duration": details.duration,
        "views": details.views,
        "quality": details.quality,
        "thumb_url": details.thumb_url,
        "is_series": details.is_series,
        "direct_links": details.direct_links,
        "base_url": base_url,
        "watch_url": details.watch_url,
    }

    await _send_video_details(query, context, details)


async def files_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send the project files as a zip archive."""
    project_dir = os.path.dirname(os.path.abspath(__file__))
    zip_path = "/tmp/qfilm_telegram_bot_files.zip"

    await context.bot.send_chat_action(update.effective_chat.id, ChatAction.UPLOAD_DOCUMENT)

    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for filename in os.listdir(project_dir):
                filepath = os.path.join(project_dir, filename)
                if filename == "__pycache__":
                    continue
                if os.path.isfile(filepath):
                    zf.write(filepath, filename)
        await context.bot.send_document(
            chat_id=update.effective_chat.id,
            document=open(zip_path, "rb"),
            caption="📁 ملفات مشروع البوت - Qfilm Telegram Bot",
        )
    except Exception as e:
        logger.error(f"Files command error: {e}")
        await update.message.reply_text("❌ حدث خطأ أثناء إرسال الملفات.", reply_markup=_main_keyboard())


def main():
    config = load_config()
    token = config.get("telegram_token", "")
    if not token or token == "YOUR_BOT_TOKEN_HERE":
        logger.error("Telegram bot token not set in config.json")
        print("❌ يرجى إضافة توكن البوت في ملف config.json")
        print("   افتح config.json وأضف التوكن في حقل telegram_token")
        return

    app = Application.builder().token(token).build()
    app.bot_data["scraper"] = QfilmScraper(CONFIG_PATH)

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("search", search_cmd))
    app.add_handler(CommandHandler("files", files_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_error_handler(error_handler)

    logger.info("Bot started")
    print("✅ البوت تم تشغيله بنجاح! أرسل /start على تليجرام")
    app.run_polling()


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error("Exception:", exc_info=context.error)


if __name__ == "__main__":
    main()
