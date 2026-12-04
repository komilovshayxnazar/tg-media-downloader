# Telegram media yuklovchi

O'z Telegram akkauntingiz orqali chat va kanallardan rasm, video, audio va fayllarni kompyuterga yuklab beradigan Python skript. Brauzer kerak emas, limit yo'q, ko'p faylni birdaniga yuklaydi.

## 1. Bir martalik sozlash

**API kalitini oling** (2 daqiqa):

1. https://my.telegram.org saytiga kiring va telefon raqamingiz bilan login qiling.
2. **API development tools** bo'limini oching.
3. Formani to'ldiring: App title va Short name'ga istalgan nom yozing, masalan `mydownloader`. Platform: Desktop.
4. Sahifada chiqqan **App api_id** va **App api_hash** kerak bo'ladi. Ularni hech kimga bermang.

**Kutubxonalarni o'rnating** (Terminal'da, shu papka ichida):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Birinchi ishga tushirish

```bash
python tg_download.py list
```

Skript bir marta quyidagilarni so'raydi:
- **API ID** va **API hash**: 1-qadamda olganlaringiz. `.env` fayliga saqlab qo'yadi.
- **Telefon raqam**: `+998...` formatida.
- **Kod**: Telegram ilovangizga keladi.
- **2FA parol**: agar yoqilgan bo'lsa.

Shundan keyin `tg_session.session` fayli yaratiladi va boshqa so'ramaydi.

> ⚠️ `tg_session.session` va `.env` fayllari akkauntingizga kirish kalitidir. Ularni hech kimga yubormang, internetga yuklamang. Akkauntdan chiqarish kerak bo'lsa: Telegram → Settings → Devices bo'limida shu sessiyani o'chiring.

`list` buyrug'i barcha chat va kanallaringizni ID'lari bilan ko'rsatadi. 🔒 belgisi yuklab olish taqiqlangan chatni bildiradi.

## 3. Yuklash

```bash
# Kanaldagi barcha media (stikerlardan tashqari)
python tg_download.py download @kanal_username

# Faqat oxirgi 50 ta video
python tg_download.py download @kanal -n 50 -t video

# Yopiq kanal: nomi bo'yicha yoki list'dagi ID bilan
python tg_download.py download "Kanal nomi"
python tg_download.py download -1001234567890

# Bitta xabar (albom bo'lsa, butun albom)
python tg_download.py download https://t.me/kanal/1234
python tg_download.py download https://t.me/c/1234567890/55

# Sana oralig'i
python tg_download.py download @kanal --since 2026-11-01 --until 2026-11-30

# 500 MB dan katta fayllarsiz, bir vaqtda 5 ta yuklash
python tg_download.py download @kanal --max-size 500 -p 5

# Avval nima yuklanishini ko'rish (hech narsa yuklamaydi)
python tg_download.py download @kanal -n 20 --dry-run
```

Fayllar `downloads/<chat nomi>/` papkasiga tushadi. Fayl nomi xabar ID'si bilan boshlanadi, masalan `1234_video.mp4`.

### Media turlari (`-t`)

| Tur | Nima |
|---|---|
| `photo` | rasmlar |
| `video` | videolar |
| `gif` | GIF / animatsiyalar |
| `round` | dumaloq video xabarlar |
| `audio` | musiqa |
| `voice` | ovozli xabarlar |
| `document` | boshqa fayllar (pdf, zip, apk…) |
| `sticker` | stikerlar (standartda o'chiq) |

Bir nechtasini vergul bilan yozing: `-t video,photo`. Hammasi uchun: `-t all`.

## Foydali narsalar

- **Uzilsa, davom etadi.** Skriptni to'xtatib (Ctrl+C) qayta ishga tushirsangiz, yuklanganlarini o'tkazib yuboradi, chala qolganini qaytadan yuklaydi.
- **Xatolar** `downloads/<chat>/_xatolar.txt` fayliga yoziladi. Qayta ishga tushirsangiz, o'shalar yana yuklanadi.
- **FloodWait:** juda ko'p so'rov yuborilsa, Telegram biroz kutishni so'raydi. Skript o'zi kutib, keyin davom etadi.
- **Tezlik:** `cryptg` o'rnatilgan bo'lsa (requirements'da bor), yuklash ancha tez bo'ladi. `-p` bilan bir vaqtda 1 dan 8 tagacha fayl yuklash mumkin. Haddan oshirsangiz, FloodWait ko'payadi.
- Fayllar Telegram'dagi yuborilgan sanasi bilan saqlanadi, shuning uchun Finder'da sana bo'yicha tartiblash mumkin.

## Eslatma

Yuklab olish taqiqlangan kanallarda bu cheklovni kanal egasi qo'ygan. Yuklaganlaringizni shaxsiy foydalanish uchun saqlang, qayta tarqatmang va mualliflik huquqini hurmat qiling. Telegram akkauntni avtomatlashtirilgan foydalanish uchun cheklashi mumkin, shuning uchun juda katta hajmlarni bir kunda tortmang.
