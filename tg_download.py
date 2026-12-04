#!/usr/bin/env python3
"""
Telegram media yuklovchi (Telethon, o'z akkauntingiz orqali).

Misollar:
    python tg_download.py list                       # chat/kanallar ro'yxati va ID'lari
    python tg_download.py download @kanal_nomi       # kanaldagi barcha media
    python tg_download.py download @kanal -n 50 -t video,photo
    python tg_download.py download "Kanal nomi" --since 2026-11-01
    python tg_download.py download https://t.me/kanal/1234   # bitta xabar (albomi bilan)

Batafsil: README.md
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from telethon import TelegramClient, errors, utils
    from telethon.tl.types import (
        Channel,
        Chat,
        MessageMediaDocument,
        MessageMediaPhoto,
        User,
    )
    from tqdm import tqdm
except ImportError:
    sys.exit(
        "Kutubxonalar o'rnatilmagan. Avval:\n"
        "    pip install -r requirements.txt"
    )

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
SESSION_FILE = BASE_DIR / "tg_session"  # .session qo'shimchasini Telethon o'zi qo'shadi
DEFAULT_OUT = BASE_DIR / "downloads"

ALL_TYPES = ["photo", "video", "gif", "round", "audio", "voice", "document", "sticker"]
DEFAULT_TYPES = [t for t in ALL_TYPES if t != "sticker"]


# --------------------------------------------------------------------------- #
# Sozlamalar (API ID / API hash)
# --------------------------------------------------------------------------- #

def load_env() -> dict[str, str]:
    data: dict[str, str] = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def get_credentials() -> tuple[int, str]:
    env = load_env()
    api_id = os.environ.get("TG_API_ID") or env.get("TG_API_ID")
    api_hash = os.environ.get("TG_API_HASH") or env.get("TG_API_HASH")

    if api_id and api_hash:
        if not api_id.isdigit():
            sys.exit(f"TG_API_ID faqat raqamlardan iborat bo'lishi kerak, hozir: {api_id!r}. .env faylini tekshiring.")
        if not re.fullmatch(r"[0-9a-fA-F]{32}", api_hash):
            sys.exit("TG_API_HASH 32 ta belgidan (0-9, a-f) iborat bo'lishi kerak. .env faylini tekshiring.")
        return int(api_id), api_hash

    if ENV_FILE.exists():
        missing = [k for k, v in (("TG_API_ID", api_id), ("TG_API_HASH", api_hash)) if not v]
        sys.exit(
            f".env faylida {', '.join(missing)} to'ldirilmagan.\n"
            f"Faylni oching ({ENV_FILE}) va https://my.telegram.org -> API development tools dagi qiymatlarni yozing."
        )

    print("API ma'lumotlari topilmadi. Ularni https://my.telegram.org -> API development tools dan oling.")
    api_id = input("API ID: ").strip()
    api_hash = getpass.getpass("API hash (yozganingiz ko'rinmaydi): ").strip()
    if not api_id.isdigit() or not api_hash:
        sys.exit("API ID raqam, API hash esa bo'sh bo'lmasligi kerak.")

    if input("Keyingi safar so'ramasligi uchun .env fayliga saqlansinmi? [h/Y]: ").strip().lower() in ("", "h", "y", "ha", "yes"):
        ENV_FILE.write_text(f"TG_API_ID={api_id}\nTG_API_HASH={api_hash}\n", encoding="utf-8")
        try:
            ENV_FILE.chmod(0o600)
        except OSError:
            pass
        print(f"Saqlandi: {ENV_FILE.name}")
    return int(api_id), api_hash


# --------------------------------------------------------------------------- #
# Yordamchi funksiyalar
# --------------------------------------------------------------------------- #

_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_name(name: str, max_len: int = 120) -> str:
    name = _BAD_CHARS.sub("_", name).strip().strip(".")
    return (name or "fayl")[:max_len]


def human_size(n: float | None) -> str:
    if n is None:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def media_type(msg) -> str | None:
    """Xabardagi media turini aniqlaydi; media bo'lmasa None."""
    media = msg.media
    if isinstance(media, MessageMediaPhoto) and msg.photo:
        return "photo"
    if not isinstance(media, MessageMediaDocument) or not msg.document:
        return None  # havola preview'lari, so'rovnomalar, joylashuv va h.k.
    if msg.sticker:
        return "sticker"
    if msg.video_note:
        return "round"
    if msg.gif:
        return "gif"
    if msg.video:
        return "video"
    if msg.voice:
        return "voice"
    if msg.audio:
        return "audio"
    return "document"


def target_name(msg, mtype: str) -> str:
    """Fayl nomi: <xabar_id>_<asl_nom>. ID boshida — qayta yuklashda tekshirish uchun."""
    original = msg.file.name if msg.file else None
    ext = (msg.file.ext if msg.file else None) or ""
    if ext == ".jpe":
        ext = ".jpg"
    if original:
        stem, oext = os.path.splitext(original)
        return f"{msg.id}_{safe_name(stem)}{oext or ext}"
    stamp = msg.date.strftime("%Y-%m-%d_%H-%M-%S") if msg.date else "nodate"
    return f"{msg.id}_{mtype}_{stamp}{ext}"


def already_downloaded(out_dir: Path, msg_id: int) -> bool:
    return any(p.suffix != ".part" for p in out_dir.glob(f"{msg_id}_*"))


def parse_date(text: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        raise argparse.ArgumentTypeError(f"Sana formati YYYY-MM-DD bo'lishi kerak: {text!r}")


def parse_types(text: str) -> list[str]:
    if text.strip().lower() == "all":
        return ALL_TYPES[:]
    types = [t.strip().lower() for t in text.split(",") if t.strip()]
    bad = [t for t in types if t not in ALL_TYPES]
    if bad:
        raise argparse.ArgumentTypeError(
            f"Noma'lum tur(lar): {', '.join(bad)}. Mumkin: {', '.join(ALL_TYPES)}, all"
        )
    return types


LINK_RE = re.compile(
    r"^(?:https?://)?(?:t\.me|telegram\.me)/(?:(c)/(\d+)|([A-Za-z0-9_]{4,}))(?:/(\d+))?(?:/(\d+))?/?(?:\?.*)?$"
)


def parse_target(text: str) -> tuple[str | int, int | None]:
    """'@kanal', 't.me/kanal', 't.me/kanal/123', 't.me/c/123456/789', '-100...' -> (chat, msg_id)."""
    text = text.strip()
    m = LINK_RE.match(text)
    if m:
        is_c, internal_id, username, p1, p2 = m.groups()
        if is_c:
            # t.me/c/<chat>/<msg> yoki t.me/c/<chat>/<topic>/<msg>
            msg_id = int(p2 or p1) if (p1 or p2) else None
            return int(f"-100{internal_id}"), msg_id
        # t.me/<kanal>/<msg> yoki t.me/<guruh>/<topic>/<msg>
        return username, int(p2 or p1) if (p1 or p2) else None
    if re.fullmatch(r"-?\d+", text):
        return int(text), None
    return text, None


def entity_title(entity) -> str:
    if isinstance(entity, User):
        return " ".join(filter(None, [entity.first_name, entity.last_name])) or entity.username or str(entity.id)
    return getattr(entity, "title", None) or str(entity.id)


async def resolve_chat(client: TelegramClient, chat: str | int):
    """Username, ID, havola yoki chat nomi (qisman) bo'yicha topadi."""
    try:
        return await client.get_entity(chat)
    except (ValueError, TypeError, errors.RPCError):
        pass

    # ID bo'lsa yoki nom bo'yicha qidirilsa — dialoglar ro'yxatidan izlaymiz
    needle = str(chat).lower().lstrip("@")
    matches = []
    async for d in client.iter_dialogs():
        if isinstance(chat, int):
            if d.id == chat or utils.get_peer_id(d.entity) == chat:
                return d.entity
            continue
        if needle in (d.name or "").lower() or needle == (getattr(d.entity, "username", "") or "").lower():
            matches.append(d)

    if not matches:
        sys.exit(f"Chat topilmadi: {chat!r}. `python tg_download.py list` bilan nomini yoki ID'sini tekshiring.")
    exact = [d for d in matches if (d.name or "").lower() == needle]
    if len(exact) == 1:
        return exact[0].entity
    if len(matches) == 1:
        return matches[0].entity
    print(f"{chat!r} bo'yicha bir nechta chat topildi, aniqroq yozing yoki ID'sini ishlating:")
    for d in matches[:20]:
        print(f"  {d.id:>16}  {d.name}")
    sys.exit(1)


# --------------------------------------------------------------------------- #
# Yuklash
# --------------------------------------------------------------------------- #

@dataclass
class Stats:
    downloaded: int = 0
    skipped: int = 0
    failed: int = 0
    bytes: int = 0
    failures: list[str] = field(default_factory=list)


class SlotPool:
    """tqdm progress-bar'lari bir-birining ustiga chiqmasligi uchun qator raqamlari."""

    def __init__(self, n: int):
        self._free = list(range(1, n + 1))

    def take(self) -> int:
        return self._free.pop(0)

    def give(self, slot: int) -> None:
        self._free.append(slot)
        self._free.sort()


async def download_one(client, msg, mtype, out_dir: Path, stats: Stats, slots: SlotPool, retries: int = 3):
    name = target_name(msg, mtype)
    final = out_dir / name
    part = out_dir / (name + ".part")
    size = msg.file.size if msg.file else None

    slot = slots.take()
    bar = tqdm(
        total=size or 0, unit="B", unit_scale=True, unit_divisor=1024,
        desc=(name[:40] + "…") if len(name) > 41 else name,
        position=slot, leave=False, dynamic_ncols=True,
    )

    def progress(cur, total):
        if total and bar.total != total:
            bar.total = total
        bar.n = cur
        bar.refresh()

    try:
        for attempt in range(1, retries + 1):
            try:
                result = await client.download_media(msg, file=str(part), progress_callback=progress)
                if not result:
                    raise RuntimeError("media bo'sh qaytdi")
                os.replace(result, final)
                stats.downloaded += 1
                stats.bytes += final.stat().st_size
                if msg.date:
                    ts = msg.date.timestamp()
                    os.utime(final, (ts, ts))
                return
            except errors.FloodWaitError as e:
                tqdm.write(f"⏳ Telegram {e.seconds} soniya kutishni so'radi (FloodWait). Kutyapman…")
                await asyncio.sleep(e.seconds + 1)
            except (errors.FileReferenceExpiredError, errors.FileReferenceInvalidError):
                # Fayl havolasi eskirgan — xabarni qayta olib, yana urinamiz
                fresh = await client.get_messages(msg.peer_id, ids=msg.id)
                if fresh:
                    msg = fresh
            except (ConnectionError, asyncio.TimeoutError, OSError, RuntimeError) as e:
                if attempt == retries:
                    raise
                tqdm.write(f"⚠️  {name}: {e} — qayta urinish {attempt + 1}/{retries}")
                await asyncio.sleep(2 * attempt)
        raise RuntimeError("urinishlar tugadi")
    except Exception as e:  # noqa: BLE001 — bitta fayl xatosi butun jarayonni to'xtatmasin
        stats.failed += 1
        stats.failures.append(f"{msg.id}\t{name}\t{type(e).__name__}: {e}")
        tqdm.write(f"❌ {name}: {type(e).__name__}: {e}")
        part.unlink(missing_ok=True)
    finally:
        bar.close()
        slots.give(slot)


async def cmd_download(client: TelegramClient, args) -> None:
    chat_ref, single_msg_id = parse_target(args.chat)
    entity = await resolve_chat(client, chat_ref)
    title = entity_title(entity)

    out_dir = Path(args.out) if args.out else DEFAULT_OUT / safe_name(title, 80)
    out_dir.mkdir(parents=True, exist_ok=True)

    types = set(args.types)
    max_bytes = args.max_size * 1024 * 1024 if args.max_size else None
    min_bytes = args.min_size * 1024 * 1024 if args.min_size else None

    print(f"📥 Chat:     {title}")
    print(f"📁 Papka:    {out_dir}")
    print(f"🎞  Turlar:   {', '.join(sorted(types))}")

    # Qaysi xabarlarni ko'rib chiqamiz
    if single_msg_id:
        msg = await client.get_messages(entity, ids=single_msg_id)
        if not msg:
            sys.exit(f"Xabar topilmadi: {single_msg_id}")
        if msg.grouped_id:  # albom bo'lsa, qo'shni xabarlardan shu guruhdagilarni olamiz
            around = await client.get_messages(entity, ids=list(range(msg.id - 10, msg.id + 11)))
            messages = [m for m in around if m and m.grouped_id == msg.grouped_id]
        else:
            messages = [msg]

        async def source():
            for m in messages:
                yield m
    else:
        offset_date = args.until + timedelta(days=1) if args.until else None

        async def source():
            async for m in client.iter_messages(
                entity,
                offset_date=offset_date,
                min_id=args.min_id or 0,
                max_id=args.max_id or 0,
                search=args.search,
                reverse=False,
            ):
                if args.since and m.date and m.date < args.since:
                    break
                yield m

    stats = Stats()
    slots = SlotPool(args.parallel)
    sem = asyncio.Semaphore(args.parallel)
    tasks: set[asyncio.Task] = set()
    found = 0
    total_bar = tqdm(desc="Topildi", unit=" fayl", position=0, dynamic_ncols=True)

    async def run(m, t):
        try:
            await download_one(client, m, t, out_dir, stats, slots)
        finally:
            sem.release()
            total_bar.update(1)

    try:
        async for m in source():
            mtype = media_type(m)
            if not mtype or mtype not in types:
                continue
            size = m.file.size if m.file else None
            if size and ((max_bytes and size > max_bytes) or (min_bytes and size < min_bytes)):
                continue

            found += 1
            total_bar.total = found
            total_bar.refresh()

            if already_downloaded(out_dir, m.id):
                stats.skipped += 1
                total_bar.update(1)
            elif args.dry_run:
                tqdm.write(f"  {m.id:>8}  {mtype:<8} {human_size(size):>10}  {target_name(m, mtype)}")
                total_bar.update(1)
            else:
                await sem.acquire()
                task = asyncio.create_task(run(m, mtype))
                tasks.add(task)
                task.add_done_callback(tasks.discard)

            if args.limit and found >= args.limit:
                break

        if tasks:
            await asyncio.gather(*tasks)
    finally:
        total_bar.close()

    print()
    if args.dry_run:
        print(f"🔎 Sinov rejimi: {found} ta fayl topildi ({stats.skipped} tasi allaqachon bor). Hech narsa yuklanmadi.")
        return

    print(f"✅ Yuklandi:   {stats.downloaded} ta ({human_size(stats.bytes)})")
    print(f"⏭  O'tkazildi: {stats.skipped} ta (avval yuklangan)")
    if stats.failed:
        log = out_dir / "_xatolar.txt"
        log.write_text("\n".join(stats.failures) + "\n", encoding="utf-8")
        print(f"❌ Xato:       {stats.failed} ta — ro'yxat: {log}")
        print("   Skriptni qayta ishga tushirsangiz, faqat yuklanmaganlari qayta yuklanadi.")


async def cmd_list(client: TelegramClient, args) -> None:
    print(f"{'ID':>16}  {'Turi':<8} {'Username':<24} Nomi")
    print("-" * 80)
    count = 0
    async for d in client.iter_dialogs(limit=args.limit or None):
        e = d.entity
        if isinstance(e, User):
            kind = "bot" if e.bot else "user"
        elif isinstance(e, Channel):
            kind = "kanal" if e.broadcast else "guruh"
        elif isinstance(e, Chat):
            kind = "guruh"
        else:
            kind = "?"
        if args.filter and args.filter.lower() not in (d.name or "").lower():
            continue
        uname = "@" + e.username if getattr(e, "username", None) else ""
        flag = " 🔒" if getattr(e, "noforwards", False) else ""
        print(f"{d.id:>16}  {kind:<8} {uname:<24} {d.name}{flag}")
        count += 1
    print(f"\nJami: {count}.  🔒 = yuklab olish/forward taqiqlangan chat.")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tg_download.py",
        description="Telegram chat/kanallaridan media yuklovchi (o'z akkauntingiz orqali).",
    )
    sub = p.add_subparsers(dest="command", required=True)

    pl = sub.add_parser("list", help="Chat va kanallaringiz ro'yxati (ID'lari bilan)")
    pl.add_argument("-f", "--filter", help="Nomida shu matn borlarini ko'rsatish")
    pl.add_argument("-n", "--limit", type=int, help="Nechta chat ko'rsatilsin")

    pd = sub.add_parser("download", help="Chat/kanaldagi medialarni yuklash")
    pd.add_argument("chat", help="@username, t.me havola, xabar havolasi, ID (-100…) yoki chat nomi")
    pd.add_argument("-n", "--limit", type=int, default=0, help="Eng ko'pi bilan nechta fayl (oxirgilaridan). 0 = hammasi")
    pd.add_argument("-t", "--types", type=parse_types, default=DEFAULT_TYPES,
                    help=f"Vergul bilan: {','.join(ALL_TYPES)} yoki all. Standart: stikersiz hammasi")
    pd.add_argument("-o", "--out", help="Saqlash papkasi (standart: downloads/<chat nomi>)")
    pd.add_argument("-p", "--parallel", type=int, default=3, help="Bir vaqtda nechta fayl (1-8, standart 3)")
    pd.add_argument("--since", type=parse_date, help="Shu sanadan boshlab (YYYY-MM-DD)")
    pd.add_argument("--until", type=parse_date, help="Shu sanagacha, shu kun ham kiradi (YYYY-MM-DD)")
    pd.add_argument("--min-id", type=int, help="Xabar ID'si shundan katta bo'lganlar")
    pd.add_argument("--max-id", type=int, help="Xabar ID'si shundan kichik bo'lganlar")
    pd.add_argument("--search", help="Faqat matnida shu so'z bor xabarlar")
    pd.add_argument("--max-size", type=float, help="Shundan katta fayllarni o'tkazib yuborish (MB)")
    pd.add_argument("--min-size", type=float, help="Shundan kichik fayllarni o'tkazib yuborish (MB)")
    pd.add_argument("--dry-run", action="store_true", help="Yuklamasdan, nima yuklanishini ko'rsatish")
    return p


async def main_async(args) -> None:
    api_id, api_hash = get_credentials()
    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    # Birinchi ishga tushishda telefon raqam, SMS/Telegram kodi va (bo'lsa) 2FA parol so'raladi.
    await client.start()
    try:
        me = await client.get_me()
        print(f"👤 Kirildi: {entity_title(me)}\n")
        if args.command == "list":
            await cmd_list(client, args)
        else:
            await cmd_download(client, args)
    finally:
        await client.disconnect()


def main() -> None:
    args = build_parser().parse_args()
    if getattr(args, "parallel", None) is not None:
        args.parallel = max(1, min(8, args.parallel))
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        print("\nTo'xtatildi. Qayta ishga tushirsangiz, qolgan joyidan davom etadi.")


if __name__ == "__main__":
    main()
