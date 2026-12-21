"""«📢 Kanalga post» bo'limi (faqat admin va ruxsat berilgan xodimlar uchun).

Rasm yuboriladi -> Billz artikuli tanlanadi -> tayyor post chatga tashlanadi ->
«✅ Tasdiqlash» (kanalga) yoki «✏️ Tahrirlash» (bo'limlar: sarlavha, holati, rangi, battery sikl/yomkost,
xotira RAM/SSD, kafolat, komplekt, narx, muddatli to'lov) -> «✅ Tamom» -> post qayta chiqib, yana tasdiq so'raladi.
Tovar Billz'da sotilsa, kanaldagi postda narx ustidan chiziladi; narx o'zgarsa yangilanadi.

Admin (POST_ADMINS / post_config.ADMINS) "👥 Ruxsatlar" orqali boshqalarga ruxsat beradi.
Mijozlar bu bo'limni ko'rmaydi."""
import asyncio
import io
import json
import logging
import os
import re
import time
from datetime import date as Date, datetime, timedelta, timezone

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto,
                           InputMediaVideo, LinkPreviewOptions, Message)

import db
import item_photos
import post_config as cfg
import post_format as pf
import webapp
from post_format import esc

log = logging.getLogger("POST")
router = Router(name="post")
ctx = {"bot": None, "fetch": None}
H = ParseMode.HTML
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
PAGE = 8
MAX_MEDIA = 10
HOME_BTN = "📢 Kanalga post"

BRAND_FIELDS = [
    ("channel", "📢 Kanal"),
    ("loc_text", "📍 Manzil matni"),
    ("loc_url", "🗺 Manzil linki"),
    ("services_url", "🛠 Xizmatlar linki"),
    ("telegram_url", "✈️ Telegram linki"),
    ("instagram_url", "📷 Instagram linki"),
    ("managers", "👤 Menejerlar"),
]
SETTING_HINTS = {
    "channel": "Kanal @username yoki -100... ID sini yuboring.\nBot o'sha kanalda admin bo'lishi shart "
               "(post joylash va tahrirlash huquqi bilan).",
    "loc_text": "Postdagi manzil matnini yuboring, masalan: A-34 Hovli tomondan kirishda",
    "loc_url": "Manzil (xarita) linkini yuboring.",
    "services_url": "«Xizmatlar» so'ziga qo'yiladigan linkni yuboring.",
    "telegram_url": "Telegram kanal linkini yuboring, masalan: https://t.me/uzmacbook",
    "instagram_url": "Instagram linkini yuboring.",
    "managers": "Menejerlarni yuboring, har qatorda bittasi:\n910130770 | @sherxonjumayev",
}
PROMPTS = {
    "nomi": "📝 Nomini yozing, masalan: Macbook Pro",
    "chip": "📝 Chipni yozing, masalan: M1, M1 Pro, M2 Max, Intel Core i7",
    "dyum": "📝 Ekran dyuymini yozing, masalan: 13.3 yoki 14",
    "yil": "📝 Yilini yozing, masalan: 2020",
    "cycles": "🔄 Battery siklini yozing, masalan: 175",
    "health": "🔋 Battery yomkostini (foiz) yozing, masalan: 86",
    "ram": "💾 RAM ni yozing (GB), masalan: 16",
    "ssd": "💾 SSD ni yozing, masalan: 512 yoki 1TB",
    "price": "💵 Narxni yozing, masalan: 889  (so'mda bo'lsa: 8 900 000 so'm)",
    "tags": "#️⃣ Teglarni yozing, masalan: #macbookprom1pro #LLA",
    "holat": "🏷 Holati bahosini yozing, masalan: 8/10",
    "rang": "🎨 Rangini yozing, masalan: Silver",
}
# Qo'lda kiritilgandan keyin qaysi menyuga qaytiladi (bo'lmasa — tahrirlash menyusi)
RETURN_TO = {"cycles": "battery", "health": "battery", "ram": "xotira", "ssd": "xotira",
             "nomi": "title", "chip": "title", "dyum": "title", "yil": "title"}
SECTIONS = ("title", "nomi", "chip", "dyum", "yil", "partiya", "battery", "xotira", "kafolat", "komplekt",
            "inst", "holat", "rang", "manager")


# ---------- Ruxsatlar ----------
def admin_tokens():
    raw = os.environ.get("POST_ADMINS") or cfg.ADMINS
    ids, names = set(), set()
    for t in re.split(r"[\s,;]+", raw or ""):
        t = t.strip().lstrip("@")
        if not t:
            continue
        if t.lstrip("-").isdigit():
            ids.add(int(t))
        else:
            names.add(t.lower())
    return ids, names


def is_admin(u):
    if not u:
        return False
    ids, names = admin_tokens()
    return u.id in ids or (u.username or "").lower() in names


def acl():
    try:
        v = json.loads(db.get_setting("post.allowed") or "[]")
        return v if isinstance(v, list) else []
    except ValueError:
        return []


def save_acl(lst):
    db.set_setting("post.allowed", json.dumps(lst, ensure_ascii=False) if lst else "")


def is_allowed(u):
    """Admin yoki admin ruxsat bergan xodim."""
    if not u or getattr(u, "is_bot", False):
        return False
    if is_admin(u):
        return True
    uname = (u.username or "").lower()
    lst = acl()
    for e in lst:
        if e.get("id"):
            if e["id"] == u.id:
                return True
        elif uname and e.get("username") == uname:
            e["id"] = u.id            # @username bilan qo'shilgan edi — endi ID ni eslab qolamiz
            save_acl(lst)
            return True
    return False


def admin_ids():
    ids, names = admin_tokens()
    out = set(ids)
    for n in names:
        r = db.user_by_username(n)
        if r:
            out.add(r["id"])
    return out


def entry_name(e):
    parts = [e.get("name") or ""]
    if e.get("username"):
        parts.append("@" + e["username"])
    elif e.get("id"):
        parts.append("ID %s" % e["id"])
    return " ".join(p for p in parts if p).strip() or "?"


def menu_row(user):
    """Asosiy menyuga qo'shiladigan tugma (faqat ruxsati borlarga)."""
    if user is not None and is_allowed(user):
        return [InlineKeyboardButton(text=HOME_BTN, callback_data="pm:home")]
    return None


# ---------- Holat ----------
class Draft:
    def __init__(self):
        self.media = []        # [(message_id, "photo"|"video", file_id)]
        self.d = None
        self.query = ""
        self.page = 0
        self.list_ids = []
        self.list_msg = None
        self.awaiting = None   # qo'lda yozilayotgan maydon yoki "media"
        self.prompt = None
        self.opts = []
        self.preview = []
        self.panel = None
        self.busy = False
        self.after = None      # "confirm" — holati tanlangach tayyor post ko'rinishiga qaytish
        self.filt = {}         # ro'yxat filtri: nomi / chip / dyum
        self.fopts = []
        self.show_posted = False
        self.keys = []         # qaysi kanal(lar)ga joylanadi
        self.day = None        # vaqt tanlashda tanlangan kun (bugundan necha kun keyin)
        self.resched = None    # rejalashtirilgan postning vaqtini o'zgartirish (scheduled_posts.id)


drafts = {}
album_tasks = {}
setting_wait = {}   # user_id -> (brand, field)
grant_wait = set()  # ruxsat beriladigan odamni kutayotgan adminlar


def reset(uid):
    """Foydalanuvchi asosiy menyuga qaytsa — post rejimidan chiqadi."""
    drafts.pop(uid, None)
    setting_wait.pop(uid, None)
    grant_wait.discard(uid)
    t = album_tasks.pop(uid, None)
    if t:
        t.cancel()


def in_post_mode(uid):
    return uid in drafts or uid in setting_wait or uid in grant_wait


# ---------- Billz (o'z keshi: artikul va maydonlar kerak) ----------
_GROUP_RX = {}


def shown(x):
    """Tovar ro'yxatda chiqadimi: post_config.SHOW dagi guruhga kiradi va aksessuar emas."""
    text = " ".join([x["name"], x["sku"]] + list(x.get("categories") or []))
    if webapp.ACC_RX.search(text):
        return False
    for g in cfg.SHOW:
        pat = cfg.GROUPS.get(g)
        if not pat:
            continue
        rx = _GROUP_RX.get(pat) or _GROUP_RX.setdefault(pat, re.compile(pat, re.I))
        if rx.search(text):
            return True
    return False

class Stock:
    def __init__(self):
        self.items, self.raw = [], {}
        self.loaded_at = 0.0
        self.last_count = 0
        self.lock = asyncio.Lock()

    async def products(self, force=False):
        if not force and self.items and time.time() - self.loaded_at < 300:
            return self.items
        async with self.lock:
            if not force and self.items and time.time() - self.loaded_at < 300:
                return self.items
            raw = await ctx["fetch"](False, 30)
            items, by_id = [], {}
            for p in raw:
                try:
                    x = pf.extract(p)
                except Exception:
                    log.exception("POST: tovarni o'qib bo'lmadi: %s", p.get("name"))
                    continue
                if not x["id"] or x["qty"] <= 0:
                    continue
                x["show"] = shown(x)
                items.append(x)
                by_id[x["id"]] = p
            self.items, self.raw = items, by_id
            self.loaded_at = time.time()
            self.last_count = len(items)
            return items

    def visible(self):
        """Ro'yxatda ko'rinadiganlar: post_config.SHOW dagi guruh va admin panelda yashirilmagan
        (tovar yoki kategoriya — Mini App bilan bir xil qoida). Sotilganini kuzatish esa hammasi bo'yicha."""
        hidden, cats = db.hidden_ids(), db.hidden_cats()
        return [x for x in self.items if x.get("show") and x["id"] not in hidden
                and ((x.get("categories") or ["Boshqa"])[-1] not in cats)]

    def find(self, pid):
        return next((x for x in self.items if x["id"] == pid), None)

    def same_sku(self, sku):
        """Sotuvdagi shu artikulli tovarlar soni (artikul bir xil bo'lib qolgan holatlar uchun)."""
        return sum(1 for x in self.items if sku and x["sku"] == sku)

    def values(self, field):
        seen = []
        for x in self.visible():
            v = (x.get(field) or "").strip()
            if v and v not in seen:
                seen.append(v)
        return seen


stock = Stock()


# ---------- Yordamchilar ----------
def bot():
    return ctx["bot"]


def kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t, callback_data=c) for t, c in row] for row in rows])


def pairs(items, n=2):
    return [items[i:i + n] for i in range(0, len(items), n)]


def brand_keys():
    return list(cfg.BRANDS.keys())


ICON_KEYS = ("location", "contact", "telegram", "instagram")
EMOJI_FIELDS = ["emoji_" + k for k in ICON_KEYS] + ["emoji_%s_alt" % k for k in ICON_KEYS]


def brand_cfg(key):
    base = dict(cfg.BRANDS.get(key) or next(iter(cfg.BRANDS.values())))
    for f in [f for f, _ in BRAND_FIELDS] + EMOJI_FIELDS:
        v = db.get_setting("post.%s.%s" % (key, f))
        if v is not None:
            base[f] = v.strip()
    return base


async def send(chat_id, text, markup=None):
    return await bot().send_message(chat_id, text, parse_mode=H, reply_markup=markup,
                                    link_preview_options=NO_PREVIEW)


async def safe_delete(chat_id, msg_id):
    if not msg_id:
        return
    try:
        await bot().delete_message(chat_id, msg_id)
    except Exception:
        pass


async def send_or_edit(chat_id, msg_id, text, markup=None):
    if msg_id:
        try:
            await bot().edit_message_text(text=text, chat_id=chat_id, message_id=msg_id, parse_mode=H,
                                          reply_markup=markup, link_preview_options=NO_PREVIEW)
            return msg_id
        except TelegramBadRequest as e:
            if "not modified" in str(e):
                return msg_id
    m = await send(chat_id, text, markup)
    return m.message_id


async def emoji_fallback(e):
    """Premium ikonka rad etildi — bir marta adminga aytiladi."""
    log.warning("POST: premium ikonkalar ishlamadi (%s) — oddiy emoji bilan yuborildi", e)
    if not ctx.get("emoji_warned"):
        ctx["emoji_warned"] = True
        await notify("ℹ️ Premium ikonkalar ishlamadi, post oddiy emoji bilan chiqdi.\n"
                     "Ular ishlashi uchun botning egasida (BotFather'da bot ochgan akkaunt) Telegram Premium bo'lishi kerak.")


async def send_post(chat_id, media, caption):
    """Rasm(lar) + post matni. Premium ikonka rad etilsa — oddiy emoji bilan qayta."""
    try:
        return await _send_post(chat_id, media, caption)
    except TelegramBadRequest as e:
        if "<tg-emoji" not in caption:
            raise
        await emoji_fallback(e)
        return await _send_post(chat_id, media, pf.strip_custom_emoji(caption))


async def edit_caption(chat_id, msg_id, caption):
    """Caption'ni yangilaydi. True — yangilandi yoki o'zgarish yo'q."""
    for attempt in (1, 2):
        try:
            await bot().edit_message_caption(chat_id=chat_id, message_id=msg_id, caption=caption, parse_mode=H)
            return True
        except TelegramBadRequest as e:
            if "not modified" in str(e).lower():
                return True
            if attempt == 1 and "<tg-emoji" in caption:
                await emoji_fallback(e)
                caption = pf.strip_custom_emoji(caption)
                continue
            raise
    return False


async def _send_post(chat_id, media, caption):
    """Rasm(lar) + post matni. Qaytaradi: (xabar id lari, chat id)."""
    media = [(k, f) for _, k, f in media][:MAX_MEDIA]
    if len(media) == 1:
        kind, fid = media[0]
        send_fn = bot().send_video if kind == "video" else bot().send_photo
        m = await send_fn(chat_id, fid, caption=caption, parse_mode=H)
        return [m.message_id], m.chat.id
    group = []
    for i, (kind, fid) in enumerate(media):
        extra = {"caption": caption, "parse_mode": H} if i == 0 else {}
        group.append(InputMediaVideo(media=fid, **extra) if kind == "video" else InputMediaPhoto(media=fid, **extra))
    msgs = await bot().send_media_group(chat_id, group)
    return [x.message_id for x in msgs], msgs[0].chat.id


async def post_link(chat_id, msg_id):
    try:
        chat = await bot().get_chat(chat_id)
        if chat.username:
            return "https://t.me/%s/%s" % (chat.username, msg_id)
    except Exception:
        pass
    s = str(chat_id)
    return "https://t.me/c/%s/%s" % (s[4:], msg_id) if s.startswith("-100") else ""


async def notify(text, extra_ids=()):
    for uid in admin_ids() | {i for i in extra_ids if i}:
        try:
            await send(uid, text)
        except Exception:
            pass


def render(d, b=None, sold=False):
    return pf.render(d, b or brand_cfg(d["brand"]), sold=sold)


# ---------- Bosh sahifa ----------
def home_text():
    return ("📢 <b>Kanalga post</b>\n\n"
            "Rasmlarni yuboring (1–10 ta, albom qilib) yoki «🆕 Yangi post» ni bosing — "
            "bot Billz artikuli bo'yicha postni o'zi yig'adi.\n"
            "Tovar Billz'da sotilsa, kanaldagi postda narx ustidan o'zi chiziladi.")


def home_kb(user):
    rows = [[("🆕 Yangi post", "pm:new"), ("📋 Postlar", "pm:posts")]]
    n = len(db.pending_scheduled())
    if n:
        rows.append([("⏰ Vaqtga qo'yilganlar (%d)" % n, "pm:sch")])
    if is_admin(user):
        rows.append([("⚙️ Sozlamalar", "pm:set"), ("👥 Ruxsatlar", "pm:acl")])
    rows.append([("⬅️ Menyu", "menu")])
    return kb(rows)


# ---------- Ro'yxat: qaysi model? ----------
FILTER_LEVELS = ("nomi", "chip", "dyum")


def filter_label(level, v):
    if level == "nomi":
        return "💻 " + str(v).replace("Macbook ", "")
    if level == "dyum":
        return '%s"' % v
    return str(v)


async def show_list(chat_id, uid, header="", edit=None, typed=False):
    """Ro'yxat: qidiruv + filtr (Air/Pro → Chip → Ekran) + standart holda faqat kanalga hali chiqmaganlar."""
    dr = drafts.get(uid)
    if not dr:
        return
    try:
        await stock.products()
        items = stock.visible()
    except Exception as e:
        log.exception("POST: Billz xatosi")
        dr.list_msg = await send_or_edit(
            chat_id, edit, "⚠️ Billz bilan bog'lanib bo'lmadi:\n<code>%s</code>" % esc(str(e)[:300]),
            kb([[("🔁 Qayta urinish", "pm:ls:retry")], [("❌ Bekor", "pm:x")]]))
        return
    q = dr.query.lower().strip()
    base = [x for x in items if q in x["search"]] if q else list(items)
    if typed and q and len(base) == 1:
        return await choose(chat_id, uid, base[0])
    posted = db.posted_product_ids()
    sched = db.scheduled_product_ids()                  # vaqtga qo'yilganlar ham «chiqqan» hisoblanadi
    hide_posted = not q and not dr.show_posted          # qidirganda — hammasi chiqadi
    pool = [x for x in base if not (hide_posted and (x["id"] in posted or x["id"] in sched))]
    n_posted = sum(1 for x in base if x["id"] in posted or x["id"] in sched)
    f = dr.filt
    found = [x for x in pool if all(not f.get(k) or x.get(k) == f[k] for k in FILTER_LEVELS)]
    found.sort(key=lambda x: (not (q and x.get("serial", "").lower().endswith(q)),   # seriya oxiri mos kelsa — tepada
                              x["id"] in posted, -x["num"], x["sku"]))
    pages = max(1, -(-len(found) // PAGE))
    dr.page = min(max(dr.page, 0), pages - 1)
    chunk = found[dr.page * PAGE:(dr.page + 1) * PAGE]
    dr.list_ids = [x["id"] for x in chunk]

    # Keyingi filtr qadami: hali tanlanmagan birinchi daraja, ichida 2 tadan ko'p variant bo'lsa
    dr.fopts, frow = [], []
    for level in FILTER_LEVELS:
        if f.get(level):
            continue
        counts = {}
        for x in found:
            if x.get(level):
                counts[x[level]] = counts.get(x[level], 0) + 1
        if len(counts) > 1:
            def order(kv):
                k = kv[0]
                if level == "dyum":
                    try:
                        return (0, float(k))
                    except ValueError:
                        return (1, 0)
                return (0, k)
            for v, n in sorted(counts.items(), key=order):
                dr.fopts.append((level, v))
                frow.append(("%s (%d)" % (filter_label(level, v), n), "pm:f:%d" % (len(dr.fopts) - 1)))
            break

    lines = [header] if header else []
    lines.append("<b>Qaysi model?</b> Artikul yoki seriyaning oxirgi 4 ta belgisini yozing "
                 "(masalan <code>0164</code> yoki <code>W1FW</code>) yoki tugmalar bilan toping 👇")
    path = [filter_label(k, f[k]) for k in FILTER_LEVELS if f.get(k)]
    if path:
        lines.append("🔽 Filtr: " + " › ".join(esc(p) for p in path))
    if q:
        lines.append("🔎 «%s» bo'yicha" % esc(dr.query))
    lines.append("Topildi: %d ta%s" % (len(found), " (kanalga chiqmaganlar)" if hide_posted else ""))
    if not found:
        lines.append("Hech narsa topilmadi. Filtrni tozalang yoki boshqacha yozib ko'ring.")
    if any(x["id"] in posted for x in chunk):
        lines.append("✅ — kanalga avval joylangan")
    if any(x["id"] in sched and x["id"] not in posted for x in chunk):
        lines.append("⏰ — vaqtga qo'yilgan")
    dup = {x["sku"] for x in chunk if stock.same_sku(x["sku"]) > 1}
    if dup:
        lines.append("⚠️ Bir xil artikul bir nechta tovarda bor: <code>%s</code>\n"
                     "Seriya raqami oxiri (…) bo'yicha to'g'risini tanlang." % esc(", ".join(sorted(dup))))
    rows = pairs(frow, 3)
    for i, x in enumerate(chunk):
        label = ("✅ " if x["id"] in posted else "⏰ " if x["id"] in sched else "") + (x["sku"] or x["name"])[:34]
        if x.get("serial"):
            label += " · …" + x["serial"][-4:]
        elif x["sku"] in dup:
            label += " · " + pf.distinguish(x)
        if x["qty"] > 1:
            label += " · %d dona" % x["qty"]
        rows.append([(label + " · " + pf.fmt_money(x["price"], x["currency"]), "pm:p:%d" % i)])
    nav = []
    if dr.page > 0:
        nav.append(("◀️", "pm:pg:%d" % (dr.page - 1)))
    if pages > 1:
        nav.append(("%d/%d" % (dr.page + 1, pages), "pm:noop"))
    if dr.page < pages - 1:
        nav.append(("▶️", "pm:pg:%d" % (dr.page + 1)))
    if nav:
        rows.append(nav)
    extra = []
    if path:
        extra.append(("↩️ Filtrni tozalash", "pm:f:reset"))
    if not q and n_posted:
        extra.append(("🙈 Joylanganlarni yashirish" if dr.show_posted else "✅ Joylanganlar ham (%d)" % n_posted,
                      "pm:f:posted"))
    if extra:
        rows.append(extra)
    last = [("🔄 Yangilash", "pm:ls:refresh")]
    if q:
        last.append(("🔎 Hammasi", "pm:ls:all"))
    last.append(("❌ Bekor", "pm:x"))
    rows.append(last)
    dr.list_msg = await send_or_edit(chat_id, edit, "\n".join(lines), kb(rows))


@router.callback_query(F.data.startswith("pm:f:"))
async def cb_filter(cb: CallbackQuery):
    """Filtr tugmalari: Air/Pro → Chip → Ekran; tozalash; joylanganlarni ko'rsatish."""
    dr = await draft_of(cb)
    if not dr:
        return
    arg = cb.data[5:]
    if arg == "reset":
        dr.filt = {}
    elif arg == "posted":
        dr.show_posted = not dr.show_posted
    else:
        i = int(arg)
        if i >= len(dr.fopts):
            return await cb.answer("Ro'yxat yangilandi, qaytadan tanlang", show_alert=True)
        level, v = dr.fopts[i]
        dr.filt[level] = v
    dr.page = 0
    await cb.answer()
    await show_list(cb.message.chat.id, cb.from_user.id, edit=cb.message.message_id)


async def choose(chat_id, uid, x, list_msg=None):
    dr = drafts.get(uid)
    if not dr:
        return
    dr.d = pf.new_draft(x, brand_keys()[0])
    note = "✅ Tanlandi: <code>%s</code>" % esc(x["sku"] or x["name"])
    if x.get("serial"):
        note += "\nSeriya: <code>%s</code>" % esc(x["serial"])
    if list_msg or dr.list_msg:
        await send_or_edit(chat_id, list_msg or dr.list_msg, note)
    else:
        await send(chat_id, note)
    dr.list_msg = None
    if dr.media:
        await show_preview(chat_id, uid)
    else:
        await send(chat_id, "📸 Endi shu model rasmlarini yuboring (1–10 ta, albom qilib).")


# ---------- Tayyor post: Tasdiqlash / Tahrirlash ----------
def val(v):
    return esc(v) if str(v or "").strip() else "❓"


def confirm_text(dr):
    d = dr.d
    lines = ["👆 <b>Post tayyor.</b> Tekshiring:",
             "Artikul: <code>%s</code>" % esc(d.get("sku") or "—")]
    if d.get("serial"):
        lines.append("Seriya: <code>%s</code>" % esc(d["serial"]))
    x = stock.find(d["product_id"])
    if x:
        lines.append("Billz: %s · qoldiq %s" % (pf.fmt_money(x["price"], x["currency"]), int(x["qty"])))
        if x["qty"] > 1:
            lines.append("ℹ️ Bu tovardan %d dona bor — narx ustidan oxirgisi sotilganda chiziladi" % x["qty"])
    n_same = stock.same_sku(d.get("sku"))
    if n_same > 1:
        lines.append("⚠️ Bu artikul Billz'da %d ta tovarda bor — seriya raqamini tekshiring" % n_same)
    if d["product_id"] in db.posted_product_ids():
        lines.append("ℹ️ Bu tovar kanalga avval joylangan")
    for r in db.scheduled_for(d["product_id"]):
        lines.append("⏰ Bu tovar %s ga vaqtga qo'yilgan" % when_text(r["run_at"]))
    miss = pf.missing(d)
    if miss:
        lines.append("⚠️ To'ldirilmagan: %s — «✏️ Tahrirlash» ni bosing" % ", ".join(miss))
    n = pf.visible_len(render(d))
    if n > 1024:
        lines.append("⚠️ Matn juda uzun (%s/1024) — teglar yoki sarlavhani qisqartiring" % n)
    if not dr.media:
        lines.append("🖼 Rasm yo'q — rasmlarni yuboring")
    lines += ["", "Hammasi to'g'rimi?"]
    return "\n".join(lines)


def confirm_kb(dr=None):
    rows = []
    if dr is not None and dr.d and not dr.d.get("holat"):
        rows.append([("🏷 Holati bahosini tanlang", "pm:e:holat_c")])
    rows += [[("✅ Tasdiqlash", "pm:ok"), ("✏️ Tahrirlash", "pm:ed")], [("❌ Bekor qilish", "pm:x")]]
    return kb(rows)


def edit_text(dr, note=""):
    d = dr.d
    lines = [note, ""] if note else []
    lines += ["✏️ <b>Qaysi qismini tahrirlaymiz?</b>", "",
              "📝 Sarlavha: %s" % esc(pf.title_text(d)),
              "🏷 Holati: %s" % holat_label(d),
              "🎨 Rangi: %s" % val(d.get("rang")),
              ("🔋 Battery: sikl %s (Intel — yomkost ko'rsatilmaydi)" % val(d.get("cycles")) if pf.is_intel(d) else
               "🔋 Battery: sikl %s / yomkost %s" % (val(d.get("cycles")),
                                                     val(d.get("health")) + ("%" if d.get("health") else ""))),
              "💾 Xotira: RAM %s / SSD %s" % (val(d.get("ram")) + (" GB" if d.get("ram") else ""),
                                             val(ssd_label(d.get("ssd")))),
              "🛡 Kafolat: %s" % val(d.get("kafolat")),
              "📦 Komplekt: %s" % val(d.get("komplekt")),
              "💵 Narx: %s" % (esc(pf.fmt_money(d["price"], d.get("currency"))) if d.get("price") else "❓"),
              "💳 Muddatli to'lov: %s" % ("Mavjud" if d.get("installment") else "Mavjud emas"),
              "🌎 Partiya: %s" % partiya_label(d.get("partiya")),
              "", "O'zgarishlar yuqoridagi postda darhol ko'rinadi. Tugatgach «✅ Tamom» ni bosing."]
    return "\n".join(lines)


def holat_label(d):
    if not d.get("holat"):
        return "❓" + (" (%s kategoriya)" % esc(d["grade"]) if d.get("grade") else "")
    g = d.get("grade") or pf.grade_of_score(d["holat"])
    return esc(d["holat"]) + (" (%s kategoriya)" % esc(g) if g else "")


def partiya_label(code):
    if not code:
        return "❓"
    return "%s (%s)" % (esc(code), esc(pf.partiya_tag(code)))


def ssd_label(ssd):
    if not ssd:
        return ""
    return ssd if str(ssd).endswith("TB") else "%s GB" % ssd


def edit_kb(dr):
    rows = [
        [("📝 Sarlavha", "pm:e:title"), ("🏷 Holati", "pm:e:holat")],
        [("🎨 Rangi", "pm:e:rang"), ("🔋 Battery", "pm:e:battery")],
        [("💾 Xotira", "pm:e:xotira"), ("🛡 Kafolat", "pm:e:kafolat")],
        [("📦 Komplekt", "pm:e:komplekt"), ("💵 Narx", "pm:e:price")],
        [("💳 Muddatli to'lov", "pm:e:inst"), ("🌎 Partiya", "pm:e:partiya")],
    ]
    extra = [("🖼 Rasmlar", "pm:e:media"), ("#️⃣ Teglar", "pm:e:tags")]
    if len(pf.manager_lines(brand_cfg(dr.d["brand"]))) > 1:
        extra.append(("👤 Menejer", "pm:e:manager"))
    rows.append(extra)
    rows.append([("✅ Tamom", "pm:done")])
    return kb(rows)


def mark(selected, label):
    return ("☑️ " if selected else "") + label


def section_view(dr, sec):
    """Bo'lim ichidagi tugmalar: (matn, tugmalar). Variant tanlanadi yoki «qo'lda» yoziladi."""
    d = dr.d
    back = ("⬅️ Orqaga", "pm:ed")
    to_title = ("⬅️ Orqaga", "pm:e:title")
    if sec == "title":
        text = ("📝 <b>Sarlavha</b> — qaysi qismini o'zgartiramiz?\nHozir: %s" % esc(pf.title_text(d)))
        rows = [[("Nomi: %s" % (d.get("nomi") or "❓"), "pm:e:nomi"), ("Chip: %s" % (d.get("chip") or "❓"), "pm:e:chip")],
                [("Ekran: %s" % ((d.get("dyum") + '"') if d.get("dyum") else "❓"), "pm:e:dyum"),
                 ("Yili: %s" % (d.get("yil") or "❓"), "pm:e:yil")],
                [back]]
    elif sec in ("nomi", "dyum"):
        opts = list(cfg.NOMI_OPTIONS if sec == "nomi" else cfg.DYUM_OPTIONS)
        cur = d.get(sec)
        if cur and cur not in opts:
            opts.insert(0, cur)
        dr.opts = opts
        label = (lambda o: o) if sec == "nomi" else (lambda o: o + '"')
        text = "📝 <b>%s</b> — tanlang yoki qo'lda yozing:" % pf.LABELS[sec]
        rows = pairs([(mark(o == cur, label(o)), "pm:o:%s:%d" % (sec, i)) for i, o in enumerate(opts)], 3 if sec == "dyum" else 2)
        rows.append([("✍️ Qo'lda yozish", "pm:w:" + sec), to_title])
    elif sec == "chip":
        opts = [v for v in stock.values("chip") if v][:12]
        cur = d.get("chip")
        if cur and cur not in opts:
            opts.insert(0, cur)
        dr.opts = opts
        text = "📝 <b>Chip</b> — tanlang yoki qo'lda yozing:"
        rows = pairs([(mark(o == cur, o), "pm:o:chip:%d" % i) for i, o in enumerate(opts)])
        rows.append([("✍️ Qo'lda yozish", "pm:w:chip"), to_title])
    elif sec == "yil":
        guess = pf.model_year(d.get("nomi"), d.get("chip"), d.get("dyum"))
        dr.opts = [guess] if guess else []
        text = "📝 <b>Yili</b> — %s" % ("modeldan aniqlangani: %s. Tanlang yoki qo'lda yozing:" % guess
                                       if guess else "qo'lda yozing:")
        rows = [[(mark(guess == d.get("yil"), guess), "pm:o:yil:0")]] if guess else []
        rows.append([("✍️ Qo'lda yozish", "pm:w:yil"), to_title])
    elif sec == "partiya":
        dr.opts = [c for c, _ in cfg.PARTIYA]
        text = "🌎 <b>Partiya</b> — tanlang (teg shunga qarab qo'yiladi):"
        rows = [[(mark(c == d.get("partiya"), "%s (%s)" % (c, tag)), "pm:o:partiya:%d" % i)
                 for i, (c, tag) in enumerate(cfg.PARTIYA)], [back]]
    elif sec == "battery":
        intel = pf.is_intel(d)
        text = ("🔋 <b>Battery</b> — %s\nHozir: %s"
                % ("Intel'da faqat sikl ko'rsatiladi:" if intel else "qaysi qismini o'zgartiramiz?",
                   val(pf.battery_text(d.get("cycles"), d.get("health"), intel))))
        row = [("🔄 Sikl: %s" % (d.get("cycles") or "❓"), "pm:w:cycles")]
        if not intel:
            row.append(("🔋 Yomkost: %s" % ((d.get("health") + "%") if d.get("health") else "❓"), "pm:w:health"))
        rows = [row, [back]]
    elif sec == "xotira":
        text = ("💾 <b>Xotira</b> — qaysi qismini o'zgartiramiz?\nHozir: %s"
                % val(pf.memory_text(d.get("ram"), d.get("ssd"))))
        rows = [[("RAM: %s" % ((d.get("ram") + " GB") if d.get("ram") else "❓"), "pm:w:ram"),
                 ("SSD: %s" % (ssd_label(d.get("ssd")) or "❓"), "pm:w:ssd")],
                [back]]
    elif sec == "kafolat":
        dr.opts = [v for _, v in cfg.KAFOLAT_OPTIONS]
        text = "🛡 <b>Kafolat</b> — tanlang:"
        rows = [[(mark(v == d.get("kafolat"), lb), "pm:o:kafolat:%d" % i)
                 for i, (lb, v) in enumerate(cfg.KAFOLAT_OPTIONS)], [back]]
    elif sec == "komplekt":
        dr.opts = [v for _, v in cfg.KOMPLEKT_OPTIONS]
        text = "📦 <b>Komplekt</b> — tanlang:"
        rows = [[(mark(v == d.get("komplekt"), lb), "pm:o:komplekt:%d" % i)
                 for i, (lb, v) in enumerate(cfg.KOMPLEKT_OPTIONS)], [back]]
    elif sec == "inst":
        dr.opts = [True, False]
        text = "💳 <b>Muddatli to'lov</b> — tanlang:"
        rows = [[(mark(bool(d.get("installment")), "Mavjud"), "pm:o:inst:0"),
                 (mark(not d.get("installment"), "Mavjud emas"), "pm:o:inst:1")], [back]]
    elif sec == "holat":
        if dr.after == "confirm":
            back = ("⬅️ Orqaga", "pm:back")
        dr.opts = [(g, sc) for g, scores in cfg.GRADE_SCORES for sc in scores]
        cur = d.get("holat")
        rows = []
        for g, scores in cfg.GRADE_SCORES:
            rows.append([(mark(sc == cur, "%s · %s" % (g, sc)), "pm:o:holat:%d" % dr.opts.index((g, sc)))
                         for sc in sorted(scores, key=lambda v: -int(v.split("/")[0]))])
        rows.append([back])
        hint = (" Billz'da: <b>%s kategoriya</b>." % esc(d["grade"])) if d.get("grade") else ""
        text = ("🏷 <b>Holati</b> — bahoni tanlang (har qator — bitta kategoriya).%s\n"
                "A: 10–9 · B: 8–7 · C: 6–4 · D: 3–1" % hint)
    elif sec == "rang":
        opts = list(cfg.OPTIONS.get(sec, []))
        opts += [v for v in stock.values(sec) if v not in opts]
        cur = d.get(sec)
        if cur and cur not in opts:
            opts.insert(0, cur)
        dr.opts = opts[:20]
        text = "🎨 <b>Rangi</b> — tanlang yoki qo'lda yozing:"
        rows = pairs([(mark(o == cur, o), "pm:o:%s:%d" % (sec, i)) for i, o in enumerate(dr.opts)])
        rows.append([("✍️ Qo'lda yozish", "pm:w:" + sec), back])
    elif sec == "manager":
        dr.opts = pf.manager_lines(brand_cfg(d["brand"]))
        text = "👤 <b>Murojaat uchun</b> — kim?"
        rows = [[(mark(i == d.get("manager"), ln), "pm:o:manager:%d" % i)] for i, ln in enumerate(dr.opts)]
        rows.append([back])
    else:
        return None
    return text, rows


async def show_preview(chat_id, uid):
    """Tayyor postni (rasm + matn) chatga tashlaydi, ostida «✅ Tasdiqlash / ✏️ Tahrirlash»."""
    dr = drafts.get(uid)
    if not dr or not dr.d:
        return
    for mid in dr.preview:
        await safe_delete(chat_id, mid)
    await safe_delete(chat_id, dr.panel)
    await safe_delete(chat_id, dr.prompt)
    dr.preview, dr.panel, dr.prompt, dr.awaiting = [], None, None, None
    if dr.media:
        try:
            dr.preview, _ = await send_post(chat_id, dr.media, render(dr.d))
        except TelegramBadRequest as e:
            await send(chat_id, "⚠️ Postni chiqarib bo'lmadi: %s" % esc(str(e)))
    m = await send(chat_id, confirm_text(dr), confirm_kb(dr))
    dr.panel = m.message_id


async def update_caption(chat_id, dr):
    if not dr.preview:
        return
    try:
        await edit_caption(chat_id, dr.preview[0], render(dr.d))
    except TelegramBadRequest as e:
        log.warning("POST: caption yangilanmadi: %s", e)


async def show_edit(chat_id, dr, note=""):
    dr.panel = await send_or_edit(chat_id, dr.panel, edit_text(dr, note), edit_kb(dr))


async def show_section(chat_id, dr, sec, note=""):
    v = section_view(dr, sec)
    if not v:
        return await show_edit(chat_id, dr, note)
    text, rows = v
    dr.panel = await send_or_edit(chat_id, dr.panel, ((note + "\n\n") if note else "") + text, kb(rows))


async def ask_text(chat_id, dr, field):
    dr.awaiting = field
    await safe_delete(chat_id, dr.prompt)
    cur = dr.d.get(field)
    if field == "price" and cur:
        cur = pf.fmt_money(cur, dr.d.get("currency"))
    m = await send(chat_id, PROMPTS[field] + "\nHozir: <code>%s</code>" % esc(cur or "—"))
    dr.prompt = m.message_id


def set_field(d, field, value):
    """Qiymatni yozadi; nomi/chip/partiya o'zgarsa teg, chip o'zgarsa kafolat ham yangilanadi."""
    if field == "chip":
        old_auto = pf.warranty_for({"chip": d.get("chip")})
        if d.get("kafolat") in ("", old_auto):
            d["kafolat"] = pf.warranty_for({"chip": value}) or d.get("kafolat")
    d[field] = value
    if field == "tags":
        d["auto_tags"] = False
    if field in ("nomi", "chip", "partiya"):
        pf.refresh_tags(d)


def saved_value(field, value):
    if field == "dyum" and value:
        return value + '"'
    if field == "partiya" and value:
        return "%s (%s)" % (value, pf.partiya_tag(value))
    return value


def saved_note(field, value, d):
    if field == "price":
        value = pf.fmt_money(value, d.get("currency")) if value else "—"
    elif field == "health" and value:
        value = "%s%%" % value
    elif field == "ram" and value:
        value = "%s GB" % value
    elif field == "ssd":
        value = ssd_label(value)
    else:
        value = saved_value(field, value)
    return "✅ Saqlandi: %s — %s" % (pf.LABELS.get(field, field), esc(value or "—"))


# ---------- Sozlamalar (faqat admin) ----------
async def settings_menu(chat_id, key, edit=None):
    b = brand_cfg(key)
    lines = ["⚙️ <b>%s</b> — post sozlamalari" % esc(b["name"]), ""]
    for f, label in BRAND_FIELDS:
        v = str(b.get(f) or "").strip()
        lines.append("%s: %s" % (label, esc(v.replace("\n", "; ")) if v else "— <i>(kiritilmagan)</i>"))
    n_icons = sum(1 for k in ICON_KEYS if str(b.get("emoji_" + k) or "").strip())
    lines.append("🎨 Ikonkalar: %s" % ("%d ta premium" % n_icons if n_icons else "oddiy emoji"))
    lines += ["", "Eng osoni: «📥 Namuna postdan olish» — kanaldagi tayyor postingizni forward qilasiz, "
                  "bot linklar va ikonkalarni o'zi oladi.", "", "Yoki bittalab o'zgartiring:"]
    rows = [[("📥 Namuna postdan olish", "pm:sf:%s:sample" % key)]]
    rows += pairs([(label, "pm:sf:%s:%s" % (key, f)) for f, label in BRAND_FIELDS])
    rows.append([("⬅️ Orqaga", "pm:home")])
    await send_or_edit(chat_id, edit, "\n".join(lines), kb(rows))


async def check_channel(value):
    try:
        chat = await bot().get_chat(value)
        me = await bot().get_me()
        member = await bot().get_chat_member(chat.id, me.id)
    except Exception as e:
        return value, "⚠️ Kanal topilmadi yoki bot unga qo'shilmagan: <code>%s</code>" % esc(str(e)[:200])
    title = esc(chat.title or chat.username or chat.id)
    if member.status not in ("administrator", "creator"):
        return str(chat.id), "⚠️ «%s» topildi, lekin bot admin emas. Kanalda botni admin qiling." % title
    if member.status == "administrator" and (getattr(member, "can_post_messages", True) is False
                                             or getattr(member, "can_edit_messages", True) is False):
        return str(chat.id), "⚠️ «%s»: botga «post joylash» va «tahrirlash» huquqini bering." % title
    return str(chat.id), "✅ Kanal «%s» ulandi, bot admin." % title


async def save_setting(m, key, field):
    v = (m.text or "").strip()
    note = ""
    if v == "-":
        v = " "                               # bo'sh (standart qiymatga qaytmaydi)
    elif field.endswith("_url") and not re.match(r"https?://", v, re.I):
        v = "https://" + v.lstrip("/")
    if field == "channel" and v.strip():
        v, note = await check_channel(v)
    db.set_setting("post.%s.%s" % (key, field), v)
    await m.answer("✅ Saqlandi. " + note, parse_mode=H)
    await settings_menu(m.chat.id, key)


# ---------- Ruxsatlar ekrani (faqat admin) ----------
async def acl_menu(chat_id, edit=None):
    ids, names = admin_tokens()
    admins = ["@" + n for n in sorted(names)] + [str(i) for i in sorted(ids)]
    lst = acl()
    lines = ["👥 <b>Ruxsatlar</b>", "", "Admin: %s" % esc(", ".join(admins) or "—"), ""]
    if lst:
        lines.append("Post joylay oladiganlar:")
        lines += ["%d. %s" % (i + 1, esc(entry_name(e))) for i, e in enumerate(lst)]
    else:
        lines.append("Hozircha hech kimga ruxsat berilmagan.")
    lines += ["", "Olib tashlash uchun ismini bosing."]
    rows = [[("❌ " + entry_name(e), "pm:acl:del:%d" % i)] for i, e in enumerate(lst)]
    rows.append([("➕ Ruxsat berish", "pm:acl:add")])
    rows.append([("⬅️ Orqaga", "pm:home")])
    await send_or_edit(chat_id, edit, "\n".join(lines), kb(rows))


def target_from(m):
    """Ruxsat beriladigan odam: forward qilingan xabar, @username yoki ID. (entry, xato)"""
    fo = getattr(m, "forward_origin", None)
    if fo is not None:
        su = getattr(fo, "sender_user", None)
        if su:
            return {"id": su.id, "username": (su.username or "").lower(),
                    "name": " ".join(x for x in (su.first_name, su.last_name) if x)}, None
        return None, "Bu odam forward'ni yopib qo'ygan. Uning @username ini yuboring."
    t = (m.text or "").strip()
    if not t:
        return None, "@username yoki ID yuboring."
    if t.lstrip("-").isdigit():
        r = db.one("SELECT * FROM users WHERE id=?", (int(t),))
        e = {"id": int(t), "username": "", "name": ""}
    else:
        if not re.fullmatch(r"@?[A-Za-z0-9_]{4,32}", t):
            return None, "Username noto'g'ri. Masalan: @baxtiyorov_zz"
        r = db.user_by_username(t)
        e = {"id": 0, "username": t.lstrip("@").lower(), "name": ""}
    if r:
        e.update(id=r["id"], username=(r.get("username") or e["username"]).lower(),
                 name=" ".join(x for x in (r.get("first_name"), r.get("last_name")) if x))
    return e, None


# ---------- Buyruqlar ----------
@router.message(Command("post"), F.from_user.func(is_allowed))
async def cmd_post(m: Message):
    await m.answer(home_text(), parse_mode=H, reply_markup=home_kb(m.from_user))


@router.message(Command("maydon"), F.from_user.func(is_allowed))
async def cmd_fields(m: Message, command: CommandObject):
    """Billz'dagi asl maydonlar va bot nimani olgani — xatoni tekshirish uchun."""
    q = (command.args or "").strip().lower()
    if not q:
        await m.answer("Masalan: <code>/maydon 0164</code>", parse_mode=H)
        return
    try:
        items = await stock.products()
    except Exception as e:
        await m.answer("⚠️ Billz: <code>%s</code>" % esc(str(e)[:300]), parse_mode=H)
        return
    found = [x for x in items if q in x["search"]][:2]
    if not found:
        await m.answer("Topilmadi.")
        return
    for x in found:
        p = stock.raw.get(x["id"], {})
        out = ["Nomi: %s" % p.get("name"), "Artikul (sku): %s" % p.get("sku"),
               "Kategoriya: %s" % ", ".join(x["categories"]), "", "Billz maydonlari:"]
        out += ["  %s = %s" % (n, v) for n, v in pf.raw_fields(p)] or ["  (yo'q)"]
        out += ["", "Bot olgani:"]
        for k in ("nomi", "chip", "dyum", "yil", "partiya", "grade", "holat", "rang", "battery", "xotira"):
            out.append("  %s = %s" % (k, x.get(k) or "—"))
        out.append("  narx = %s, qoldiq = %s" % (pf.fmt_money(x["price"], x["currency"]), x["qty"]))
        await m.answer("<pre>%s</pre>" % esc("\n".join(out)[:3800]), parse_mode=H)


# ---------- Admin ruxsat beradigan odamni yuboradi ----------
@router.message(F.from_user.func(lambda u: u is not None and u.id in grant_wait))
async def on_grant(m: Message):
    uid = m.from_user.id
    if not is_admin(m.from_user):
        grant_wait.discard(uid)
        return
    if (m.text or "").strip() == "-":
        grant_wait.discard(uid)
        await acl_menu(m.chat.id)
        return
    e, err = target_from(m)
    if err:
        await m.answer("⚠️ " + err + "\nBekor qilish: «-»")
        return
    grant_wait.discard(uid)
    lst = acl()
    if any((x.get("id") and x["id"] == e["id"]) or (e["username"] and x.get("username") == e["username"])
           for x in lst):
        await m.answer("Bu odamda ruxsat allaqachon bor.")
    else:
        lst.append(e)
        save_acl(lst)
        note = ""
        if e["id"]:
            try:
                await send(e["id"], "✅ Sizga <b>kanalga post</b> joylash ruxsati berildi.\n"
                                    "/start → «%s»" % HOME_BTN)
                note = " Unga xabar yuborildi."
            except Exception:
                note = " (Unga xabar bora olmadi — botga /start bosishi kerak.)"
        else:
            note = " U botga /start bossa, tugma ko'rinadi."
        await m.answer("✅ %s ga ruxsat berildi.%s" % (entry_name(e), note))
    await acl_menu(m.chat.id)


# ---------- Namuna post: linklar va ikonkalarni olish ----------
ignore_group = {}   # user_id -> media_group_id (namuna albomning qolgan rasmlari post bo'lib ketmasin)


def u16_to_py(text, off):
    """Telegram entity offseti (UTF-16) -> Python indeksi."""
    return len(text.encode("utf-16-le")[:off * 2].decode("utf-16-le", errors="ignore"))


def parse_sample(text, entities):
    """Namuna postdan: linklar (manzil, Xizmatlar, Telegram, Instagram) va premium ikonkalar."""
    found = {}
    links = []
    for e in entities or []:
        start = u16_to_py(text, e.offset)
        end = u16_to_py(text, e.offset + e.length)
        part = text[start:end]
        if e.type == "text_link" and e.url:
            links.append((part.strip(), e.url))
        elif e.type == "custom_emoji" and e.custom_emoji_id:
            after = text[end:end + 40].lower()
            if "murojaat" in after:
                k = "contact"
            elif "telegram" in after[:15]:
                k = "telegram"
            elif "instagram" in after[:15]:
                k = "instagram"
            else:
                k = "location"
            if "emoji_" + k not in found:
                found["emoji_" + k] = e.custom_emoji_id
                found["emoji_%s_alt" % k] = part
    for part, url in links:
        low = part.lower()
        if "xizmat" in low:
            found.setdefault("services_url", url)
        elif "telegram" in low:
            found.setdefault("telegram_url", url)
        elif "instagram" in low:
            found.setdefault("instagram_url", url)
        elif "loc_url" not in found and part:
            found["loc_url"], found["loc_text"] = url, part
    return found


SAMPLE_LABELS = {"loc_url": "🗺 Manzil linki", "loc_text": "📍 Manzil matni", "services_url": "🛠 Xizmatlar linki",
                 "telegram_url": "✈️ Telegram linki", "instagram_url": "📷 Instagram linki"}


@router.message(F.from_user.func(lambda u: u is not None and setting_wait.get(u.id, (0, 0))[1] == "sample"))
async def on_sample(m: Message):
    uid = m.from_user.id
    key = setting_wait[uid][0]
    if not is_admin(m.from_user):
        setting_wait.pop(uid, None)
        return
    if (m.text or "").strip() == "-":
        setting_wait.pop(uid, None)
        return await settings_menu(m.chat.id, key)
    text = m.caption or m.text or ""
    entities = m.caption_entities or m.entities or []
    if not text:
        if m.media_group_id:
            ignore_group[uid] = m.media_group_id     # albomning matnsiz rasmi — matnlisini kutamiz
            return
        return await m.answer("Matni bor postni forward qiling. Bekor qilish: «-»")
    found = parse_sample(text, entities)
    if not found:
        return await m.answer("Bu postda link ham, premium ikonka ham topilmadi. "
                              "Kanaldagi tayyor postni forward qiling. Bekor qilish: «-»")
    setting_wait.pop(uid, None)
    if m.media_group_id:
        ignore_group[uid] = m.media_group_id
    for f, v in found.items():
        db.set_setting("post.%s.%s" % (key, f), v)
    got = [SAMPLE_LABELS[f] for f in SAMPLE_LABELS if f in found]
    n_icons = sum(1 for k in ICON_KEYS if "emoji_" + k in found)
    if n_icons:
        got.append("🎨 Ikonkalar: %d ta" % n_icons)
    await m.answer("✅ Namuna postdan olindi:\n" + "\n".join("• " + g for g in got), parse_mode=H)
    await settings_menu(m.chat.id, key)


# ---------- Rasm / video ----------
@router.message(F.photo | F.video, F.from_user.func(is_allowed))
async def on_media(m: Message):
    uid = m.from_user.id
    if m.media_group_id and ignore_group.get(uid) == m.media_group_id:
        return                                 # namuna albomning davomi
    dr = drafts.get(uid)
    old_prompt = None
    setting_wait.pop(uid, None)
    if uid in album_tasks and dr:
        pass                                   # albomning davomi
    elif dr and dr.awaiting == "media":
        dr.media, dr.awaiting = [], None       # rasmlarni almashtirish
        old_prompt, dr.prompt = dr.prompt, None
    elif dr and (not dr.d or not dr.media):
        pass                                   # artikul hali tanlanmagan yoki rasm kutilmoqda
    else:
        dr = drafts[uid] = Draft()             # yangi post
    item = (m.message_id, "video", m.video.file_id) if m.video else (m.message_id, "photo", m.photo[-1].file_id)
    dr.media.append(item)
    if m.caption and not dr.d:
        dr.query = m.caption.strip()
    old = album_tasks.get(uid)
    if old:
        old.cancel()
    album_tasks[uid] = asyncio.create_task(after_album(uid, m.chat.id))
    await safe_delete(m.chat.id, old_prompt)


async def after_album(uid, chat_id):
    try:
        await asyncio.sleep(1.5)
    except asyncio.CancelledError:
        return
    album_tasks.pop(uid, None)
    dr = drafts.get(uid)
    if not dr:
        return
    try:
        dr.media.sort(key=lambda t: t[0])      # albom tartibi saqlansin
        if len(dr.media) > MAX_MEDIA:
            dr.media = dr.media[:MAX_MEDIA]
            await send(chat_id, "⚠️ Albomga ko'pi bilan 10 ta rasm sig'adi, birinchi 10 tasi olindi.")
        if dr.d:
            await show_preview(chat_id, uid)
        else:
            await safe_delete(chat_id, dr.list_msg)
            dr.list_msg = None
            await show_list(chat_id, uid, header="📸 %s ta rasm qabul qilindi." % len(dr.media),
                            typed=bool(dr.query))
    except Exception:
        log.exception("POST: rasmdan keyingi qadamda xato")


# ---------- Matn (faqat post rejimida) ----------
@router.message(F.text, F.from_user.func(lambda u: u is not None and in_post_mode(u.id) and is_allowed(u)))
async def on_text(m: Message):
    uid = m.from_user.id
    text = m.text.strip()
    sw = setting_wait.pop(uid, None)
    if sw:
        if is_admin(m.from_user):
            await save_setting(m, *sw)
        return
    dr = drafts.get(uid)
    if dr and dr.awaiting == "when":
        await safe_delete(m.chat.id, m.message_id)
        if text == "-":
            dr.awaiting = None
            await safe_delete(m.chat.id, dr.prompt)
            dr.prompt = None
            return await day_view(m.chat.id, dr)
        ts, err = parse_when(text, dr.day)
        if err:
            await m.answer("⚠️ " + err + "\nBekor qilish: «-»")
            return
        dr.awaiting = None
        await safe_delete(m.chat.id, dr.prompt)
        dr.prompt = None
        await do_schedule(m.chat.id, m.from_user, dr, ts)
        return
    if dr and dr.d and dr.awaiting and dr.awaiting != "media":
        field = dr.awaiting
        val, err = pf.parse_input(field, text, dr.d)
        if err:
            await m.answer("⚠️ " + err)
            return
        set_field(dr.d, field, val)
        dr.awaiting = None
        await safe_delete(m.chat.id, m.message_id)
        await safe_delete(m.chat.id, dr.prompt)
        dr.prompt = None
        await update_caption(m.chat.id, dr)
        note = saved_note(field, val, dr.d)
        if field in RETURN_TO:
            await show_section(m.chat.id, dr, RETURN_TO[field], note)
        else:
            await show_edit(m.chat.id, dr, note)
        return
    if dr and dr.d and dr.media:
        await m.answer("Postni o'zgartirish uchun «✏️ Tahrirlash» tugmasini bosing.\n"
                       "Yangi post uchun rasm yuboring yoki «🆕 Yangi post».")
        return
    if not dr:
        dr = drafts[uid] = Draft()
    dr.d = None
    dr.query, dr.page, dr.filt = text, 0, {}
    await safe_delete(m.chat.id, dr.list_msg)
    dr.list_msg = None
    await show_list(m.chat.id, uid, typed=True)


# ---------- Tugmalar ----------
async def staff_cb(cb: CallbackQuery, admin_only=False):
    ok = is_admin(cb.from_user) if admin_only else is_allowed(cb.from_user)
    if not ok:
        await cb.answer("⛔ Ruxsat yo'q", show_alert=True)
    return ok


async def draft_of(cb: CallbackQuery):
    if not await staff_cb(cb):
        return None
    dr = drafts.get(cb.from_user.id)
    if not dr or not cb.message or cb.message.message_id not in (dr.panel, dr.list_msg):
        await cb.answer("Bu xabar eskirgan. Yangi post uchun rasm yuboring.", show_alert=True)
        return None
    return dr


@router.callback_query(F.data == "pm:noop")
async def cb_noop(cb: CallbackQuery):
    await cb.answer()


@router.callback_query(F.data == "pm:home")
async def cb_home(cb: CallbackQuery):
    if not await staff_cb(cb):
        return
    setting_wait.pop(cb.from_user.id, None)
    grant_wait.discard(cb.from_user.id)
    await cb.answer()
    await send_or_edit(cb.message.chat.id, cb.message.message_id, home_text(), home_kb(cb.from_user))


@router.callback_query(F.data == "pm:new")
async def cb_new(cb: CallbackQuery):
    if not await staff_cb(cb):
        return
    uid = cb.from_user.id
    drafts[uid] = Draft()
    await cb.answer()
    await show_list(cb.message.chat.id, uid, edit=cb.message.message_id,
                    header="🆕 Yangi post. Rasmlarni hozir ham, keyin ham yuborsangiz bo'ladi.")


@router.callback_query(F.data == "pm:posts")
async def cb_posts(cb: CallbackQuery):
    if not await staff_cb(cb):
        return
    await cb.answer()
    rows = db.recent_channel_posts(15)
    if not rows:
        text = "Hali post joylanmagan."
    else:
        icons = {"active": "🟢", "sold": "🔴", "deleted": "⚪"}
        lines = ["📋 <b>Oxirgi postlar</b> (🟢 sotuvda, 🔴 sotildi, ⚪ o'chirilgan)", ""]
        for r in rows:
            d = json.loads(r["data"] or "{}")
            sku = esc(r["sku"] or pf.title_text(d) or "?")
            name = '<a href="%s">%s</a>' % (esc(r["link"]), sku) if r["link"] else sku
            price = pf.fmt_money(d.get("price") or 0, d.get("currency") or "USD")
            day = time.strftime("%d.%m", time.gmtime((r["created_at"] or 0) + db.TZ_SHIFT))
            lines.append("%s %s · %s · %s" % (icons.get(r["status"], "•"), name, price, day))
        text = "\n".join(lines)
    await send_or_edit(cb.message.chat.id, cb.message.message_id, text, kb([[("⬅️ Orqaga", "pm:home")]]))


@router.callback_query(F.data == "pm:set")
async def cb_settings(cb: CallbackQuery):
    if not await staff_cb(cb, admin_only=True):
        return
    await cb.answer()
    keys = brand_keys()
    if len(keys) == 1:
        await settings_menu(cb.message.chat.id, keys[0], edit=cb.message.message_id)
    else:
        rows = [[(brand_cfg(k)["name"], "pm:sb:" + k)] for k in keys] + [[("⬅️ Orqaga", "pm:home")]]
        await send_or_edit(cb.message.chat.id, cb.message.message_id, "Qaysi brend?", kb(rows))


@router.callback_query(F.data.startswith("pm:sb:"))
async def cb_settings_brand(cb: CallbackQuery):
    if not await staff_cb(cb, admin_only=True):
        return
    await cb.answer()
    await settings_menu(cb.message.chat.id, cb.data[6:], edit=cb.message.message_id)


@router.callback_query(F.data.startswith("pm:sf:"))
async def cb_settings_field(cb: CallbackQuery):
    if not await staff_cb(cb, admin_only=True):
        return
    _, _, key, field = cb.data.split(":", 3)
    if field == "sample":
        setting_wait[cb.from_user.id] = (key, "sample")
        await cb.answer()
        return await send(cb.message.chat.id,
                          "📥 Kanaldagi o'zingiz qilgan tayyor postni shu yerga <b>forward</b> qiling.\n"
                          "Bot undan manzil, Xizmatlar, Telegram, Instagram linklarini va ikonkalarni oladi.\n\n"
                          "Bekor qilish: «-»")
    if field not in SETTING_HINTS:
        return await cb.answer()
    setting_wait[cb.from_user.id] = (key, field)
    cur = str(brand_cfg(key).get(field) or "").strip()
    await cb.answer()
    await send(cb.message.chat.id, "%s\n\nHozir: <code>%s</code>\n«-» yuborsangiz tozalanadi."
               % (SETTING_HINTS[field], esc(cur) if cur else "—"))


@router.callback_query(F.data == "pm:acl")
async def cb_acl(cb: CallbackQuery):
    if not await staff_cb(cb, admin_only=True):
        return
    grant_wait.discard(cb.from_user.id)
    await cb.answer()
    await acl_menu(cb.message.chat.id, edit=cb.message.message_id)


@router.callback_query(F.data == "pm:acl:add")
async def cb_acl_add(cb: CallbackQuery):
    if not await staff_cb(cb, admin_only=True):
        return
    grant_wait.add(cb.from_user.id)
    await cb.answer()
    await send(cb.message.chat.id,
               "➕ Ruxsat bermoqchi bo'lgan odamning <b>@username</b> ini yuboring "
               "yoki uning biror xabarini shu yerga <b>forward</b> qiling.\n"
               "U botga /start bosgan bo'lsa, unga xabar boradi.\n\nBekor qilish: «-»")


@router.callback_query(F.data.startswith("pm:acl:del:"))
async def cb_acl_del(cb: CallbackQuery):
    if not await staff_cb(cb, admin_only=True):
        return
    i = int(cb.data.rsplit(":", 1)[1])
    lst = acl()
    if 0 <= i < len(lst):
        e = lst.pop(i)
        save_acl(lst)
        if e.get("id"):
            reset(e["id"])
        await cb.answer("❌ %s — ruxsat olib tashlandi" % entry_name(e), show_alert=True)
    else:
        await cb.answer()
    await acl_menu(cb.message.chat.id, edit=cb.message.message_id)


@router.callback_query(F.data.startswith("pm:pg:") | F.data.startswith("pm:ls:"))
async def cb_list(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr:
        return
    if cb.data.startswith("pm:pg:"):
        dr.page = int(cb.data[6:])
    elif cb.data == "pm:ls:all":
        dr.query, dr.page, dr.filt = "", 0, {}
    elif cb.data == "pm:ls:refresh":
        try:
            await stock.products(force=True)
        except Exception:
            pass
    await cb.answer()
    await show_list(cb.message.chat.id, cb.from_user.id, edit=cb.message.message_id)


@router.callback_query(F.data.startswith("pm:p:"))
async def cb_pick(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr:
        return
    i = int(cb.data[5:])
    if i >= len(dr.list_ids):
        return await cb.answer("Ro'yxat yangilandi, qaytadan tanlang", show_alert=True)
    pid = dr.list_ids[i]
    x = stock.find(pid)
    if not x:
        try:
            await stock.products(force=True)
        except Exception:
            pass
        x = stock.find(pid)
    if not x:
        return await cb.answer("Bu tovar Billz'da sotuvda emas (sotilgan bo'lishi mumkin).", show_alert=True)
    await cb.answer()
    await choose(cb.message.chat.id, cb.from_user.id, x, list_msg=cb.message.message_id)


@router.callback_query(F.data == "pm:ed")
async def cb_edit_menu(cb: CallbackQuery):
    """✏️ Tahrirlash — qaysi qismini o'zgartirish."""
    dr = await draft_of(cb)
    if not dr or not dr.d:
        return
    dr.awaiting, dr.after = None, None
    await safe_delete(cb.message.chat.id, dr.prompt)
    dr.prompt = None
    await cb.answer()
    await show_edit(cb.message.chat.id, dr)


@router.callback_query(F.data.startswith("pm:e:"))
async def cb_section(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr or not dr.d:
        return
    chat_id, sec = cb.message.chat.id, cb.data[5:]
    dr.awaiting = None
    await safe_delete(chat_id, dr.prompt)
    dr.prompt = None
    if sec == "holat_c":                       # tayyor post ostidagi tugmadan
        dr.after, sec = "confirm", "holat"
    elif sec in SECTIONS:
        dr.after = None
    if sec in SECTIONS:
        await cb.answer()
        await show_section(chat_id, dr, sec)
    elif sec == "media":
        dr.awaiting = "media"
        await cb.answer()
        m = await send(chat_id, "🖼 Yangi rasmlarni yuboring (1–10 ta, albom qilib). Eskilari almashtiriladi.")
        dr.prompt = m.message_id
    elif sec in PROMPTS:
        await cb.answer()
        await ask_text(chat_id, dr, sec)
    else:
        await cb.answer()


@router.callback_query(F.data.startswith("pm:w:"))
async def cb_write(cb: CallbackQuery):
    """Qo'lda yozish: sikl, yomkost, RAM, SSD, holati, rangi."""
    dr = await draft_of(cb)
    if not dr or not dr.d:
        return
    await cb.answer()
    field = cb.data[5:]
    if field in PROMPTS:
        await ask_text(cb.message.chat.id, dr, field)


@router.callback_query(F.data.startswith("pm:o:"))
async def cb_option(cb: CallbackQuery):
    """Variant tanlandi -> postga yoziladi -> tahrirlash menyusiga qaytadi."""
    dr = await draft_of(cb)
    if not dr or not dr.d:
        return
    _, _, f, i = cb.data.split(":")
    i = int(i)
    if i >= len(dr.opts):
        return await cb.answer("Qaytadan tanlang", show_alert=True)
    v = dr.opts[i]
    if f == "inst":
        dr.d["installment"] = bool(v)
        shown = "Mavjud" if v else "Mavjud emas"
        label = "Muddatli to'lov"
    elif f == "manager":
        dr.d["manager"] = i
        shown, label = v, "Murojaat uchun"
    elif f == "holat":
        dr.d["grade"], dr.d["holat"] = v
        shown, label = "%s (%s kategoriya)" % (v[1], v[0]), "Holati"
        if dr.after == "confirm":            # tayyor post ko'rinishiga qaytadi
            dr.after = None
            await cb.answer("✅")
            await update_caption(cb.message.chat.id, dr)
            dr.panel = await send_or_edit(cb.message.chat.id, dr.panel,
                                          "✅ Holati: %s\n\n%s" % (esc(shown), confirm_text(dr)), confirm_kb(dr))
            return
    else:
        set_field(dr.d, f, v)
        shown, label = saved_value(f, v), pf.LABELS.get(f, f)
    await cb.answer("✅")
    await update_caption(cb.message.chat.id, dr)
    note = "✅ Saqlandi: %s — %s" % (label, esc(shown))
    if f in RETURN_TO:
        await show_section(cb.message.chat.id, dr, RETURN_TO[f], note)
    else:
        await show_edit(cb.message.chat.id, dr, note)


@router.callback_query(F.data == "pm:done")
async def cb_done(cb: CallbackQuery):
    """✅ Tamom — yangilangan post qayta chiqadi va yana tasdiq so'raladi."""
    dr = await draft_of(cb)
    if not dr or not dr.d:
        return
    await cb.answer()
    await show_preview(cb.message.chat.id, cb.from_user.id)


@router.callback_query(F.data == "pm:back")
async def cb_back(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr or not dr.d:
        return
    dr.after = None
    await cb.answer()
    dr.panel = await send_or_edit(cb.message.chat.id, dr.panel, confirm_text(dr), confirm_kb(dr))


@router.callback_query(F.data == "pm:x")
async def cb_cancel(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr:
        return
    drafts.pop(cb.from_user.id, None)
    await safe_delete(cb.message.chat.id, dr.prompt)
    await cb.answer()
    await send_or_edit(cb.message.chat.id, cb.message.message_id, "❌ Bekor qilindi.",
                       kb([[(HOME_BTN, "pm:home")]]))


def publish_targets():
    return [k for k in brand_keys() if str(brand_cfg(k).get("channel") or "").strip()]


@router.callback_query(F.data == "pm:ok")
async def cb_confirm(cb: CallbackQuery):
    """✅ Tasdiqlash — kanalga joylanadi."""
    dr = await draft_of(cb)
    if not dr or not dr.d:
        return
    d = dr.d
    miss = pf.missing(d)
    if miss:
        return await cb.answer("⚠️ Avval to'ldiring: " + ", ".join(miss) + "\n«✏️ Tahrirlash» ni bosing.",
                               show_alert=True)
    if not dr.media:
        return await cb.answer("⚠️ Rasm yo'q. Avval rasmlarni yuboring.", show_alert=True)
    if pf.visible_len(render(d)) > 1024:
        return await cb.answer("⚠️ Matn 1024 belgidan uzun. Teglar yoki sarlavhani qisqartiring.", show_alert=True)
    targets = publish_targets()
    if not targets:
        who = "⚙️ Sozlamalar → 📢 Kanal" if is_admin(cb.from_user) else "adminga ayting"
        return await cb.answer("Kanal kiritilmagan: " + who, show_alert=True)
    await cb.answer()
    if len(targets) == 1:
        dr.keys = targets
        return await when_view(cb.message.chat.id, dr)
    rows = [[("📢 " + brand_cfg(k)["name"], "pm:pk:" + k)] for k in targets] + [[("📢 Hammasiga", "pm:pk:*")]]
    rows.append([("⬅️ Orqaga", "pm:back")])
    await send_or_edit(cb.message.chat.id, dr.panel, "📢 <b>Qaysi kanalga?</b>", kb(rows))


@router.callback_query(F.data.startswith("pm:pk:"))
async def cb_publish_to(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr or not dr.d:
        return
    k = cb.data[6:]
    dr.keys = publish_targets() if k == "*" else [k]
    await cb.answer()
    await when_view(cb.message.chat.id, dr)


@router.callback_query(F.data == "pm:now")
async def cb_publish_now(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr or not dr.d:
        return
    await do_publish(cb, dr, dr.keys or publish_targets())


async def publish_core(d, media, keys, author_id):
    """Kanal(lar)ga joylaydi, kuzatuvga qo'shadi, rasmlarni Mini App'ga qo'yadi.
    Qaytaradi: (natija qatorlari, kamida bittasi joylandimi)."""
    x = stock.find(d["product_id"])
    billz_price = x["price"] if x else d.get("price")
    results = []
    for key in keys:
        b = brand_cfg(key)
        data = dict(d, brand=key)
        try:
            ids, chat_id = await send_post(str(b["channel"]).strip(), media, render(data, b))
        except Exception as e:
            log.exception("POST: joylashda xato")
            results.append("❌ %s: <code>%s</code>" % (esc(b["name"]), esc(str(e)[:200])))
            continue
        link = await post_link(chat_id, ids[0])
        db.add_channel_post(data["product_id"], data["sku"], key, chat_id, ids[0], link, data,
                            billz_price, author_id)
        results.append("✅ %s: %s" % (esc(b["name"]), link or "joylandi"))
    ok = any(r.startswith("✅") for r in results)
    if ok:
        n = await save_item_photos(d["product_id"], media)
        if n > 0:
            results.append("🖼 Mini App'ga %d ta rasm qo'yildi" % n)
        elif n < 0:
            results.append("⚠️ Rasmlarni Mini App'ga qo'yib bo'lmadi")
    return results, ok


async def do_publish(cb, dr, keys):
    if dr.busy:
        return await cb.answer("Joylanyapti...")
    dr.busy = True
    await cb.answer("Joylanyapti...")
    try:
        results, ok = await publish_core(dr.d, dr.media, keys, cb.from_user.id)
        if ok:
            drafts.pop(cb.from_user.id, None)
            await send_or_edit(cb.message.chat.id, cb.message.message_id,
                               "🎉 <b>Kanalga joylandi</b>\n" + "\n".join(results) +
                               "\n\nBillz'da sotilsa, postdagi narx ustidan o'zi chiziladi.",
                               kb([[(HOME_BTN, "pm:home")]]))
            log.info("POST: %s joyladi: %s", cb.from_user.id, dr.d.get("sku"))
        else:
            await send_or_edit(cb.message.chat.id, cb.message.message_id,
                               "\n".join(results) + "\n\nKanal sozlamasini tekshiring.", confirm_kb(dr))
    finally:
        dr.busy = False


async def save_item_photos(pid, media):
    """Post rasmlarini Telegram'dan yuklab, Mini App'da aynan shu tovarning rasmi qiladi.
    Qaytaradi: saqlangan rasmlar soni (-1 — xato). Video olinmaydi."""
    blobs = []
    try:
        for _, kind, fid in sorted(media, key=lambda t: t[0]):
            if kind != "photo":
                continue
            buf = io.BytesIO()
            await bot().download(fid, destination=buf)
            blobs.append(buf.getvalue())
        if not blobs:
            return 0
        n = item_photos.replace(pid, blobs)
        log.info("POST: %s tovariga %s ta rasm Mini App'ga qo'yildi", pid, n)
        return n
    except Exception:
        log.exception("POST: rasmlarni Mini App'ga qo'yib bo'lmadi")
        return -1


# ---------- Vaqtga qo'yish ----------
TZ = timezone(timedelta(seconds=db.TZ_SHIFT))          # Toshkent (UTC+5, yozgi vaqt yo'q)
OYLAR = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr",
         "noyabr", "dekabr"]
KUNLAR = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"]
SLOT_HOURS = range(8, 23)          # tayyor tugmalar: 08:00 ... 22:00
DAYS_AHEAD = 7                     # kun tugmalari: bugun + 7 kun
MIN_AHEAD = 60                     # eng kami 1 daqiqa keyin
MAX_DAYS = 30                      # eng ko'pi 30 kun oldinga
SCHED_CHECK = 30                   # vaqti kelganini necha soniyada bir tekshiradi


def today():
    return datetime.now(TZ).date()


def ts_of(day, hh, mm):
    return int(datetime(day.year, day.month, day.day, hh, mm, tzinfo=TZ).timestamp())


def day_label(day):
    off = (day - today()).days
    if off == 0:
        return "bugun"
    if off == 1:
        return "ertaga"
    return "%d-%s, %s" % (day.day, OYLAR[day.month - 1], KUNLAR[day.weekday()])


def when_text(ts):
    dt = datetime.fromtimestamp(ts, TZ)
    return "%s, soat %02d:%02d" % (day_label(dt.date()), dt.hour, dt.minute)


def parse_when(text, day_off=None):
    """«18:30», «18.30», «18», «ertaga 18:00», «23.12 18:30», «23.12.2026 18:30» -> (unix vaqt, xato)."""
    t = " " + text.lower().replace("soat", " ").strip() + " "
    off = day_off
    for word, n in (("indinga", 2), ("ertaga", 1), ("bugun", 0)):
        if word in t:
            off, t = n, t.replace(word, " ")
    t = t.strip()
    m = re.search(r"(\d{1,2})(?:[:.](\d{2}))?$", t)
    if not m:
        return None, "Vaqtni shunday yozing: 18:30 yoki 23.12 18:30"
    hh, mm = int(m.group(1)), int(m.group(2) or 0)
    if hh > 23 or mm > 59:
        return None, "Bunday vaqt yo'q: %02d:%02d" % (hh, mm)
    rest = t[:m.start()].strip()
    day = None
    if rest:
        dm = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2,4}))?", rest)
        if not dm:
            return None, "Sanani shunday yozing: 23.12 18:30"
        dd, mo, yy = int(dm.group(1)), int(dm.group(2)), dm.group(3)
        year = (int(yy) + (2000 if len(yy) == 2 else 0)) if yy else today().year
        try:
            day = Date(year, mo, dd)
        except ValueError:
            return None, "Bunday sana yo'q: %s" % rest
        if not yy and day < today():
            day = Date(year + 1, mo, dd)
    elif off is not None:
        day = today() + timedelta(days=off)
    else:                                   # faqat soat: bugun, o'tib ketgan bo'lsa — ertaga
        day = today()
        if ts_of(day, hh, mm) <= time.time() + MIN_AHEAD:
            day += timedelta(days=1)
    ts = ts_of(day, hh, mm)
    if ts <= time.time() + MIN_AHEAD:
        return None, "Bu vaqt o'tib ketgan: %s" % when_text(ts)
    if ts > time.time() + MAX_DAYS * 86400:
        return None, "%d kundan uzoqqa qo'yib bo'lmaydi" % MAX_DAYS
    return ts, None


async def when_view(chat_id, dr):
    d = dr.d
    names = ", ".join(brand_cfg(k)["name"] for k in dr.keys)
    lines = ["🚀 <b>Qachon joylaymiz?</b>", "📢 Kanal: %s" % esc(names)]
    if d["product_id"] in db.posted_product_ids():
        lines.append("⚠️ Bu tovar kanalga avval ham joylangan.")
    for r in db.scheduled_for(d["product_id"]):
        lines.append("⚠️ Bu tovar %s ga vaqtga qo'yilgan." % when_text(r["run_at"]))
    rows = [[("🚀 Hozir joylash", "pm:now")], [("⏰ Vaqtini belgilash", "pm:when")], [("⬅️ Orqaga", "pm:back")]]
    dr.panel = await send_or_edit(chat_id, dr.panel, "\n".join(lines), kb(rows))


async def day_view(chat_id, dr):
    head = "⏰ <b>Qaysi kuni joylaymiz?</b>"
    if dr.resched:
        r = db.get_scheduled(dr.resched)
        if r:
            head = "🕒 <b>Yangi vaqt</b> — <code>%s</code>\nHozir: %s\n\nQaysi kuni?" % (
                esc(r["sku"] or "?"), when_text(r["run_at"]))
    btns = []
    for off in range(DAYS_AHEAD + 1):
        day = today() + timedelta(days=off)
        label = ("Bugun", "Ertaga")[off] if off < 2 else "%d-%s · %s" % (
            day.day, OYLAR[day.month - 1][:3], KUNLAR[day.weekday()][:4])
        btns.append((label, "pm:wd:%d" % off))
    rows = pairs(btns, 2)
    rows += [[("✍️ Qo'lda yozish (masalan 23.12 18:30)", "pm:wm")], [("⬅️ Orqaga", "pm:wb")]]
    dr.panel = await send_or_edit(chat_id, dr.panel, head, kb(rows))


async def hour_view(chat_id, dr, off):
    day = today() + timedelta(days=off)
    slots = [h for h in SLOT_HOURS if ts_of(day, h, 0) > time.time() + MIN_AHEAD]
    lines = ["⏰ <b>%s</b> — soat nechada joylaymiz?" % day_label(day).capitalize()]
    if not slots:
        lines.append("Bu kun uchun tayyor vaqtlar o'tib ketgan — «✍️ Boshqa vaqt» ni bosing.")
    rows = pairs([("%02d:00" % h, "pm:wt:%d:%02d00" % (off, h)) for h in slots], 4)
    rows += [[("✍️ Boshqa vaqt (masalan 18:30)", "pm:wm:%d" % off)], [("⬅️ Orqaga", "pm:when")]]
    dr.panel = await send_or_edit(chat_id, dr.panel, "\n".join(lines), kb(rows))


async def do_schedule(chat_id, user, dr, ts):
    after = kb([[("⏰ Vaqtga qo'yilganlar", "pm:sch")], [(HOME_BTN, "pm:home")]])
    drafts.pop(user.id, None)
    if dr.resched:
        r = db.get_scheduled(dr.resched)
        if not r or r["status"] != "pending":
            text = "Bu post endi kutilmayapti (joylangan yoki bekor qilingan)."
        else:
            db.update_scheduled(r["id"], run_at=ts)
            text = "🕒 <b>Vaqti o'zgardi</b>\n<code>%s</code> → %s" % (esc(r["sku"] or "?"), when_text(ts))
        await send_or_edit(chat_id, dr.panel, text, after)
        return
    d = dr.d
    db.add_scheduled(d["product_id"], d.get("sku"), dr.keys or publish_targets(), d, dr.media, ts, user.id)
    log.info("POST: %s vaqtga qo'ydi: %s -> %s", user.id, d.get("sku"), when_text(ts))
    names = ", ".join(brand_cfg(k)["name"] for k in (dr.keys or publish_targets()))
    await send_or_edit(chat_id, dr.panel,
                       "⏰ <b>Vaqtga qo'yildi</b>\n\n💻 %s\nArtikul: <code>%s</code>\n📢 %s\n🗓 %s\n\n"
                       "Vaqti kelganda bot postni o'zi joylaydi va sizga xabar beradi. "
                       "Tovar shu orada Billz'da sotilib ketsa — joylanmaydi."
                       % (esc(pf.title_text(d)), esc(d.get("sku") or "—"), esc(names), when_text(ts)), after)


@router.callback_query(F.data == "pm:when")
async def cb_when(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr:
        return
    dr.awaiting = None
    await cb.answer()
    await day_view(cb.message.chat.id, dr)


@router.callback_query(F.data == "pm:wb")
async def cb_when_back(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr:
        return
    await cb.answer()
    if dr.resched:
        drafts.pop(cb.from_user.id, None)
        return await sched_view(cb.message.chat.id, cb.message.message_id)
    if dr.d:
        await when_view(cb.message.chat.id, dr)


@router.callback_query(F.data.startswith("pm:wd:"))
async def cb_when_day(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr:
        return
    await cb.answer()
    dr.day = int(cb.data[6:])
    await hour_view(cb.message.chat.id, dr, dr.day)


@router.callback_query(F.data.startswith("pm:wt:"))
async def cb_when_time(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr:
        return
    off, hhmm = cb.data[6:].split(":")
    ts = ts_of(today() + timedelta(days=int(off)), int(hhmm[:2]), int(hhmm[2:]))
    if ts <= time.time() + MIN_AHEAD:
        await cb.answer("Bu vaqt o'tib ketdi, boshqasini tanlang", show_alert=True)
        return await hour_view(cb.message.chat.id, dr, int(off))
    await cb.answer("⏰ " + when_text(ts))
    await do_schedule(cb.message.chat.id, cb.from_user, dr, ts)


@router.callback_query(F.data.startswith("pm:wm"))
async def cb_when_manual(cb: CallbackQuery):
    dr = await draft_of(cb)
    if not dr:
        return
    await cb.answer()
    dr.day = int(cb.data[6:]) if cb.data.startswith("pm:wm:") else None
    dr.awaiting = "when"
    await safe_delete(cb.message.chat.id, dr.prompt)
    hint = ("%s uchun soatni yozing: <code>18:30</code>" % day_label(today() + timedelta(days=dr.day)).capitalize()
            if dr.day is not None else
            "Vaqtni yozing: <code>18:30</code> (bugun), <code>ertaga 10:00</code> yoki <code>23.12 18:30</code>")
    m = await send(cb.message.chat.id, "✍️ " + hint + "\n\nBekor qilish: «-»")
    dr.prompt = m.message_id


async def sched_view(chat_id, msg_id=None):
    rows_db = db.pending_scheduled()
    if not rows_db:
        return await send_or_edit(chat_id, msg_id, "⏰ Vaqtga qo'yilgan post yo'q.", kb([[("⬅️ Orqaga", "pm:home")]]))
    lines = ["⏰ <b>Vaqtga qo'yilgan postlar</b>", ""]
    rows = []
    for i, r in enumerate(rows_db[:10], 1):
        d = json.loads(r["data"] or "{}")
        price = pf.fmt_money(d.get("price") or 0, d.get("currency") or "USD")
        lines.append("%d. 🗓 <b>%s</b>\n     %s · <code>%s</code> · %s" % (
            i, when_text(r["run_at"]), esc(pf.title_text(d)), esc(r["sku"] or "?"), price))
        rows.append([("🚀 %d hozir" % i, "pm:sn:%d" % r["id"]), ("🕒 %d vaqt" % i, "pm:sr:%d" % r["id"]),
                     ("❌ %d" % i, "pm:sx:%d" % r["id"])])
    if len(rows_db) > 10:
        lines.append("… yana %d ta" % (len(rows_db) - 10))
    lines += ["", "🚀 — hozir joylash · 🕒 — vaqtini o'zgartirish · ❌ — bekor qilish"]
    rows.append([("⬅️ Orqaga", "pm:home")])
    return await send_or_edit(chat_id, msg_id, "\n".join(lines), kb(rows))


@router.callback_query(F.data == "pm:sch")
async def cb_sched(cb: CallbackQuery):
    if not await staff_cb(cb):
        return
    await cb.answer()
    await sched_view(cb.message.chat.id, cb.message.message_id)


@router.callback_query(F.data.startswith("pm:sn:") | F.data.startswith("pm:sx:") | F.data.startswith("pm:sr:"))
async def cb_sched_item(cb: CallbackQuery):
    if not await staff_cb(cb):
        return
    act, sid = cb.data[3:5], int(cb.data[6:])
    r = db.get_scheduled(sid)
    if not r or r["status"] != "pending":
        await cb.answer("Bu post endi kutilmayapti", show_alert=True)
        return await sched_view(cb.message.chat.id, cb.message.message_id)
    if act == "sx":
        db.update_scheduled(sid, status="cancelled", result="bekor qildi: %s" % cb.from_user.id)
        await cb.answer("❌ Bekor qilindi", show_alert=True)
        return await sched_view(cb.message.chat.id, cb.message.message_id)
    if act == "sn":
        await cb.answer("Joylanyapti...")
        await run_scheduled(r)
        return await sched_view(cb.message.chat.id, cb.message.message_id)
    cur = drafts.get(cb.from_user.id)
    if cur and cur.d:
        return await cb.answer("Avval ochiq postni tugating yoki «❌ Bekor qilish» ni bosing.", show_alert=True)
    dr = drafts[cb.from_user.id] = Draft()
    dr.resched, dr.panel = sid, cb.message.message_id
    await cb.answer()
    await day_view(cb.message.chat.id, dr)


async def run_scheduled(r):
    """Vaqti kelgan postni joylaydi. Tovar Billz'da sotilib ketgan bo'lsa — joylamaydi."""
    if not db.claim_scheduled(r["id"]):
        return False
    sid, author = r["id"], r["author_id"]
    sku, when = esc(r["sku"] or "?"), when_text(r["run_at"])
    try:
        d = json.loads(r["data"] or "{}")
        media = json.loads(r["media"] or "[]")
        live = publish_targets()
        keys = [k for k in json.loads(r["brands"] or "[]") if k in live]
        if not keys or not media:
            db.update_scheduled(sid, status="failed", result="kanal yoki rasm yo'q")
            await notify("❌ <code>%s</code> (%s) joylanmadi: kanal sozlamasi yoki rasm topilmadi." % (sku, when),
                         [author])
            return False
        x, checked, prev = None, False, stock.last_count
        try:
            items = await stock.products(force=True)                 # joylashdan oldin — Billz'dan yangisi
            if items and not (prev and len(items) < prev * 0.3):     # Billz to'liq javob berdi
                checked = True
                x = next((i for i in items if i["id"] == d.get("product_id")), None)
        except Exception:
            log.exception("POST: vaqtga qo'yilgan post — Billz tekshirilmadi, baribir joylanadi")
        if checked and x is None:
            db.update_scheduled(sid, status="skipped", result="tovar sotilgan")
            await notify("⚠️ <code>%s</code> Billz'da sotilib ketgan — %s ga qo'yilgan post joylanmadi." % (sku, when),
                         [author])
            return False
        if x and cfg.AUTO_PRICE and x["price"] > 0:                  # narx o'zgargan bo'lsa — yangisi bilan
            d.update(price=x["price"], old_price=x["old_price"], currency=x["currency"])
        results, ok = await publish_core(d, media, keys, author)
        db.update_scheduled(sid, status="done" if ok else "failed", result=re.sub(r"<[^>]+>", "", "\n".join(results)))
        late = int(time.time()) - int(r["run_at"])
        note = ("\n⚠️ Bot ishlamay turgani uchun %d daqiqa kechikib joylandi." % (late // 60)
                if ok and late > 300 else "")
        head = "⏰ <b>Vaqtga qo'yilgan post joylandi</b>" if ok else "❌ <b>Vaqtga qo'yilgan post joylanmadi</b>"
        await notify("%s\n<code>%s</code> · %s\n%s%s" % (head, sku, when, "\n".join(results), note), [author])
        log.info("POST: vaqtga qo'yilgan %s (%s) — %s", r["sku"], when, "joylandi" if ok else "xato")
        return ok
    except Exception:
        log.exception("POST: vaqtga qo'yilgan postni joylashda xato")
        db.update_scheduled(sid, status="failed", result="xato")
        await notify("❌ <code>%s</code> (%s) joylanmadi — xato. Qaytadan joylang." % (sku, when), [author])
        return False


async def sched_loop():
    await asyncio.sleep(15)
    while True:
        try:
            for r in db.due_scheduled(time.time()):
                await run_scheduled(r)
        except Exception:
            log.exception("POST: vaqtga qo'yilganlarni tekshirishda xato")
        await asyncio.sleep(SCHED_CHECK)


# ---------- Sotilganini kuzatish ----------
async def edit_channel_post(r, d, sold):
    try:
        return await edit_caption(r["chat_id"], r["msg_id"], render(d, brand_cfg(r["brand"]), sold=sold))
    except TelegramBadRequest as e:
        s = str(e).lower()
        if "not found" in s:
            db.update_channel_post(r["id"], status="deleted")
        log.warning("POST: post %s tahrirlanmadi: %s", r["id"], e)
        return False


async def sync_once():
    rows = db.tracked_channel_posts()
    if not rows:
        return
    prev = stock.last_count
    try:
        items = await stock.products(force=True)
    except Exception:
        log.exception("POST sync: Billz xatosi, bu safar o'tkazib yuborildi")
        return
    if not items or (prev and len(items) < prev * 0.3):
        log.warning("POST sync: Billz %s ta tovar qaytardi (oldin %s) — shubhali, o'tkazildi", len(items), prev)
        return
    by_id = {x["id"]: x for x in items}
    for r in rows:
        d = json.loads(r["data"] or "{}")
        x = by_id.get(r["product_id"])
        sku, link, author = esc(r["sku"]), r["link"] or "", [r.get("author_id")]
        if x and x["qty"] > 0:
            changed = r["status"] == "sold"
            upd = {"status": "active", "miss": 0}
            old_bp = float(r["billz_price"] or 0)
            if cfg.AUTO_PRICE and x["price"] > 0 and abs(x["price"] - old_bp) > 0.009:
                d.update(price=x["price"], old_price=x["old_price"], currency=x["currency"])
                upd.update(data=d, billz_price=x["price"])
                changed = True
                await notify("💵 <code>%s</code> narxi o'zgardi: %s → %s. Post yangilandi: %s" % (
                    sku, pf.fmt_money(old_bp, x["currency"]), pf.fmt_money(x["price"], x["currency"]), link), author)
            if changed and await edit_channel_post(r, d, sold=False) and r["status"] == "sold":
                await notify("♻️ <code>%s</code> yana sotuvda — narx qayta tiklandi: %s" % (sku, link), author)
            db.update_channel_post(r["id"], **upd)
        else:
            miss = (r["miss"] or 0) + 1
            if r["status"] == "active" and miss >= 2:     # ikki marta ketma-ket yo'q — sotilgan
                if await edit_channel_post(r, d, sold=True):
                    db.update_channel_post(r["id"], status="sold", miss=miss)
                    await notify("🔴 <code>%s</code> sotildi — kanaldagi postda narx ustidan chizildi: %s"
                                 % (sku, link), author)
                    continue
            db.update_channel_post(r["id"], miss=miss)


async def sync_loop():
    await asyncio.sleep(60)
    while True:
        try:
            await sync_once()
        except Exception:
            log.exception("POST: sync xatosi")
        await asyncio.sleep(max(2, cfg.SYNC_MINUTES) * 60)


def setup(bot_obj, fetch, plan_fn=None, shop_id=""):
    """shop_bot.py dan chaqiriladi. fetch = billz_products(include_empty, max_pages)."""
    ctx.update(bot=bot_obj, fetch=fetch)
    if plan_fn:
        pf.plan_fn = plan_fn
    pf.set_shop_id(shop_id or os.environ.get("BILLZ_SHOP_ID", ""))


def start():
    asyncio.create_task(sync_loop())
    db.unstick_scheduled()
    asyncio.create_task(sched_loop())
    ids, names = admin_tokens()
    log.info("POST: «Kanalga post» yoqildi. Admin: %s", ", ".join(["@" + n for n in names] + [str(i) for i in ids]))
