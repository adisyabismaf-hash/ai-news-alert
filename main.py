"""
AI News Alert Bot (bot Telegram "Tony")
=========================================
Tiap hari jam 08:00 WIB (lewat GitHub Actions) kirim 2 pesan Telegram:
  Pesan 1: Hugging Face trending (7 model) + top 10 berita AI 24 jam terakhir
  Pesan 2: 8 cerita AI viral di Hacker News + panduan skor

Tiap berita dapat skor viral 1-10 dan nomor urut global (1, 2, 3, ...) yang
nyambung dari pesan 1 ke pesan 2, supaya nanti bisa dipilih dengan "ambil N".

Cuma pakai Python standard library (tanpa pip install).

Cara pakai:
  python main.py            -> ambil berita dan kirim ke Telegram
  python main.py --dry-run  -> ambil berita dan tampilkan di layar, tidak kirim apa pun
"""

import datetime
import email.utils
import html
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

# ============================================================
# CONFIG
# ============================================================

NEWS_MAX_AGE_HOURS = 24     # berita lebih tua dari ini dibuang
NEWS_TOP_N = 10             # jumlah berita RSS di pesan 1
HN_TOP_N = 8                # jumlah cerita Hacker News di pesan 2
HN_MIN_POINTS = 100         # minimal poin HN
HF_TOP_N = 7                # jumlah model Hugging Face trending
TRANSLATE = True            # terjemahkan judul ke Bahasa Indonesia (MyMemory)

RSS_FEEDS = [
    ("TechCrunch", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("The Verge", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("Ars Technica", "https://arstechnica.com/ai/feed/"),
    ("MIT Tech Review", "https://www.technologyreview.com/topic/artificial-intelligence/feed"),
    ("The Decoder", "https://the-decoder.com/feed/"),
]

# Judul HN harus mengandung salah satu kata ini supaya dihitung berita AI
HN_AI_TERMS = [
    "AI", "A.I.", "LLM", "LLMs", "GPT", "ChatGPT", "OpenAI", "Anthropic", "Claude",
    "Gemini", "DeepMind", "Llama", "Mistral", "DeepSeek", "Qwen", "Grok", "xAI",
    "Copilot", "Nvidia", "neural", "transformer", "diffusion", "agent", "agents",
    "machine learning", "deep learning", "chatbot", "inference", "fine-tune",
]

HIGH_IMPACT = [
    "launch", "launches", "launched", "release", "releases", "released", "unveil",
    "unveils", "open-source", "open source", "open-sources", "acquire", "acquires",
    "acquisition", "billion", "lawsuit", "sues", "sued", "ban", "bans", "banned",
    "outage", "leak", "leaked", "breach", "layoff", "layoffs", "shuts down", "recall",
]
MED_IMPACT = [
    "funding", "raises", "raised", "partnership", "partners", "regulation", "regulators",
    "law", "benchmark", "agent", "agents", "chip", "chips", "nvidia", "valuation",
    "million", "investment", "deal", "policy", "court", "ipo",
]

USER_AGENT = "AINewsAlertBot/1.0 (+github actions)"
HTTP_TIMEOUT = 20
TELEGRAM_LIMIT = 4000       # Telegram maksimal 4096 karakter per pesan

WIB = datetime.timezone(datetime.timedelta(hours=7))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("ai-alert")


# ============================================================
# HTTP
# ============================================================

def http_get(url: str, timeout: int = HTTP_TIMEOUT) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def http_post_json(url: str, payload: dict, timeout: int = HTTP_TIMEOUT) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ============================================================
# FETCH: RSS
# ============================================================

def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = email.utils.parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d


def fetch_rss(name: str, url: str, now: datetime.datetime) -> list:
    """Ambil satu feed RSS/Atom, kembalikan berita yang umurnya <= NEWS_MAX_AGE_HOURS."""
    out = []
    root = ET.fromstring(http_get(url))
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        fields = {}
        for c in it:
            fields.setdefault(c.tag.split("}")[-1], c)
        title = re.sub(r"\s+", " ", (fields["title"].text or "") if "title" in fields else "").strip()
        title = html.unescape(title)
        link = ""
        if "link" in fields:
            link = (fields["link"].text or "").strip() or fields["link"].get("href", "")
        pub = None
        for k in ("pubDate", "published", "updated", "date"):
            if k in fields and fields[k].text:
                pub = parse_date(fields[k].text)
                break
        if not title or pub is None:
            continue
        age_h = (now - pub).total_seconds() / 3600
        if age_h > NEWS_MAX_AGE_HOURS or age_h < -1:
            continue
        out.append({"title": title, "url": link, "source": name, "published": pub})
    return out


def fetch_all_rss(now, status: list) -> list:
    items = []
    for name, url in RSS_FEEDS:
        try:
            got = fetch_rss(name, url, now)
            items += got
            status.append(f"{name}: {len(got)} berita")
            log.info("RSS %s: %d berita <= %dh", name, len(got), NEWS_MAX_AGE_HOURS)
        except Exception as e:
            status.append(f"{name}: GAGAL ({type(e).__name__})")
            log.warning("RSS %s gagal: %s", name, e)
    return items


# ============================================================
# FETCH: Hacker News + Hugging Face
# ============================================================

_HN_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(t) for t in HN_AI_TERMS) + r")(?![A-Za-z])", re.I)
# "AI" dicek case-sensitive supaya kata seperti "ai" di tengah teks lain tidak ikut
_HN_AI_UPPER = re.compile(r"(?<![A-Za-z])AI(?![A-Za-z])")


def is_ai_title(title: str) -> bool:
    if _HN_AI_UPPER.search(title):
        return True
    m = _HN_RE.search(title)
    return bool(m and m.group(1).upper() != "AI")


def fetch_hn(now, status: list) -> list:
    since = int(now.timestamp() - NEWS_MAX_AGE_HOURS * 3600)
    url = ("https://hn.algolia.com/api/v1/search?tags=story&hitsPerPage=200"
           f"&numericFilters=created_at_i>{since},points>={HN_MIN_POINTS}")
    try:
        data = json.loads(http_get(url))
    except Exception as e:
        status.append(f"Hacker News: GAGAL ({type(e).__name__})")
        log.warning("HN gagal: %s", e)
        return []
    out = []
    for h in data.get("hits", []):
        title = (h.get("title") or "").strip()
        if not title or not is_ai_title(title):
            continue
        hn_link = f"https://news.ycombinator.com/item?id={h['objectID']}"
        out.append({
            "title": title,
            "url": h.get("url") or hn_link,
            "hn_url": hn_link,
            "source": "Hacker News",
            "points": h.get("points") or 0,
            "comments": h.get("num_comments") or 0,
        })
    status.append(f"Hacker News: {len(out)} cerita AI >= {HN_MIN_POINTS} poin")
    log.info("HN: %d cerita AI", len(out))
    return out


def fetch_hf(status: list) -> list:
    try:
        data = json.loads(http_get(f"https://huggingface.co/api/models?sort=trendingScore&limit={HF_TOP_N}"))
        models = [{"id": m.get("id"), "likes": m.get("likes", 0),
                   "task": m.get("pipeline_tag") or ""} for m in data if m.get("id")]
        status.append(f"Hugging Face: {len(models)} model")
        return models
    except Exception as e:
        status.append(f"Hugging Face: GAGAL ({type(e).__name__})")
        log.warning("HF gagal: %s", e)
        return []


# ============================================================
# SKOR
# ============================================================

_STOP = set("""the a an of to in for on and with is are as at by from its it this that be will new
after over into says say how why what more than about now just your you their they our has have
can could would should not but was were been out up""".split())


def _keywords(title: str) -> set:
    return {w for w in re.findall(r"[a-z0-9$.\-]+", title.lower()) if len(w) > 3 and w not in _STOP}


def _has_term(title_l: str, term: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", title_l) is not None


def score_rss(items: list) -> list:
    """Skor 2 + dampak keyword + liputan multi-media + angka di judul (maks 10).
    Cerita yang sama dari beberapa media digabung jadi satu baris."""
    kw = [_keywords(i["title"]) for i in items]
    for idx, it in enumerate(items):
        outlets = {it["source"]}
        for j, other in enumerate(items):
            if j != idx and other["source"] != it["source"] and len(kw[idx] & kw[j]) >= 3:
                outlets.add(other["source"])
        it["outlets"] = sorted(outlets)
        t = it["title"].lower()
        s = 2
        if any(_has_term(t, k) for k in HIGH_IMPACT):
            s += 4
        elif any(_has_term(t, k) for k in MED_IMPACT):
            s += 2
        if len(outlets) >= 3:
            s += 3
        elif len(outlets) == 2:
            s += 1
        if re.search(r"\d", it["title"]):
            s += 1
        it["score"] = min(s, 10)

    # gabung duplikat: simpan versi paling baru per cerita
    items.sort(key=lambda x: (x["score"], x["published"]), reverse=True)
    kept = []
    for it in items:
        k = _keywords(it["title"])
        if any(len(k & _keywords(o["title"])) >= 3 for o in kept):
            continue
        kept.append(it)
    return kept


def score_hn(points: int, comments: int) -> int:
    if points >= 1000:
        s = 10
    elif points >= 500:
        s = 9
    elif points >= 300:
        s = 8
    elif points >= 200:
        s = 7
    else:
        s = 6
    if comments >= 200:
        s += 1
    return min(s, 10)


def label(score: int) -> str:
    if score >= 9:
        return "🔴🔴🔴"
    if score >= 7:
        return "🟠🟠"
    if score >= 5:
        return "🟡"
    return "🟢"


# ============================================================
# TERJEMAHAN (MyMemory, gratis, tanpa key)
# ============================================================

def translate_id(text: str) -> str:
    """Terjemahkan ke Bahasa Indonesia. Kalau gagal / kuota habis, kembalikan None."""
    if not TRANSLATE:
        return None
    try:
        q = urllib.parse.urlencode({"q": text[:450], "langpair": "en|id"})
        data = json.loads(http_get(f"https://api.mymemory.translated.net/get?{q}", timeout=15))
        out = (data.get("responseData") or {}).get("translatedText") or ""
        out = html.unescape(out).strip()
        if not out or "MYMEMORY WARNING" in out.upper() or out.lower() == text.lower():
            return None
        return out
    except Exception as e:
        log.info("Terjemahan gagal (%s), pakai judul asli", type(e).__name__)
        return None


# ============================================================
# FORMAT PESAN
# ============================================================

def esc(s) -> str:
    return html.escape(str(s or ""), quote=False)


def fmt_item(n: int, it: dict) -> str:
    sc = it["score"]
    title_id = it.get("title_id")
    lines = [f"{n}. {label(sc)} <b>[{sc}/10]</b> {esc(title_id or it['title'])}"]
    if title_id:
        lines.append(f"   🇬🇧 <i>{esc(it['title'])}</i>")
    if it["source"] == "Hacker News":
        lines.append(f"   🔥 {it['points']} poin · 💬 {it['comments']} komentar")
        lines.append(f"   🔗 {esc(it['url'])}")
        if it["url"] != it["hn_url"]:
            lines.append(f"   🗨️ {esc(it['hn_url'])}")
    else:
        src = ", ".join(it.get("outlets") or [it["source"]])
        lines.append(f"   📰 {esc(src)}")
        lines.append(f"   🔗 {esc(it['url'])}")
    return "\n".join(lines)


def split_long(blocks: list, limit: int = TELEGRAM_LIMIT) -> list:
    """Gabung blok jadi pesan; pecah kalau > limit karakter."""
    msgs, cur = [], ""
    for b in blocks:
        add = (b if not cur else "\n\n" + b)
        if len(cur) + len(add) > limit and cur:
            msgs.append(cur)
            cur = b
        else:
            cur += add
    if cur:
        msgs.append(cur)
    return msgs


def format_messages(news: list, hn: list, hf: list, status: list, now) -> list:
    tgl = now.astimezone(WIB).strftime("%d %b %Y, %H:%M WIB")
    red = sum(1 for x in news + hn if x["score"] >= 9)

    m1 = [f"🤖 <b>AI NEWS ALERT</b> · {tgl}",
          f"🔴 Harus baca hari ini: <b>{red}</b> berita"]
    if hf:
        hf_lines = ["🤗 <b>Hugging Face trending</b>"]
        for m in hf:
            task = f" · {esc(m['task'])}" if m["task"] else ""
            hf_lines.append(f"• <a href=\"https://huggingface.co/{esc(m['id'])}\">{esc(m['id'])}</a>{task}")
        m1.append("\n".join(hf_lines))
    m1.append(f"📰 <b>Top {len(news)} berita AI ({NEWS_MAX_AGE_HOURS} jam terakhir)</b>")
    n = 0
    for it in news:
        n += 1
        it["no"] = n
        m1.append(fmt_item(n, it))
    if not news:
        m1.append("(tidak ada berita baru dari feed RSS)")

    m2 = [f"🔥 <b>Viral di Hacker News</b> (≥{HN_MIN_POINTS} poin, {NEWS_MAX_AGE_HOURS} jam)"]
    for it in hn:
        n += 1
        it["no"] = n
        m2.append(fmt_item(n, it))
    if not hn:
        m2.append("(belum ada cerita AI yang lolos batas poin)")
    m2.append("📊 <b>Panduan skor</b>\n"
              "🔴🔴🔴 9-10 Extreme, harus baca\n"
              "🟠🟠 7-8 High\n"
              "🟡 5-6 Medium\n"
              "🟢 1-4 Low")
    m2.append("ℹ️ Sumber: " + esc(" · ".join(status)))
    return split_long(m1) + split_long(m2)


# ============================================================
# TELEGRAM
# ============================================================

def send_telegram_message(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        log.error("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID belum diisi")
        return False
    try:
        r = http_post_json(f"https://api.telegram.org/bot{token}/sendMessage", {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        })
        if not r.get("ok"):
            log.error("Telegram menolak pesan: %s", r.get("description"))
            return False
        return True
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        log.error("Telegram HTTP %s: %s", e.code, body)
        return False
    except Exception as e:
        log.error("Telegram gagal: %s", e)
        return False


def send_telegram_messages(messages: list) -> bool:
    ok = True
    for i, m in enumerate(messages):
        ok = send_telegram_message(m) and ok
        if i < len(messages) - 1:
            time.sleep(1.2)
    return ok


# ============================================================
# MAIN
# ============================================================

def collect(now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    status = []
    hf = fetch_hf(status)
    news = score_rss(fetch_all_rss(now, status))[:NEWS_TOP_N]
    hn = fetch_hn(now, status)
    for h in hn:
        h["score"] = score_hn(h["points"], h["comments"])
    hn.sort(key=lambda x: (x["score"], x["points"]), reverse=True)
    hn = hn[:HN_TOP_N]
    for it in news + hn:
        it["title_id"] = translate_id(it["title"])
        time.sleep(0.3)
    return news, hn, hf, status, now


def write_latest(news, hn, hf, status, now, path="latest.json"):
    """Simpan daftar berita bernomor ke latest.json supaya bot komando (Caesar) bisa baca nomor N."""
    keys = ("no", "score", "title", "title_id", "url", "hn_url", "source", "outlets", "points", "comments")
    items = [{k: it[k] for k in keys if it.get(k) not in (None, "", [])} for it in news + hn]
    data = {"bot": "Tony", "track": "ai",
            "sent": now.astimezone(WIB).strftime("%Y-%m-%d %H:%M WIB"),
            "status": status, "huggingface": [m["id"] for m in hf], "items": items}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def main(dry_run: bool = False) -> int:
    news, hn, hf, status, now = collect()
    messages = format_messages(news, hn, hf, status, now)
    write_latest(news, hn, hf, status, now)
    if dry_run:
        sys.stdout.reconfigure(encoding="utf-8")
        for i, m in enumerate(messages, 1):
            print(f"\n===== PESAN {i}/{len(messages)} ({len(m)} karakter) =====\n{m}")
        return 0
    ok = send_telegram_messages(messages)
    log.info("Selesai: %d pesan, %s", len(messages), "terkirim" if ok else "ADA YANG GAGAL")
    return 0 if ok else 1


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv or os.environ.get("DRY_RUN") == "1"
    sys.exit(main(dry_run=dry))
