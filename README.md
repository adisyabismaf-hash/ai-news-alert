# AI News Alert Bot (bot Telegram "Tony")

Bot yang mengirim briefing berita AI ke Telegram setiap hari jam 08:00 WIB, lewat bot **Tony** (terpisah dari Andre, bot Crypto Social Alert). Setiap berita diberi **skor viral 1–10** dan judulnya diterjemahkan ke **Bahasa Indonesia**.

Biaya: **$0/bulan** (repo Public + GitHub Actions + API gratis tanpa key).

---

## Cara kerja

```
GitHub Actions (08:00 WIB)
        │
        ▼
     main.py ──► ambil 3 sumber ──► hitung skor ──► terjemahkan ──► kirim pesan
        │
        ▼
     Telegram
```

Script hanya hidup beberapa detik sehari. Tidak ada server yang jalan terus.

## Sumber data

| Sumber | Yang diambil | Sinyal viral | API key |
|---|---|---|---|
| TechCrunch AI | RSS | keyword + liputan multi-media | Tidak |
| The Verge AI | Atom | keyword + liputan multi-media | Tidak |
| Ars Technica AI | RSS | keyword + liputan multi-media | Tidak |
| MIT Technology Review AI | RSS | keyword + liputan multi-media | Tidak |
| The Decoder | RSS | keyword + liputan multi-media | Tidak |
| Hacker News (Algolia API) | Story AI ≥ 100 points, 24 jam terakhir | points + jumlah komentar | Tidak |
| Hugging Face | 7 model trending | trendingScore | Tidak |

## Isi pesan Telegram

**Pesan 1** — Trending Hugging Face + 10 berita AI teratas (24 jam)
**Pesan 2** — 8 story AI viral di Hacker News + panduan skor + status tiap sumber

Kalau pesan 1 lebih dari 4.000 karakter, otomatis dipecah (jadi 3 pesan).

**Nomor urut global:** berita RSS bernomor 1–10, Hacker News lanjut 11–18. Nomor ini dipakai nanti untuk perintah "ambil N" ke News Picker, jadi tidak ada dua berita dengan nomor sama dalam satu hari.

Cerita yang sama dari beberapa media digabung jadi satu baris; semua medianya ditulis di baris 📰.

Contoh satu baris berita:

```
1. 🟠🟠 [8/10] OpenAI meluncurkan model baru dengan kesepakatan komputasi $2 miliar
   🇬🇧 OpenAI launches new model with $2 billion compute deal
   📰 TechCrunch
   🔗 https://...
```

## Skor viral

| Skor | Label | Arti |
|---|---|---|
| 9–10 | 🔴🔴🔴 Extreme | Harus baca |
| 7–8 | 🟠🟠 High | Berita penting |
| 5–6 | 🟡 Medium | Perlu tahu |
| 1–4 | 🟢 Low | Info biasa |

**Berita RSS** — mulai 2, maksimal 10:

| Komponen | Poin |
|---|---|
| Keyword high impact (`launches`, `releases`, `open-source`, `acquires`, `billion`, `lawsuit`, `ban`, `outage`, `leak`, `breach`, `layoffs`, dll) | +4 |
| Keyword medium impact (`funding`, `raises`, `partnership`, `regulation`, `benchmark`, `agent`, `chip`, `Nvidia`, `valuation`, `million`, dll) | +2 |
| Topik sama diliput 3+ media | +3 |
| Topik sama diliput 2 media | +1 |
| Ada angka di judul | +1 |

**Hacker News** — berdasarkan points:

| Points | Skor |
|---|---|
| ≥ 1000 | 10 |
| 500–999 | 9 |
| 300–499 | 8 |
| 200–299 | 7 |
| 100–199 | 6 |

Bonus +1 kalau komentar ≥ 200. Maksimal 10.

Skor ini heuristik buatan sendiri, bukan metrik resmi. Kalibrasi ulang setelah 1–2 minggu jalan.

## Setup

### 1. Bot Telegram
- Buka @BotFather → `/newbot` → simpan **token**.
- Kirim pesan "test" ke bot, buka `https://api.telegram.org/bot<TOKEN>/getUpdates`, ambil angka di `"chat":{"id":...}` → **Chat ID**.
- Pakai bot **Tony**, bukan Andre (bot crypto): token-nya beda. Chat ID boleh sama (chat pribadi kamu), tapi kirim "test" dulu ke Tony supaya bot itu boleh mengirim ke kamu.

### 2. Repo
- Buat repo **Public** (repo private bisa kena error billing GitHub Actions).
- Upload semua file di folder ini **kecuali `.env`** (sudah dikecualikan di `.gitignore`).

### 3. Secrets
**Settings → Secrets and variables → Actions → New repository secret:**

| Name | Value |
|---|---|
| `TELEGRAM_BOT_TOKEN` | token bot Tony dari @BotFather |
| `TELEGRAM_CHAT_ID` | Chat ID |

Nama harus persis, huruf besar semua.

### 4. Workflow

`.github/workflows/daily-alert.yml`:

```yaml
name: AI News Alert

on:
  schedule:
    - cron: '0 1 * * *'   # 01:00 UTC = 08:00 WIB
  workflow_dispatch:

jobs:
  run-alert:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Run AI News Alert Bot
        env:
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
        run: python main.py
```

### 5. Test
**Di komputer dulu (tanpa kirim apa pun):**

```
python test_local.py --dry-run
```

Isi pesan tampil di layar. Tidak butuh token.

**Kirim beneran dari komputer:** `copy .env.example .env`, isi token Tony + Chat ID, lalu `python test_local.py`.

**Di GitHub:** **Actions → AI News Alert → Run workflow** → tunggu 1–2 menit → cek Telegram.

`requirements.txt` cuma berisi catatan: code hanya memakai library bawaan Python.

## Konfigurasi

Semua setting ada di bagian `CONFIG` di `main.py`:

| Variabel | Default | Fungsi |
|---|---|---|
| `NEWS_MAX_AGE_HOURS` | `24` | Umur maksimal berita |
| `NEWS_TOP_N` / `HN_TOP_N` / `HF_TOP_N` | `10` / `8` / `7` | Jumlah item per bagian |
| `HN_MIN_POINTS` | `100` | Batas minimum points Hacker News |
| `TRANSLATE` | `True` | Terjemahan judul lewat MyMemory |
| `RSS_FEEDS` | 5 feed AI | Daftar sumber berita |
| `HN_AI_TERMS` | AI, LLM, GPT, OpenAI, dll | Filter story HN yang relevan AI |
| `HIGH_IMPACT` / `MED_IMPACT` | lihat code | Kamus keyword skor |

**Ganti topik** (energi, properti, dll): cukup ubah `RSS_FEEDS`, `HN_AI_TERMS`, `HIGH_IMPACT`, `MED_IMPACT`.

## Troubleshooting

Cek log: **Actions → run terakhir → `run-alert` → step "Run AI News Alert Bot"**.

| Gejala | Arti | Tindakan |
|---|---|---|
| `RSS <nama> gagal: HTTP Error 403` / status `GAGAL` di pesan | Situs memblok server GitHub | Hapus/ganti feed itu di `RSS_FEEDS` |
| `parse error` di satu feed | Feed rusak atau format berubah | Hapus/ganti feed itu |
| `Hacker News: 0 story AI` | Hari sepi | Turunkan `HN_MIN_POINTS` ke `50` |
| `Telegram ... chat not found` | Chat ID salah, atau belum pernah kirim pesan ke Tony | Ambil ulang dari `getUpdates`, update secret |
| `Telegram HTTP 401 ... Unauthorized` | Token salah | Copy ulang dari @BotFather, update secret |
| `Telegram ... can't parse entities` | Karakter HTML lolos | Kirim log ke Claude |
| Judul tetap Bahasa Inggris | Kuota MyMemory harian habis | Tunggu besok, otomatis pakai judul asli |
| Run merah: "payments have failed" | Repo masih private | Settings → Danger Zone → Change visibility → Public |

## Batasan

- Jadwal GitHub Actions bisa telat **10–30 menit**.
- Jadwal otomatis **mati sendiri** kalau repo tidak ada aktivitas **60 hari**. Pasang pengingat tiap 50 hari: edit README, commit.
- Terjemahan MyMemory gratis punya kuota harian; kalau habis, bot tetap jalan dengan judul asli.
- Tidak ada data X/Twitter, TikTok, Instagram: ketiganya tidak menyediakan akses baca gratis.
- Anthropic dan Meta AI tidak punya RSS feed, jadi tidak dipantau langsung.

## Struktur repo

```
ai-news-alert/
├── .github/
│   └── workflows/
│       └── daily-alert.yml
├── main.py            # bot
├── test_local.py      # test di komputer (--dry-run = tanpa kirim)
├── requirements.txt   # catatan: tanpa dependency
├── .env.example       # contoh isi .env (yang asli jangan di-upload)
├── .gitignore
└── README.md
```
