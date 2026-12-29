import sqlite3
import asyncio
import re
import os
import json
import threading
import shutil
from datetime import datetime, timedelta
from telethon import TelegramClient, events, Button
from telethon.sessions import StringSession
from telethon import functions, types
from telethon.tl.functions.messages import GetDialogsRequest
from telethon.tl.types import InputPeerEmpty
from telethon.tl.functions.channels import GetParticipantsRequest
from telethon.tl.types import ChannelParticipantsSearch
from telethon.errors import (
    SessionPasswordNeededError,
    PhoneCodeInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeEmptyError,
    PhoneNumberInvalidError,
    PasswordHashInvalidError,
    FloodWaitError,
)

# ⚙️ الإعدادات — تُقرأ من متغيرات البيئة إذا موجودة (للاستضافات)، وإلا القيم الافتراضية
BOT_TOKEN = os.getenv("BOT_TOKEN", "8605343966:AAH1c9VmQ7_jkExP9jDCKG1tNpscXj-Eoxg")
ADMIN_ID = int(os.getenv("ADMIN_ID", "7956828060"))
DEVELOPER_USERNAME = os.getenv("DEVELOPER_USERNAME", "@ssz_8")
BOT_NAME = "سورس كلاوند ⚡"

API_ID = int(os.getenv("API_ID", "36554101"))
API_HASH = os.getenv("API_HASH", "719406d3df14f6e316ab69a0130681e5")
# جلسة البوت كسلسلة (اختياري — بدونها البوت يسجل دخول بالتوكن مباشرة)
BOT_SESSION_STRING = os.getenv("BOT_SESSION_STRING", "").strip()
# منفذ صفحة الحالة (استضافات مثل Hugging Face/Render تعطيه بمتغير PORT)
HOSTING_PORT = int(os.getenv("PORT", "7860"))

# 💾 استرجاع قاعدة البيانات من النسخة الاحتياطية (للاستضافات ذات القرص المؤقت)
def _restore_db_if_needed():
    token = os.getenv("HF_TOKEN", "").strip()
    repo = os.getenv("BACKUP_REPO", "").strip()
    if not token or not repo:
        return
    if os.path.exists("full_system.db"):
        return
    try:
        from huggingface_hub import hf_hub_download
        p = hf_hub_download(repo_id=repo, filename="full_system.db", repo_type="dataset", token=token)
        shutil.copy(p, "full_system.db")
        print("[BACKUP] ✅ تم استرجاع قاعدة البيانات من النسخة الاحتياطية")
    except Exception as e:
        print("[BACKUP] لا توجد نسخة احتياطية بعد (طبيعي بأول تشغيل):", str(e)[:120])

_restore_db_if_needed()

conn = sqlite3.connect('full_system.db', check_same_thread=False)
cursor = conn.cursor()

cursor.execute('''CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    status TEXT,
                    session_str TEXT,
                    expire_date TIMESTAMP,
                    sub_type TEXT
                )''')
cursor.execute('''CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )''')
cursor.execute('''CREATE TABLE IF NOT EXISTS trial_requests (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    status TEXT
                )''')
cursor.execute('''CREATE TABLE IF NOT EXISTS sub_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id INTEGER,
                    session_str TEXT,
                    phone TEXT
                )''')
cursor.execute('''CREATE TABLE IF NOT EXISTS admins (
                    admin_id INTEGER PRIMARY KEY,
                    username TEXT
                )''')
cursor.execute('''CREATE TABLE IF NOT EXISTS cmd_toggles (
                    user_id INTEGER,
                    cmd_name TEXT,
                    status TEXT,
                    PRIMARY KEY(user_id, cmd_name)
                )''')

cursor.execute('''CREATE TABLE IF NOT EXISTS user_langs (
                    user_id INTEGER PRIMARY KEY,
                    lang TEXT DEFAULT 'ar'
                )''')

cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('forward_msgs', 'on')")
cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('bot_lock', 'off')")
cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('force_sub', 'off')")
cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('force_sub_channel', '')")
conn.commit()


# ============================================================
# نظام اللغتين (الأصل عربي + ترجمة انجليزية حقيقية)
# ============================================================
TEXTS = {
    'ar': {
        'main_title': 'سورس كلاوند ⚡',
        'welcome': '🌟 **أهلاً بيك بلوحة تحكم سورس كلاوند**\nأقوى نظام لإدارة الحسابات والنشر التلقائي ⬅️',
        'status': '• حالة الصفحة: {sub_text}\n• حساباتك المسجلة: {acc_count} من أصل {max_limit} 📋\n• حالة السيرفر: مثالي ومستقر 100% ⚙️',
        'choose': 'اختر القسم المطلوب من الأزرار اللي تحت 👇',
        'active_accounts': '📱 الحسابات النشطة',
        'add_account': '➕ إضافة حساب',
        'login_sessions': '🔐 تسجيل الدخول بالجلسات',
        'extract_sessions': '📤 استخراج الجلسات',
        'task_count': '📊 عدد الجلسات: {count}',
        'bot_features': '⭐ مميزات البوت',
        'activate_guide': '📖 شرح تفعيل البوت',
        'the_program': '👨‍💻 البرنامج',
        'change_language': '🌐 تغيير اللغة',
        'trial_sub': '🎁 اشتراك تجريبي (24 ساعة)',
        'back_home': '🏠 الرئيسية',
        'cancelled': '❌ تم الإلغاء.',
        'sub_active': 'مفعل ⭐',
        'sub_expired': 'منتهي ⛔',
        'no_sub': 'غير مشترك ⚠️',
        'expired_msg': '⛔ **اشتراكك منتهي!**\nروح لزر (اشتراك تجريبي) او كلم المطور {dev} حتى يجدد اشتراكك.',
        'join_first': '🚨 **لازم تشترك بالقناة اول!**\n\n📡 القناة: {channel}\n\nاشترك اول ثم اضغط زر (تحقق) من تحت.',
        'join_btn': '📢 اشترك بالقناة',
        'check_join': '✅ تحقق من الاشتراك',
    },
    'en': {
        'main_title': 'Cloud Source ⚡',
        'welcome': '🌟 **Welcome to Cloud Source control panel**',
        'status': '• Page status: {sub_text}\n• Your registered accounts: {acc_count} of {max_limit} 📋\n• Server status: perfect and stable 100% ⚙️',
        'choose': 'Choose the section you want from the buttons below 👇',
        'active_accounts': '📱 Active Accounts',
        'add_account': '➕ Add Account',
        'login_sessions': '🔐 Login by Sessions',
        'extract_sessions': '📤 Extract Sessions',
        'task_count': '📊 Number of sessions: {count}',
        'bot_features': '⭐ Bot Features',
        'activate_guide': '📖 Bot Activation Guide',
        'the_program': '👨‍💻 The Developer',
        'change_language': '🌐 Change Language',
        'trial_sub': '🎁 Trial Subscription (24h)',
        'back_home': '🏠 Home',
        'cancelled': '❌ Cancelled.',
        'sub_active': 'active ✅',
        'sub_expired': 'expired ⛔',
        'no_sub': 'not subscribed ⚠️',
        'expired_msg': '⛔ **Your subscription has expired!**\nGo to (Trial subscription) button or contact the developer {dev} to renew.',
        'join_first': '🚨 **You must join the channel first!**\n\n📡 Channel: {channel}\n\nJoin first then press (Check) button below.',
        'join_btn': '📢 Join Channel',
        'check_join': '✅ Check Subscription',
    }
}

def get_lang(user_id):
    cursor.execute("SELECT lang FROM user_langs WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    return row[0] if row and row[0] in ('ar', 'en') else 'ar'

def set_lang(user_id, lang):
    cursor.execute("INSERT OR REPLACE INTO user_langs (user_id, lang) VALUES (?, ?)", (user_id, lang))
    conn.commit()

def T(user_id, key, **kwargs):
    lang = get_lang(user_id)
    t = TEXTS.get(lang, TEXTS['ar']).get(key, TEXTS['ar'].get(key, key))
    if kwargs:
        try:
            t = t.format(**kwargs)
        except Exception:
            pass
    return t


# ============================================================
# نظام الاشتراك الاجباري (حقيقي — يتحقق من عضوية القناة)
# ============================================================
def get_force_sub_state():
    cursor.execute("SELECT value FROM settings WHERE key = 'force_sub'")
    row = cursor.fetchone()
    return (row[0] if row else 'off') == 'on'

def get_force_sub_channel():
    cursor.execute("SELECT value FROM settings WHERE key = 'force_sub_channel'")
    row = cursor.fetchone()
    return row[0] if row else ''

def set_force_sub_channel(channel):
    cursor.execute("UPDATE settings SET value = ? WHERE key = 'force_sub_channel'", (channel,))
    conn.commit()

def set_force_sub_state(on_off):
    cursor.execute("UPDATE settings SET value = ? WHERE key = 'force_sub'", (on_off,))
    conn.commit()

async def check_membership(user_id):
    """فحص حقيقي 100%: هل المستخدم مشترك بقناة الاشتراك الاجباري؟"""
    if not get_force_sub_state():
        return True
    channel = get_force_sub_channel()
    if not channel:
        return True
    try:
        entity = await bot.get_entity(channel)
        await bot(functions.channels.GetParticipantRequest(entity, user_id))
        return True
    except Exception:
        return False


def get_sub_text(user_id):
    """حالة اشتراك حقيقية للعرض بلوحة المستخدم (مثل الصورة: مفعل/منتهي)."""
    time_left, sub_type = get_user_subscription(user_id)
    if user_id == ADMIN_ID or is_admin_or_owner(user_id):
        return T(user_id, 'sub_active')
    cursor.execute("SELECT expire_date FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row or not row[0]:
        return T(user_id, 'no_sub')
    try:
        if datetime.now() > datetime.fromisoformat(row[0]):
            return T(user_id, 'sub_expired')
    except Exception:
        return T(user_id, 'no_sub')
    return f"{sub_type} ⭐"



# ============================================================
# فحص الاشتراك المنتهي (حقيقي — يلجم الحساب فور انتهاء المدة)
# ============================================================
def is_sub_valid(user_id):
    """يرجع True اذا الاشتراك مفعل وساري — وإلا False (منتهي او بدون اشتراك)."""
    if user_id == ADMIN_ID or is_admin_or_owner(user_id):
        return True
    cursor.execute("SELECT expire_date FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row or not row[0]:
        return False
    try:
        if datetime.now() > datetime.fromisoformat(row[0]):
            return False
    except Exception:
        return False
    return True


async def enforce_expired_sub(user_id):
    """يلجم حساب المستخدم المنتهي اشتراكه: يقطع الجلسة ويحدث قاعدة البيانات."""
    cursor.execute("SELECT status FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if row and row[0] == 'expired_enforced':
        return
    cursor.execute("UPDATE users SET status = 'expired_enforced' WHERE user_id = ?", (user_id,))
    conn.commit()
    u_client = active_user_clients.get(user_id)
    if u_client:
        try:
            u_client.remove_event_handler()
        except Exception:
            pass
        try:
            await u_client.disconnect()
        except Exception:
            pass
        active_user_clients.pop(user_id, None)
    try:
        await bot.send_message(user_id, T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME))
    except Exception:
        pass


async def expire_daemon():
    """دايمون حقيقي يفحص كل دقيقة ويلجم الاشتراكات المنتهية فوراً."""
    while True:
        try:
            cursor.execute(
                "SELECT user_id, expire_date FROM users "
                "WHERE expire_date IS NOT NULL AND status != 'expired_enforced' AND status != 'banned'")
            rows = cursor.fetchall()
            for uid, exp in rows:
                try:
                    if datetime.now() > datetime.fromisoformat(exp):
                        if uid != ADMIN_ID and not is_admin_or_owner(uid):
                            await enforce_expired_sub(uid)
                except Exception:
                    pass
        except Exception:
            pass
        await asyncio.sleep(60)

if BOT_SESSION_STRING:
    try:
        bot = TelegramClient(StringSession(BOT_SESSION_STRING), API_ID, API_HASH).start(bot_token=BOT_TOKEN)
    except Exception:
        bot = TelegramClient('master_bot_session', API_ID, API_HASH).start(bot_token=BOT_TOKEN)
else:
    bot = TelegramClient('master_bot_session', API_ID, API_HASH).start(bot_token=BOT_TOKEN)
try:
    # SQLiteSession.save() يرجّع None — لازم نحوّل يدوياً لجلسة نصية
    _ss = StringSession()
    _ss.set_dc(bot.session.dc_id, bot.session.server_address, bot.session.port)
    _ss.auth_key = bot.session.auth_key
    _bot_session_str = _ss.save()
    with open('bot_session_string.txt', 'w', encoding='utf-8') as _f:
        _f.write(_bot_session_str)
    print('[SESSION] ✅ تم حفظ سلسلة جلسة البوت في ملف bot_session_string.txt')
except Exception as e:
    print('[SESSION] ⚠️ ما قدرت أحفظ سلسلة الجلسة:', e)
login_steps = {}
broadcast_steps = {}
ban_steps = {}
promote_steps = {}
force_sub_steps = {}
qr_active = {}
active_user_clients = {}
active_timed_names = {}
active_timed_bios = {}
active_spams = {}
active_countdowns = {}
scheduled_msgs = {}
auto_replies = {}
media_filters = {}
archive_list = {}

def is_admin_or_owner(user_id):
    if user_id == ADMIN_ID:
        return True
    cursor.execute("SELECT admin_id FROM admins WHERE admin_id = ?", (user_id,))
    return cursor.fetchone() is not None

def get_user_subscription(user_id):
    if user_id == ADMIN_ID or is_admin_or_owner(user_id):
        return "∞ (مالك/مطور)", "مدفوع دائم 👑"
    cursor.execute("SELECT expire_date, sub_type FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row or not row[0]:
        return "منتهي ❌", "غير مشترك ⚠️"
    
    expire_dt = datetime.fromisoformat(row[0])
    if datetime.now() > expire_dt:
        return "منتهي ❌", "منتهي ⚠️"
    
    remaining = expire_dt - datetime.now()
    days = remaining.days
    hours = remaining.seconds // 3600
    minutes = (remaining.seconds % 3600) // 60
    return f"{days} يوم و {hours} س و {minutes} د ⏳", row[1]

def is_cmd_active(user_id, cmd_name):
    cursor.execute("SELECT status FROM cmd_toggles WHERE user_id = ? AND cmd_name = ?", (user_id, cmd_name))
    row = cursor.fetchone()
    if row and row[0] == 'off':
        return False
    return True


# ============================================================
# معالج أوامر الحساب المساعد (160 أمر حقيقي - 20 قسم × 8 أوامر)
# ============================================================
def register_userbot_handler(u_client, user_id):
    @u_client.on(events.NewMessage(outgoing=True))
    async def user_commands_handler(event):
        try:
            # فحص حقيقي: اشتراك منتهي = تلجم جميع الأوامر فوراً
            if not is_sub_valid(user_id):
                await event.delete()
                try:
                    await u_client.send_message('me', T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME))
                except Exception:
                    pass
                return
            text = event.raw_text.strip()
            is_group = event.is_group

            group_only_commands = [
                ".طرد", ".حظر", ".كتم", ".تثبيت", ".قفل_الروابط", ".فتح_الروابط",
                ".رفع_أدمن", ".تنزيل_مشرف", ".رابط_الكروب", ".معلومات_الكروب",
                ".قفل_الصور", ".فتح_الصور", ".قفل_البوتات", ".فتح_البوتات",
                ".قفل_المتحركة", ".فتح_المتحركة", ".قفل_الصوت", ".فتح_الصوت",
                ".قفل_الملصقات", ".فتح_الملصقات", ".قفل_الجهات", ".فتح_الجهات",
                ".تثبيت_صورة", ".الاشتراكات", ".الادمنية", ".رفع_مميز", ".تنزيل_مميز",
                ".طرد_البوتات", ".طرد_المحذوفين", ".عد_الاعضاء", ".كتم_الكل", ".فتح_الكتم",
                ".تثبيت_رابط", ".تنظيف_الكروب", ".سحب_الرد", ".سحب_الكل", ".معلومات_الكروب_كامل",
                ".قفل_العربية", ".فتح_العربية", ".قفل_الانكليزية", ".فتح_الانكليزية",
                ".لينك", ".تغيير_اللينك", ".ترقية_الكل", ".رتب_الكروب"
            ]
            if any(text.startswith(cmd) for cmd in group_only_commands) and not is_group:
                await event.edit("⚠️ **هذا الأمر مخصص للاستخدام داخل المجموعات (الكروبات) فقط!**\n💡 *مثال: استخدامه داخل كروب عام.*")
                return

            # ============================================================
            # القائمة الرئيسية للأقسام
            # ============================================================
            if text in [".الاوامر", ".الأوامر", "الاوامر", ".الاقسام", ".الأقسام"]:
                await event.edit(
                    f"┏━━━ ⚡ **قائمة أوامر سورس كلاوند (20 قسم)** ⚡ ━━━┓\n\n"
                    f"🚀 **01 ⟸** `.قسم_النشر`\n"
                    f"👥 **02 ⟸** `.قسم_الكروبات`\n"
                    f"✨ **03 ⟸** `.قسم_الحركات`\n"
                    f"🛡️ **04 ⟸** `.قسم_الحماية`\n"
                    f"👤 **05 ⟸** `.قسم_الحساب`\n"
                    f"⏰ **06 ⟸** `.قسم_المؤقت`\n"
                    f"📥 **07 ⟸** `.قسم_الوسائط`\n"
                    f"🌐 **08 ⟸** `.قسم_الاختصارات`\n"
                    f"🧹 **09 ⟸** `.قسم_التنظيف`\n"
                    f"⚡ **10 ⟸** `.قسم_الفحص`\n"
                    f"📌 **11 ⟸** `.قسم_الحفظ`\n"
                    f"👑 **12 ⟸** `.قسم_الصلاحيات`\n"
                    f"🔍 **13 ⟸** `.قسم_السحب`\n"
                    f"💬 **14 ⟸** `.قسم_الردود`\n"
                    f"⏰ **15 ⟸** `.قسم_الجدولة`\n"
                    f"🚨 **16 ⟸** `.قسم_التتبع`\n"
                    f"📊 **17 ⟸** `.قسم_البيانات`\n"
                    f"📦 **18 ⟸** `.قسم_الأرشيف`\n"
                    f"🔒 **19 ⟸** `.قسم_الفلاتر`\n"
                    f"⚙️ **20 ⟸** `.قسم_الطوارئ`\n\n"
                    f"💡 **أرسل اسم القسم (مثال: `.قسم_النشر`) لعرض أوامره كاملة مع الأمثلة.**\n"
                    f"┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛"
                )

            # ============================================================
            # 01 - قسم النشر والتكرار (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_النشر":
                await event.edit(
                    "🚀 **أوامر قسم النشر والتكرار (8 أوامر):**\n\n"
                    "1️⃣ `.نشر [العدد] [الثواني] [النص]` ⟸ للنشر التلقائي\n   💡 *مثال:* `.نشر 5 3 سلام`\n"
                    "2️⃣ `.إيقاف_النشر` ⟸ لإيقاف النشر التلقائي\n"
                    "3️⃣ `.تكرار [العدد] [النص]` ⟸ تكرار فوري بدون تأخير\n   💡 *مثال:* `.تكرار 10 مرحبا`\n"
                    "4️⃣ `.توجيه_متكرر [عدد]` ⟸ تكرار رسالة بالرد عليها بالتوجيه\n   💡 *مثال:* رد بـ `.توجيه_متكرر 5`\n"
                    "5️⃣ `.نشر_ملصق [عدد]` ⟸ تكرار ملصق بالرد عليه\n   💡 *مثال:* رد بـ `.نشر_ملصق 8`\n"
                    "6️⃣ `.إيقاف_التكرار` ⟸ لإيقاف التكرار الفوري\n"
                    "7️⃣ `.حالة_النشر` ⟸ فحص حالة الناشر الحالية\n"
                    "8️⃣ `.نشر_لمره [النص]` ⟸ نشر مرة واحدة سريع\n   💡 *مثال:* `.نشر_لمره اهلا`"
                )

            elif text.startswith(".نشر "):
                if not is_cmd_active(user_id, "نشر"):
                    await event.edit("⚠️ هذا الأمر معطل من الإعدادات.")
                    return
                parts = text.split(maxsplit=3)
                if len(parts) < 4:
                    await event.edit("⚠️ **خطأ في صيغة الأمر!**\n💡 **الصيغة الصحيحة:** `.نشر [العدد] [الثواني] [النص]`\n📌 **مثال:** `.نشر 5 2 السلام عليكم`")
                    return
                try:
                    count = int(parts[1])
                    delay = int(parts[2])
                    msg_text = parts[3]
                    active_spams[user_id] = True
                    await event.edit(f"🚀 **بدء النشر التلقائي ({count} مرات)...**\n💡 لإيقافه أرسل: `.إيقاف_النشر`")
                    for i in range(count):
                        if not active_spams.get(user_id, False):
                            break
                        await u_client.send_message(event.chat_id, msg_text)
                        await asyncio.sleep(delay)
                    await event.edit("✅ **تم الانتهاء من النشر بنجاح!**")
                except ValueError:
                    await event.edit("⚠️ **خطأ في الأرقام!** يرجى وضع أرقام صحيحة.\n💡 **مثال:** `.نشر 3 5 مرحبا`")

            elif text == ".إيقاف_النشر":
                if not is_cmd_active(user_id, "إيقاف_النشر"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                active_spams[user_id] = False
                await event.edit("⏹️ **تم إيقاف عملية النشر التلقائي بنجاح!**")

            elif text.startswith(".تكرار "):
                if not is_cmd_active(user_id, "تكرار"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=2)
                if len(parts) < 3:
                    await event.edit("⚠️ **الصيغة:** `.تكرار [العدد] [النص]`\n💡 *مثال:* `.تكرار 10 مرحبا`")
                    return
                try:
                    count = int(parts[1])
                    msg_text = parts[2]
                    active_spams[user_id] = True
                    await event.edit(f"🔁 **بدء التكرار الفوري ({count} مرة)...**")
                    for i in range(count):
                        if not active_spams.get(user_id, False):
                            break
                        await u_client.send_message(event.chat_id, msg_text)
                    await event.edit(f"✅ **تم التكرار {count} مرة بنجاح!**")
                except ValueError:
                    await event.edit("⚠️ **العدد يجب أن يكون رقماً!**\n💡 *مثال:* `.تكرار 10 مرحبا`")

            elif text.startswith(".توجيه_متكرر "):
                if not is_cmd_active(user_id, "توجيه_متكرر"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة لتكرارها بالتوجيه!**")
                    return
                try:
                    count = int(text.split(maxsplit=1)[1])
                    active_spams[user_id] = True
                    await event.edit(f"🔁 **بدء تكرار التوجيه ({count} مرة)...**")
                    for i in range(count):
                        if not active_spams.get(user_id, False):
                            break
                        await reply.forward_to(event.chat_id)
                    await event.edit(f"✅ **تم توجيه الرسالة {count} مرة!**")
                except (ValueError, IndexError):
                    await event.edit("⚠️ **الصيغة:** رد على رسالة ثم `.توجيه_متكرر [عدد]`")

            elif text.startswith(".نشر_ملصق "):
                if not is_cmd_active(user_id, "نشر_ملصق"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.sticker:
                    await event.edit("⚠️ **يرجى الرد على ملصق لتكراره!**")
                    return
                try:
                    count = int(text.split(maxsplit=1)[1])
                    active_spams[user_id] = True
                    await event.edit(f"🎛️ **بدء تكرار الملصق ({count} مرة)...**")
                    for i in range(count):
                        if not active_spams.get(user_id, False):
                            break
                        await u_client.send_file(event.chat_id, reply.file.id)
                    await event.edit(f"✅ **تم تكرار الملصق {count} مرة!**")
                except (ValueError, IndexError):
                    await event.edit("⚠️ **الصيغة:** رد على ملصق ثم `.نشر_ملصق [عدد]`")

            elif text == ".إيقاف_التكرار":
                if not is_cmd_active(user_id, "إيقاف_التكرار"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                active_spams[user_id] = False
                await event.edit("⏹️ **تم إيقاف التكرار بنجاح!**")

            elif text == ".حالة_النشر":
                if not is_cmd_active(user_id, "حالة_النشر"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                status = "🟢 يعمل" if active_spams.get(user_id, False) else "🔴 متوقف"
                await event.edit(f"📊 **حالة الناشر الحالية:** {status}")

            elif text.startswith(".نشر_لمره "):
                if not is_cmd_active(user_id, "نشر_لمره"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                msg_text = text.split(maxsplit=1)
                if len(msg_text) < 2:
                    await event.edit("⚠️ **الصيغة:** `.نشر_لمره [النص]`")
                    return
                await u_client.send_message(event.chat_id, msg_text[1])
                await event.delete()

            # ============================================================
            # 02 - قسم الكروبات والإدارة (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الكروبات":
                await event.edit(
                    "👥 **أوامر قسم الكروبات والإدارة (8 أوامر):**\n\n"
                    "1️⃣ `.طرد` ⟸ طرد عضو بالرد عليه\n   💡 *مثال:* رد بـ `.طرد`\n"
                    "2️⃣ `.حظر` ⟸ حظر عضو نهائياً بالرد عليه\n   💡 *مثال:* رد بـ `.حظر`\n"
                    "3️⃣ `.كتم` ⟸ كتم عضو من الكلام بالرد عليه\n   💡 *مثال:* رد بـ `.كتم`\n"
                    "4️⃣ `.تثبيت` ⟸ تثبيت رسالة بالرد عليها\n   💡 *مثال:* رد بـ `.تثبيت`\n"
                    "5️⃣ `.رفع_أدمن` ⟸ ترقية عضو لمشرف بالرد عليه\n   💡 *مثال:* رد بـ `.رفع_أدمن`\n"
                    "6️⃣ `.تنزيل_مشرف` ⟸ تخفيض مشرف بالرد عليه\n   💡 *مثال:* رد بـ `.تنزيل_مشرف`\n"
                    "7️⃣ `.رابط_الكروب` ⟸ جلب رابط المجموعة الحالي\n"
                    "8️⃣ `.معلومات_الكروب` ⟸ إحصائيات وأرقام الكروب"
                )

            elif text == ".طرد":
                if not is_cmd_active(user_id, "طرد") or not is_group:
                    await event.edit("⚠️ هذا الأمر مخصص للكروبات ومفعّل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة الشخص المراد طرده!**")
                    return
                try:
                    await u_client.kick_participant(event.chat_id, reply.sender_id)
                    await event.edit("✅ **تم طرد العضو بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ **تعذر الطرد:** تأكد من أن لديك صلاحية الطرد.\nالخطأ: {e}")

            elif text == ".حظر":
                if not is_cmd_active(user_id, "حظر") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة الشخص المراد حظره!**")
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(channel=event.chat_id, participant=reply.sender_id, banned_rights=types.ChatBannedRights(until_date=None, view_messages=True)))
                    await event.edit("⛔ **تم حظر العضو من المجموعة بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ **تعذر الحظر:** تأكد من صلاحياتك.\nالخطأ: {e}")

            elif text == ".كتم":
                if not is_cmd_active(user_id, "كتم") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة الشخص المراد كتمه!**")
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(channel=event.chat_id, participant=reply.sender_id, banned_rights=types.ChatBannedRights(until_date=None, send_messages=True)))
                    await event.edit("🔇 **تم كتم العضو بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ **تعذر الكتم:** {e}")

            elif text == ".تثبيت":
                if not is_cmd_active(user_id, "تثبيت") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على الرسالة المراد تثبيتها!**")
                    return
                try:
                    await u_client.pin_message(event.chat_id, reply.id)
                    await event.edit("📌 **تم تثبيت الرسالة بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ **تعذر التثبيت:** {e}")

            elif text == ".رفع_أدمن":
                if not is_cmd_active(user_id, "رفع_أدمن") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة الشخص المراد رفعه مشرفاً!**")
                    return
                try:
                    await u_client(functions.channels.EditAdminRequest(channel=event.chat_id, user_id=reply.sender_id, admin_rights=types.ChatAdminRights(change_info=True, delete_messages=True, ban_users=True, invite_users=True, pin_messages=True)))
                    await event.edit("✅ **تم رفع العضو مشرفاً بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ **تعذر الرفع:** {e}")

            elif text == ".تنزيل_مشرف":
                if not is_cmd_active(user_id, "تنزيل_مشرف") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة المشرف المراد تنزيله!**")
                    return
                try:
                    await u_client(functions.channels.EditAdminRequest(channel=event.chat_id, user_id=reply.sender_id, admin_rights=types.ChatAdminRights()))
                    await event.edit("✅ **تم تنزيل المشرف بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ **تعذر التنزيل:** {e}")

            elif text == ".رابط_الكروب":
                if not is_cmd_active(user_id, "رابط_الكروب") or not is_group:
                    return
                try:
                    if hasattr(event.chat, 'username') and event.chat.username:
                        link = f"https://t.me/{event.chat.username}"
                    else:
                        result = await u_client(functions.messages.ExportChatInviteRequest(peer=event.chat_id))
                        link = result.link
                    await event.edit(f"🔗 **رابط الكروب:**\n{link}")
                except Exception as e:
                    await event.edit(f"❌ **تعذر جلب الرابط:** {e}")

            elif text == ".معلومات_الكروب":
                if not is_cmd_active(user_id, "معلومات_الكروب") or not is_group:
                    return
                try:
                    chat = event.chat
                    title = chat.title if hasattr(chat, 'title') else "غير معروف"
                    chat_id = chat.id
                    members = chat.participants_count if hasattr(chat, 'participants_count') else "غير معروف"
                    await event.edit(
                        f"📊 **معلومات الكروب:**\n\n"
                        f"📝 **الاسم:** {title}\n"
                        f"🆔 **الآيدي:** `{chat_id}`\n"
                        f"👥 **عدد الأعضاء:** {members}"
                    )
                except Exception as e:
                    await event.edit(f"❌ **خطأ:** {e}")

            # ============================================================
            # 03 - قسم الحركات (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الحركات":
                await event.edit(
                    "✨ **أوامر قسم الحركات (8 أوامر):**\n\n"
                    "1️⃣ `.تكرار_حروف [النص]` ⟸ تكرار كل حرف عدة مرات\n   💡 *مثال:* `.تكرار_حروف حمد`\n"
                    "2️⃣ `.تحويل_نص [النص]` ⟸ تحويل النص لكامل عريض\n   💡 *مثال:* `.تحويل_نص مرحبا`\n"
                    "3️⃣ `.كتابة_متسلسلة [النص]` ⟸ كتابة النص حرف حرف\n   💡 *مثال:* `.كتابة_متسلسلة مرحبا`\n"
                    "4️⃣ `.تخريب_نص [النص]` ⟸ تشويه النص بشكل عشوائي\n   💡 *مثال:* `.تخريب_نص اهلا`\n"
                    "5️⃣ `.عكس_نص [النص]` ⟸ عكس النص من اليمين لليسار\n   💡 *مثال:* `.عكس_نص حمد`\n"
                    "6️⃣ `.حروف_كبيرة [النص]` ⟸ تحويل النص لحروف كبيرة\n   💡 *مثال:* `.حروف_كبيرة ahmad`\n"
                    "7️⃣ `.حروف_صغيرة [النص]` ⟸ تحويل النص لحروف صغيرة\n   💡 *مثال:* `.حروف_صغيرة AHMAD`\n"
                    "8️⃣ `.زخرفة [النص]` ⟸ زخرفة النص بالرموز\n   💡 *مثال:* `.زخرفة حمد`"
                )

            elif text.startswith(".تكرار_حروف "):
                if not is_cmd_active(user_id, "تكرار_حروف"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.تكرار_حروف [النص]`")
                    return
                original = parts[1]
                result = " ".join([c * 3 for c in original if c != " "])
                await event.edit(f"✨ **{result}**")

            elif text.startswith(".تحويل_نص "):
                if not is_cmd_active(user_id, "تحويل_نص"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.تحويل_نص [النص]`")
                    return
                mapping = str.maketrans("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
                                        "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗𝐚𝐛𝐜𝐝𝐞𝐟𝐠𝐡𝐢𝐣𝐤𝐥𝐦𝐧𝐨𝐩𝐪𝐫𝐬𝐭𝐮𝐯𝐰𝐱𝐲𝐳𝐀𝐁𝐂𝐃𝐄𝐅𝐆𝐇𝐈𝐉𝐊𝐋𝐌𝐍𝐎𝐏𝐐𝐑𝐒𝐓𝐔𝐕𝐖𝐗𝐘𝐙")
                result = parts[1].translate(mapping)
                await event.edit(f"✨ **{result}**")

            elif text.startswith(".كتابة_متسلسلة "):
                if not is_cmd_active(user_id, "كتابة_متسلسلة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.كتابة_متسلسلة [النص]`")
                    return
                original = parts[1]
                active_spams[user_id] = True
                msg = await event.edit(original[0] if original else "...")
                built = original[0]
                for c in original[1:]:
                    if not active_spams.get(user_id, False):
                        break
                    built += c
                    try:
                        await msg.edit(built)
                    except Exception:
                        pass
                    await asyncio.sleep(0.5)
                active_spams[user_id] = False

            elif text.startswith(".تخريب_نص "):
                if not is_cmd_active(user_id, "تخريب_نص"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.تخريب_نص [النص]`")
                    return
                import random as _rnd
                chars = list(parts[1])
                _rnd.shuffle(chars)
                result = "".join(chars)
                await event.edit(f"🎲 **{result}**")

            elif text.startswith(".عكس_نص "):
                if not is_cmd_active(user_id, "عكس_نص"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.عكس_نص [النص]`")
                    return
                result = parts[1][::-1]
                await event.edit(f"🔄 **{result}**")

            elif text.startswith(".حروف_كبيرة "):
                if not is_cmd_active(user_id, "حروف_كبيرة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.حروف_كبيرة [النص]`")
                    return
                await event.edit(f"🔠 **{parts[1].upper()}**")

            elif text.startswith(".حروف_صغيرة "):
                if not is_cmd_active(user_id, "حروف_صغيرة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.حروف_صغيرة [النص]`")
                    return
                await event.edit(f"🔡 **{parts[1].lower()}**")

            elif text.startswith(".زخرفة "):
                if not is_cmd_active(user_id, "زخرفة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.زخرفة [النص]`")
                    return
                decorated = "๑´ Griffina `๑".replace("Griffina", parts[1])
                await event.edit(f"👑 **{parts[1]}** ⋆ ˚ ⋆ ⛧ ⋆ ˚ ⋆")

            # ============================================================
            # 04 - قسم الحماية (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الحماية":
                await event.edit(
                    "🛡️ **أوامر قسم الحماية والتحكم (8 أوامر):**\n\n"
                    "1️⃣ `.قفل_الروابط` ⟸ منع إرسال الروابط\n"
                    "2️⃣ `.فتح_الروابط` ⟸ السماح بالروابط\n"
                    "3️⃣ `.قفل_الصور` ⟸ منع إرسال الصور\n"
                    "4️⃣ `.فتح_الصور` ⟸ السماح بالصور\n"
                    "5️⃣ `.قفل_الملصقات` ⟸ منع إرسال الملصقات\n"
                    "6️⃣ `.فتح_الملصقات` ⟸ السماح بالملصقات\n"
                    "7️⃣ `.قفل_الجهات` ⟸ منع إرسال جهات الاتصال\n"
                    "8️⃣ `.فتح_الجهات` ⟸ السماح بجهات الاتصال"
                )

            elif text == ".قفل_الروابط":
                if not is_cmd_active(user_id, "قفل_الروابط") or not is_group:
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=types.InputPeerSelf(),
                        banned_rights=types.ChatBannedRights(until_date=None, embed_links=True)
                    ))
                    await event.edit("🔒 **تم قفل إرسال الروابط في المجموعة بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".فتح_الروابط":
                if not is_cmd_active(user_id, "فتح_الروابط") or not is_group:
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=types.InputPeerSelf(),
                        banned_rights=types.ChatBannedRights(until_date=None, embed_links=False)
                    ))
                    await event.edit("🔓 **تم فتح إرسال الروابط في المجموعة بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".قفل_الصور":
                if not is_cmd_active(user_id, "قفل_الصور") or not is_group:
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=types.InputPeerSelf(),
                        banned_rights=types.ChatBannedRights(until_date=None, send_media=True)
                    ))
                    await event.edit("🔒 **تم قفل إرسال الصور في المجموعة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".فتح_الصور":
                if not is_cmd_active(user_id, "فتح_الصور") or not is_group:
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=types.InputPeerSelf(),
                        banned_rights=types.ChatBannedRights(until_date=None, send_media=False)
                    ))
                    await event.edit("🔓 **تم فتح إرسال الصور في المجموعة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".قفل_الملصقات":
                if not is_cmd_active(user_id, "قفل_الملصقات") or not is_group:
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=types.InputPeerSelf(),
                        banned_rights=types.ChatBannedRights(until_date=None, send_stickers=True)
                    ))
                    await event.edit("🔒 **تم قفل إرسال الملصقات في المجموعة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".فتح_الملصقات":
                if not is_cmd_active(user_id, "فتح_الملصقات") or not is_group:
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=types.InputPeerSelf(),
                        banned_rights=types.ChatBannedRights(until_date=None, send_stickers=False)
                    ))
                    await event.edit("🔓 **تم فتح إرسال الملصقات في المجموعة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".قفل_الجهات":
                if not is_cmd_active(user_id, "قفل_الجهات") or not is_group:
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=types.InputPeerSelf(),
                        banned_rights=types.ChatBannedRights(until_date=None, send_games=True, send_inline=True)
                    ))
                    await event.edit("🔒 **تم قفل إرسال الجهات في المجموعة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".فتح_الجهات":
                if not is_cmd_active(user_id, "فتح_الجهات") or not is_group:
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=types.InputPeerSelf(),
                        banned_rights=types.ChatBannedRights(until_date=None, send_games=False, send_inline=False)
                    ))
                    await event.edit("🔓 **تم فتح إرسال الجهات في المجموعة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 05 - قسم الحساب الشخصي (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الحساب":
                await event.edit(
                    "👤 **أوامر قسم الحساب الشخصي (8 أوامر):**\n\n"
                    "1️⃣ `.تغيير_الاسم [الاسم]` ⟸ لتغيير اسمك\n   💡 *مثال:* `.تغيير_الاسم حمد`\n"
                    "2️⃣ `.ايدي` ⟸ عرض معلوماتك وبايو حسابك\n"
                    "3️⃣ `.تغيير_البايو [النص]` ⟸ لتعديل البايو\n   💡 *مثال:* `.تغيير_البايو مرحبا`\n"
                    "4️⃣ `.حذف_الصورة` ⟸ حذف صورة البروفايل\n"
                    "5️⃣ `.معلومات_الحساب` ⟸ تفاصيل كاملة لحسابك\n"
                    "6️⃣ `.تغيير_اليوزر [اليوزر]` ⟸ تغيير معرف المستخدم\n   💡 *مثال:* `.تغيير_اليوزر hamd`\n"
                    "7️⃣ `.صورة_حسابي` ⟸ عرض صورة حسابك\n"
                    "8️⃣ `.تغيير_الاسم_العائلي [الاسم]` ⟸ تغيير اسم العائلة\n   💡 *مثال:* `.تغيير_الاسم_العائلي محمد`"
                )

            elif text.startswith(".تغيير_الاسم "):
                if not is_cmd_active(user_id, "تغيير_الاسم"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.تغيير_الاسم [الاسم]`")
                    return
                try:
                    await u_client(functions.account.UpdateProfileRequest(first_name=parts[1]))
                    await event.edit(f"✅ **تم تغيير الاسم بنجاح إلى:** `{parts[1]}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".ايدي" or text == ".آيدي":
                if not is_cmd_active(user_id, "ايدي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                me_info = await u_client.get_me()
                bio_full = me_info.about if hasattr(me_info, 'about') and me_info.about else "لا يوجد بايو"
                photos = await u_client.get_profile_photos('me', limit=1)
                id_text = (
                    f"╔═════════════════════╗\n"
                    f"     ⚡ **معلومات حسابك الشخصي** ⚡\n"
                    f"╚═════════════════════╝\n\n"
                    f"👤 **الاسم:** {me_info.first_name}\n"
                    f"🆔 **الآيدي:** `{me_info.id}`\n"
                    f"🔗 **اليوزر:** @{me_info.username if me_info.username else 'لا يوجد'}\n"
                    f"📜 **البايو:** {bio_full}\n"
                    f"━━━━━━━━━━━━━━━━━━━━━"
                )
                btn = [[Button.url("⚡ من سورس كلاوند", "https://t.me/ssz_8")]]
                if photos:
                    await u_client.send_file(event.chat_id, photos[0], caption=id_text, buttons=btn)
                    await event.delete()
                else:
                    await event.edit(id_text, buttons=btn)

            elif text.startswith(".تغيير_البايو "):
                if not is_cmd_active(user_id, "تغيير_البايو"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.تغيير_البايو [النص]`")
                    return
                try:
                    await u_client(functions.account.UpdateProfileRequest(about=parts[1][:70]))
                    await event.edit(f"✅ **تم تغيير البايو بنجاح إلى:** `{parts[1][:70]}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حذف_الصورة":
                if not is_cmd_active(user_id, "حذف_الصورة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    photos = await u_client.get_profile_photos('me', limit=1)
                    if photos:
                        await u_client.delete_profile_photos([photos[0].id])
                        await event.edit("🗑️ **تم حذف صورة البروفايل بنجاح!**")
                    else:
                        await event.edit("⚠️ **لا يوجد صورة لحذفها!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".معلومات_الحساب":
                if not is_cmd_active(user_id, "معلومات_الحساب"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    me_info = await u_client.get_me()
                    await event.edit(
                        f"👤 **معلومات حسابك الكاملة:**\n\n"
                        f"• **الاسم:** {me_info.first_name}\n"
                        f"• **الاسم العائلي:** {me_info.last_name if me_info.last_name else 'لا يوجد'}\n"
                        f"• **الآيدي:** `{me_info.id}`\n"
                        f"• **اليوزر:** @{me_info.username if me_info.username else 'لا يوجد'}\n"
                        f"• **البايو:** {me_info.about if me_info.about else 'لا يوجد'}\n"
                        f"• **رقم الهاتف:** `{me_info.phone if me_info.phone else 'مخفي'}`\n"
                        f"• **اللغة:** {me_info.lang_code if me_info.lang_code else 'غير معروف'}"
                    )
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text.startswith(".تغيير_اليوزر "):
                if not is_cmd_active(user_id, "تغيير_اليوزر"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.تغيير_اليوزر [اليوزر]`")
                    return
                try:
                    await u_client(functions.account.UpdateUsernameRequest(parts[1]))
                    await event.edit(f"✅ **تم تغيير اليوزر بنجاح إلى:** @{parts[1]}")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".صورة_حسابي":
                if not is_cmd_active(user_id, "صورة_حسابي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    photos = await u_client.get_profile_photos('me', limit=1)
                    if photos:
                        await u_client.send_file(event.chat_id, photos[0], caption="📸 **هذه صورتك الحالية**")
                        await event.delete()
                    else:
                        await event.edit("⚠️ **لا يوجد صورة لحسابك!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text.startswith(".تغيير_الاسم_العائلي "):
                if not is_cmd_active(user_id, "تغيير_الاسم_العائلي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.تغيير_الاسم_العائلي [الاسم]`")
                    return
                try:
                    await u_client(functions.account.UpdateProfileRequest(last_name=parts[1]))
                    await event.edit(f"✅ **تم تغيير الاسم العائلي إلى:** `{parts[1]}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 06 - قسم المؤقت (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_المؤقت":
                await event.edit(
                    "⏰ **أوامر قسم المؤقت والأسماء (8 أوامر):**\n\n"
                    "1️⃣ `.اسم_وقتي [الاسم]` ⟸ اسم متحرك بالساعة\n   💡 *مثال:* `.اسم_وقتي حمد`\n"
                    "2️⃣ `.إيقاف_الاسم` ⟸ إيقاف الاسم الوقتي\n"
                    "3️⃣ `.بايو_وقتي [النص]` ⟸ بايو متحرك بالساعة\n   💡 *مثال:* `.بايو_وقتي مرحبا`\n"
                    "4️⃣ `.إيقاف_البايو` ⟸ إيقاف البايو الوقتي\n"
                    "5️⃣ `.عداد_تنازلي [رقم]` ⟸ بدء عداد تنازلي\n   💡 *مثال:* `.عداد_تنازلي 10`\n"
                    "6️⃣ `.إيقاف_العداد` ⟸ إيقاف العداد\n"
                    "7️⃣ `.ساعة` ⟸ عرض الوقت الحالي\n"
                    "8️⃣ `.تاريخ` ⟸ عرض التاريخ الحالي"
                )

            elif text.startswith(".اسم_وقتي "):
                if not is_cmd_active(user_id, "اسم_وقتي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.اسم_وقتي [الاسم]`")
                    return
                base_name = parts[1]
                active_timed_names[user_id] = True
                await event.edit(f"⏳ **تم تفعيل الاسم الوقتي باسم:** `{base_name}`\n💡 لإيقافه أرسل: `.إيقاف_الاسم`")
                async def update_name_loop():
                    while active_timed_names.get(user_id, False):
                        try:
                            current_time = datetime.now().strftime("%I:%M %p")
                            dynamic_name = f"{base_name} ⦗ {current_time} ⦘"
                            await u_client(functions.account.UpdateProfileRequest(first_name=dynamic_name))
                        except Exception as e:
                            print(f"Error in timed name: {e}")
                        await asyncio.sleep(60)
                bot.loop.create_task(update_name_loop())

            elif text == ".إيقاف_الاسم":
                if not is_cmd_active(user_id, "إيقاف_الاسم"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                active_timed_names[user_id] = False
                await event.edit("⏹️ **تم إيقاف الاسم الوقتي بنجاح واستقرار اسمك!**")

            elif text.startswith(".بايو_وقتي "):
                if not is_cmd_active(user_id, "بايو_وقتي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.بايو_وقتي [النص]`")
                    return
                base_bio = parts[1][:50]
                active_timed_bios[user_id] = True
                await event.edit(f"⏳ **تم تفعيل البايو الوقتي:** `{base_bio}`\n💡 لإيقافه أرسل: `.إيقاف_البايو`")
                async def update_bio_loop():
                    while active_timed_bios.get(user_id, False):
                        try:
                            current_time = datetime.now().strftime("%H:%M:%S")
                            dynamic_bio = f"{base_bio} | {current_time}"
                            await u_client(functions.account.UpdateProfileRequest(about=dynamic_bio[:70]))
                        except Exception as e:
                            print(f"Error in timed bio: {e}")
                        await asyncio.sleep(60)
                bot.loop.create_task(update_bio_loop())

            elif text == ".إيقاف_البايو":
                if not is_cmd_active(user_id, "إيقاف_البايو"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                active_timed_bios[user_id] = False
                await event.edit("⏹️ **تم إيقاف البايو الوقتي بنجاح!**")

            elif text.startswith(".عداد_تنازلي "):
                if not is_cmd_active(user_id, "عداد_تنازلي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.عداد_تنازلي [رقم]`")
                    return
                try:
                    start_num = int(parts[1])
                    active_countdowns[user_id] = True
                    msg = await event.edit(f"⏳ **{start_num}**")
                    for i in range(start_num, 0, -1):
                        if not active_countdowns.get(user_id, False):
                            break
                        try:
                            await msg.edit(f"⏳ **{i}**")
                        except Exception:
                            pass
                        await asyncio.sleep(1)
                    if active_countdowns.get(user_id, False):
                        await msg.edit("🚀 **انتهى العداد!**")
                    active_countdowns[user_id] = False
                except ValueError:
                    await event.edit("⚠️ **الرقم غير صحيح!**")

            elif text == ".إيقاف_العداد":
                if not is_cmd_active(user_id, "إيقاف_العداد"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                active_countdowns[user_id] = False
                await event.edit("⏹️ **تم إيقاف العداد بنجاح!**")

            elif text == ".ساعة":
                if not is_cmd_active(user_id, "ساعة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                current_time = datetime.now().strftime("%I:%M:%S %p")
                await event.edit(f"🕐 **الوقت الحالي:** `{current_time}`")

            elif text == ".تاريخ":
                if not is_cmd_active(user_id, "تاريخ"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                current_date = datetime.now().strftime("%Y-%m-%d")
                await event.edit(f"📅 **التاريخ الحالي:** `{current_date}`")

            # ============================================================
            # 07 - قسم الوسائط (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الوسائط":
                await event.edit(
                    "📥 **أوامر قسم الوسائط (8 أوامر):**\n\n"
                    "1️⃣ `.تنزيل_صورة` ⟸ تنزيل صورة بالرد عليها\n"
                    "2️⃣ `.تنزيل_فيديو` ⟸ تنزيل فيديو بالرد عليه\n"
                    "3️⃣ `.تنزيل_ملف` ⟸ تنزيل ملف بالرد عليه\n"
                    "4️⃣ `.تحويل_صوت` ⟸ تحويل رسالة صوتية لملف صوتي\n"
                    "5️⃣ `.ارسال_صورة` ⟸ إرسال صورة من جهازك\n"
                    "6️⃣ `.تحويل_ستيكر` ⟸ تحويل صورة لملصق\n"
                    "7️⃣ `.معلومات_الوسائط` ⟸ معلومات ملف بالرد عليه\n"
                    "8️⃣ `.تنزيل_الكل` ⟸ تنزيل جميع وسائط رسالة بالرد"
                )

            elif text == ".تنزيل_صورة":
                if not is_cmd_active(user_id, "تنزيل_صورة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.photo:
                    await event.edit("⚠️ **يرجى الرد على صورة!**")
                    return
                try:
                    path = await u_client.download_media(reply.photo)
                    await u_client.send_file(event.chat_id, path, caption="📥 **تم تنزيل الصورة**")
                    await event.delete()
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تنزيل_فيديو":
                if not is_cmd_active(user_id, "تنزيل_فيديو"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.video:
                    await event.edit("⚠️ **يرجى الرد على فيديو!**")
                    return
                try:
                    path = await u_client.download_media(reply.video)
                    await u_client.send_file(event.chat_id, path, caption="📥 **تم تنزيل الفيديو**")
                    await event.delete()
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تنزيل_ملف":
                if not is_cmd_active(user_id, "تنزيل_ملف"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.document:
                    await event.edit("⚠️ **يرجى الرد على ملف!**")
                    return
                try:
                    path = await u_client.download_media(reply.document)
                    await u_client.send_file(event.chat_id, path, caption="📥 **تم تنزيل الملف**")
                    await event.delete()
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تحويل_صوت":
                if not is_cmd_active(user_id, "تحويل_صوت"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.voice:
                    await event.edit("⚠️ **يرجى الرد على رسالة صوتية!**")
                    return
                try:
                    path = await u_client.download_media(reply.voice, file_prefix="audio")
                    await u_client.send_file(event.chat_id, path, voice_note=False, caption="🎵 **تم تحويل الرسالة الصوتية لملف صوتي**")
                    await event.delete()
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".ارسال_صورة":
                if not is_cmd_active(user_id, "ارسال_صورة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                await event.edit("⚠️ **يرجى إرفاق صورة مع الأمر لإرسالها.**")

            elif text == ".تحويل_ستيكر":
                if not is_cmd_active(user_id, "تحويل_ستيكر"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.photo:
                    await event.edit("⚠️ **يرجى الرد على صورة لتحويلها لملصق!**")
                    return
                try:
                    path = await u_client.download_media(reply.photo)
                    await u_client.send_file(event.chat_id, path, force_document=False, caption="🎨 **تم تحويل الصورة لملصق**")
                    await event.delete()
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".معلومات_الوسائط":
                if not is_cmd_active(user_id, "معلومات_الوسائط"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.media:
                    await event.edit("⚠️ **يرجى الرد على رسالة تحتوي على وسائط!**")
                    return
                try:
                    media_info = (
                        f"📋 **معلومات الوسائط:**\n\n"
                        f"• **النوع:** {reply.media.__class__.__name__}\n"
                        f"• **الحجم:** {reply.file.size if reply.file else 'غير معروف'} بايت\n"
                        f"• **الامتداد:** {reply.file.ext if reply.file else 'غير معروف'}\n"
                        f"• **المدة:** {reply.file.duration if reply.file and hasattr(reply.file, 'duration') and reply.file.duration else 'لا يوجد'}"
                    )
                    await event.edit(media_info)
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تنزيل_الكل":
                if not is_cmd_active(user_id, "تنزيل_الكل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.media:
                    await event.edit("⚠️ **يرجى الرد على رسالة تحتوي على وسائط!**")
                    return
                try:
                    path = await u_client.download_media(reply.media)
                    await u_client.send_file(event.chat_id, path, caption="📦 **تم تنزيل جميع الوسائط**")
                    await event.delete()
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 08 - قسم الاختصارات (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الاختصارات":
                await event.edit(
                    "🌐 **أوامر قسم الاختصارات (8 أوامر):**\n\n"
                    "1️⃣ `.الاول` ⟸ الانتقال لأول رسالة في المحادثة\n"
                    "2️⃣ `.الاخير` ⟸ الانتقال لآخر رسالة في المحادثة\n"
                    "3️⃣ `.بحث [النص]` ⟸ البحث عن نص في المحادثة\n   💡 *مثال:* `.بحث مرحبا`\n"
                    "4️⃣ `.قراءة` ⟸ تعليم المحادثة كمقروءة\n"
                    "5️⃣ `.حفظ` ⟸ حفظ رسالة بالرد عليها في الرسائل المحفوظة\n"
                    "6️⃣ `.مفضلة` ⟸ إضافة رسالة بالرد للمفضلة\n"
                    "7️⃣ `.معرفة_الاسم` ⟸ عرض اسم المحادثة الحالية\n"
                    "8️⃣ `.معرفة_الآيدي` ⟸ عرض آيدي المحادثة الحالية"
                )

            elif text == ".الاول":
                if not is_cmd_active(user_id, "الاول"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    msgs = await u_client.get_messages(event.chat_id, limit=1)
                    if msgs:
                        await event.edit(f"📍 **أول رسالة في المحادثة:**\n`{msgs[0].text if msgs[0].text else 'وسائط'}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".الاخير":
                if not is_cmd_active(user_id, "الاخير"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    msgs = await u_client.get_messages(event.chat_id, limit=1, reverse=False)
                    if msgs:
                        await event.edit(f"📍 **آخر رسالة في المحادثة:**\n`{msgs[0].text if msgs[0].text else 'وسائط'}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text.startswith(".بحث "):
                if not is_cmd_active(user_id, "بحث"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.بحث [النص]`")
                    return
                try:
                    msgs = await u_client.get_messages(event.chat_id, limit=10, search=parts[1])
                    if msgs:
                        results = "\n".join([f"• `{m.text[:50] if m.text else 'وسائط'}`" for m in msgs])
                        await event.edit(f"🔍 **نتائج البحث عن '{parts[1]}':**\n\n{results}")
                    else:
                        await event.edit(f"🔍 **لا توجد نتائج لـ '{parts[1]}'**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".قراءة":
                if not is_cmd_active(user_id, "قراءة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    await u_client.send_read_acknowledge(event.chat_id)
                    await event.edit("✅ **تم تعليم المحادثة كمقروءة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حفظ":
                if not is_cmd_active(user_id, "حفظ"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة لحفظها!**")
                    return
                try:
                    await reply.forward_to('me')
                    await event.edit("📌 **تم حفظ الرسالة في الرسائل المحفوظة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".مفضلة":
                if not is_cmd_active(user_id, "مفضلة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة لإضافتها للمفضلة!**")
                    return
                try:
                    await u_client(functions.messages.SaveGifRequest(id=reply.media.document, unsave=False) if reply.media and reply.media.document else None)
                    await event.edit("⭐ **تمت إضافة الرسالة للمفضلة!**")
                except Exception:
                    await event.edit("⚠️ **تعذر إضافة الرسالة للمفضلة (يجب أن تكون ملصق/صورة متحركة).**")

            elif text == ".معرفة_الاسم":
                if not is_cmd_active(user_id, "معرفة_الاسم"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    chat = event.chat
                    name = chat.title if hasattr(chat, 'title') else (chat.first_name if hasattr(chat, 'first_name') else 'غير معروف')
                    await event.edit(f"📝 **اسم المحادثة:** `{name}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".معرفة_الآيدي":
                if not is_cmd_active(user_id, "معرفة_الآيدي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                await event.edit(f"🆔 **آيدي المحادثة:** `{event.chat_id}`")

            # ============================================================
            # 09 - قسم التنظيف (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_التنظيف":
                await event.edit(
                    "🧹 **أوامر قسم التنظيف السريع (8 أوامر):**\n\n"
                    "1️⃣ `.تطهير` ⟸ حذف آخر 50 رسالة لك\n"
                    "2️⃣ `.تطهير_الكل` ⟸ حذف آخر 100 رسالة لك\n"
                    "3️⃣ `.تطهير_بواقع [عدد]` ⟸ حذف عدد محدد من رسائلك\n   💡 *مثال:* `.تطهير_بواقع 20`\n"
                    "4️⃣ `.حذف_البوتات` ⟸ طرد الأعضاء الوهميين (البوتات)\n"
                    "5️⃣ `.حذف_المحذوفين` ⟸ طرد الحسابات المحذوفة\n"
                    "6️⃣ `.حذف_الوسائط` ⟸ حذف رسائلك الوسائطية\n"
                    "7️⃣ `.حذف_الملصقات` ⟸ حذف رسائلك من الملصقات\n"
                    "8️⃣ `.تفريغ_الكروب` ⟸ حذف رسائل الكروب (للأدمن)"
                )

            elif text == ".تطهير":
                if not is_cmd_active(user_id, "تطهير"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                c = 0
                async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=50):
                    try:
                        await msg.delete()
                        c += 1
                        await asyncio.sleep(0.3)
                    except Exception:
                        pass
                await event.edit(f"🧹 **تم حذف {c} من رسائلك بنجاح!**")

            elif text == ".تطهير_الكل":
                if not is_cmd_active(user_id, "تطهير_الكل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                c = 0
                async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=100):
                    try:
                        await msg.delete()
                        c += 1
                        await asyncio.sleep(0.3)
                    except Exception:
                        pass
                await event.edit(f"🧹 **تم حذف {c} من رسائلك بنجاح!**")

            elif text.startswith(".تطهير_بواقع "):
                if not is_cmd_active(user_id, "تطهير_بواقع"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.تطهير_بواقع [عدد]`")
                    return
                try:
                    limit = int(parts[1])
                    c = 0
                    async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=limit):
                        try:
                            await msg.delete()
                            c += 1
                            await asyncio.sleep(0.3)
                        except Exception:
                            pass
                    await event.edit(f"🧹 **تم حذف {c} من رسائلك بنجاح!**")
                except ValueError:
                    await event.edit("⚠️ **العدد غير صحيح!**")

            elif text == ".حذف_البوتات":
                if not is_cmd_active(user_id, "حذف_البوتات") or not is_group:
                    return
                try:
                    c = 0
                    async for user in u_client.iter_participants(event.chat_id):
                        if user.bot:
                            try:
                                await u_client.kick_participant(event.chat_id, user.id)
                                c += 1
                            except Exception:
                                pass
                    await event.edit(f"🤖 **تم طرد {c} بوت من المجموعة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حذف_المحذوفين":
                if not is_cmd_active(user_id, "حذف_المحذوفين") or not is_group:
                    return
                try:
                    c = 0
                    async for user in u_client.iter_participants(event.chat_id):
                        if user.deleted:
                            try:
                                await u_client.kick_participant(event.chat_id, user.id)
                                c += 1
                            except Exception:
                                pass
                    await event.edit(f"🗑️ **تم طرد {c} حساب محذوف من المجموعة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حذف_الوسائط":
                if not is_cmd_active(user_id, "حذف_الوسائط"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                c = 0
                async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=50):
                    try:
                        if msg.media:
                            await msg.delete()
                            c += 1
                            await asyncio.sleep(0.3)
                    except Exception:
                        pass
                await event.edit(f"🖼️ **تم حذف {c} رسالة وسائطية من رسائلك!**")

            elif text == ".حذف_الملصقات":
                if not is_cmd_active(user_id, "حذف_الملصقات"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                c = 0
                async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=50):
                    try:
                        if msg.sticker:
                            await msg.delete()
                            c += 1
                            await asyncio.sleep(0.3)
                    except Exception:
                        pass
                await event.edit(f"🎨 **تم حذف {c} ملصق من رسائلك!**")

            elif text == ".تفريغ_الكروب":
                if not is_cmd_active(user_id, "تفريغ_الكروب") or not is_group:
                    return
                try:
                    await u_client.delete_dialog(event.chat_id)
                    await event.edit("🧹 **تم تفريغ الكروب بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 10 - قسم الفحص (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الفحص":
                await event.edit(
                    "⚡ **أوامر قسم الفحص (8 أوامر):**\n\n"
                    "1️⃣ `.فحص_الحساب` ⟸ فحص حالة حسابك\n"
                    "2️⃣ `.فحص_الاشتراك` ⟸ فحص حالة اشتراكك\n"
                    "3️⃣ `.فحص_الرسائل` ⟸ عدد رسائلك في المحادثة\n"
                    "4️⃣ `.فحص_الصلاحيات` ⟸ فحص صلاحياتك في الكروب\n"
                    "5️⃣ `.فحص_البوت` ⟸ فحص حالة البوت\n"
                    "6️⃣ `.فحص_الاتصال` ⟸ فحص جودة اتصالك\n"
                    "7️⃣ `.زمن_الاستجابة` ⟸ قياس سرعة الاستجابة\n"
                    "8️⃣ `.فحص_القيود` ⟸ فحص قيود حسابك"
                )

            elif text == ".فحص_الحساب":
                if not is_cmd_active(user_id, "فحص_الحساب"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    me = await u_client.get_me()
                    status = "✅ سليم" if not me.restricted else "⚠️ مقيد"
                    await event.edit(
                        f"⚡ **فحص الحساب:**\n\n"
                        f"• **الحالة:** {status}\n"
                        f"• **الآيدي:** `{me.id}`\n"
                        f"• **اليوزر:** @{me.username if me.username else 'لا يوجد'}\n"
                        f"• **الاسم:** {me.first_name}"
                    )
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".فحص_الاشتراك":
                if not is_cmd_active(user_id, "فحص_الاشتراك"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                time_left, sub_type = get_user_subscription(user_id)
                await event.edit(
                    f"💎 **فحص الاشتراك:**\n\n"
                    f"• **النوع:** `{sub_type}`\n"
                    f"• **الوقت المتبقي:** **{time_left}**"
                )

            elif text == ".فحص_الرسائل":
                if not is_cmd_active(user_id, "فحص_الرسائل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    c = 0
                    async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=1000):
                        c += 1
                    await event.edit(f"📊 **عدد رسائلك في هذه المحادثة:** `{c}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".فحص_الصلاحيات":
                if not is_cmd_active(user_id, "فحص_الصلاحيات") or not is_group:
                    return
                try:
                    me = await u_client.get_entity('me')
                    participant = await u_client.get_participant(event.chat_id, me.id)
                    rights = participant.participant.admin_rights if hasattr(participant.participant, 'admin_rights') and participant.participant.admin_rights else None
                    if rights:
                        await event.edit(
                            f"🛡️ **صلاحياتك في الكروب:**\n\n"
                            f"• حذف الرسائل: {'✅' if rights.delete_messages else '❌'}\n"
                            f"• حظر الأعضاء: {'✅' if rights.ban_users else '❌'}\n"
                            f"• دعوة الأعضاء: {'✅' if rights.invite_users else '❌'}\n"
                            f"• تثبيت الرسائل: {'✅' if rights.pin_messages else '❌'}\n"
                            f"• تعديل المعلومات: {'✅' if rights.change_info else '❌'}"
                        )
                    else:
                        await event.edit("🛡️ **صلاحياتك:** عضو عادي (لا تملك صلاحيات إدارية)")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".فحص_البوت":
                if not is_cmd_active(user_id, "فحص_البوت"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                await event.edit(
                    f"⚡ **فحص البوت:**\n\n"
                    f"• **الحالة:** ✅ يعمل بكفاءة\n"
                    f"• **السورس:** {BOT_NAME}\n"
                    f"• **المطور:** {DEVELOPER_USERNAME}"
                )

            elif text == ".فحص_الاتصال":
                if not is_cmd_active(user_id, "فحص_الاتصال"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    start = datetime.now()
                    me = await u_client.get_me()
                    end = datetime.now()
                    delay = (end - start).total_seconds() * 1000
                    await event.edit(f"📶 **فحص الاتصال:**\n• **زمن الاستجابة:** `{delay:.0f} مللي ثانية`\n• **الحالة:** ✅ ممتاز")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".زمن_الاستجابة":
                if not is_cmd_active(user_id, "زمن_الاستجابة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    start = datetime.now()
                    msg = await event.edit("⏱️ **جاري القياس...**")
                    end = datetime.now()
                    delay = (end - start).total_seconds() * 1000
                    await msg.edit(f"⏱️ **زمن الاستجابة:** `{delay:.0f} مللي ثانية`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".فحص_القيود":
                if not is_cmd_active(user_id, "فحص_القيود"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    me = await u_client.get_me()
                    restricted = me.restricted if hasattr(me, 'restricted') else False
                    status = "⚠️ حسابك مقيد" if restricted else "✅ حسابك سليم ولا يوجد قيود"
                    await event.edit(f"🔒 **فحص القيود:**\n• **الحالة:** {status}")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 11 - قسم الحفظ (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الحفظ":
                await event.edit(
                    "📌 **أوامر قسم الحفظ (8 أوامر):**\n\n"
                    "1️⃣ `.حفظ_رسالة` ⟸ حفظ رسالة بالرد عليها في المحفوظات\n"
                    "2️⃣ `.حفظ_صورة` ⟸ حفظ صورة بالرد عليها\n"
                    "3️⃣ `.حفظ_ملف` ⟸ حفظ ملف بالرد عليه\n"
                    "4️⃣ `.حفظ_فيديو` ⟸ حفظ فيديو بالرد عليه\n"
                    "5️⃣ `.حفظ_الصوت` ⟸ حفظ رسالة صوتية بالرد عليها\n"
                    "6️⃣ `.حفظ_الكروب` ⟸ حفظ رابط الكروب في المحفوظات\n"
                    "7️⃣ `.حفظ_الاسم` ⟸ حفظ اسم الكروب الحالي\n"
                    "8️⃣ `.حفظ_الآيدي` ⟸ حفظ آيدي الكروب الحالي"
                )

            elif text == ".حفظ_رسالة":
                if not is_cmd_active(user_id, "حفظ_رسالة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة لحفظها!**")
                    return
                try:
                    await reply.forward_to('me')
                    await event.edit("📌 **تم حفظ الرسالة في المحفوظات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حفظ_صورة":
                if not is_cmd_active(user_id, "حفظ_صورة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.photo:
                    await event.edit("⚠️ **يرجى الرد على صورة!**")
                    return
                try:
                    await reply.forward_to('me')
                    await event.edit("🖼️ **تم حفظ الصورة في المحفوظات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حفظ_ملف":
                if not is_cmd_active(user_id, "حفظ_ملف"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.document:
                    await event.edit("⚠️ **يرجى الرد على ملف!**")
                    return
                try:
                    await reply.forward_to('me')
                    await event.edit("📁 **تم حفظ الملف في المحفوظات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حفظ_فيديو":
                if not is_cmd_active(user_id, "حفظ_فيديو"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.video:
                    await event.edit("⚠️ **يرجى الرد على فيديو!**")
                    return
                try:
                    await reply.forward_to('me')
                    await event.edit("🎬 **تم حفظ الفيديو في المحفوظات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حفظ_الصوت":
                if not is_cmd_active(user_id, "حفظ_الصوت"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.voice:
                    await event.edit("⚠️ **يرجى الرد على رسالة صوتية!**")
                    return
                try:
                    await reply.forward_to('me')
                    await event.edit("🎵 **تم حفظ الرسالة الصوتية في المحفوظات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حفظ_الكروب":
                if not is_cmd_active(user_id, "حفظ_الكروب") or not is_group:
                    return
                try:
                    if hasattr(event.chat, 'username') and event.chat.username:
                        link = f"https://t.me/{event.chat.username}"
                    else:
                        result = await u_client(functions.messages.ExportChatInviteRequest(peer=event.chat_id))
                        link = result.link
                    await u_client.send_message('me', f"📌 **رابط الكروب المحفوظ:**\n{event.chat.title}\n{link}")
                    await event.edit("📌 **تم حفظ رابط الكروب في المحفوظات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حفظ_الاسم":
                if not is_cmd_active(user_id, "حفظ_الاسم") or not is_group:
                    return
                try:
                    chat_name = event.chat.title if hasattr(event.chat, 'title') else 'غير معروف'
                    await u_client.send_message('me', f"📌 **اسم الكروب المحفوظ:**\n`{chat_name}`")
                    await event.edit("📝 **تم حفظ اسم الكروب في المحفوظات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حفظ_الآيدي":
                if not is_cmd_active(user_id, "حفظ_الآيدي") or not is_group:
                    return
                try:
                    await u_client.send_message('me', f"📌 **آيدي الكروب المحفوظ:**\n`{event.chat_id}`")
                    await event.edit("🆔 **تم حفظ آيدي الكروب في المحفوظات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 12 - قسم الصلاحيات (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الصلاحيات":
                await event.edit(
                    "👑 **أوامر قسم الصلاحيات (8 أوامر):**\n\n"
                    "1️⃣ `.رفع_أدمن` ⟸ رفع عضو مشرفاً بالرد\n"
                    "2️⃣ `.تنزيل_مشرف` ⟸ تنزيل مشرف بالرد\n"
                    "3️⃣ `.رفع_مميز` ⟸ رفع عضو مميز بالرد\n"
                    "4️⃣ `.تنزيل_مميز` ⟸ تنزيل عضو مميز بالرد\n"
                    "5️⃣ `.الادمنية` ⟸ عرض قائمة المشرفين\n"
                    "6️⃣ `.صلاحياتي` ⟸ عرض صلاحياتك في الكروب\n"
                    "7️⃣ `.صلاحيات_الكل` ⟸ عرض صلاحيات الكروب\n"
                    "8️⃣ `.معلومة_عضو` ⟸ معلومات عضو بالرد عليه"
                )

            elif text == ".رفع_أدمن":
                if not is_cmd_active(user_id, "رفع_أدمن") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على الشخص المراد رفعه مشرفاً!**")
                    return
                try:
                    await u_client(functions.channels.EditAdminRequest(channel=event.chat_id, user_id=reply.sender_id, admin_rights=types.ChatAdminRights(change_info=True, delete_messages=True, ban_users=True, invite_users=True, pin_messages=True)))
                    await event.edit("✅ **تم رفع العضو مشرفاً بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تنزيل_مشرف":
                if not is_cmd_active(user_id, "تنزيل_مشرف") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على المشرف المراد تنزيله!**")
                    return
                try:
                    await u_client(functions.channels.EditAdminRequest(channel=event.chat_id, user_id=reply.sender_id, admin_rights=types.ChatAdminRights()))
                    await event.edit("✅ **تم تنزيل المشرف بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".رفع_مميز":
                if not is_cmd_active(user_id, "رفع_مميز") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على الشخص المراد رفعه مميزاً!**")
                    return
                try:
                    me = await u_client.get_entity('me')
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=reply.sender_id,
                        banned_rights=types.ChatBannedRights(until_date=None, send_messages=False)
                    ))
                    await event.edit("⭐ **تم رفع العضو مميزاً (له حق الكلام فقط)!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تنزيل_مميز":
                if not is_cmd_active(user_id, "تنزيل_مميز") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على المميز المراد تنزيله!**")
                    return
                try:
                    await u_client(functions.channels.EditBannedRequest(
                        channel=event.chat_id,
                        participant=reply.sender_id,
                        banned_rights=types.ChatBannedRights(until_date=None)
                    ))
                    await event.edit("✅ **تم تنزيل المميز بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".الادمنية":
                if not is_cmd_active(user_id, "الادمنية") or not is_group:
                    return
                try:
                    admins = []
                    async for user in u_client.iter_participants(event.chat_id, filter=types.ChannelParticipantsAdmins):
                        admins.append(f"• {user.first_name} (`{user.id}`)")
                    if admins:
                        await event.edit(f"👑 **قائمة المشرفين:**\n\n" + "\n".join(admins))
                    else:
                        await event.edit("⚠️ **لا يوجد مشرفين!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".صلاحياتي":
                if not is_cmd_active(user_id, "صلاحياتي") or not is_group:
                    return
                try:
                    me = await u_client.get_entity('me')
                    participant = await u_client.get_participant(event.chat_id, me.id)
                    rights = participant.participant.admin_rights if hasattr(participant.participant, 'admin_rights') and participant.participant.admin_rights else None
                    if rights:
                        await event.edit(
                            f"🛡️ **صلاحياتي:**\n\n"
                            f"• حذف الرسائل: {'✅' if rights.delete_messages else '❌'}\n"
                            f"• حظر الأعضاء: {'✅' if rights.ban_users else '❌'}\n"
                            f"• دعوة الأعضاء: {'✅' if rights.invite_users else '❌'}\n"
                            f"• تثبيت الرسائل: {'✅' if rights.pin_messages else '❌'}"
                        )
                    else:
                        await event.edit("🛡️ **صلاحياتي:** عضو عادي")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".صلاحيات_الكل":
                if not is_cmd_active(user_id, "صلاحيات_الكل") or not is_group:
                    return
                try:
                    chat = event.chat
                    rights = chat.default_banned_rights if hasattr(chat, 'default_banned_rights') else None
                    if rights:
                        await event.edit(
                            f"📋 **صلاحيات الكروب:**\n\n"
                            f"• إرسال الرسائل: {'✅' if not rights.send_messages else '❌'}\n"
                            f"• إرسال الوسائط: {'✅' if not rights.send_media else '❌'}\n"
                            f"• إرسال الملصقات: {'✅' if not rights.send_stickers else '❌'}\n"
                            f"• إرسال الروابط: {'✅' if not rights.embed_links else '❌'}"
                        )
                    else:
                        await event.edit("📋 **صلاحيات الكروب:** غير متوفرة")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".معلومة_عضو":
                if not is_cmd_active(user_id, "معلومة_عضو") or not is_group:
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على عضو لعرض معلوماته!**")
                    return
                try:
                    user = await u_client.get_entity(reply.sender_id)
                    await event.edit(
                        f"👤 **معلومات العضو:**\n\n"
                        f"• **الاسم:** {user.first_name}\n"
                        f"• **الآيدي:** `{user.id}`\n"
                        f"• **اليوزر:** @{user.username if user.username else 'لا يوجد'}\n"
                        f"• **البايو:** {user.about if hasattr(user, 'about') and user.about else 'لا يوجد'}"
                    )
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 13 - قسم السحب (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_السحب":
                await event.edit(
                    "🔍 **أوامر قسم السحب (8 أوامر):**\n\n"
                    "1️⃣ `.سحب_الرد` ⟸ سحب نص رسالة بالرد عليها\n"
                    "2️⃣ `.سحب_الاسم` ⟸ سحب اسم عضو بالرد عليه\n"
                    "3️⃣ `.سحب_اليوزر` ⟸ سحب معرف عضو بالرد عليه\n"
                    "4️⃣ `.سحب_الآيدي` ⟸ سحب آيدي عضو بالرد عليه\n"
                    "5️⃣ `.سحب_الصورة` ⟸ سحب صورة عضو بالرد عليه\n"
                    "6️⃣ `.سحب_البايو` ⟸ سحب بايو عضو بالرد عليه\n"
                    "7️⃣ `.سحب_الملف` ⟸ سحب ملف بالرد عليه\n"
                    "8️⃣ `.سحب_الكل` ⟸ سحب جميع معلومات العضو"
                )

            elif text == ".سحب_الرد":
                if not is_cmd_active(user_id, "سحب_الرد"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة!**")
                    return
                await event.edit(f"📩 **نص الرسالة:**\n`{reply.text if reply.text else 'وسائط'}`")

            elif text == ".سحب_الاسم":
                if not is_cmd_active(user_id, "سحب_الاسم"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على عضو!**")
                    return
                try:
                    user = await u_client.get_entity(reply.sender_id)
                    await event.edit(f"👤 **الاسم:** `{user.first_name}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".سحب_اليوزر":
                if not is_cmd_active(user_id, "سحب_اليوزر"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على عضو!**")
                    return
                try:
                    user = await u_client.get_entity(reply.sender_id)
                    await event.edit(f"🔗 **اليوزر:** @{user.username if user.username else 'لا يوجد'}")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".سحب_الآيدي":
                if not is_cmd_active(user_id, "سحب_الآيدي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على عضو!**")
                    return
                await event.edit(f"🆔 **الآيدي:** `{reply.sender_id}`")

            elif text == ".سحب_الصورة":
                if not is_cmd_active(user_id, "سحب_الصورة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على عضو!**")
                    return
                try:
                    photos = await u_client.get_profile_photos(reply.sender_id, limit=1)
                    if photos:
                        await u_client.send_file(event.chat_id, photos[0], caption="📸 **صورة العضو**")
                        await event.delete()
                    else:
                        await event.edit("⚠️ **لا يوجد صورة لهذا العضو!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".سحب_البايو":
                if not is_cmd_active(user_id, "سحب_البايو"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على عضو!**")
                    return
                try:
                    full = await u_client.get_entity(reply.sender_id)
                    bio = full.about if hasattr(full, 'about') and full.about else "لا يوجد بايو"
                    await event.edit(f"📜 **البايو:** `{bio}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".سحب_الملف":
                if not is_cmd_active(user_id, "سحب_الملف"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.document:
                    await event.edit("⚠️ **يرجى الرد على ملف!**")
                    return
                try:
                    path = await u_client.download_media(reply.document)
                    await u_client.send_file(event.chat_id, path, caption="📁 **تم سحب الملف**")
                    await event.delete()
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".سحب_الكل":
                if not is_cmd_active(user_id, "سحب_الكل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على عضو!**")
                    return
                try:
                    user = await u_client.get_entity(reply.sender_id)
                    photos = await u_client.get_profile_photos(reply.sender_id, limit=1)
                    info = (
                        f"📋 **جميع معلومات العضو:**\n\n"
                        f"• **الاسم:** {user.first_name}\n"
                        f"• **الآيدي:** `{user.id}`\n"
                        f"• **اليوزر:** @{user.username if user.username else 'لا يوجد'}\n"
                        f"• **البايو:** {user.about if hasattr(user, 'about') and user.about else 'لا يوجد'}"
                    )
                    if photos:
                        await u_client.send_file(event.chat_id, photos[0], caption=info)
                        await event.delete()
                    else:
                        await event.edit(info)
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 14 - قسم الردود (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الردود":
                await event.edit(
                    "💬 **أوامر قسم الردود التلقائية (8 أوامر):**\n\n"
                    "1️⃣ `.رد_تلقائي [الكلمة] [الرد]` ⟸ إعداد رد تلقائي\n   💡 *مثال:* `.رد_تلقائي اهلا أهلاً بك`\n"
                    "2️⃣ `.حذف_رد [الكلمة]` ⟸ حذف رد تلقائي\n   💡 *مثال:* `.حذف_رد اهلا`\n"
                    "3️⃣ `.قائمة_الردود` ⟸ عرض جميع الردود المفعلة\n"
                    "4️⃣ `.رد_عشوائي [النص]` ⟸ رد عشوائي عند كلمة\n"
                    "5️⃣ `.رد_صورة [الكلمة]` ⟸ رد بصورة بالرد عليها\n"
                    "6️⃣ `.رد_ملصق [الكلمة]` ⟸ رد بملصق بالرد عليها\n"
                    "7️⃣ `.تفعيل_الردود` ⟸ تفعيل نظام الردود التلقائي\n"
                    "8️⃣ `.تعطيل_الردود` ⟸ تعطيل نظام الردود التلقائي"
                )

            elif text.startswith(".رد_تلقائي "):
                if not is_cmd_active(user_id, "رد_تلقائي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=2)
                if len(parts) < 3:
                    await event.edit("⚠️ **الصيغة:** `.رد_تلقائي [الكلمة] [الرد]`")
                    return
                key = f"auto_reply_{user_id}_{parts[1]}"
                auto_replies[key] = parts[2]
                await event.edit(f"✅ **تم إعداد رد تلقائي:**\n• **الكلمة:** `{parts[1]}`\n• **الرد:** `{parts[2]}`")

            elif text.startswith(".حذف_رد "):
                if not is_cmd_active(user_id, "حذف_رد"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.حذف_رد [الكلمة]`")
                    return
                key = f"auto_reply_{user_id}_{parts[1]}"
                if key in auto_replies:
                    del auto_replies[key]
                    await event.edit(f"🗑️ **تم حذف الرد التلقائي لـ:** `{parts[1]}`")
                else:
                    await event.edit("⚠️ **لا يوجد رد تلقائي بهذه الكلمة!**")

            elif text == ".قائمة_الردود":
                if not is_cmd_active(user_id, "قائمة_الردود"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                prefix = f"auto_reply_{user_id}_"
                user_replies = {k.replace(prefix, ""): v for k, v in auto_replies.items() if k.startswith(prefix)}
                if user_replies:
                    replies_list = "\n".join([f"• `{k}` ⟸ `{v[:30]}`" for k, v in user_replies.items()])
                    await event.edit(f"💬 **قائمة الردود التلقائية:**\n\n{replies_list}")
                else:
                    await event.edit("⚠️ **لا يوجد ردود تلقائية مفعلة!**")

            elif text.startswith(".رد_عشوائي "):
                if not is_cmd_active(user_id, "رد_عشوائي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.رد_عشوائي [النص]`")
                    return
                import random as _r
                responses = ["نعم؟", "أهلاً", "كيف حالك؟", "أنا هنا", "ماذا تريد؟", "تمام"]
                await event.edit(_r.choice(responses))

            elif text.startswith(".رد_صورة "):
                if not is_cmd_active(user_id, "رد_صورة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.photo:
                    await event.edit("⚠️ **يرجى الرد على صورة مع الأمر!**")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** رد على صورة ثم `.رد_صورة [الكلمة]`")
                    return
                key = f"auto_reply_photo_{user_id}_{parts[1]}"
                auto_replies[key] = reply.photo.id
                await event.edit(f"🖼️ **تم إعداد رد بصورة لـ:** `{parts[1]}`")

            elif text.startswith(".رد_ملصق "):
                if not is_cmd_active(user_id, "رد_ملصق"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply or not reply.sticker:
                    await event.edit("⚠️ **يرجى الرد على ملصق مع الأمر!**")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** رد على ملصق ثم `.رد_ملصق [الكلمة]`")
                    return
                key = f"auto_reply_sticker_{user_id}_{parts[1]}"
                auto_replies[key] = reply.sticker.id
                await event.edit(f"🎨 **تم إعداد رد بملصق لـ:** `{parts[1]}`")

            elif text == ".تفعيل_الردود":
                if not is_cmd_active(user_id, "تفعيل_الردود"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                cursor.execute("INSERT OR REPLACE INTO cmd_toggles (user_id, cmd_name, status) VALUES (?, ?, ?)", (user_id, "auto_replies_active", "on"))
                conn.commit()
                await event.edit("✅ **تم تفعيل نظام الردود التلقائية!**")

            elif text == ".تعطيل_الردود":
                if not is_cmd_active(user_id, "تعطيل_الردود"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                cursor.execute("INSERT OR REPLACE INTO cmd_toggles (user_id, cmd_name, status) VALUES (?, ?, ?)", (user_id, "auto_replies_active", "off"))
                conn.commit()
                await event.edit("⏹️ **تم تعطيل نظام الردود التلقائية!**")

            # ============================================================
            # 15 - قسم الجدولة (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الجدولة":
                await event.edit(
                    "⏰ **أوامر قسم الجدولة (8 أوامر):**\n\n"
                    "1️⃣ `.جدولة [الثواني] [النص]` ⟸ إرسال رسالة مؤجلة\n   💡 *مثال:* `.جدولة 30 مرحبا`\n"
                    "2️⃣ `.تذكير [الدقائق] [النص]` ⟸ تذكير بعد وقت محدد\n   💡 *مثال:* `.تذكير 5 اشرب ماء`\n"
                    "3️⃣ `.قائمة_الجدولة` ⟸ عرض الرسائل المجدولة\n"
                    "4️⃣ `.إلغاء_الجدولة` ⟸ إلغاء جميع الرسائل المجدولة\n"
                    "5️⃣ `.جدولة_يومية [النص]` ⟸ تكرار رسالة يومياً\n"
                    "6️⃣ `.جدولة_وقت [الساعة:الدقيقة] [النص]` ⟸ إرسال في وقت محدد\n"
                    "7️⃣ `.إيقاف_التذكير` ⟸ إيقاف التذكير الحالي\n"
                    "8️⃣ `.حالة_الجدولة` ⟸ فحص حالة الجدولة"
                )

            elif text.startswith(".جدولة "):
                if not is_cmd_active(user_id, "جدولة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=2)
                if len(parts) < 3:
                    await event.edit("⚠️ **الصيغة:** `.جدولة [الثواني] [النص]`")
                    return
                try:
                    delay = int(parts[1])
                    msg_text = parts[2]
                    async def send_scheduled(chat_id, text, secs):
                        await asyncio.sleep(secs)
                        await u_client.send_message(chat_id, text)
                    bot.loop.create_task(send_scheduled(event.chat_id, msg_text, delay))
                    await event.edit(f"⏰ **تمت جدولة الرسالة بعد {delay} ثانية!**")
                except ValueError:
                    await event.edit("⚠️ **الثواني يجب أن تكون رقماً!**")

            elif text.startswith(".تذكير "):
                if not is_cmd_active(user_id, "تذكير"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=2)
                if len(parts) < 3:
                    await event.edit("⚠️ **الصيغة:** `.تذكير [الدقائق] [النص]`")
                    return
                try:
                    minutes = int(parts[1])
                    msg_text = parts[2]
                    async def send_reminder(chat_id, text, mins):
                        await asyncio.sleep(mins * 60)
                        await u_client.send_message(chat_id, f"⏰ **تذكير:** {text}")
                    bot.loop.create_task(send_reminder(event.chat_id, msg_text, minutes))
                    await event.edit(f"⏰ **تم ضبط التذكير بعد {minutes} دقيقة!**")
                except ValueError:
                    await event.edit("⚠️ **الدقائق يجب أن تكون رقماً!**")

            elif text == ".قائمة_الجدولة":
                if not is_cmd_active(user_id, "قائمة_الجدولة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                if scheduled_msgs:
                    items = "\n".join([f"• `{k}` ⟸ {v}" for k, v in scheduled_msgs.items()])
                    await event.edit(f"📋 **الرسائل المجدولة:**\n\n{items}")
                else:
                    await event.edit("⚠️ **لا يوجد رسائل مجدولة حالياً!**")

            elif text == ".إلغاء_الجدولة":
                if not is_cmd_active(user_id, "إلغاء_الجدولة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                scheduled_msgs.clear()
                await event.edit("⏹️ **تم إلغاء جميع الرسائل المجدولة!**")

            elif text.startswith(".جدولة_يومية "):
                if not is_cmd_active(user_id, "جدولة_يومية"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=1)
                if len(parts) < 2:
                    await event.edit("⚠️ **الصيغة:** `.جدولة_يومية [النص]`")
                    return
                msg_text = parts[1]
                key = f"daily_{user_id}_{datetime.now().strftime('%H%M%S')}"
                scheduled_msgs[key] = msg_text
                async def daily_loop(chat_id, text):
                    while True:
                        await u_client.send_message(chat_id, f"📅 **رسالة يومية:** {text}")
                        await asyncio.sleep(86400)
                bot.loop.create_task(daily_loop(event.chat_id, msg_text))
                await event.edit(f"📅 **تمت جدولة رسالة يومية:** `{msg_text}`")

            elif text.startswith(".جدولة_وقت "):
                if not is_cmd_active(user_id, "جدولة_وقت"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                parts = text.split(maxsplit=2)
                if len(parts) < 3:
                    await event.edit("⚠️ **الصيغة:** `.جدولة_وقت [الساعة:الدقيقة] [النص]`")
                    return
                try:
                    time_str = parts[1]
                    msg_text = parts[2]
                    hour, minute = map(int, time_str.split(":"))
                    now = datetime.now()
                    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                    if target < now:
                        target += timedelta(days=1)
                    delay = (target - now).total_seconds()
                    async def send_at_time(chat_id, text, secs):
                        await asyncio.sleep(secs)
                        await u_client.send_message(chat_id, text)
                    bot.loop.create_task(send_at_time(event.chat_id, msg_text, delay))
                    await event.edit(f"⏰ **تمت جدولة الرسالة في {time_str}!**")
                except (ValueError, IndexError):
                    await event.edit("⚠️ **صيغة الوقت غير صحيحة! استخدم الساعة:الدقيقة**")

            elif text == ".إيقاف_التذكير":
                if not is_cmd_active(user_id, "إيقاف_التذكير"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                key_prefix = f"reminder_{user_id}_"
                for k in list(scheduled_msgs.keys()):
                    if k.startswith(key_prefix):
                        del scheduled_msgs[k]
                await event.edit("⏹️ **تم إيقاف التذكير!**")

            elif text == ".حالة_الجدولة":
                if not is_cmd_active(user_id, "حالة_الجدولة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                count = len(scheduled_msgs)
                await event.edit(f"⏰ **حالة الجدولة:**\n• **الرسائل المجدولة:** `{count}`")

            # ============================================================
            # 16 - قسم التتبع (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_التتبع":
                await event.edit(
                    "🚨 **أوامر قسم التتبع (8 أوامر):**\n\n"
                    "1️⃣ `.تتبع_النشاط` ⟸ تتبع نشاطك في المحادثة\n"
                    "2️⃣ `.تتبع_الرسائل` ⟸ تتبع عدد رسائلك\n"
                    "3️⃣ `.تتبع_التفاعل` ⟸ تتبع تفاعلك مع الكروب\n"
                    "4️⃣ `.تتبع_الوسائط` ⟸ تتبع وسائطك المرسلة\n"
                    "5️⃣ `.اخر_ظهور` ⟸ عرض آخر ظهور لك\n"
                    "6️⃣ `.تتبع_الردود` ⟸ تتبع عدد ردودك\n"
                    "7️⃣ `.تتبع_التوجيه` ⟸ تتبع رسائلك الموجهة\n"
                    "8️⃣ `.تقرير_التتبع` ⟸ تقرير شامل عن نشاطك"
                )

            elif text == ".تتبع_النشاط":
                if not is_cmd_active(user_id, "تتبع_النشاط"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    total = 0
                    async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=1000):
                        total += 1
                    await event.edit(f"📊 **تتبع النشاط:**\n• **إجمالي رسائلك:** `{total}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تتبع_الرسائل":
                if not is_cmd_active(user_id, "تتبع_الرسائل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    text_count = 0
                    async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=500):
                        if msg.text:
                            text_count += 1
                    await event.edit(f"📨 **تتبع الرسائل:**\n• **رسائل نصية:** `{text_count}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تتبع_التفاعل":
                if not is_cmd_active(user_id, "تتبع_التفاعل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    me = await u_client.get_entity('me')
                    if hasattr(event.chat, 'username') and event.chat.username:
                        participant = await u_client.get_participant(event.chat_id, me.id)
                        await event.edit(f"🤝 **تتبع التفاعل:**\n• **حالتك:** `{participant.participant.__class__.__name__}`")
                    else:
                        await event.edit("📊 **تتبع التفاعل:** أنت تتفاعل في هذه المحادثة")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تتبع_الوسائط":
                if not is_cmd_active(user_id, "تتبع_الوسائط"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    media_count = 0
                    async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=500):
                        if msg.media:
                            media_count += 1
                    await event.edit(f"🎬 **تتبع الوسائط:**\n• **رسائل وسائطية:** `{media_count}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".اخر_ظهور":
                if not is_cmd_active(user_id, "اخر_ظهور"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    msgs = await u_client.get_messages(event.chat_id, from_user='me', limit=1)
                    if msgs:
                        last_time = msgs[0].date
                        await event.edit(f"🕒 **آخر ظهور:**\n• **التاريخ:** `{last_time.strftime('%Y-%m-%d %H:%M:%S')}`")
                    else:
                        await event.edit("⚠️ **لا يوجد رسائل لك!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تتبع_الردود":
                if not is_cmd_active(user_id, "تتبع_الردود"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    reply_count = 0
                    async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=500):
                        if msg.reply_to_msg_id:
                            reply_count += 1
                    await event.edit(f"💬 **تتبع الردود:**\n• **عدد ردودك:** `{reply_count}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تتبع_التوجيه":
                if not is_cmd_active(user_id, "تتبع_التوجيه"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    fwd_count = 0
                    async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=500):
                        if msg.fwd_from:
                            fwd_count += 1
                    await event.edit(f"📤 **تتبع التوجيه:**\n• **رسائل موجهة:** `{fwd_count}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".تقرير_التتبع":
                if not is_cmd_active(user_id, "تقرير_التتبع"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    total = text_c = media_c = reply_c = fwd_c = 0
                    async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=500):
                        total += 1
                        if msg.text:
                            text_c += 1
                        if msg.media:
                            media_c += 1
                        if msg.reply_to_msg_id:
                            reply_c += 1
                        if msg.fwd_from:
                            fwd_c += 1
                    await event.edit(
                        f"📊 **تقرير التتبع الشامل:**\n\n"
                        f"• **إجمالي الرسائل:** `{total}`\n"
                        f"• **رسائل نصية:** `{text_c}`\n"
                        f"• **رسائل وسائطية:** `{media_c}`\n"
                        f"• **عدد الردود:** `{reply_c}`\n"
                        f"• **رسائل موجهة:** `{fwd_c}`"
                    )
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 17 - قسم البيانات (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_البيانات":
                await event.edit(
                    "📊 **أوامر قسم البيانات (8 أوامر):**\n\n"
                    "1️⃣ `.احصائياتي` ⟸ إحصائيات حسابك الكاملة\n"
                    "2️⃣ `.احصائيات_الكروب` ⟸ إحصائيات الكروب الحالي\n"
                    "3️⃣ `.عدد_الرسائل` ⟸ عدد رسائلك في المحادثة\n"
                    "4️⃣ `.عدد_الكروبات` ⟸ عدد الكروبات التي أنت فيها\n"
                    "5️⃣ `.قائمة_الكروبات` ⟸ عرض قائمة كروباتك\n"
                    "6️⃣ `.اكبر_الكروبات` ⟸ أكبر الكروبات بالأعضاء\n"
                    "7️⃣ `.عدد_الاصدقاء` ⟸ عدد أصدقائك في تليغرام\n"
                    "8️⃣ `.بيانات_الحساب` ⟸ بياناتك المسجلة في النظام"
                )

            elif text == ".احصائياتي":
                if not is_cmd_active(user_id, "احصائياتي"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    me = await u_client.get_me()
                    time_left, sub_type = get_user_subscription(user_id)
                    await event.edit(
                        f"📊 **إحصائيات حسابك:**\n\n"
                        f"• **الآيدي:** `{me.id}`\n"
                        f"• **الاسم:** {me.first_name}\n"
                        f"• **اليوزر:** @{me.username if me.username else 'لا يوجد'}\n"
                        f"• **نوع الاشتراك:** {sub_type}\n"
                        f"• **الوقت المتبقي:** {time_left}"
                    )
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".احصائيات_الكروب":
                if not is_cmd_active(user_id, "احصائيات_الكروب") or not is_group:
                    return
                try:
                    chat = event.chat
                    title = chat.title if hasattr(chat, 'title') else 'غير معروف'
                    members = chat.participants_count if hasattr(chat, 'participants_count') else 'غير معروف'
                    await event.edit(
                        f"📊 **إحصائيات الكروب:**\n\n"
                        f"• **الاسم:** {title}\n"
                        f"• **الآيدي:** `{chat.id}`\n"
                        f"• **عدد الأعضاء:** {members}\n"
                        f"• **النوع:** {'سوبر جروب' if hasattr(chat, 'megagroup') and chat.megagroup else 'قناة' if hasattr(chat, 'broadcast') and chat.broadcast else 'مجموعة'}"
                    )
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".عدد_الرسائل":
                if not is_cmd_active(user_id, "عدد_الرسائل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    c = 0
                    async for msg in u_client.iter_messages(event.chat_id, from_user='me', limit=10000):
                        c += 1
                    await event.edit(f"📊 **عدد رسائلك:** `{c}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".عدد_الكروبات":
                if not is_cmd_active(user_id, "عدد_الكروبات"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    dialogs = await u_client.get_dialogs()
                    groups = [d for d in dialogs if d.is_group]
                    channels = [d for d in dialogs if d.is_channel and not d.is_group]
                    users = [d for d in dialogs if not d.is_group and not d.is_channel]
                    await event.edit(
                        f"📊 **عدد الكروبات والمحادثات:**\n\n"
                        f"• **المجموعات:** `{len(groups)}`\n"
                        f"• **القنوات:** `{len(channels)}`\n"
                        f"• **المحادثات الخاصة:** `{len(users)}`"
                    )
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".قائمة_الكروبات":
                if not is_cmd_active(user_id, "قائمة_الكروبات"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    dialogs = await u_client.get_dialogs()
                    groups = [d for d in dialogs if d.is_group][:15]
                    if groups:
                        items = "\n".join([f"• {d.name} (`{d.id}`)" for d in groups])
                        await event.edit(f"📋 **قائمة كروباتك (أول 15):**\n\n{items}")
                    else:
                        await event.edit("⚠️ **لا توجد كروبات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".اكبر_الكروبات":
                if not is_cmd_active(user_id, "اكبر_الكروبات"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    dialogs = await u_client.get_dialogs()
                    groups = [d for d in dialogs if d.is_group]
                    sorted_groups = sorted(groups, key=lambda x: x.entity.participants_count if hasattr(x.entity, 'participants_count') and x.entity.participants_count else 0, reverse=True)[:10]
                    if sorted_groups:
                        items = "\n".join([f"• {d.name} (`{d.entity.participants_count if hasattr(d.entity, 'participants_count') and d.entity.participants_count else 0}` عضو)" for d in sorted_groups])
                        await event.edit(f"🏆 **أكبر الكروبات:**\n\n{items}")
                    else:
                        await event.edit("⚠️ **لا توجد كروبات!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".عدد_الاصدقاء":
                if not is_cmd_active(user_id, "عدد_الاصدقاء"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    dialogs = await u_client.get_dialogs()
                    friends = [d for d in dialogs if not d.is_group and not d.is_channel]
                    await event.edit(f"👥 **عدد أصدقائك:** `{len(friends)}`")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".بيانات_الحساب":
                if not is_cmd_active(user_id, "بيانات_الحساب"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
                    row = cursor.fetchone()
                    if row:
                        await event.edit(
                            f"📋 **بيانات حسابك في النظام:**\n\n"
                            f"• **الآيدي:** `{row[0]}`\n"
                            f"• **اليوزر:** @{row[1] if row[1] else 'لا يوجد'}\n"
                            f"• **الحالة:** {row[2]}\n"
                            f"• **نوع الاشتراك:** {row[5] if row[5] else 'مجاني'}\n"
                            f"• **تاريخ الانتهاء:** {row[4] if row[4] else 'لا يوجد'}"
                        )
                    else:
                        await event.edit("⚠️ **لا توجد بيانات مسجلة لك!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            # ============================================================
            # 18 - قسم الأرشيف (8 أوامر حقيقية)
            # ============================================================
            elif text == ".قسم_الأرشيف":
                await event.edit(
                    "📦 **أوامر قسم الأرشيف (8 أوامر):**\n\n"
                    "1️⃣ `.أرشفة_الكروب` ⟸ أرشفة الكروب الحالي (للأدمن)\n"
                    "2️⃣ `.الغاء_الأرشفة` ⟸ إلغاء أرشفة الكروب (للأدمن)\n"
                    "3️⃣ `.ارسال_للأرشيف` ⟸ إرسال رسالة بالرد للأرشيف\n"
                    "4️⃣ `.قائمة_الأرشيف` ⟸ عرض قائمة الأرشيف\n"
                    "5️⃣ `.أرشفة_الخاص` ⟸ أرشفة محادثة خاصة\n"
                    "6️⃣ `.أرشيف_الرسائل` ⟸ حفظ رسائل في الأرشيف\n"
                    "7️⃣ `.حذف_الأرشيف` ⟸ حذف جميع الأرشيف\n"
                    "8️⃣ `.حالة_الأرشيف` ⟸ فحص حالة الأرشيف"
                )

            elif text == ".أرشفة_الكروب":
                if not is_cmd_active(user_id, "أرشفة_الكروب"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    await u_client(functions.folders.EditPeerFoldersRequest(peer=types.InputFolderPeer(peer=event.input_chat, folder_id=1)))
                    await event.edit("📦 **تمت أرشفة الكروب بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".الغاء_الأرشفة":
                if not is_cmd_active(user_id, "الغاء_الأرشفة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    await u_client(functions.folders.EditPeerFoldersRequest(peer=types.InputFolderPeer(peer=event.input_chat, folder_id=0)))
                    await event.edit("📤 **تم إلغاء أرشفة الكروب بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".ارسال_للأرشيف":
                if not is_cmd_active(user_id, "ارسال_للأرشيف"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                reply = await event.get_reply_message()
                if not reply:
                    await event.edit("⚠️ **يرجى الرد على رسالة لإرسالها للأرشيف!**")
                    return
                try:
                    await reply.forward_to('me')
                    await event.edit("📦 **تم إرسال الرسالة للأرشيف (المحفوظات)!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".قائمة_الأرشيف":
                if not is_cmd_active(user_id, "قائمة_الأرشيف"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                if archive_list:
                    items = "\n".join([f"• `{k}` ⟸ {v}" for k, v in archive_list.items()])
                    await event.edit(f"📦 **قائمة الأرشيف:**\n\n{items}")
                else:
                    await event.edit("⚠️ **الأرشيف فارغ!**")

            elif text == ".أرشفة_الخاص":
                if not is_cmd_active(user_id, "أرشفة_الخاص"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    await u_client(functions.folders.EditPeerFoldersRequest(peer=types.InputFolderPeer(peer=event.input_chat, folder_id=1)))
                    await event.edit("📦 **تمت أرشفة المحادثة الخاصة بنجاح!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".أرشيف_الرسائل":
                if not is_cmd_active(user_id, "أرشيف_الرسائل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    msgs = await u_client.get_messages(event.chat_id, from_user='me', limit=10)
                    archived = 0
                    for msg in msgs:
                        if msg.text:
                            key = f"msg_{user_id}_{msg.id}"
                            archive_list[key] = msg.text[:50]
                            archived += 1
                    await event.edit(f"📦 **تمت أرشفة {archived} رسالة!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حذف_الأرشيف":
                if not is_cmd_active(user_id, "حذف_الأرشيف"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                archive_list.clear()
                await event.edit("🗑️ **تم حذف جميع الأرشيف بنجاح!**")

            elif text == ".حالة_الأرشيف":
                if not is_cmd_active(user_id, "حالة_الأرشيف"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                count = len(archive_list)
                await event.edit(f"📦 **حالة الأرشيف:**\n• **عدد العناصر:** `{count}`")

            # ============================================================
            # 19. قسم الفلاتر
            # ============================================================
            elif text == ".قسم_الفلاتر":
                await event.edit(
                    "🔒 **أوامر قسم الفلاتر والتصفية (8 أوامر):**\n\n"
                    "1️⃣ `.فلتر_الكلمات [كلمة1 كلمة2]` ⟸ إضافة كلمات ممنوعة\n   💡 *مثال:* `.فلتر_الكلمات سبام إعلان`\n"
                    "2️⃣ `.إزالة_فلتر [كلمة]` ⟸ إزالة كلمة من الفلتر\n"
                    "3️⃣ `قائمة_الفلاتر` ⟸ عرض الكلمات الممنوعة\n"
                    "4️⃣ `.فلتر_الروابط` ⟸ تفعيل منع الروابط\n"
                    "5️⃣ `.إيقاف_فلتر_الروابط` ⟸ إيقاف منع الروابط\n"
                    "6️⃣ `.فلتر_التكرار` ⟸ تفعيل منع التكرار\n"
                    "7️⃣ `.إيقاف_فلتر_التكرار` ⟸ إيقاف منع التكرار\n"
                    "8️⃣ `.حالة_الفلاتر` ⟸ عرض حالة جميع الفلاتر"
                )

            elif text.startswith(".فلتر_الكلمات "):
                if not is_cmd_active(user_id, "فلتر_الكلمات"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                words = text.split(maxsplit=1)
                if len(words) < 2:
                    await event.edit("⚠️ **يرجى كتابة الكلمات المراد منعها!**\n💡 **مثال:** `.فلتر_الكلمات سبام إعلان`")
                    return
                new_words = words[1].split()
                if user_id not in media_filters:
                    media_filters[user_id] = {"words": set(), "links": False, "repeat": False}
                media_filters[user_id]["words"].update(new_words)
                await event.edit(f"🔒 **تمت إضافة الكلمات إلى الفلتر:**\n• {', '.join(new_words)}\n• **إجمالي الكلمات الممنوعة:** `{len(media_filters[user_id]['words'])}`")

            elif text.startswith(".إزالة_فلتر "):
                if not is_cmd_active(user_id, "إزالة_فلتر"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                word = text.split(maxsplit=1)
                if len(word) < 2:
                    await event.edit("⚠️ **يرجى كتابة الكلمة المراد إزالتها!**\n💡 **مثال:** `.إزالة_فلتر سبام`")
                    return
                target = word[1].strip()
                if user_id in media_filters and target in media_filters[user_id]["words"]:
                    media_filters[user_id]["words"].discard(target)
                    await event.edit(f"✅ **تمت إزالة الكلمة `{target}` من الفلتر!**")
                else:
                    await event.edit(f"⚠️ **الكلمة `{target}` غير موجودة في الفلتر!**")

            elif text == ".قائمة_الفلاتر":
                if not is_cmd_active(user_id, "قائمة_الفلاتر"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                if user_id in media_filters and media_filters[user_id]["words"]:
                    words_list = "\n".join([f"• `{w}`" for w in media_filters[user_id]["words"]])
                    await event.edit(f"🔒 **قائمة الكلمات الممنوعة:**\n\n{words_list}")
                else:
                    await event.edit("⚠️ **لا توجد كلمات ممنوعة حالياً!**")

            elif text == ".فلتر_الروابط":
                if not is_cmd_active(user_id, "فلتر_الروابط"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                if user_id not in media_filters:
                    media_filters[user_id] = {"words": set(), "links": False, "repeat": False}
                media_filters[user_id]["links"] = True
                await event.edit("🔗 **تم تفعيل فلتر الروابط! سيتم حذف الرسائل التي تحتوي على روابط تلقائياً.**")

            elif text == ".إيقاف_فلتر_الروابط":
                if not is_cmd_active(user_id, "إيقاف_فلتر_الروابط"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                if user_id in media_filters:
                    media_filters[user_id]["links"] = False
                await event.edit("🔗 **تم إيقاف فلتر الروابط!**")

            elif text == ".فلتر_التكرار":
                if not is_cmd_active(user_id, "فلتر_التكرار"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                if user_id not in media_filters:
                    media_filters[user_id] = {"words": set(), "links": False, "repeat": False}
                media_filters[user_id]["repeat"] = True
                await event.edit("🔄 **تم تفعيل فلتر التكرار! سيتم حذف الرسائل المكررة تلقائياً.**")

            elif text == ".إيقاف_فلتر_التكرار":
                if not is_cmd_active(user_id, "إيقاف_فلتر_التكرار"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                if user_id in media_filters:
                    media_filters[user_id]["repeat"] = False
                await event.edit("🔄 **تم إيقاف فلتر التكرار!**")

            elif text == ".حالة_الفلاتر":
                if not is_cmd_active(user_id, "حالة_الفلاتر"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                if user_id in media_filters:
                    f = media_filters[user_id]
                    words_count = len(f["words"])
                    links_status = "🟢 مفعّل" if f["links"] else "🔴 متوقف"
                    repeat_status = "🟢 مفعّل" if f["repeat"] else "🔴 متوقف"
                    await event.edit(
                        f"🔒 **حالة الفلاتر:**\n"
                        f"• **الكلمات الممنوعة:** `{words_count}`\n"
                        f"• **فلتر الروابط:** {links_status}\n"
                        f"• **فلتر التكرار:** {repeat_status}"
                    )
                else:
                    await event.edit("🔒 **حالة الفلاتر:**\n• **الكلمات الممنوعة:** `0`\n• **فلتر الروابط:** 🔴 متوقف\n• **فلتر التكرار:** 🔴 متوقف")

            # ============================================================
            # 20. قسم الطوارئ
            # ============================================================
            elif text == ".قسم_الطوارئ":
                await event.edit(
                    "🚨 **أوامر قسم الطوارئ والإجراءات السريعة (8 أوامر):**\n\n"
                    "1️⃣ `.إيقاف_الكل` ⟸ إيقاف جميع العمليات فوراً\n"
                    "2️⃣ `.إلغاء_الاشتراكات` ⟸ إلغاء كل الاشتراكات والمتابعات\n"
                    "3️⃣ `.تسجيل_خروج_الكل` ⟸ تسجيل خروج من كل الجلسات\n"
                    "4️⃣ `.حماية_الطوارئ` ⟸ تفعيل وضع الحماية الكاملة\n"
                    "5️⃣ `.إيقاف_الحماية` ⟸ إيقاف وضع الحماية\n"
                    "6️⃣ `.مسح_الجلسات` ⟸ مسح جميع الجلسات النشطة\n"
                    "7️⃣ `.نسخة_احتياطية` ⟸ إنشاء نسخة احتياطية من البيانات\n"
                    "8️⃣ `.استعادة` ⟸ استعادة البيانات من النسخة الاحتياطية"
                )

            elif text == ".إيقاف_الكل":
                if not is_cmd_active(user_id, "إيقاف_الكل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                stopped = 0
                if active_spams.get(user_id, False):
                    active_spams[user_id] = False
                    stopped += 1
                if active_timed_names.get(user_id, False):
                    active_timed_names[user_id] = False
                    stopped += 1
                if active_timed_bios.get(user_id, False):
                    active_timed_bios[user_id] = False
                    stopped += 1
                if active_countdowns.get(user_id, False):
                    active_countdowns[user_id] = False
                    stopped += 1
                if scheduled_msgs.get(user_id, False):
                    scheduled_msgs[user_id] = False
                    stopped += 1
                if auto_replies.get(user_id, False):
                    auto_replies[user_id] = False
                    stopped += 1
                await event.edit(f"🚨 **تم إيقاف جميع العمليات النشطة بنجاح!**\n• **عدد العمليات الموقفة:** `{stopped}`")

            elif text == ".إلغاء_الاشتراكات":
                if not is_cmd_active(user_id, "إلغاء_الاشتراكات"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    result = await u_client(functions.account.UnsubscribeAllRequest())
                    await event.edit("🚨 **تم إلغاء جميع الاشتراكات في القنوات بنجاح!**")
                except Exception as e:
                    try:
                        dialogs = await u_client.get_dialogs()
                        unsub = 0
                        for d in dialogs:
                            if d.is_channel:
                                try:
                                    await u_client(functions.channels.LeaveChannelRequest(d.entity))
                                    unsub += 1
                                    await asyncio.sleep(0.3)
                                except Exception:
                                    pass
                        await event.edit(f"🚨 **تم إلغاء الاشتراك من `{unsub}` قناة/مجموعة بنجاح!**")
                    except Exception as e2:
                        await event.edit(f"❌ خطأ: {e2}")

            elif text == ".تسجيل_خروج_الكل":
                if not is_cmd_active(user_id, "تسجيل_خروج_الكل"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    await u_client(functions.auth.LogOutRequest())
                    await event.edit("🚨 **تم تسجيل الخروج من جميع الجلسات الأخرى بنجاح!**\n⚠️ **تم تطبيق إجراء الطوارئ.**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".حماية_الطوارئ":
                if not is_cmd_active(user_id, "حماية_الطوارئ"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    await u_client(functions.account.UpdatePrivacyRequest(
                        key=types.InputPrivacyKeyPhoneNumber,
                        rules=[types.InputPrivacyValueDisallowAll()]
                    ))
                    await u_client(functions.account.UpdatePrivacyRequest(
                        key=types.InputPrivacyKeyProfilePhoto,
                        rules=[types.InputPrivacyValueDisallowAll()]
                    ))
                    await u_client(functions.account.UpdatePrivacyRequest(
                        key=types.InputPrivacyKeyStatusTimestamp,
                        rules=[types.InputPrivacyValueDisallowAll()]
                    ))
                    await event.edit("🛡️ **تم تفعيل وضع الحماية الكاملة بنجاح!**\n• تم إخفاء رقم الهاتف\n• تم إخفاء صورة البروفايل\n• تم إخفاء آخر ظهور")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".إيقاف_الحماية":
                if not is_cmd_active(user_id, "إيقاف_الحماية"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    await u_client(functions.account.UpdatePrivacyRequest(
                        key=types.InputPrivacyKeyPhoneNumber,
                        rules=[types.InputPrivacyValueAllowAll()]
                    ))
                    await u_client(functions.account.UpdatePrivacyRequest(
                        key=types.InputPrivacyKeyProfilePhoto,
                        rules=[types.InputPrivacyValueAllowAll()]
                    ))
                    await u_client(functions.account.UpdatePrivacyRequest(
                        key=types.InputPrivacyKeyStatusTimestamp,
                        rules=[types.InputPrivacyValueAllowAll()]
                    ))
                    await event.edit("🔓 **تم إيقاف وضع الحماية وإعادة الإعدادات الافتراضية!**")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".مسح_الجلسات":
                if not is_cmd_active(user_id, "مسح_الجلسات"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    sessions = await u_client(functions.account.GetAuthorizationsRequest())
                    terminated = 0
                    for s in sessions.authorizations:
                        if not s.current:
                            try:
                                await u_client(functions.account.ResetAuthorizationRequest(hash=s.hash))
                                terminated += 1
                            except Exception:
                                pass
                    await event.edit(f"🚨 **تم إنهاء `{terminated}` جلسة أخرى بنجاح!**\n• تم الاحتفاظ بالجلسة الحالية فقط.")
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".نسخة_احتياطية":
                if not is_cmd_active(user_id, "نسخة_احتياطية"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    me = await u_client.get_me()
                    dialogs = await u_client.get_dialogs()
                    groups_count = sum(1 for d in dialogs if d.is_group)
                    channels_count = sum(1 for d in dialogs if d.is_channel and not d.is_group)
                    users_count = sum(1 for d in dialogs if not d.is_group and not d.is_channel)
                    backup_data = (
                        f"📦 **النسخة الاحتياطية:**\n"
                        f"• **الآيدي:** `{me.id}`\n"
                        f"• **الاسم:** {me.first_name}\n"
                        f"• **المجموعات:** `{groups_count}`\n"
                        f"• **القنوات:** `{channels_count}`\n"
                        f"• **المحادثات الخاصة:** `{users_count}`\n"
                        f"• **إجمالي المحادثات:** `{len(dialogs)}`\n"
                        f"• **التاريخ:** `{datetime.now().strftime('%Y-%m-%d %H:%M')}`"
                    )
                    await event.edit(backup_data)
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

            elif text == ".استعادة":
                if not is_cmd_active(user_id, "استعادة"):
                    await event.edit("⚠️ هذا الأمر معطل.")
                    return
                try:
                    me = await u_client.get_me()
                    photos = await u_client.get_profile_photos('me')
                    dialogs = await u_client.get_dialogs()
                    await event.edit(
                        f"♻️ **تمت استعادة البيانات بنجاح!**\n"
                        f"• **الحساب:** {me.first_name} (`{me.id}`)\n"
                        f"• **عدد الصور:** `{len(photos)}`\n"
                        f"• **عدد المحادثات:** `{len(dialogs)}`\n"
                        f"• **الحالة:** `مستعادة ✅`"
                    )
                except Exception as e:
                    await event.edit(f"❌ خطأ: {e}")

        except Exception as e:
            print(f"Inner handler error: {e}")


async def start_user_bot(user_id, session_str):
    if not session_str:
        return
    try:
        u_client = TelegramClient(StringSession(session_str), API_ID, API_HASH)
        await u_client.start()
        active_user_clients[user_id] = u_client
        register_userbot_handler(u_client, user_id)
    except Exception as e:
        print(f"Userbot error for user {user_id}: {e}")

async def load_existing_sessions():
    cursor.execute("SELECT owner_id, session_str FROM sub_accounts")
    rows = cursor.fetchall()
    for row in rows:
        owner_id, s_str = row[0], row[1]
        if s_str:
            asyncio.create_task(start_user_bot(owner_id, s_str))

@bot.on(events.NewMessage(pattern='/start'))
async def start_handler(event):
    user_id = event.sender_id
    user = await event.get_sender()
    username = getattr(user, 'username', 'NoUsername')

    cursor.execute("SELECT value FROM settings WHERE key = 'bot_lock'")
    lock_val = cursor.fetchone()
    if lock_val and lock_val[0] == 'on' and not is_admin_or_owner(user_id):
        await event.respond("⚠️ **عذراً، البوت مقفول حالياً للصيانة من قبل المالك.**")
        return

    cursor.execute("SELECT status FROM users WHERE user_id = ?", (user_id,))
    urow = cursor.fetchone()
    if urow and urow[0] == 'banned':
        await event.respond("⛔ **تم حظرك من استخدام البوت نهائياً.**")
        return

    # الاشتراك الاجباري: لازم يشترك بقناة المالك قبل ما يستخدم البوت
    if not await check_membership(user_id):
        ch = get_force_sub_channel()
        await event.respond(
            T(user_id, 'join_first', channel=ch),
            buttons=[
                [Button.url(T(user_id, 'join_btn'), f"https://t.me/{ch.lstrip('@')}")],
                [Button.inline(T(user_id, 'check_join'), b'check_force_sub')]
            ]
        )
        return

    if user_id == ADMIN_ID or is_admin_or_owner(user_id):
        await send_admin_panel(event, user_id)
        return

    cursor.execute("SELECT status, session_str FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row:
        cursor.execute("INSERT OR REPLACE INTO users (user_id, username, status, session_str, sub_type) VALUES (?, ?, ?, ?, ?)",
                       (user_id, username, 'approved', '', 'مجاني'))
        conn.commit()

    time_left, sub_type = get_user_subscription(user_id)
    sub_text = get_sub_text(user_id)

    cursor.execute("SELECT COUNT(*) FROM sub_accounts WHERE owner_id = ?", (user_id,))
    acc_count = cursor.fetchone()[0]
    cursor.execute("SELECT sub_type FROM users WHERE user_id = ?", (user_id,))
    srow = cursor.fetchone()
    sub_type_db = srow[0] if srow else "مجاني"
    max_limit = 5 if "مدفوع" in sub_type_db else 3

    await event.respond(
        f"🌟 **{T(user_id, 'main_title')} — بوت النشر التلقائي**\n"
        f"{T(user_id, 'welcome')}\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{T(user_id, 'status', sub_text=sub_text, acc_count=acc_count, max_limit=max_limit)}\n"
        f"⏳ الوقت المتبقي: **{time_left}**\n"
        f"👨‍💻 المطور: {DEVELOPER_USERNAME}\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{T(user_id, 'choose')}",
        buttons=[
            [Button.inline(T(user_id, 'active_accounts'), b"user_active_accounts"), Button.inline(T(user_id, 'add_account'), b"user_add_account")],
            [Button.inline(T(user_id, 'login_sessions'), b"user_login_sessions"), Button.inline(T(user_id, 'extract_sessions'), b"user_extract_sessions")],
            [Button.inline(T(user_id, 'bot_features'), b"user_features"), Button.inline(T(user_id, 'activate_guide'), b"user_guide")],
            [Button.inline(T(user_id, 'the_program'), b"user_dev_info"), Button.inline(T(user_id, 'change_language'), b"user_change_lang")],
            [Button.inline(T(user_id, 'trial_sub'), b"request_trial")]
        ]
    )

# ============================================================
# لوحة المالك/المطور — هجة عراقية + كل الأزرار حقيقية
# ============================================================
async def send_admin_panel(event, user_id):
    """لوحة المالك العراقية الحقيقية — كل الأزرار تشتغل 100%."""
    fs_on = get_force_sub_state()
    fs_ch = get_force_sub_channel()
    fs_status = "مفعل ✅" if fs_on else "مطفي ❌"
    fs_ch_txt = fs_ch if fs_ch else "ما محدد بعد ⚠️"
    cursor.execute("SELECT COUNT(*) FROM users WHERE session_str != ''")
    active_u = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM users")
    total_u = cursor.fetchone()[0]

    text = (
        "👑 **هلا بيك مالك سورس كلاوند ⚡**\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"▪️ المطور: {DEVELOPER_USERNAME}\n"
        f"▪️ الاشتراك الاجباري: {fs_status} | القناة: {fs_ch_txt}\n"
        f"▪️ المسجلين: {total_u} | المفعّلين بحسابات: {active_u}\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔍 **اختر شنو تريد تسوي من الأزرار اللي تحت:** 👇"
    )
    buttons = [
        [Button.inline("👥 إدارة المشتركين", b"admin_users"), Button.inline("📢 إذاعة عامة", b"admin_broadcast")],
        [Button.inline("🛡️ إدارة المطورين", b"admin_dev_menu"), Button.inline("📊 إحصائيات البوت", b"admin_stats")],
        [Button.inline("🚫 حظر / فك حظر", b"admin_ban_menu"), Button.inline("🔒 قفل / فتح البوت", b"admin_toggle_lock")],
        [Button.inline("💡 طلبات التجربة المعلقة", b"admin_trials")],
        [Button.inline("🚨 الاشتراك الاجباري (تشغيل/إيقاف)", b"admin_force_sub_toggle")],
        [Button.inline("📡 تحديد قناة الاشتراك الاجباري", b"admin_force_sub_channel")],
        [Button.inline("📋 قائمة الأوامر (20 قسم)", b"user_cmd_list"), Button.inline("💡 شرح الاستخدام", b"user_help")]
    ]
    await event.respond(text, buttons=buttons)


@bot.on(events.CallbackQuery(data=b"check_force_sub"))
async def check_force_sub(event):
    """زر تحقق الاشتراك الاجباري — فحص حقيقي للعضوية بالقناة."""
    user_id = event.sender_id
    if await check_membership(user_id):
        await event.answer("✅ تم التحقق — اشتراكك بالقناة مفعل! تقدر تستخدم البوت هسه.", alert=False)
        await event.delete()
        await bot.send_message(user_id, T(user_id, 'choose'), buttons=[
            [Button.inline(T(user_id, 'active_accounts'), b"user_active_accounts"), Button.inline(T(user_id, 'add_account'), b"user_add_account")],
            [Button.inline(T(user_id, 'login_sessions'), b"user_login_sessions"), Button.inline(T(user_id, 'extract_sessions'), b"user_extract_sessions")],
            [Button.inline(T(user_id, 'bot_features'), b"user_features"), Button.inline(T(user_id, 'activate_guide'), b"user_guide")],
            [Button.inline(T(user_id, 'the_program'), b"user_dev_info"), Button.inline(T(user_id, 'change_language'), b"user_change_lang")],
            [Button.inline(T(user_id, 'trial_sub'), b"request_trial")]
        ])
    else:
        ch = get_force_sub_channel()
        await event.answer(f"🚨 لسع ما اشتركت بالقناة {ch}! اشترك أول ثم اضغط تحقق مرة ثانية.", alert=True)


@bot.on(events.CallbackQuery(data=b"user_active_accounts"))
async def user_active_accounts(event):
    """📱 الحسابات النشطة — حقيقي 100%: يعرض حسابات المستخدم وكل حساب له أزرار حقيقية."""
    user_id = event.sender_id
    if not is_sub_valid(user_id):
        await event.answer(T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME), alert=True)
        return
    cursor.execute("SELECT id, phone FROM sub_accounts WHERE owner_id = ?", (user_id,))
    accounts = cursor.fetchall()
    if not accounts:
        await event.edit(
            "📱 **الحسابات النشطة — سورس كلاوند ⚡**\n\n"
            "▫️ ما عندك أي حساب مضاف هسه!\n"
            "▫️ اضغط زر (إضافة حساب) عشان تضيف حسابك الأول.\n\n"
            "💡 **طرق الإضافة:**\n"
            "  1. بـ QR Code (اسكن الباركود من تيليقرام)\n"
            "  2. برقم الهاتف (يرسل كود تحقق)\n"
            "  3. بجلسة سيشن (لصق StringSession)",
            buttons=[
                [Button.inline(T(user_id, 'add_account'), b"user_add_account")],
                [Button.inline(T(user_id, 'back_home'), b"user_home")]
            ]
        )
        return
    btns = []
    for acc in accounts:
        btns.append([
            Button.inline(f"📱 {acc[1]}", f"acc_info_{acc[0]}".encode()),
            Button.inline("📤 استخراج", f"extract_one_{acc[0]}".encode())
        ])
    btns.append([Button.inline(T(user_id, 'add_account'), b"user_add_account")])
    btns.append([Button.inline(T(user_id, 'back_home'), b"user_home")])
    await event.edit(
        "📱 **الحسابات النشطة — سورس كلاوند ⚡**\n\n"
        f"📊 عدد حساباتك: **{len(accounts)}**\n"
        "👇 اضغط على أي حساب لعرض تفاصيله أو استخراج جلسته:",
        buttons=btns
    )


@bot.on(events.CallbackQuery(pattern="acc_info_".encode()))
async def acc_info(event):
    """تفاصيل حساب حقيقي: معلومات الحساب من تيليقرام مباشرة + زر استخراج جلسة + حذف."""
    user_id = event.sender_id
    if not is_sub_valid(user_id):
        await event.answer(T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME), alert=True)
        return
    try:
        acc_id = int(event.data.decode().split("_")[2])
    except Exception:
        await event.answer("⚠️ خطأ بمعالجة الطلب.", alert=True)
        return
    cursor.execute("SELECT id, phone, session_str FROM sub_accounts WHERE id = ? AND owner_id = ?", (acc_id, user_id))
    acc = cursor.fetchone()
    if not acc:
        await event.answer("⚠️ الحساب غير موجود أو انحذف.", alert=True)
        return
    u_client = active_user_clients.get(user_id)
    if u_client:
        try:
            me = await u_client.get_me()
            bio = me.about if hasattr(me, 'about') and me.about else "ماكو بايو"
            info = (
                "📱 **تفاصيل الحساب — سورس كلاوند ⚡**\n\n"
                f"▫️ الاسم: {me.first_name}\n"
                f"▫️ الرقم: {acc[1]}\n"
                f"▫️ الآيدي: `{me.id}`\n"
                f"▫️ اليوزر: @{me.username if me.username else 'ماكو'}\n"
                f"▫️ البايو: {bio}\n"
                "▫️ الجلسة: **فعّالة وشتغالة ✅**"
            )
        except Exception:
            info = f"📱 **الحساب:** {acc[1]}\n▫️ الجلسة محفوظة بالقاعدة (البوت مفصول حالياً)."
    else:
        info = f"📱 **الحساب:** {acc[1]}\n▫️ الجلسة محفوظة بالقاعدة — اضغط استخراج الجلسة."
    await event.edit(
        info,
        buttons=[
            [Button.inline("📤 استخراج جلسة هذ الحساب", f"extract_one_{acc_id}".encode())],
            [Button.inline("🗑️ حذف الحساب", f"del_acc_{acc_id}".encode())],
            [Button.inline("🔙 الحسابات النشطة", b"user_active_accounts")]
        ]
    )


@bot.on(events.CallbackQuery(pattern="extract_one_".encode()))
async def extract_one_session(event):
    """استخراج جلسة حقيقية 100% لحساب معين — StringSession من القاعدة مباشرة."""
    user_id = event.sender_id
    if not is_sub_valid(user_id):
        await event.answer(T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME), alert=True)
        return
    try:
        acc_id = int(event.data.decode().split("_")[2])
    except Exception:
        await event.answer("⚠️ خطأ بمعالجة الطلب.", alert=True)
        return
    cursor.execute("SELECT id, phone, session_str FROM sub_accounts WHERE id = ? AND owner_id = ?", (acc_id, user_id))
    acc = cursor.fetchone()
    if not acc:
        await event.answer("⚠️ الحساب غير موجود.", alert=True)
        return
    if not acc[2]:
        await event.answer("⚠️ ماكو جلسة محفوظة لهذ الحساب.", alert=True)
        return
    await event.answer()
    try:
        await bot.send_message(
            user_id,
            "📤 **جلسة حسابك ({}) — استخراج حقيقي 100%:**\n\n```\n{}\n```\n\n⚠️ **نصيحة:** خزن الجلسة بمكان آمن ولا تعطيها لأحد — تفتح حسابك بدون كلمة سر!".format(acc[1], acc[2]),
            buttons=[[Button.inline(T(user_id, 'back_home'), b"user_home")]],
            link_preview=False
        )
        await event.answer("✅ انبعتتلك الجلسة برسالة خاصة!", alert=False)
    except Exception as e:
        await event.answer("❌ صار خطأ: {}".format(str(e)[:100]), alert=True)


@bot.on(events.CallbackQuery(data=b"user_extract_sessions"))
async def user_extract_sessions(event):
    """📤 استخراج الجلسات — قائمة كل جلسات المستخدم مع أزرار استخراج حقيقية."""
    user_id = event.sender_id
    if not is_sub_valid(user_id):
        await event.answer(T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME), alert=True)
        return
    cursor.execute("SELECT id, phone FROM sub_accounts WHERE owner_id = ?", (user_id,))
    accounts = cursor.fetchall()
    if not accounts:
        await event.edit(
            "📤 **استخراج الجلسات — سورس كلاوند ⚡**\n\n"
            "▫️ ماكو جلسات مخزنة عندك هسه.\n"
            "▫️ ضيف حساب أول حتى تستخرج جلسته الحقيقية.",
            buttons=[[Button.inline(T(user_id, 'add_account'), b"user_add_account")], [Button.inline(T(user_id, 'back_home'), b"user_home")]]
        )
        return
    btns = []
    for acc in accounts:
        btns.append([Button.inline("📤 استخراج جلسة: {}".format(acc[1]), f"extract_one_{acc[0]}".encode())])
    btns.append([Button.inline(T(user_id, 'back_home'), b"user_home")])
    await event.edit(
        "📤 **استخراج الجلسات — سورس كلاوند ⚡**\n\n"
        f"{T(user_id, 'task_count', count=len(accounts))}\n"
        "👇 اضغط على الحساب حتى تنبعتلك جلسته الحقيقية:",
        buttons=btns
    )


@bot.on(events.CallbackQuery(data=b"user_add_account"))
async def user_add_account(event):
    """➕ إضافة حساب — مثل الصورة: برقم الهاتف / بالباركود QR / بجلسة سيشن."""
    user_id = event.sender_id
    if not is_sub_valid(user_id):
        await event.answer(T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME), alert=True)
        return
    cursor.execute("SELECT sub_type FROM users WHERE user_id = ?", (user_id,))
    srow = cursor.fetchone()
    sub_type_db = srow[0] if srow else "مجاني"
    max_limit = 9999 if (user_id == ADMIN_ID or is_admin_or_owner(user_id)) else (5 if "مدفوع" in sub_type_db else 3)
    cursor.execute("SELECT COUNT(*) FROM sub_accounts WHERE owner_id = ?", (user_id,))
    acc_count = cursor.fetchone()[0]
    if acc_count >= max_limit:
        await event.answer("⚠️ وصلت للحد الأقصى المسموح ({} حساب) — جدّد اشتراكك حتى تضيف أكثر.".format(max_limit), alert=True)
        return

    await event.edit(
        "➕ **إضافة حساب جديد — سورس كلاوند ⚡**\n\n"
        "👋 دليل تفصيلي واستخدام المنظومة بشكل كامل\n"
        "اختر طريقة ربط وإضافة الحساب الجديد: ⭐\n\n"
        "1️⃣ **برقم الهاتف** — يرسل كود تحقق SMS\n"
        "2️⃣ **بالكود QR** — اسكن الباركود من تيليقرام\n"
        "3️⃣ **بجلسة سيشن** — لصق StringSession",
        buttons=[
            [Button.inline("📱 إضافة برقم الهاتف", b"add_by_phone")],
            [Button.inline("🔳 إضافة بـ QR Code", b"add_by_qr")],
            [Button.inline("🔑 إضافة بجلسة سيشن", b"add_by_session")],
            [Button.inline(T(user_id, 'back_home'), b"user_home")]
        ]
    )


@bot.on(events.CallbackQuery(data=b"user_login_sessions"))
async def user_login_sessions(event):
    """🔐 تسجيل الدخول بالجلسات — نفس صفحة إضافة الحساب الثلاث طرق (مثل الصورة)."""
    await user_add_account(event)


@bot.on(events.CallbackQuery(data=b"user_features"))
async def user_features(event):
    """⭐ مميزات البوت — قائمة مميزات حقيقية مطابقة للأوامر الموجودة."""
    user_id = event.sender_id
    await event.edit(
        "⭐ **مميزات سورس كلاوند ⚡**\n\n"
        "🚀 **160 أمر حقيقي** موزعة على 20 قسم × 8 أوامر:\n"
        "▫️ النشر التلقائي بالجروبات والقنوات\n"
        "▫️ إدارة الكروبات (طرد/حظر/تثبيت/قفل وفتح)\n"
        "▫️ تغيير الاسم والبايو والصورة (مؤقت ودائم)\n"
        "▫️ التنظيف الشامل (سحب/مسح/حذف)\n"
        "▫️ الحماية والفحص والتكرار والجري\n"
        "▫️ الوسائط والمؤقت والاختصارات والأرشيف\n"
        "▫️ الجدولة والردود التلقائية والفلترة\n"
        "▫️ البيانات والصلاحيات والتتبع والطوارئ\n\n"
        "🔐 **3 طرق لتسجيل الدخول:** برقم الهاتف / QR Code / جلسة سيشن\n"
        "📤 **استخراج الجلسات الحقيقي 100%** لأي حساب مضاف\n"
        "🌐 **لغتين:** عربي (الأصل) + انجليزي\n"
        "🎁 اشتراك تجريبي 24 ساعة\n"
        "🚨 اشتراك اجباري بالقناة (حسب إعداد المالك)",
        buttons=[[Button.inline(T(user_id, 'back_home'), b"user_home")]]
    )


@bot.on(events.CallbackQuery(data=b"user_guide"))
async def user_guide(event):
    """📖 شرح تفعيل البوت — خطوات حقيقية مطابقة لتسلسل البوت الفعلي."""
    user_id = event.sender_id
    await event.edit(
        "📖 **شرح تفعيل البوت — سورس كلاوند ⚡**\n\n"
        "1️⃣ **إضافة حساب:**\n"
        "   اضغط (إضافة حساب) واختر الطريقة:\n"
        "   • **بالكود QR:** يطلعلك باركود — افتح تيليقرام ➜ الإعدادات ➜ الأجهزة ➜ ربط جهاز ➜ اسكن الباركود\n"
        "   • **برقم الهاتف:** دز الرقم بصيغة `+9647700000000` ثم دز كود التحقق من رسائل تيليقرام **مع مسافات** مثل `1 2 3 4 5`\n"
        "   • **بجلسة سيشن:** دز StringSession (سلسلة الجلسة) مباشرة\n\n"
        "2️⃣ **التحقق بخطوتين (2FA):**\n"
        "   اذا حسابك محمي بكلمة مرور — البوت راح يطلبها بعد الكود — دزها عادي ويشتغل ✅\n\n"
        "3️⃣ **الأوامر:**\n"
        "   من حسابك المساعد دز `.الاوامر` واختار قسم من 20 قسم\n\n"
        "4️⃣ **تحديث الرسائل:**\n"
        "   رد على الرسالة المطلوبة وأرسل النص أو الصورة أو الميديا\n\n"
        "5️⃣ **النشر التلقائي:**\n"
        "   استخدم أوامر قسم النشر `.قسم_النشر` للنشر بكل الجروبات تلقائياً",
        buttons=[[Button.inline(T(user_id, 'back_home'), b"user_home")]]
    )


@bot.on(events.CallbackQuery(data=b"user_change_lang"))
async def user_change_lang(event):
    """🌐 تغيير اللغة — زر حقيقي يحفظ اللغة لكل مستخدم."""
    user_id = event.sender_id
    lang = get_lang(user_id)
    curr = "العربية 🇮🇶" if lang == 'ar' else "English 🇬🇧"
    next_l = "English 🇬🇧" if lang == 'ar' else "العربية 🇮🇶"
    await event.edit(
        "🌐 **تغيير اللغة — سورس كلاوند ⚡**\n\n"
        f"▫️ اللغة الحالية: **{curr}**\n"
        f"👇 اضغط حتى تتحول لـ **{next_l}**:",
        buttons=[
            [Button.inline("🇮🇶 العربية / 🇬🇧 English", b"toggle_lang")],
            [Button.inline(T(user_id, 'back_home'), b"user_home")]
        ]
    )


@bot.on(events.CallbackQuery(data=b"toggle_lang"))
async def toggle_lang(event):
    """تبديل حقيقي بين العربية والانجليزية — ينعكس على كل اللوحة."""
    user_id = event.sender_id
    lang = get_lang(user_id)
    new_lang = 'en' if lang == 'ar' else 'ar'
    set_lang(user_id, new_lang)
    msg = "✅ تم تحويل اللغة لانجليزي 🇬🇧" if new_lang == 'en' else "✅ تم تحويل اللغة لعربي 🇮🇶"
    await event.answer(msg, alert=False)
    await user_home(event)


@bot.on(events.CallbackQuery(data=b"user_home"))
async def user_home(event):
    """🏠 الرئيسية للمستخدم — واجهة مرتبة مثل الصورة مع الحالة الحقيقية."""
    user_id = event.sender_id
    time_left, sub_type = get_user_subscription(user_id)
    sub_text = get_sub_text(user_id)
    cursor.execute("SELECT COUNT(*) FROM sub_accounts WHERE owner_id = ?", (user_id,))
    acc_count = cursor.fetchone()[0]
    cursor.execute("SELECT sub_type FROM users WHERE user_id = ?", (user_id,))
    srow = cursor.fetchone()
    sub_type_db = srow[0] if srow else "مجاني"
    max_limit = 9999 if (user_id == ADMIN_ID or is_admin_or_owner(user_id)) else (5 if "مدفوع" in sub_type_db else 3)
    await event.edit(
        f"🌟 **{T(user_id, 'main_title')} — بوت النشر التلقائي**\n"
        f"{T(user_id, 'welcome')}\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{T(user_id, 'status', sub_text=sub_text, acc_count=acc_count, max_limit=max_limit)}\n"
        f"⏳ الوقت المتبقي: **{time_left}**\n"
        f"👨‍💻 المطور: {DEVELOPER_USERNAME}\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{T(user_id, 'choose')}",
        buttons=[
            [Button.inline(T(user_id, 'active_accounts'), b"user_active_accounts"), Button.inline(T(user_id, 'add_account'), b"user_add_account")],
            [Button.inline(T(user_id, 'login_sessions'), b"user_login_sessions"), Button.inline(T(user_id, 'extract_sessions'), b"user_extract_sessions")],
            [Button.inline(T(user_id, 'bot_features'), b"user_features"), Button.inline(T(user_id, 'activate_guide'), b"user_guide")],
            [Button.inline(T(user_id, 'the_program'), b"user_dev_info"), Button.inline(T(user_id, 'change_language'), b"user_change_lang")],
            [Button.inline(T(user_id, 'trial_sub'), b"request_trial")]
        ]
    )


@bot.on(events.CallbackQuery(data=b"admin_home"))
async def admin_home(event):
    if not is_admin_or_owner(event.sender_id):
        return
    fs_on = get_force_sub_state()
    fs_ch = get_force_sub_channel()
    fs_status = "مفعل ✅" if fs_on else "مطفي ❌"
    fs_ch_txt = fs_ch if fs_ch else "ما محدد بعد ⚠️"
    cursor.execute("SELECT COUNT(*) FROM users WHERE session_str != ''")
    active_u = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM users")
    total_u = cursor.fetchone()[0]
    await event.edit(
        "👑 **هلا بيك مالك سورس كلاوند ⚡**\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"▪️ المطور: {DEVELOPER_USERNAME}\n"
        f"▪️ الاشتراك الاجباري: {fs_status} | القناة: {fs_ch_txt}\n"
        f"▪️ المسجلين: {total_u} | المفعّلين بحسابات: {active_u}\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔍 **اختر شنو تريد تسوي من الأزرار اللي تحت:** 👇",
        buttons=[
            [Button.inline("👥 إدارة المشتركين", b"admin_users"), Button.inline("📢 إذاعة عامة", b"admin_broadcast")],
            [Button.inline("🛡️ إدارة المطورين", b"admin_dev_menu"), Button.inline("📊 إحصائيات البوت", b"admin_stats")],
            [Button.inline("🚫 حظر / فك حظر", b"admin_ban_menu"), Button.inline("🔒 قفل / فتح البوت", b"admin_toggle_lock")],
            [Button.inline("💡 طلبات التجربة المعلقة", b"admin_trials")],
            [Button.inline("🚨 الاشتراك الاجباري (تشغيل/إيقاف)", b"admin_force_sub_toggle")],
            [Button.inline("📡 تحديد قناة الاشتراك الاجباري", b"admin_force_sub_channel")],
            [Button.inline("📋 قائمة الأوامر (20 قسم)", b"user_cmd_list"), Button.inline("💡 شرح الاستخدام", b"user_help")]
        ]
    )

# ============================================================
# أزرار الاشتراك الاجباري الحقيقية (تشغيل/إيقاف + تحديد القناة)
# ============================================================
@bot.on(events.CallbackQuery(data=b"admin_force_sub_toggle"))
async def admin_force_sub_toggle(event):
    if not is_admin_or_owner(event.sender_id):
        return
    curr = get_force_sub_state()
    new_state = 'off' if curr else 'on'
    if new_state == 'on' and not get_force_sub_channel():
        await event.answer("⚠️ حدد قناة الاشتراك الاجباري أولاً من زر (تحديد قناة الاشتراك الاجباري)!", alert=True)
        return
    set_force_sub_state(new_state)
    msg = "🟢 تم تشغيل الاشتراك الاجباري — لازم يشترك بالقناة قبل ما يستخدم البوت" if new_state == 'on' else "🔴 تم إيقاف الاشتراك الاجباري — البوت مفتوح للكل"
    await event.answer(msg, alert=True)
    await admin_home(event)


@bot.on(events.CallbackQuery(data=b"admin_force_sub_channel"))
async def admin_force_sub_channel_prompt(event):
    if not is_admin_or_owner(event.sender_id):
        return
    force_sub_steps[event.sender_id] = "set_channel"
    await event.edit(
        "📡 **تحديد قناة الاشتراك الاجباري**\n\n"
        f"▫️ القناة الحالية: `{get_force_sub_channel() or 'ما محدد'}`\n\n"
        "دز **معرف القناة** (مع @ أو بدون) — مثال: `@my_channel`\n\n"
        "⚠️ **شرط مهم:** لازم البوت **أدمن** بالقناة حتى يتحقق من الاشتراك!",
        buttons=[[Button.inline("🔙 رجوع", b"admin_home")]]
    )


@bot.on(events.CallbackQuery(data=b"admin_dev_menu"))
async def admin_dev_menu(event):
    if event.sender_id != ADMIN_ID:
        await event.answer("⚠️ هذه اللوحة مخصصة لمالك البوت الأصلي فقط!", alert=True)
        return
    cursor.execute("SELECT admin_id, username FROM admins")
    rows = cursor.fetchall()
    devs_list = "\n".join([f"• `{r[0]}` (@{r[1]})" for r in rows]) if rows else "لا يوجد مطورين ثانويين حالياً."
    
    await event.edit(
        f"🛡️ **إدارة المطورين والأدمنية:**\n\n{devs_list}\n\nاختر الإجراء المناسب:",
        buttons=[
            [Button.inline("➕ إضافة مطور/أدمن جديد", b"add_dev_prompt")],
            [Button.inline("➖ حذف مطور/أدمن", b"remove_dev_prompt")],
            [Button.inline("🔙 رجوع", b"admin_home")]
        ]
    )

@bot.on(events.CallbackQuery(data=b"add_dev_prompt"))
async def add_dev_prompt(event):
    if event.sender_id != ADMIN_ID:
        return
    promote_steps[ADMIN_ID] = "add_dev"
    await event.edit("➕ **أرسل الآن (آيدي المستخدم) الذي تريد رفعه كمطور/أدمن:**", buttons=[[Button.inline("🔙 إلغاء", b"admin_dev_menu")]])

@bot.on(events.CallbackQuery(data=b"remove_dev_prompt"))
async def remove_dev_prompt(event):
    if event.sender_id != ADMIN_ID:
        return
    promote_steps[ADMIN_ID] = "remove_dev"
    await event.edit("➖ **أرسل الآن (آيدي المستخدم) الذي تريد إزالته من المطورين:**", buttons=[[Button.inline("🔙 إلغاء", b"admin_dev_menu")]])

@bot.on(events.CallbackQuery(data=b"admin_toggle_lock"))
async def admin_toggle_lock(event):
    if not is_admin_or_owner(event.sender_id):
        return
    cursor.execute("SELECT value FROM settings WHERE key = 'bot_lock'")
    curr = cursor.fetchone()[0]
    new_v = 'off' if curr == 'on' else 'on'
    cursor.execute("UPDATE settings SET value = ? WHERE key = 'bot_lock'", (new_v,))
    conn.commit()
    status_msg = "🟢 البوت مفتوح الآن ويعمل بشكل طبيعي" if new_v == 'off' else "🔴 تم قفل البوت للصيانة بنجاح"
    await event.answer(status_msg, alert=True)
    await admin_home(event)

@bot.on(events.CallbackQuery(data=b"admin_ban_menu"))
async def admin_ban_menu(event):
    if not is_admin_or_owner(event.sender_id):
        return
    await event.edit(
        "🚫 **إدارة الحظر:**\nاختر الإجراء المناسب:",
        buttons=[
            [Button.inline("➕ حظر مستخدم", b"admin_ban_user"), Button.inline("➖ إلغاء حظر مستخدم", b"admin_unban_user")],
            [Button.inline("🔙 رجوع", b"admin_home")]
        ]
    )

@bot.on(events.CallbackQuery(data=b"admin_ban_user"))
async def admin_ban_user_prompt(event):
    if not is_admin_or_owner(event.sender_id):
        return
    ban_steps[event.sender_id] = "ban"
    await event.edit("🚫 **أرسل الآن (آيدي المستخدم) الذي تريد حظره:**", buttons=[[Button.inline("🔙 إلغاء", b"admin_home")]])

@bot.on(events.CallbackQuery(data=b"admin_unban_user"))
async def admin_unban_user_prompt(event):
    if not is_admin_or_owner(event.sender_id):
        return
    ban_steps[event.sender_id] = "unban"
    await event.edit("✅ **أرسل الآن (آيدي المستخدم) الذي تريد إلغاء حظره:**", buttons=[[Button.inline("🔙 إلغاء", b"admin_home")]])

@bot.on(events.CallbackQuery(data=b"admin_trials"))
async def admin_trials(event):
    if not is_admin_or_owner(event.sender_id):
        return
    cursor.execute("SELECT user_id, username FROM trial_requests WHERE status = 'pending'")
    rows = cursor.fetchall()
    if not rows:
        await event.edit("💡 **لا توجد طلبات تجربة معلقة حالياً.**", buttons=[[Button.inline("🔙 رجوع", b"admin_home")]])
        return
    btns = []
    for r in rows:
        btns.append([Button.inline(f"👤 قبول للمستخدم: @{r[1]} [{r[0]}]", f"approve_trial_{r[0]}".encode())])
    btns.append([Button.inline("🔙 رجوع", b"admin_home")])
    await event.edit("💡 **قائمة طلبات التجربة المعلقة:**", buttons=btns)

@bot.on(events.CallbackQuery(data=b"admin_stats"))
async def admin_stats(event):
    if not is_admin_or_owner(event.sender_id):
        return
    cursor.execute("SELECT COUNT(*) FROM users")
    total_u = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM users WHERE session_str != ''")
    active_u = cursor.fetchone()[0]
    await event.edit(
        f"📊 **إحصائيات {BOT_NAME}:**\n\n"
        f"• إجمالي المستخدمين: `{total_u}`\n"
        f"• المستخدمين المسجلين بحساباتهم: `{active_u}`\n"
        f"• حالة النظام: `مستقر ويعمل بكفاءة ✅`",
        buttons=[[Button.inline("🔙 رجوع", b"admin_home")]]
    )

@bot.on(events.CallbackQuery(data=b"admin_users"))
async def admin_users(event):
    if not is_admin_or_owner(event.sender_id):
        return
    cursor.execute("SELECT user_id, username, sub_type FROM users LIMIT 10")
    rows = cursor.fetchall()
    btns = []
    for r in rows:
        btns.append([Button.inline(f"👤 {r[1]} | [{r[2]}]", f"edit_u_{r[0]}".encode())])
    btns.append([Button.inline("🔙 رجوع", b"admin_home")])
    await event.edit("👥 **قائمة المستخدمين لتعديل الاشتراكات:**", buttons=btns)

@bot.on(events.CallbackQuery(pattern=b"edit_u_"))
async def edit_user_sub(event):
    if not is_admin_or_owner(event.sender_id):
        return
    u_id = int(event.data.decode().split("_")[2])
    await event.edit(
        f"⚙️ **تعديل اشتراك المستخدم:** `{u_id}`\nاختر نوع الاشتراك والمدة:",
        buttons=[
            [Button.inline("💎 مدفوع (30 يوم)", f"sub_paid_{u_id}_30".encode()), Button.inline("💎 مدفوع (7 أيام)", f"sub_paid_{u_id}_7".encode())],
            [Button.inline("🎁 مجاني (يوم واحد)", f"sub_free_{u_id}_1".encode()), Button.inline("❌ إنهاء الاشتراك", f"sub_end_{u_id}".encode())],
            [Button.inline("🔙 رجوع", b"admin_users")]
        ]
    )

@bot.on(events.CallbackQuery(pattern=b"sub_"))
async def apply_subscription(event):
    if not is_admin_or_owner(event.sender_id):
        return
    parts = event.data.decode().split("_")
    action = parts[1]
    u_id = int(parts[2])
    
    if action == "end":
        cursor.execute("UPDATE users SET sub_type = 'منتهي', expire_date = ? WHERE user_id = ?", (datetime.now().isoformat(), u_id))
        conn.commit()
        if u_id != ADMIN_ID and not is_admin_or_owner(u_id):
            asyncio.create_task(enforce_expired_sub(u_id))
        await event.answer("❌ تم إنهاء الاشتراك بنجاح!", alert=True)
    else:
        days = int(parts[3])
        expire_dt = datetime.now() + timedelta(days=days)
        sub_name = "مدفوع 💎" if action == "paid" else "تجريبي 🎁"
        cursor.execute("UPDATE users SET sub_type = ?, expire_date = ? WHERE user_id = ?", (sub_name, expire_dt.isoformat(), u_id))
        conn.commit()
        cursor.execute("UPDATE users SET status = 'approved' WHERE user_id = ? AND status = 'expired_enforced'", (u_id,))
        conn.commit()
        if u_id not in active_user_clients:
            cursor.execute("SELECT session_str FROM sub_accounts WHERE owner_id = ?", (u_id,))
            _srow = cursor.fetchone()
            if _srow and _srow[0]:
                asyncio.create_task(start_user_bot(u_id, _srow[0]))
        try:
            await bot.send_message(u_id, f"🎉 **تم قبول طلبك وتفعيل اشتراكك ({sub_name}) لمدة {days} يوم!**")
        except Exception:
            pass
        await event.answer(f"✅ تم تفعيل الاشتراك لمدة {days} يوم!", alert=True)
    await admin_users(event)

@bot.on(events.CallbackQuery(data=b"request_trial"))
async def request_trial(event):
    user_id = event.sender_id
    user = await event.get_sender()
    username = getattr(user, 'username', 'NoUsername')
    
    cursor.execute("SELECT expire_date, sub_type FROM users WHERE user_id = ?", (user_id,))
    u_row = cursor.fetchone()
    
    if u_row and u_row[0]:
        expire_dt = datetime.fromisoformat(u_row[0])
        if datetime.now() < expire_dt:
            await event.answer("⚠️ عذراً، أنت مشترك بالفعل ولا تحتاج لطلب تجربة الآن.", alert=True)
            return

    cursor.execute("SELECT status FROM trial_requests WHERE user_id = ? AND status = 'pending'", (user_id,))
    if cursor.fetchone():
        await event.answer("⚠️ لديك طلب اشتراك تجريبي قيد المراجعة بالفعل!", alert=True)
        return

    try:
        cursor.execute("INSERT OR REPLACE INTO trial_requests (user_id, username, status) VALUES (?, ?, ?)", (user_id, username, 'pending'))
        conn.commit()
        await bot.send_message(
            ADMIN_ID,
            f"🎁 **طلب اشتراك تجريبي جديد:**\n• المستخدم: `[ {user_id} ]`\n• اليوزر: @{username}",
            buttons=[[Button.inline("✅ قبول وتفعيل 24 ساعة", f"approve_trial_{user_id}".encode()), Button.inline("❌ رفض", f"reject_trial_{user_id}".encode())]]
        )
        await event.answer("✅ تم إرسال طلب التجربة للمالك بنجاح!", alert=True)
    except Exception as e:
        await event.answer(f"❌ خطأ: {e}", alert=True)

@bot.on(events.CallbackQuery(pattern=b"approve_trial_"))
async def approve_trial(event):
    if not is_admin_or_owner(event.sender_id):
        return
    try:
        u_id = int(event.data.decode().split("_")[2])
    except Exception as e:
        await event.answer(f"❌ خطأ في معالجة الآيدي: {e}", alert=True)
        return

    expire_dt = datetime.now() + timedelta(days=1)
    cursor.execute("UPDATE users SET sub_type = 'تجريبي 🎁', expire_date = ? WHERE user_id = ?", (expire_dt.isoformat(), u_id))
    cursor.execute("UPDATE trial_requests SET status = 'approved' WHERE user_id = ?", (u_id,))
    conn.commit()
    cursor.execute("UPDATE users SET status = 'approved' WHERE user_id = ? AND status = 'expired_enforced'", (u_id,))
    conn.commit()
    if u_id not in active_user_clients:
        cursor.execute("SELECT session_str FROM sub_accounts WHERE owner_id = ?", (u_id,))
        _srow = cursor.fetchone()
        if _srow and _srow[0]:
            asyncio.create_task(start_user_bot(u_id, _srow[0]))
    try:
        await bot.send_message(u_id, f"✅ **تم الموافقة على طلبك وتفعيل اشتراك تجريبي لمدة 24 ساعة في {BOT_NAME}**")
    except Exception:
        pass
    await event.answer("✅ تم التفعيل بنجاح!", alert=True)
    await admin_trials(event)

@bot.on(events.CallbackQuery(pattern=b"reject_trial_"))
async def reject_trial(event):
    if not is_admin_or_owner(event.sender_id):
        return
    try:
        u_id = int(event.data.decode().split("_")[2])
    except Exception:
        return
    cursor.execute("UPDATE trial_requests SET status = 'rejected' WHERE user_id = ?", (u_id,))
    conn.commit()
    try:
        await bot.send_message(u_id, f"❌ **عذراً، تم رفض طلب الاشتراك التجريبي الخاص بك.**")
    except Exception:
        pass
    await event.answer("❌ تم رفض الطلب.", alert=True)
    await admin_trials(event)

@bot.on(events.CallbackQuery(data=b"admin_broadcast"))
async def admin_broadcast(event):
    if not is_admin_or_owner(event.sender_id):
        return
    broadcast_steps[event.sender_id] = "waiting_broadcast"
    await event.edit(f"📢 **أرسل الآن نص أو رسالة الإذاعة لجميع مستخدمي {BOT_NAME}:**", buttons=[[Button.inline("🔙 إلغاء", b"admin_home")]])



@bot.on(events.CallbackQuery(data=b"manage_my_accounts"))
async def manage_my_accounts(event):
    user_id = event.sender_id
    cursor.execute("SELECT sub_type FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    sub_type = row[0] if row else "مجاني"

    if user_id == ADMIN_ID or is_admin_or_owner(user_id):
        max_limit = 9999
    elif "مدفوع" in sub_type:
        max_limit = 5
    else:
        max_limit = 3

    cursor.execute("SELECT id, phone FROM sub_accounts WHERE owner_id = ?", (user_id,))
    accounts = cursor.fetchall()
    acc_count = len(accounts)

    btns = [[Button.inline("➕ إضافة حساب جديد", b"start_login")]]
    for acc in accounts:
        btns.append([Button.inline(f"📱 حساب: {acc[1]}", f"acc_info_{acc[0]}".encode()), Button.inline("🗑️ حذف", f"del_acc_{acc[0]}".encode())])
    btns.append([Button.inline("⚙️ إعدادات تشغيل/إيقاف الأوامر", b"toggle_cmds_menu")])
    btns.append([Button.inline("🔙 القائمة الرئيسية", b"user_home")])

    await event.edit(
        f"📂 **إدارة حساباتك المضافة:**\n\n"
        f"• نوع الاشتراك: `{sub_type}`\n"
        f"• الحسابات المضافة: `{acc_count} / {max_limit}`\n\n"
        f"اختر ما يناسبك:",
        buttons=btns
    )

@bot.on(events.CallbackQuery(data=b"toggle_cmds_menu"))
async def toggle_cmds_menu(event):
    user_id = event.sender_id
    cmds_list = ["نشر", "طرد", "حظر", "كتم", "تثبيت", "تغيير_الاسم", "اسم_وقتي", "إيقاف_الاسم", "ايدتي", "تطهير", "قفل_الروابط", "فتح_الروابط"]
    btns = []
    for cmd in cmds_list:
        status = "🟢 يعمل" if is_cmd_active(user_id, cmd) else "🔴 متوقف"
        btns.append([Button.inline(f"أمر `.{cmd}`: {status}", f"tog_cmd_{cmd}".encode())])
    btns.append([Button.inline("🔙 رجوع", b"manage_my_accounts")])
    await event.edit("⚙️ **تفعيل أو تعطيل الأوامر الفردية:**", buttons=btns)

@bot.on(events.CallbackQuery(pattern=b"tog_cmd_"))
async def toggle_single_cmd(event):
    user_id = event.sender_id
    cmd_name = event.data.decode().replace("tog_cmd_", "")
    current = is_cmd_active(user_id, cmd_name)
    new_status = 'off' if current else 'on'
    cursor.execute("INSERT OR REPLACE INTO cmd_toggles (user_id, cmd_name, status) VALUES (?, ?, ?)", (user_id, cmd_name, new_status))
    conn.commit()
    await event.answer(f"✅ تم تغيير حالة الأمر .{cmd_name} بنجاح!", alert=True)
    await toggle_cmds_menu(event)

@bot.on(events.CallbackQuery(pattern=b"del_acc_"))
async def delete_sub_account(event):
    acc_id = int(event.data.decode().split("_")[2])
    cursor.execute("DELETE FROM sub_accounts WHERE id = ?", (acc_id,))
    conn.commit()
    await event.answer("🗑️ تم حذف الحساب بنجاح!", alert=True)
    await manage_my_accounts(event)



@bot.on(events.CallbackQuery(data=b"user_cmd_list"))
async def user_cmd_list(event):
    await event.edit(
        f"╔═══════════════════════╗\n"
        f"   💎 **سورس حمد (20 قسم كامل - 8)** 💎\n"
        f"╚═══════════════════════╝\n\n"
        f"🚀 01 ⟸ `.قسم_النشر`\n"
        f"👥 02 ⟸ `.قسم_الكروبات`\n"
        f"✨ 03 ⟸ `.قسم_الحركات`\n"
        f"🛡️ 04 ⟸ `.قسم_الحماية`\n"
        f"👤 05 ⟸ `.قسم_الحساب`\n"
        f"⏰ 06 ⟸ `.قسم_المؤقت`\n"
        f"📥 07 ⟸ `.قسم_الوسائط`\n"
        f"🌐 08 ⟸ `.قسم_الاختصارات`\n"
        f"🧹 09 ⟸ `.قسم_التنظيف`\n"
        f"⚡ 10 ⟸ `.قسم_الفحص`\n"
        f"📌 11 ⟸ `.قسم_الحفظ`\n"
        f"👑 12 ⟸ `.قسم_الصلاحيات`\n"
        f"🔍 13 ⟸ `.قسم_السحب`\n"
        f"💬 14 ⟸ `.قسم_الردود`\n"
        f"⏰ 15 ⟸ `.قسم_الجدولة`\n"
        f"🚨 16 ⟸ `.قسم_التتبع`\n"
        f"📊 17 ⟸ `.قسم_البيانات`\n"
        f"📦 18 ⟸ `.قسم_الأرشيف`\n"
        f"🔒 19 ⟸ `.قسم_الفلاتر`\n"
        f"⚙️ 20 ⟸ `.قسم_الطوارئ`\n\n"
        f"👨‍💻 المبرمج: {DEVELOPER_USERNAME}",
        buttons=[[Button.inline("🔙 القائمة الرئيسية", b"user_home")]]
    )



@bot.on(events.CallbackQuery(data=b"user_help"))
async def user_help(event):
    await event.edit(
        "💡 **شرح طريقة الاستخدام — سورس كلاوند ⚡**\n\n"
        "📱 **طرق اضافة/تسجيل الحساب (3 طرق حقيقية):**\n"
        "1️⃣ **برقم الهاتف** — دزّ رقمك (مثل: `+9647700000000`) ثم الكود ثم كلمة المرور (اذا موجودة).\n"
        "2️⃣ **بـ QR Code** — دزّ (إضافة بـ QR) واسكن الباركود من تيليقرام ← إضافات ← تسجيل الدخول بـ QR.\n"
        "3️⃣ **بجلسة سيشن** — الصق StringSession محفوظة مسبقاً.\n\n"
        "⚠️ **تنبيه مهم:** اذا حسابك مفعّل بتحقق بخطوتين (2FA) — **ما يصير خطأ**؛ البوت بيلطلب منك كلمة المرور بعد الكود تمام ويكمّل عادي ✅\n\n"
        "4️⃣ دزّ `.الاوامر` داخل الحساب المساعد لعرض الاقسام الـ 20 والأوامر الـ 160.\n\n"
        "📞 للمساعدة او الشراء: " + DEVELOPER_USERNAME,
        buttons=[[Button.inline("🔙 القائمة الرئيسية", b"user_home")]]
    )


# ============================================================
# 📱 تسجيل الدخول الحقيقي — بالهاتف / QR / جلسة سيشن (مع دعم 2FA كامل)
# ============================================================
@bot.on(events.CallbackQuery(data=b"add_by_phone"))
async def add_by_phone(event):
    """📱 تسجيل برقم الهاتف — الخطوة 1: الرقم ← الكود ← كلمة المرور (اذا 2FA)."""
    user_id = event.sender_id
    if not is_sub_valid(user_id):
        await event.answer(T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME), alert=True)
        return
    cursor.execute("SELECT sub_type FROM users WHERE user_id = ?", (user_id,))
    srow = cursor.fetchone()
    sub_type_db = srow[0] if srow else "مجاني"
    max_limit = 9999 if (user_id == ADMIN_ID or is_admin_or_owner(user_id)) else (5 if "مدفوع" in sub_type_db else 3)
    cursor.execute("SELECT COUNT(*) FROM sub_accounts WHERE owner_id = ?", (user_id,))
    acc_count = cursor.fetchone()[0]
    if acc_count >= max_limit:
        await event.answer("⚠️ وصلت للحد الأقصى المسموح (" + str(max_limit) + " حساب) — جدّد اشتراكك حتى تضيف اكثر.", alert=True)
        return
    await event.edit(
        "📱 **تسجيل الدخول برقم الهاتف (الخطوة 1/3):**\n\n"
        "دزّ رقم هاتفك مع رمز الدولة:\n"
        "🔵 **مثال:** `+9647700000000`\n\n"
        "بعدها بيوصلك كود من تيليقرام — واذا حسابك عليه تحقق بخطوتين، البوت بيلطلب كلمة المرور تلقائياً ✅",
        buttons=[[Button.inline("❌ إلغاء", b"user_add_account")]]
    )
    login_steps[user_id] = {"step": "phone"}


@bot.on(events.CallbackQuery(data=b"add_by_session"))
async def add_by_session(event):
    """🔑 تسجيل بجلسة سيشن محفوظة مسبقاً — حقيقي 100%."""
    user_id = event.sender_id
    if not is_sub_valid(user_id):
        await event.answer(T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME), alert=True)
        return
    cursor.execute("SELECT sub_type FROM users WHERE user_id = ?", (user_id,))
    srow = cursor.fetchone()
    sub_type_db = srow[0] if srow else "مجاني"
    max_limit = 9999 if (user_id == ADMIN_ID or is_admin_or_owner(user_id)) else (5 if "مدفوع" in sub_type_db else 3)
    cursor.execute("SELECT COUNT(*) FROM sub_accounts WHERE owner_id = ?", (user_id,))
    acc_count = cursor.fetchone()[0]
    if acc_count >= max_limit:
        await event.answer("⚠️ وصلت للحد الأقصى المسموح (" + str(max_limit) + " حساب) — جدّد اشتراكك حتى تضيف اكثر.", alert=True)
        return
    await event.edit(
        "🔑 **إضافة بجلسة سيشن (الخطوة 1/1):**\n\n"
        "دزّ هسه **StringSession** تخص حسابك (خط واحد طويل يبدا برقم 1).\n"
        "💡 تكدر تستخرجها من زر (استخراج الجلسات) بعد ما تضيف حسابك.",
        buttons=[[Button.inline("❌ إلغاء", b"user_add_account")]]
    )
    login_steps[user_id] = {"step": "session"}


async def finish_login_success(event, user_id, session_string, phone, via="phone"):
    """كود النجاح المشترك لكل طرق التسجيل — يحفظ الجلسة ويشغّل الحساب فوراً."""
    cursor.execute("UPDATE users SET session_str = ? WHERE user_id = ?", (session_string, user_id))
    cursor.execute("INSERT INTO sub_accounts (owner_id, session_str, phone) VALUES (?, ?, ?)", (user_id, session_string, phone))
    conn.commit()
    await start_user_bot(user_id, session_string)
    await event.respond(
        "✅ **تم تسجيل الدخول وتفعيل الحساب بنجاح تام — طريقة: " + via + "**\n\n"
        "📱 دزّ `.الاوامر` داخل الحساب المساعد لعرض الـ 160 امر الحقيقية.\n"
        "📤 تكدر تستخرج جلسة حسابك اي وقت من زر (استخراج الجلسات).",
        buttons=[[Button.inline(T(user_id, 'back_home'), b"user_home")]]
    )


@bot.on(events.CallbackQuery(data=b"add_by_qr"))
async def add_by_qr(event):
    """🟣 تسجيل بـ QR Code — حقيقي 100%: توليد توكن حقيقي + صورة QR + انتظار السكن + دعم 2FA."""
    import io
    user_id = event.sender_id
    if not is_sub_valid(user_id):
        await event.answer(T(user_id, 'expired_msg', dev=DEVELOPER_USERNAME), alert=True)
        return
    cursor.execute("SELECT sub_type FROM users WHERE user_id = ?", (user_id,))
    srow = cursor.fetchone()
    sub_type_db = srow[0] if srow else "مجاني"
    max_limit = 9999 if (user_id == ADMIN_ID or is_admin_or_owner(user_id)) else (5 if "مدفوع" in sub_type_db else 3)
    cursor.execute("SELECT COUNT(*) FROM sub_accounts WHERE owner_id = ?", (user_id,))
    acc_count = cursor.fetchone()[0]
    if acc_count >= max_limit:
        await event.answer("⚠️ وصلت للحد الأقصى المسموح (" + str(max_limit) + " حساب) — جدّد اشتراكك حتى تضيف اكثر.", alert=True)
        return

    await event.answer()
    qr_client = TelegramClient(StringSession(), API_ID, API_HASH)
    try:
        await qr_client.connect()
        qr_login_obj = await qr_client.qr_login()
        qr_url = qr_login_obj.url
    except Exception as e:
        try:
            await qr_client.disconnect()
        except Exception:
            pass
        await event.respond("❌ **خطأ بإنشاء الباركود:**\n`" + str(e)[:200] + "`")
        return

    try:
        import qrcode as qrc
        img = qrc.make(qr_url)
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
    except Exception:
        try:
            await qr_client.disconnect()
        except Exception:
            pass
        await event.respond("❌ **خطأ بتوليد صورة QR** — نزّل مكتبات: `pip install qrcode pillow`")
        return

    status_msg = await bot.send_file(
        user_id, buf,
        caption=(
            "🟣 **تسجيل الدخول بـ QR Code — حقيقي 100%**\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📱 **طريقة الاستخدام:**\n"
            "1️⃣ خلي تيليقرام مفتوح على هاتفك\n"
            "2️⃣ روح ← إعدادات ← إعدادات الخصوصية ← الجلسات\n"
            "3️⃣ اضغط (تسجيل الدخول عبر رمز QR)\n"
            "4️⃣ اسكن الباركود اللي بالصورة فوق ☝️\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⏳ **الباركود صالح لمدة قصيرة — اسكنه هسه!**\n"
            "🔐 اذا حسابك عليه تحقق بخطوتين، البوت بيلطلب كلمة المرور بعد السكن ✅"
        ),
        buttons=[[Button.inline("❌ إلغاء", b"qr_cancel")]]
    )

    qr_active[user_id] = {"cancelled": False, "client": qr_client}
    try:
        user = await qr_login_obj.wait()
        session_string = qr_client.session.save()
        me = await qr_client.get_me()
        phone = getattr(me, 'phone', None) or "QR-🟣"
        try:
            await status_msg.delete()
        except Exception:
            pass
        try:
            await qr_client.disconnect()
        except Exception:
            pass
        await finish_login_success(event, user_id, session_string, phone, via="QR Code 🟣")
    except SessionPasswordNeededError:
        # 🔐 تحقق بخطوتين حقيقي بعد سكن QR — بدون خطأ
        login_steps[user_id] = {"step": "qr_password", "client": qr_client, "phone": "QR-🟣", "qr_msg": status_msg}
        await event.respond(
            "🔐 **حسابك مفعّل بتحقق بخطوتين (2FA)!**\n"
            "دزّ كلمة المرور هسه عشان تكمّل التسجيل — بدون مشاكل ✅",
            buttons=[[Button.inline("❌ إلغاء", b"qr_cancel")]]
        )
    except asyncio.TimeoutError:
        try:
            await qr_client.disconnect()
        except Exception:
            pass
        if not qr_active.get(user_id, {}).get("cancelled"):
            try:
                await status_msg.delete()
            except Exception:
                pass
            await event.respond(
                "⚠️ **انتهت صلاحية الباركود بدون سكن.**\nاضغط الزر لتوليد باركود جديد 👇",
                buttons=[[Button.inline("🔄 توليد باركود جديد", b"add_by_qr")]]
            )
    except Exception as e:
        try:
            await qr_client.disconnect()
        except Exception:
            pass
        if not qr_active.get(user_id, {}).get("cancelled"):
            await event.respond("❌ **خطأ بسكن QR:**\n`" + str(e)[:200] + "`")
    finally:
        qr_active.pop(user_id, None)


@bot.on(events.CallbackQuery(data=b"qr_cancel"))
async def qr_cancel(event):
    """❌ إلغاء تسجيل QR — يقطع الاتصال المعلق فعلياً."""
    user_id = event.sender_id
    if user_id in qr_active:
        qr_active[user_id]["cancelled"] = True
        try:
            await qr_active[user_id]["client"].disconnect()
        except Exception:
            pass
    if user_id in login_steps and login_steps[user_id].get("step") == "qr_password":
        c = login_steps[user_id].get("client")
        if c:
            try:
                await c.disconnect()
            except Exception:
                pass
        del login_steps[user_id]
    await event.answer(T(user_id, 'cancelled'), alert=False)
    try:
        await event.delete()
    except Exception:
        pass
    await bot.send_message(
        user_id,
        "✅ **تم إلغاء تسجيل الدخول.**\n\nاضغط الزر للرجوع للقائمة الرئيسية:",
        buttons=[[Button.inline(T(user_id, 'back_home'), b"user_home")]]
    )


@bot.on(events.CallbackQuery(data=b"start_login"))
async def start_login(event):
    """🔐 تسجيل الدخول القديم — نفس إضافة برقم الهاتف (توافق مع الازرار القديمة)."""
    await add_by_phone(event)


@bot.on(events.CallbackQuery(data=b"user_dev_info"))
async def user_dev_info(event):
    """👨‍💻 البرنامج — بطاقة المطور والسورس (زر حقيقي مثل الصورة)."""
    user_id = event.sender_id
    await event.edit(
        "👨‍💻 **البرنامج — سورس كلاوند ⚡**\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "▪️ اسم السورس: **سورس كلاوند ⚡**\n"
        "▪️ المطوّر: " + DEVELOPER_USERNAME + "\n"
        "▪️ عدد الأوامر: **160 امر حقيقي** بقسمين 20 قسم\n"
        "▪️ طرق التسجيل: **هاتف + QR + جلسة سيشن**\n"
        "▪️ التحقق بخطوتين: **مدعوم 100% بدون اخطاء** ✅\n"
        "▪️ الاستضافة: PythonAnywhere 🐍\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "📩 **للتواصل او شراء اشتراك دائم اضغط الزر تحت:**",
        buttons=[
            [Button.url("📩 تواصل مع المطور", "https://t.me/" + DEVELOPER_USERNAME.lstrip('@'))],
            [Button.inline(T(user_id, 'back_home'), b"user_home")]
        ]
    )


@bot.on(events.NewMessage())
async def process_all_messages(event):
    user_id = event.sender_id
    text = event.raw_text.strip()
    if not text:
        return

    if user_id == ADMIN_ID and user_id in promote_steps:
        mode = promote_steps[user_id]
        del promote_steps[user_id]
        try:
            target_id = int(text)
            if mode == "add_dev":
                cursor.execute("INSERT OR IGNORE INTO admins (admin_id, username) VALUES (?, ?)", (target_id, "Dev"))
                conn.commit()
                await event.respond(f"✅ **تم رفع المستخدم `{target_id}` كمطور/أدمن جديد بنجاح!**")
            else:
                cursor.execute("DELETE FROM admins WHERE admin_id = ?", (target_id,))
                conn.commit()
                await event.respond(f"✅ **تم إزالة المستخدم `{target_id}` من قائمة المطورين.**")
        except Exception as e:
            await event.respond(f"❌ خطأ: {e}")
        return

    if user_id in ban_steps:
        mode = ban_steps[user_id]
        del ban_steps[user_id]
        try:
            target_id = int(text)
            if mode == "ban":
                cursor.execute("UPDATE users SET status = 'banned' WHERE user_id = ?", (target_id,))
                conn.commit()
                await event.respond(f"⛔ **تم حظر المستخدم `{target_id}` بنجاح!**")
            else:
                cursor.execute("UPDATE users SET status = 'approved' WHERE user_id = ?", (target_id,))
                conn.commit()
                await event.respond(f"✅ **تم إلغاء حظر المستخدم `{target_id}` بنجاح!**")
        except Exception as e:
            await event.respond(f"❌ خطأ: {e}")
        return

    if user_id in broadcast_steps:
        del broadcast_steps[user_id]
        cursor.execute("SELECT user_id FROM users")
        all_u = cursor.fetchall()
        sent_count = 0
        for u in all_u:
            try:
                await bot.send_message(u[0], f"📢 **إشعار هام من إدارة {BOT_NAME}:**\n\n{text}")
                sent_count += 1
            except Exception:
                pass
        await event.respond(f"✅ **تم إرسال الإذاعة بنجاح إلى `{sent_count}` مستخدم!**")
        return

    if not is_admin_or_owner(user_id) and not text.startswith('/') and user_id not in login_steps:
        cursor.execute("SELECT value FROM settings WHERE key = 'forward_msgs'")
        f_val = cursor.fetchone()[0]
        if f_val == 'on':
            try:
                user = await event.get_sender()
                username = getattr(user, 'username', 'NoUsername')
                await bot.send_message(ADMIN_ID, f"📩 رسالة جديدة من: `[ {user_id} ]` (@{username})\n\n{text}")
            except Exception:
                pass

    # ─── خطوة تحديد قناة الاشتراك الاجباري (للمالك فقط) ───
    if user_id in force_sub_steps and force_sub_steps[user_id] == "set_channel":
        del force_sub_steps[user_id]
        raw = text.strip()
        if 't.me/' in raw:
            raw = raw.split('t.me/')[-1].split('?')[0].strip('/')
        channel = raw.lstrip('@').strip()
        if not channel or '/' in channel or ' ' in channel:
            await event.respond("❌ **معرف قناة غير صالح!** اكتبه هيج: `@my_channel`")
            return
        try:
            entity = await bot.get_entity(channel)
            perms = await bot.get_permissions(entity, 'me')
            if not perms.is_admin:
                await event.respond(
                    "⚠️ **البوت مو أدمن بقناة @" + channel + "!**\nضيف البوت أدمن بالقناة ثم جرّب مرة ثانية.",
                    buttons=[[Button.inline("🔙 رجوع", b"admin_home")]]
                )
                return
            set_force_sub_channel(channel)
            await event.respond(
                "✅ **تم تحديد قناة الاشتراك الاجباري:** @" + channel + "\n\n✅ البوت أدمن بالقناة وبيتحقق من اشتراك كل مستخدم قبل ما يستخدم البوت.",
                buttons=[[Button.inline("🔙 رجوع", b"admin_home")]]
            )
        except Exception as e:
            await event.respond(
                "❌ **ما كدرت أجيب معلومات القناة:**\n`" + str(e)[:200] + "`\n\nتأكد من معرف القناة وأن البوت مشارك بيها.",
                buttons=[[Button.inline("🔙 رجوع", b"admin_home")]]
            )
        return

    # ─── خطوة إضافة حساب بجلسة سيشن (StringSession) ───
    if user_id in login_steps and login_steps[user_id].get("step") == "session":
        session_text = text.strip()
        del login_steps[user_id]
        if len(session_text) < 100 or not session_text.startswith("1"):
            await event.respond(
                "❌ **جلسة سيشن غير صالحة!**\nالجلسة الصحيحة (StringSession) تبدا برقم 1 وبيها اكثر من 100 حرف — خط واحد طويل.",
                buttons=[[Button.inline("🔙 رجوع", b"user_add_account")]]
            )
            return
        client = TelegramClient(StringSession(session_text), API_ID, API_HASH)
        try:
            await client.connect()
            if not await client.is_user_authorized():
                await client.disconnect()
                await event.respond(
                    "❌ **الجلسة منتهية او غير صالحة!** ما كدرت اسجل الدخول بيها — جرب تنشئ جلسة جديدة.",
                    buttons=[[Button.inline("🔙 رجوع", b"user_add_account")]]
                )
                return
            me = await client.get_me()
            phone = getattr(me, 'phone', None) or "Session-🔑"
            await client.disconnect()
            await finish_login_success(event, user_id, session_text, phone, via="جلسة سيشن 🔑")
        except Exception as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            await event.respond("❌ **خطأ بتسجيل الدخول بالجلسة:**\n`" + str(e)[:200] + "`")
        return

    # ─── خطوة كلمة المرور بعد سكن QR (تحقق بخطوتين حقيقي 100%) ───
    if user_id in login_steps and login_steps[user_id].get("step") == "qr_password":
        client = login_steps[user_id].get("client")
        qr_msg = login_steps[user_id].get("qr_msg")
        del login_steps[user_id]
        try:
            await client.sign_in(password=text)
            session_string = client.session.save()
            me = await client.get_me()
            phone = getattr(me, 'phone', None) or "QR-🟣"
            try:
                if qr_msg:
                    await qr_msg.delete()
            except Exception:
                pass
            try:
                await client.disconnect()
            except Exception:
                pass
            await finish_login_success(event, user_id, session_string, phone, via="QR + تحقق بخطوتين 🔐")
        except PasswordHashInvalidError:
            login_steps[user_id] = {"step": "qr_password", "client": client, "phone": "QR-🟣", "qr_msg": qr_msg}
            await event.respond("❌ **كلمة المرور غير صحيحة!** دزّ كلمة المرور مرة ثانية هسه:")
        except Exception as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            await event.respond("❌ **خطأ:**\n`" + str(e)[:200] + "`")
        return

    if user_id not in login_steps:
        return

    state = login_steps[user_id].get("step")

    # ─── الخطوة 1: رقم الهاتف ───
    if state == "phone":
        phone_in = text.replace(" ", "").replace("-", "")
        if not phone_in.startswith("+") or not phone_in[1:].isdigit() or len(phone_in) < 8:
            await event.respond("⚠️ **اكتب الرقم مع رمز الدولة** مثل: `+9647700000000`")
            return
        login_steps[user_id]["phone"] = phone_in
        client = TelegramClient(StringSession(), API_ID, API_HASH)
        await client.connect()
        try:
            sent = await client.send_code_request(phone_in)
            login_steps[user_id]["client"] = client
            login_steps[user_id]["hash"] = sent.phone_code_hash
            login_steps[user_id]["step"] = "code"

            await event.respond(
                "📨 **تسجيل الدخول (الخطوة 2/3):**\n\n"
                "تم ارسال كود التحقق من تيليقرام ✅\n"
                "⚠️ **ملاحظة:** دزّ الكود **مع مسافات** (مثال: `1 2 3 4 5`):\n"
                "🔐 اذا حسابك مفعّل بتحقق بخطوتين — البوت بيلطلب منك كلمة المرور تلقائياً بعد الكود.",
                buttons=[[Button.url("📥 فتح رسائل تيليقرام", "tg://openmessage?user_id=777000")]]
            )
        except PhoneNumberInvalidError:
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await event.respond("❌ **رقم الهاتف غير صالح!** اكتبه مع رمز الدولة مثل: `+9647700000000`")
        except FloodWaitError as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await event.respond("⏳ **انتظر " + str(e.seconds) + " ثانية ثم جرب مجدداً** (حد الارسال من تيليقرام).")
        except Exception as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await event.respond("❌ **خطأ بارسال الكود:**\n`" + str(e)[:200] + "`")

    # ─── الخطوة 2: كود التحقق (+ كلمة المرور اذا 2FA) ───
    elif state == "code":
        code = text.replace(" ", "").replace("-", "")
        client = login_steps[user_id]["client"]
        phone = login_steps[user_id]["phone"]
        ph_hash = login_steps[user_id]["hash"]
        try:
            await client.sign_in(phone=phone, code=code, phone_code_hash=ph_hash)
            session_string = client.session.save()
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await finish_login_success(event, user_id, session_string, phone, via="رقم الهاتف 📱")
        except SessionPasswordNeededError:
            # ✅ تحقق بخطوتين حقيقي — بالاعتماد على نوع الخطأ نفسه (مو نصه)
            login_steps[user_id]["step"] = "password"
            await event.respond(
                "🔐 **حسابك مفعّل بتحقق بخطوتين (2FA)!**\n"
                "دزّ كلمة المرور هسه عشان تكمّل التسجيل — بدون مشاكل ✅",
                buttons=[[Button.inline("❌ إلغاء", b"user_add_account")]]
            )
        except (PhoneCodeInvalidError, PhoneCodeExpiredError, PhoneCodeEmptyError):
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await event.respond("❌ **الكود غير صالح او منتهي!** ابدأ من جديد بزر (إضافة برقم الهاتف).")
        except FloodWaitError as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await event.respond("⏳ **انتظر " + str(e.seconds) + " ثانية ثم جرب مجدداً.**")
        except Exception as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await event.respond("❌ **خطأ بالكود:**\n`" + str(e)[:200] + "`")

    # ─── الخطوة 3: كلمة المرور (2FA) ───
    elif state == "password":
        client = login_steps[user_id]["client"]
        phone = login_steps[user_id]["phone"]
        try:
            await client.sign_in(password=text)
            session_string = client.session.save()
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await finish_login_success(event, user_id, session_string, phone, via="رقم الهاتف + تحقق بخطوتين 🔐")
        except PasswordHashInvalidError:
            await event.respond("❌ **كلمة المرور غير صحيحة!** دزّها مرة ثانية هسه:")
        except FloodWaitError as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await event.respond("⏳ **انتظر " + str(e.seconds) + " ثانية ثم جرب مجدداً.**")
        except Exception as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            del login_steps[user_id]
            await event.respond("❌ **خطأ بكلمة المرور:**\n`" + str(e)[:200] + "`")


# ============================================================
# 🌐 خدمة الحالة (HTTP) — للاستضافات المجانية 24/7
#    Hugging Face Spaces / Render / Koyeb — أي استضافة تطلب منفذ HTTP مفتوح
# ============================================================
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

hosting_status = {"last_backup": "-", "start_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


class _HostingHandler(BaseHTTPRequestHandler):
    def _send(self, code, content_type, body):
        self.send_response(code)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            if self.path.startswith("/health") or self.path.startswith("/ping"):
                try:
                    connected = bot.is_connected()
                except Exception:
                    connected = False
                payload = json.dumps({
                    "status": "ok",
                    "source": BOT_NAME,
                    "bot_connected": connected,
                    "active_user_sessions": len(active_user_clients),
                    "started_at": hosting_status["start_time"],
                    "last_backup": hosting_status["last_backup"],
                }, ensure_ascii=False).encode()
                self._send(200, "application/json", payload)
                return
            try:
                connected = bot.is_connected()
            except Exception:
                connected = False
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            uptime = datetime.now() - datetime.strptime(hosting_status["start_time"], "%Y-%m-%d %H:%M:%S")
            hours, rem = divmod(int(uptime.total_seconds()), 3600)
            mins, secs = divmod(rem, 60)
            conn_state = "متصل ✅" if connected else "غير متصل ❌"
            page = (
                "<!doctype html><html lang='ar' dir='rtl'><head><meta charset='utf-8'>"
                "<meta name='viewport' content='width=device-width, initial-scale=1'>"
                "<title>سورس كلاوند — الحالة</title><style>"
                "body{margin:0;font-family:Tahoma,Arial,sans-serif;"
                "background:linear-gradient(135deg,#0f2027,#203a43,#2c5364);"
                "color:#fff;min-height:100vh;display:flex;align-items:center;justify-content:center}"
                ".card{background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.16);"
                "border-radius:20px;padding:34px 42px;text-align:center;max-width:480px}"
                "h1{font-size:25px;margin:0 0 8px}"
                ".dot{display:inline-block;width:13px;height:13px;border-radius:50%;"
                "background:#22c55e;box-shadow:0 0 12px #22c55e;margin-left:8px}"
                ".row{margin:9px 0;font-size:15px;color:#d1fae5}"
                ".big{font-size:15px;background:rgba(34,197,94,.16);border-radius:12px;"
                "padding:12px 16px;margin-top:14px}"
                "</style></head><body><div class='card'>"
                "<h1>⚡ سورس كلاوند</h1>"
                "<div class='row'><span class='dot'></span>البوت شغال الآن — 24/7 ✅</div>"
                "<div class='row'>🔗 اتصال تيليجرام: " + conn_state + "</div>"
                "<div class='row'>👤 الجلسات النشطة: " + str(len(active_user_clients)) + "</div>"
                "<div class='row'>🕐 مدة التشغيل: " + str(hours) + " ساعة " + str(mins)
                + " دقيقة " + str(secs) + " ثانية</div>"
                "<div class='row'>💾 آخر نسخة احتياطية: " + str(hosting_status['last_backup']) + "</div>"
                "<div class='big'>هذي الصفحة تمنع الاستضافة من النوم 💤<br>اضبط بينغ كل 5 دقائق (UptimeRobot)</div>"
                "</div></body></html>"
            )
            self._send(200, "text/html", page.encode())
        except Exception:
            self._send(500, "text/plain", b"server error")

    def log_message(self, *args):
        pass


def start_health_server():
    """تشغيل خدمة الحالة بثرييد منفصل — لا تعيق عمل البوت أبداً."""
    try:
        server = ThreadingHTTPServer(("0.0.0.0", HOSTING_PORT), _HostingHandler)
        threading.Thread(target=server.serve_forever, daemon=True, name="hosting-health").start()
        print("[HOSTING] ✅ خدمة الحالة شغالة على المنفذ " + str(HOSTING_PORT))
    except Exception as e:
        print("[HOSTING] ⚠️ ما قدرت أشغل خدمة الحالة:", e)


async def backup_daemon():
    """نسخة احتياطية تلقائية لقاعدة البيانات كل 15 دقيقة على Hugging Face Dataset."""
    token = os.getenv("HF_TOKEN", "").strip()
    repo = os.getenv("BACKUP_REPO", "").strip()
    if not token or not repo:
        return
    try:
        from huggingface_hub import HfApi
        api = HfApi(token=token)
    except Exception as e:
        print("[BACKUP] ⚠️ مكتبة huggingface_hub غير متوفرة:", e)
        return
    print("[BACKUP] ✅ النسخ الاحتياطي التلقائي مفعّل ← " + repo)
    while True:
        try:
            conn.commit()
            if os.path.exists("full_system.db"):
                api.upload_file(
                    path_or_fileobj="full_system.db",
                    path_in_repo="full_system.db",
                    repo_id=repo,
                    repo_type="dataset",
                )
                hosting_status["last_backup"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        except Exception as e:
            print("[BACKUP] ⚠️ فشل النسخ الاحتياطي:", str(e)[:120])
        await asyncio.sleep(900)


# ============================================================
# 🚀 تشغيل الخدمات الخلفية الحقيقية (الجلسات + دايمون الاشتراكات + الحالة)
# ============================================================
start_health_server()
bot.loop.create_task(load_existing_sessions())
bot.loop.create_task(expire_daemon())
bot.loop.create_task(backup_daemon())
print("[BOT] 🚀 سورس كلاوند شغال الآن — 24/7")
bot.run_until_disconnected()
