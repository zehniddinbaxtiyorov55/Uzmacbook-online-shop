"""Do'kon boti: Mini App (Billz tovarlari), /start, /id, /kanal, /hisobot (kunlik savdo hisoboti),
admin panel (admin.py), «📢 Kanalga post» (post_bot.py, faqat xodimlar uchun),
«📣 Guruhga reklama berish» — guruh himoyasi (group_guard.py).
Javob beruvchi AI bot (bot.py) dan alohida ishlaydi."""
import asyncio, hashlib, logging, os, re, time
import aiohttp
from aiohttp import web
from aiogram.webhook.aiohttp_server import SimpleRequestHandler
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
                           ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove, WebAppInfo)
import admin
import db
import group_guard
import post_bot
import post_format
import report
import settings
import webapp

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("BOT")

BOT_TOKEN = os.environ["BOT_TOKEN"]
BILLZ_SECRET = os.environ["BILLZ_SECRET_KEY"]
BILLZ_URL = os.environ.get("BILLZ_URL", "https://api-admin.billz.ai")
BILLZ_PLATFORM = os.environ.get(
    "BILLZ_PLATFORM_ID", "7d4a4c38-dd84-4902-b744-0488b80a4c01")

# Cashback balansi: cashback Apps Script'ning /exec manzili (?phone=...&key=... -> {"text": ...})
CASHBACK_API = os.environ.get("CASHBACK_API", "").strip()
CASHBACK_KEY = os.environ.get("CASHBACK_KEY", "").strip()
# "Savollar va takliflar" tugmasi shu lichkaga olib boradi
QUESTIONS_CONTACT = os.environ.get("QUESTIONS_CONTACT", "sherxonjumayev").lstrip("@")

BOT_NAME = "Uzmacbook / MagicPro.uz"

WELCOME = (
    "Assalomu alaykum! \U0001F44B\n"
    "%s rasmiy botiga xush kelibsiz.\n\n"
    "Bu bot orqali:\n"
    "• MacBooklarni ko'rish va buyurtma berish\n"
    "• Muddatli to'lov shartlarini bilish\n"
    "• Garantiya shartlari\n"
    "• 24/7 servis\n"
    "• Cashback hisobingizni tekshirish\n"
    "• Savol va takliflaringizni yuborish\n\n"
    "Kerakli bo'limni tanlang \U0001F447" % BOT_NAME)

INSTALL_TEXT = (
    "\U0001F4B3 Muddatli to'lov shartlari\n\n"
    "Muddatli to'lov hozircha faqat MacBooklar uchun.\n\n"
    "• Mahsulot narxining 50% i oldindan to'lanadi.\n"
    "• Qolgan summa oylarga teng bo'lib to'lanadi.\n"
    "• Qolgan summaga har oy uchun 6% ustama qo'shiladi.\n"
    "• Muddat: eng kami 3 oy, eng ko'pi 8 oy.\n"
    "• ⚠️ Oylik to'lov muddatida qilinmasa va oldindan ogohlantirilmasa, MacBook bloklanadi.\n\n"
    "Misol — $2000 lik MacBook, 3 oyga:\n"
    "• Oldindan (50%): $1000\n"
    "• Qolgan summa: $1000\n"
    "• Ustama: har oy 6% × 3 oy = 18% → $1000 × 18% = $180\n"
    "• Bo'lib to'lanadigan qism: $1000 + $180 = $1180\n"
    "• Oyiga: $1180 ÷ 3 ≈ $393\n"
    "• Umumiy: $2180\n\n"
    "O'zingizga kerakli narx va muddat bo'yicha hisoblash uchun \U0001F9EE Nasiya kalkulator "
    "tugmasini bosing \U0001F447")

WARRANTY_TEXT = (
    "\U0001F6E1 Kafolat va savdo shartlari\n\n"
    "✅ Halol savdo\n"
    "Sotuvchi Mac'ning barcha ma'lum kamchiliklarini oldindan aytadi. "
    "Mac'ni joyida tekshirib qabul qilasiz.\n\n"
    "\U0001F6E0 Bepul kafolat — 3 oy\n"
    "Xariddan keyin 3 oy ichida sizning aybingizsiz apparat nuqsoni chiqsa, do'kon bepul "
    "ta'mirlaydi. Ta'mirlab bo'lmasa yoki ta'mir narxi Mac narxining 50% idan oshsa — "
    "Mac almashtirib beriladi.\n\n"
    "\U0001F510 MDM / iCloud kafolati\n"
    "MDM bilan sotilgan Mac qulflanib qolsa, do'kon uni bepul ochib beradi. "
    "Ocha olmasa — Mac almashtirib beriladi.\n\n"
    "\U0001F504 Trade-in\n"
    "Mac'ingizni boshqasiga almashtirmoqchi bo'lsangiz, do'kon uni bozor narxidan "
    "qimmatroq baholab oladi.\n\n"
    "⚠️ Kafolatga kirmaydi\n"
    "• tushib ketish, urilish, suyuqlik tegishi va xaridor yetkazgan boshqa zarar\n"
    "• do'kon muhri buzilgan yoki Mac boshqa ustada ochilgan bo'lsa — kafolat bekor bo'ladi\n"
    "• dasturiy muammolar, o'zingiz qo'ygan parol yoki iCloud bloki\n"
    "• batareyaning eskirishi (foiz tushishi, sikl ko'payishi, \"Service\" yozuvi)\n\n"
    "\U0001F4CB Kafolatdan foydalanish\n"
    "Kafolat qog'ozi bilan keling. Do'kon Mac'ni 3 ish kuni ichida tekshiradi, "
    "ta'mir 14 kungacha davom etadi.\n\n"
    "\U0001F4E6 Buyurtma (zakaz)\n"
    "• Oldindan to'lov: 900$ gacha — 50$, 900$ dan yuqori — narxning 50%. "
    "100% oldindan to'lasangiz — chegirma.\n"
    "• Yetkazish: 5–10 kun. 15 kun ichida kelmasa yoki tavsifga mos kelmasa — "
    "oldindan to'lov to'liq qaytariladi.\n"
    "• Tovar tavsifga mos kelib, olishdan bosh tortsangiz — oldindan to'lov qaytarilmaydi.\n\n"
    "Kafolat tugagandan keyingi yordam: \U0001F527 24/7 Servis.")

# 24/7 servis matni: standart shu yerda, admin panel > Sozlamalar orqali o'zgartiriladi
SERVICE_TEXT = os.environ.get("SERVICE_TEXT", "").strip() or (
    "\U0001F527 24/7 Servis\n\n"
    "Bizdan MacBook olgan bo'lsangiz, servis (ta'mirlash) xarajatlarini do'kon "
    "o'z zimmasiga oladi. Qoplanadigan summa MacBook narxiga bog'liq:\n\n"
    "\U0001F4BB 600$ gacha — 600 000 so'mgacha\n"
    "\U0001F4BB 601–1000$ — 1 000 000 so'mgacha\n"
    "\U0001F4BB 1001–1500$ — 1 500 000 so'mgacha\n"
    "\U0001F4BB 1500$ dan yuqori — 1 800 000 so'mgacha\n\n"
    "✅ Nosozlik kimning aybi bilan chiqqanidan qat'i nazar qoplanadi — "
    "hatto o'zingizning aybingiz bilan bo'lsa ham.\n"
    "☝ Qoplash bir marta amalga oshiriladi.\n"
    "\U0001F3EA Ta'mir faqat do'kon orqali qilinadi.\n\n"
    "Muammo chiqsa, kunning istalgan vaqtida ✍ Savollar va takliflar orqali "
    "yozing — yordam beramiz.")

INFO_KEYS = ("install", "warranty", "service")

cashback_pending = set()  # cashback uchun raqam kutilayotgan user_id lar
calc_pending = set()      # nasiya kalkulatori uchun narx kutilayotgan user_id lar
cashback_info = {}        # user_id -> oxirgi balans ma'lumoti ("Nega cashback yo'q?" uchun)

CASHBACK_HOW = (
    "\U0001F4B0 Cashback qanday ishlaydi?\n\n"
    "1️⃣ Bizdan MacBook olganingizda sizga shaxsiy promokod beriladi.\n"
    "2️⃣ Do'stingiz shu promokod bilan MacBook olsa, ikkalangizga ham cashback yoziladi.\n"
    "3️⃣ Promokod 3 oy amal qiladi va 2 ta do'st uchun ishlaydi.\n"
    "4️⃣ To'plangan cashbackni keyingi xaridingizda ishlatasiz.\n\n"
    "Hisobingizni ko'rish uchun pastdagi tugma orqali raqamingizni yuboring \U0001F447")

NOT_BOUGHT = (
    "Siz hali bizdan MacBook olmagansiz — demak eng foydali qismi hali oldinda \U0001F642\n\n"
    "\U0001F381 Bizdan MacBook olsangiz:\n"
    "• shaxsiy promokodingiz bo'ladi;\n"
    "• do'stingiz shu kod bilan MacBook olsa, sizga ham, unga ham cashback yoziladi "
    "(2 ta do'stgacha);\n"
    "• to'plangan cashback bilan keyingi xaridingiz arzonroq tushadi.\n\n"
    "Ya'ni MacBookni bir marta olasiz, foydasi esa keyin ham kelaveradi.\n\n"
    "\U0001F6E1 3 oy kafolat, \U0001F527 24/7 servis va \U0001F4B3 bo'lib to'lash ham bor.\n\n"
    "\U0001F447 O'zingizga mos MacBookni \U0001F6CD Online do'kondan tanlang.\n\n"
    "(Agar bizdan xarid qilgan bo'lsangiz, xaridda boshqa raqam yozilgan bo'lishi mumkin — "
    "✍ Savollar va takliflar orqali yozing.)")


# Admin panelda o'zgartirilmagan bo'lsa shu matnlar ishlatiladi
settings.DEFAULTS.update(
    welcome=WELCOME, install=INSTALL_TEXT, warranty=WARRANTY_TEXT, service=SERVICE_TEXT,
    cashback_how=CASHBACK_HOW, not_bought=NOT_BOUGHT, questions_contact=QUESTIONS_CONTACT)


def parse_cashback(text):
    """Apps Script javob matnidan kerakli ma'lumotlarni ajratadi."""
    t = text or ""
    if "topilmadi" in t:
        return {"found": False}

    def money(rx):
        mm = re.search(rx, t)
        return float(mm.group(1)) if mm else 0.0
    friends = [int(x) for x in re.findall(r"do'stlar:\s*(\d+)", t)]
    return {
        "found": True,
        "left": money(r"Hisobingizdagi cashback:\s*\$([\d.]+)"),
        "used": money(r"ishlatilgan:\s*\$([\d.]+)"),
        "codes": re.findall(r"Promokod:\s*(\S+)", t),
        "statuses": [s.strip() for s in re.findall(r"Holati:\s*([^\n(]+)", t)],
        "friends": sum(friends),
    }


def why_no_cashback(info):
    lines = ["❓ Nega cashback yo'q?\n",
             "Cashback o'zingizning xaridingiz uchun berilmaydi. U faqat do'stingiz "
             "sizning promokodingiz bilan MacBook olganda yoziladi."]
    codes = info.get("codes") or []
    active = any(s.lower().startswith("faol") for s in info.get("statuses") or [])
    code = codes[0] if codes else ""
    if info.get("used", 0) > 0:
        lines.append("• Avval yozilgan cashbackingiz ($%s) keyingi xaridingizda ishlatilgan."
                     % ("%g" % info["used"]))
    if info.get("friends", 0) == 0:
        if code and active:
            lines.append("• Hozircha promokodingiz (%s) bilan hech kim xarid qilmagan. "
                         "Uni do'stlaringizga yuboring." % code)
        elif code:
            lines.append("• Promokodingiz (%s) muddati tugagan yoki faol emas." % code)
        else:
            lines.append("• Promokodingiz hali berilmagan.")
    else:
        lines.append("• Do'stingiz yaqinda xarid qilgan bo'lsa, cashback hisobga biroz "
                     "kechroq tushishi mumkin.")
    if not active and info.get("friends", 0) >= 2:
        lines.append("• Promokod 2 ta do'st uchun ishlatib bo'lingan.")
    lines.append("\n\U0001F4A1 Muhim: do'stingiz xarid paytida promokodni sotuvchiga aytishi shart, "
                 "aks holda cashback yozilmaydi.")
    lines.append("Savol bo'lsa: ✍ Savollar va takliflar.")
    return "\n".join(lines)

bot = Bot(BOT_TOKEN)
dp = Dispatcher()
# Guruh xabarlari birinchi shu yerda: reklama tekshiriladi va ular do'kon botining boshqa qismlariga
# (salom javobi, post bo'limi, mijozlar bazasi) o'tmaydi. Shuning uchun eng birinchi turadi.
dp.message.outer_middleware(group_guard.mw)
dp.message.outer_middleware(report.remember_mw)  # hisobot @username orqali topilishi uchun


async def track_mw(handler, event, data):
    """Botga yozgan / tugma bosgan har bir mijozni bazaga yozadi (admin panel va xabar yuborish uchun)."""
    try:
        chat = getattr(getattr(event, "message", None) or event, "chat", None)
        if chat is None or chat.type == "private":
            db.touch_user(getattr(event, "from_user", None))
    except Exception:
        log.exception("BOT: mijozni bazaga yozib bo'lmadi")
    return await handler(event, data)


dp.message.outer_middleware(track_mw)
dp.callback_query.outer_middleware(track_mw)
billz = {"token": ""}


# ---------- Billz ----------
def num(x):
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, dict):
        x = x.get("amount") or x.get("value") or x.get("price")
    s = re.sub(r"[^\d.,\-]", "", str(x or ""))
    if s.count(",") > 1 or ("," in s and "." in s):
        s = s.replace(",", "")
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


async def billz_login(session):
    async with session.post(BILLZ_URL + "/v1/auth/login",
                            json={"secret_token": BILLZ_SECRET},
                            headers={"platform-id": BILLZ_PLATFORM}) as r:
        body = await r.json(content_type=None)
        if r.status != 200:
            raise RuntimeError("login status=%s body=%s" % (r.status, str(body)[:200]))
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    token = data.get("access_token") or data.get("token")
    if not token:
        raise RuntimeError("login javobida token yo'q")
    billz["token"] = token


async def billz_get(session, params):
    for attempt in (1, 2):
        if not billz["token"]:
            await billz_login(session)
        headers = {"Authorization": "Bearer " + billz["token"], "platform-id": BILLZ_PLATFORM}
        async with session.get(BILLZ_URL + "/v2/products", params=params, headers=headers) as r:
            if r.status == 401 and attempt == 1:
                billz["token"] = ""
                continue
            body = await r.json(content_type=None)
            if r.status != 200:
                raise RuntimeError("products status=%s body=%s" % (r.status, str(body)[:200]))
            return body


async def billz_products(include_empty, max_pages):
    out = []
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as session:
        for page in range(1, max_pages + 1):
            body = await billz_get(session, {
                "page": page, "limit": 100,
                "include_empty_stocks": "true" if include_empty else "false"})
            items = body.get("products") or []
            out.extend(items)
            if len(items) < 100:
                break
    return out


# ---------- Telegram ----------
def main_menu(user=None):
    """user berilsa va unga ruxsat bo'lsa — «📢 Kanalga post» tugmasi ham qo'shiladi (mijozlar ko'rmaydi)."""
    rows = []
    if webapp.URL:
        rows.append([InlineKeyboardButton(
            text="🛍 Online do'kon", web_app=WebAppInfo(url=webapp.URL))])
    rows.append([
        InlineKeyboardButton(text="💳 Muddatli to'lov", callback_data="info:install"),
        InlineKeyboardButton(text="🛡 Garantiya", callback_data="info:warranty"),
    ])
    rows.append([
        InlineKeyboardButton(text="🔧 24/7 Servis", callback_data="info:service"),
        InlineKeyboardButton(text="💰 Cashbackim", callback_data="cash:start"),
    ])
    rows.append([InlineKeyboardButton(text="✍️ Savollar va takliflar", callback_data="ask:start")])
    for staff in (post_bot.menu_row(user), group_guard.menu_row(user)):
        if staff:
            rows.append(staff)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="⬅️ Menyu", callback_data="menu")]])


async def fetch_cashback(phone):
    """Cashback Apps Script'dan balans matnini oladi. Ulanmasa yoki xato bo'lsa None."""
    if not CASHBACK_API:
        return None
    params = {"phone": phone}
    if CASHBACK_KEY:
        params["key"] = CASHBACK_KEY
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
            async with s.get(CASHBACK_API, params=params) as r:
                data = await r.json(content_type=None)
        if isinstance(data, dict):
            return data.get("text")
    except Exception:
        log.exception("BOT: cashback API xatosi")
    return None


@dp.message(CommandStart())
async def on_start(m: Message, command: CommandObject):
    if m.from_user:
        post_bot.reset(m.from_user.id)
        group_guard.reset(m.from_user.id)
        calc_pending.discard(m.from_user.id)
    key = (command.args or "").strip()
    if key in INFO_KEYS and m.from_user:
        await start_info(m, key)
        return
    await m.answer(settings.get("welcome"), reply_markup=main_menu(m.from_user))


async def start_info(m: Message, key):
    """Kanal postidagi «Batafsil» linki (t.me/<bot>?start=install) — botdagi «💳 Muddatli to'lov» tugmasi
    bosilgandek: obuna tekshiriladi, keyin shartlar va «🧮 Nasiya kalkulator» tugmasi."""
    if not await is_subscribed(m.from_user.id):
        await m.answer(SUB_TEXT, reply_markup=sub_kb("info:" + key))
        return
    await m.answer(settings.get(key), reply_markup=install_kb() if key == "install" else back_kb())


# ---------- 📢 Majburiy obuna (🛍 Online do'kondan boshqa hamma bo'limlar uchun) ----------
SUB_OK = ("member", "administrator", "creator")
sub_cache = {}  # user_id -> obuna tasdiqlangan vaqt


def sub_channel():
    ch = (settings.get("sub_channel") or os.environ.get("SUB_CHANNEL", "")
          or db.get_setting("post.uzmacbook.channel") or "").strip()
    if not ch:
        return ""
    if ch.lstrip("-").isdigit():
        return ch
    return "@" + ch.lstrip("@").split("/")[-1]


def sub_url(ch):
    return "https://t.me/%s" % ch.lstrip("@") if ch.startswith("@") else ""


async def is_subscribed(uid):
    ch = sub_channel()
    if not ch:
        return True
    if time.time() - sub_cache.get(uid, 0) < 600:
        return True
    try:
        mem = await bot.get_chat_member(ch, uid)
    except Exception as e:
        # Kanal noto'g'ri yoki bot admin emas — mijozni to'xtatib qo'ymaymiz
        log.warning("BOT: obunani tekshirib bo'lmadi (%s): %s — bot kanalda adminmi?", ch, e)
        return True
    ok = mem.status in SUB_OK or (mem.status == "restricted" and getattr(mem, "is_member", False))
    if ok:
        sub_cache[uid] = time.time()
    return ok


def sub_kb(action):
    rows = []
    url = sub_url(sub_channel())
    if url:
        rows.append([InlineKeyboardButton(text="📢 Kanalga obuna bo'lish", url=url)])
    rows.append([InlineKeyboardButton(text="✅ Obuna bo'ldim", callback_data="sub:" + action)])
    rows.append([InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


SUB_TEXT = ("📢 Bu bo'limdan foydalanish uchun avval kanalimizga obuna bo'ling.\n\n"
            "Kanalda yangi kelgan MacBooklar, narxlar va aksiyalar chiqib turadi.\n\n"
            "Obuna bo'lgach, «✅ Obuna bo'ldim» tugmasini bosing 👇")


async def gate(c: CallbackQuery, action):
    """Obuna bo'lmagan bo'lsa, obuna so'raydi va False qaytaradi."""
    if await is_subscribed(c.from_user.id):
        return True
    try:
        await c.message.edit_text(SUB_TEXT, reply_markup=sub_kb(action))
    except Exception:
        await c.message.answer(SUB_TEXT, reply_markup=sub_kb(action))
    await c.answer()
    return False


async def run_action(c: CallbackQuery, action):
    if action.startswith("info:"):
        await show_info(c, action.split(":", 1)[1])
    elif action == "cash:start":
        await start_cash(c)
    elif action == "calc:start":
        await start_calc(c)
    elif action == "ask:start":
        await show_ask(c)
    else:
        await c.answer()


@dp.callback_query(F.data.startswith("sub:"))
async def on_sub_check(c: CallbackQuery):
    action = c.data.split(":", 1)[1]
    sub_cache.pop(c.from_user.id, None)
    if not await is_subscribed(c.from_user.id):
        await c.answer("Hali obuna bo'lmagansiz. Avval kanalga obuna bo'ling 🙂", show_alert=True)
        return
    await run_action(c, action)


@dp.callback_query(F.data == "ask:start")
async def on_ask(c: CallbackQuery):
    if await gate(c, "ask:start"):
        await show_ask(c)


async def show_ask(c: CallbackQuery):
    user = (settings.get("questions_contact") or QUESTIONS_CONTACT).lstrip("@")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✍️ Menejerga yozish", url="https://t.me/%s" % user)],
        [InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu")]])
    text = "✍️ Savol yoki taklifingiz bo'lsa, menejerimizga yozing — tez orada javob beradi."
    try:
        await c.message.edit_text(text, reply_markup=kb)
    except Exception:
        await c.message.answer(text, reply_markup=kb)
    await c.answer()


@dp.callback_query(F.data.startswith("info:"))
async def on_info(c: CallbackQuery):
    if await gate(c, c.data):
        await show_info(c, c.data.split(":", 1)[1])


async def show_info(c: CallbackQuery, key):
    text = settings.get(key) if key in INFO_KEYS else None
    if text:
        kb = install_kb() if key == "install" else back_kb()
        try:
            await c.message.edit_text(text, reply_markup=kb)
        except Exception:
            await c.message.answer(text, reply_markup=kb)
    await c.answer()


# ---------- 🧮 Nasiya kalkulator (Muddatli to'lov ichida) ----------
CALC_ASK = ("🧮 Nasiya kalkulator\n\n"
            "Olmoqchi bo'lgan MacBookingiz narxini dollarda yozing.\n"
            "Masalan: 1200")
PRICE_MIN, PRICE_MAX = 100, 20000


def install_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🧮 Nasiya kalkulator", callback_data="calc:start")],
        [InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu")]])


def usd(x):
    x = round(float(x), 2)
    return "$%s" % (("{:,.0f}" if x == int(x) else "{:,.2f}").format(x).replace(",", " "))


def parse_price(text):
    t = (text or "").lower().replace("$", " ").replace("usd", " ").replace("dollar", " ")
    t = re.sub(r"(?<=\d)[\s,'](?=\d{3}\b)", "", t.strip())  # "1 200", "1,200"
    mm = re.search(r"\d+(?:[.,]\d+)?", t)
    if not mm:
        return None
    return float(mm.group(0).replace(",", "."))


def months_kb(price):
    p = webapp.plan()
    nums = list(range(p["min"], p["max"] + 1)) or list(range(3, 9))
    rows, row = [], []
    for mo in nums:
        row.append(InlineKeyboardButton(text="%d oy" % mo, callback_data="calc:%g:%d" % (price, mo)))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="✏️ Boshqa narx", callback_data="calc:start"),
                 InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def calc_text(price, months):
    p = webapp.plan()
    down, monthly, total = webapp.plan_calc(price, months, p)
    markup = total - price
    return ("🧮 Nasiya hisobi\n\n"
            "💻 MacBook narxi: %s\n"
            "📅 Muddat: %d oy\n\n"
            "💵 Oldindan to'lov (%g%%): %s\n"
            "📆 Oyiga: %s × %d oy\n"
            "➕ Ustama (qolgan summaga oyiga %g%%): %s\n"
            "💰 Jami: %s\n\n"
            "📌 Shartlar:\n"
            "• Muddat: eng kami %d oy, eng ko'pi %d oy.\n"
            "• ⚠️ Oylik to'lov muddatida qilinmasa va oldindan ogohlantirilmasa, "
            "MacBook bloklanadi.\n"
            "• Muddatli to'lov faqat MacBooklar uchun.\n\n"
            "Boshqa muddatni ko'rish uchun pastdan tanlang 👇"
            % (usd(price), months, p["down"], usd(down), usd(monthly), months,
               p["pct"], usd(markup), usd(total), p["min"], p["max"]))


@dp.callback_query(F.data == "calc:start")
async def on_calc_start(c: CallbackQuery):
    if await gate(c, "calc:start"):
        await start_calc(c)


async def start_calc(c: CallbackQuery):
    calc_pending.add(c.from_user.id)
    cashback_pending.discard(c.from_user.id)
    await c.message.answer(CALC_ASK, reply_markup=back_kb())
    await c.answer()


@dp.callback_query(F.data.startswith("calc:"))
async def on_calc_month(c: CallbackQuery):
    try:
        _, price, months = c.data.split(":")
        price, months = float(price), int(months)
    except ValueError:
        await c.answer()
        return
    text = calc_text(price, months)
    try:
        await c.message.edit_text(text, reply_markup=months_kb(price))
    except Exception:
        await c.message.answer(text, reply_markup=months_kb(price))
    await c.answer()


@dp.message(F.text, F.func(lambda m: m.from_user is not None and m.from_user.id in calc_pending))
async def on_calc_price(m: Message):
    if m.text.startswith("/"):
        calc_pending.discard(m.from_user.id)
        await m.answer(settings.get("welcome"), reply_markup=main_menu(m.from_user))
        return
    price = parse_price(m.text)
    if price is None or not PRICE_MIN <= price <= PRICE_MAX:
        await m.answer("Narxni dollarda raqam bilan yozing, masalan: 1200", reply_markup=back_kb())
        return
    calc_pending.discard(m.from_user.id)
    await m.answer("💻 Narx: %s\n\nNecha oyga bo'lib to'lamoqchisiz? 👇" % usd(price),
                   reply_markup=months_kb(price))


@dp.callback_query(F.data == "menu")
async def on_menu(c: CallbackQuery):
    post_bot.reset(c.from_user.id)
    calc_pending.discard(c.from_user.id)
    group_guard.reset(c.from_user.id)
    try:
        await c.message.edit_text(settings.get("welcome"), reply_markup=main_menu(c.from_user))
    except Exception:
        await c.message.answer(settings.get("welcome"), reply_markup=main_menu(c.from_user))
    await c.answer()


@dp.callback_query(F.data == "cash:start")
async def on_cash(c: CallbackQuery):
    if await gate(c, "cash:start"):
        await start_cash(c)


async def start_cash(c: CallbackQuery):
    cashback_pending.add(c.from_user.id)
    calc_pending.discard(c.from_user.id)
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True)
    await c.message.answer(settings.get("cashback_how"), reply_markup=kb)
    await c.answer()


@dp.callback_query(F.data == "cash:why")
async def on_cash_why(c: CallbackQuery):
    info = cashback_info.get(c.from_user.id)
    if not info:
        await c.message.answer("Avval 💰 Cashbackim orqali raqamingizni yuboring.",
                               reply_markup=main_menu(c.from_user))
    else:
        await c.message.answer(why_no_cashback(info), reply_markup=main_menu(c.from_user))
    await c.answer()


@dp.message(Command("id"))
async def on_id(m: Message):
    await m.answer("Chat ID: %s" % m.chat.id)


@dp.message(Command("kanal"))
async def on_kanal(m: Message, command: CommandObject):
    if not webapp.ADMIN:
        await m.answer("Avval server sozlamalariga (.env) ADMIN_CHAT_ID=%s qo'shing." % m.chat.id)
        return
    if str(m.chat.id) != webapp.ADMIN.strip():
        await m.answer("Bu buyruq faqat do'kon egasi uchun.")
        return
    ch = (command.args or "").strip()
    if not ch:
        await m.answer("Shunday yozing: /kanal @kanal_username")
        return
    try:
        me = await bot.get_me()
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
            text="🛍 Do'kon", url="https://t.me/%s?startapp" % me.username)]])
        msg = await bot.send_message(ch, "Do'konimizdan xarid qiling 👇", reply_markup=kb)
        await bot.pin_chat_message(ch, msg.message_id, disable_notification=True)
        await m.answer("Tayyor! Kanalga joylandi va qadaldi.")
    except Exception as e:
        await m.answer("Xato: %s\nBot kanalda adminmi?" % e)


@dp.message(F.contact)
async def on_contact(m: Message):
    """Kontakt: Mini App buyurtmasi uchun raqam saqlanadi; cashback so'ralgan bo'lsa balans ko'rsatiladi."""
    c = m.contact
    if not (m.from_user and c.user_id == m.from_user.id):
        await m.answer("Iltimos, faqat o'zingizning raqamingizni yuboring.")
        return
    phone = "+" + "".join(ch for ch in c.phone_number if ch.isdigit())
    db.set_phone(m.from_user.id, phone)
    log.info("BOT: telefon qabul qilindi: user %s", m.from_user.id)
    if m.from_user.id in cashback_pending:
        cashback_pending.discard(m.from_user.id)
        text = await fetch_cashback(phone)
        if not text:
            await m.answer("Hozircha cashback xizmatiga ulana olmadim. Birozdan keyin qayta "
                           "urinib ko'ring yoki ✍️ Savollar va takliflar orqali yozing.",
                           reply_markup=ReplyKeyboardRemove())
            await m.answer("Yana nimadir kerakmi?", reply_markup=main_menu(m.from_user))
            return
        info = parse_cashback(text)
        if not info["found"]:
            await m.answer("Tekshirdim 👌", reply_markup=ReplyKeyboardRemove())
            await m.answer(settings.get("not_bought"), reply_markup=main_menu(m.from_user))
            return
        cashback_info[m.from_user.id] = info
        await m.answer(text, reply_markup=ReplyKeyboardRemove())
        kb = main_menu(m.from_user)
        if info["left"] <= 0:
            kb.inline_keyboard.insert(0, [InlineKeyboardButton(
                text="❓ Nega cashback yo'q?", callback_data="cash:why")])
            await m.answer("Hisobingizda hozircha cashback yo'q. Sababini bilish uchun "
                           "pastdagi tugmani bosing 👇", reply_markup=kb)
        else:
            await m.answer("Yana nimadir kerakmi?", reply_markup=kb)


@dp.message(Command("hisobot"))
async def on_hisobot(m: Message, command: CommandObject):
    """Kunlik savdo hisoboti (report.py). Faqat REPORT_TO dagilar va ADMIN uchun."""
    if not await report.on_command(m, command.args or ""):
        await on_any(m)


# «📢 Kanalga post» (xodimlar) — umumiy javobdan OLDIN tekshiriladi.
# Dispatcher avval o'z handlerlarini, keyin ulangan routerlarni tekshiradi, shuning uchun
# "hamma xabarga salom" javobi alohida routerda va eng oxirida turadi.
dp.include_router(group_guard.router)   # guruh paneli (shaxsiy chatdagi kiritishlar post bo'limidan oldin)
dp.include_router(post_bot.router)
fallback = Router(name="fallback")


@fallback.message()
async def on_any(m: Message):
    await m.answer(settings.get("welcome"), reply_markup=main_menu(m.from_user))


dp.include_router(fallback)


async def go_live(secret):
    """Webhook va menyu tugmasini faqat o'z HTTPS manzilimiz ishlayotganda o'rnatamiz.
    Domen/SSL hali tayyor bo'lmasa, eski server (Render) ishlashda davom etadi, biz esa
    har 30 soniyada tekshirib turamiz."""
    url = webapp.URL + "api/alive"
    warned = False
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
        while True:
            try:
                async with s.get(url) as r:
                    if r.status == 200 and (await r.text()).strip() == webapp.ALIVE:
                        break
                    err = "status %s" % r.status
            except Exception as e:
                err = repr(e)
            if not warned:
                log.warning("BOT: %s hali ochilmayapti (%s). Domen DNS va SSL tayyor bo'lishini "
                            "kutyapman, har 30 soniyada tekshiraman.", url, err[:150])
                warned = True
            await asyncio.sleep(30)
    await bot.set_webhook(webapp.URL + "tg/" + secret, secret_token=secret,
                          allowed_updates=dp.resolve_used_update_types())
    await webapp.set_menu(bot)
    log.info("BOT: webhook rejimi yoqildi: %s", webapp.URL)


async def main():
    db.conn()
    db.mark_stuck_broadcasts()
    app = webapp.make_app(bot, billz_products, num)
    try:
        report.setup(app, bot, billz_login, billz, BILLZ_URL, BILLZ_PLATFORM, num, webapp.URL, webapp.ADMIN)
    except Exception:
        log.exception("BOT: kunlik hisobotni ulab bo'lmadi")
    admin.setup(app, bot, main_menu)
    post_bot.setup(bot, billz_products, plan_fn=webapp.plan)
    group_guard.setup(bot)
    try:
        post_format.INSTALL_URL = "https://t.me/%s?start=install" % (await bot.get_me()).username
    except Exception:
        log.exception("BOT: bot username olinmadi — postdagi «Batafsil» linksiz bo'ladi")
    secret = hashlib.sha256(BOT_TOKEN.encode()).hexdigest()[:32]
    if webapp.URL:
        SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=secret).register(
            app, path="/tg/" + secret)
    runner = web.AppRunner(app)
    await runner.setup()
    host = os.environ.get("HOST", "0.0.0.0")  # serverda 127.0.0.1 — tashqaridan faqat Caddy (HTTPS) orqali
    port = int(os.environ.get("PORT", "8080"))
    await web.TCPSite(runner, host, port).start()
    log.info("BOT: server %s:%s da ishga tushdi", host, port)
    try:
        report.start()  # kunlik hisobot standart o'chiq (REPORT_DAILY=1 bilan yoqiladi)
    except Exception:
        log.exception("BOT: kunlik hisobot jadvalini ishga tushirib bo'lmadi")
    post_bot.start()  # kanaldagi postlarni Billz bilan solishtirib turadi (sotildi / narx)
    if webapp.URL:
        asyncio.create_task(go_live(secret))
        asyncio.create_task(webapp.load())
        webapp.usd_rate()  # kursni orqa fonda yuklashni boshlaydi
        await asyncio.Event().wait()
    else:
        await bot.delete_webhook()
        await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
