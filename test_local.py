"""
Test Runner untuk Local Testing
================================
  python test_local.py --dry-run   -> ambil berita, tampilkan di layar (tanpa .env, tanpa kirim)
  python test_local.py             -> load .env (token bot Andre), lalu kirim beneran ke Telegram
"""

import os
import sys


def load_env_file(filepath: str = ".env") -> int:
    if not os.path.exists(filepath):
        print(f"❌ File '{filepath}' tidak ditemukan!")
        print("   Jalankan: copy .env.example .env")
        print("   Lalu isi token bot Andre dan chat ID di file .env")
        sys.exit(1)
    loaded = 0
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if not value or value.startswith("your_"):
                continue
            os.environ[key] = value
            masked = value[:6] + "..." + value[-4:] if len(value) > 10 else "***"
            print(f"  ✅ Loaded: {key} = {masked}")
            loaded += 1
    return loaded


def validate_config():
    required = {
        "TELEGRAM_BOT_TOKEN": "Token bot Andre dari @BotFather",
        "TELEGRAM_CHAT_ID": "Chat ID kamu (angka)",
    }
    missing = [f"  ❌ {k} — {d}" for k, d in required.items()
               if not os.environ.get(k, "") or os.environ.get(k, "").startswith("your_")]
    if missing:
        print("\n⚠️  Ada environment variable yang belum diisi:")
        print("\n".join(missing))
        print("\nEdit file .env dan isi semua value yang diperlukan.")
        sys.exit(1)


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    sys.stdout.reconfigure(encoding="utf-8")
    dry = "--dry-run" in sys.argv
    print("=" * 50)
    print("🧪 AI News Alert — LOCAL TEST" + (" (DRY RUN, tidak kirim)" if dry else ""))
    print("=" * 50)
    if not dry:
        print("\n📂 Loading .env file...")
        print(f"   Loaded {load_env_file()} variables\n")
        print("🔍 Validating config...")
        validate_config()
        print("   ✅ Config OK\n")
    print("🚀 Running bot...\n" + "-" * 50)
    from main import main
    sys.exit(main(dry_run=dry))
