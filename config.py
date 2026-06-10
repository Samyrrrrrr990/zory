"""Central config. All env vars loaded here via python-dotenv. No secrets hardcoded."""
import os
from dotenv import load_dotenv

load_dotenv()


def _int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _list(name, default=""):
    raw = os.getenv(name, default) or ""
    return [x.strip() for x in raw.split(",") if x.strip()]


# --- OpenRouter ---
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# Verified working on free tier 2026-06-09 (stale IDs from the original spec
# 404'd). gpt-oss + gemma-4 confirmed 200; the rest are extra fallbacks that may
# be upstream-throttled at any moment — hence the chain.
OPENROUTER_MODELS = [
    "openai/gpt-oss-120b:free",
    "google/gemma-4-31b-it:free",
    "openai/gpt-oss-20b:free",
    "qwen/qwen3-next-80b-a3b-instruct:free",
    "meta-llama/llama-3.3-70b-instruct:free",
]
OPENROUTER_CLASSIFY_MODEL = "openai/gpt-oss-20b:free"

# --- Gmail (personal tone) ---
GMAIL_USER = os.getenv("GMAIL_USER", "")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")
GMAIL_DAILY_LIMIT = _int("GMAIL_DAILY_LIMIT", 150)
GMAIL_SENDER_NAME = os.getenv("GMAIL_SENDER_NAME", "Alex Carter")

# --- Privatemail (sales rep tone) ---
PRIVATEMAIL_USER = os.getenv("PRIVATEMAIL_USER", "")
PRIVATEMAIL_PASSWORD = os.getenv("PRIVATEMAIL_PASSWORD", "")
PRIVATEMAIL_SMTP_HOST = os.getenv("PRIVATEMAIL_SMTP_HOST", "mail.privateemail.com")
PRIVATEMAIL_SMTP_PORT = _int("PRIVATEMAIL_SMTP_PORT", 465)
PRIVATEMAIL_IMAP_HOST = os.getenv("PRIVATEMAIL_IMAP_HOST", "mail.privateemail.com")
PRIVATEMAIL_IMAP_PORT = _int("PRIVATEMAIL_IMAP_PORT", 993)
PRIVATEMAIL_DAILY_LIMIT = _int("PRIVATEMAIL_DAILY_LIMIT", 50)
PRIVATEMAIL_SENDER_NAME = os.getenv("PRIVATEMAIL_SENDER_NAME", "Jordan Mills | Zory")

# --- Business identity (CASL: required in every commercial email) ---
BUSINESS_NAME = os.getenv("BUSINESS_NAME", "Zory")
BUSINESS_MAILING_ADDRESS = os.getenv("BUSINESS_MAILING_ADDRESS", "")
UNSUBSCRIBE_EMAIL = os.getenv("UNSUBSCRIBE_EMAIL", "")

# --- Sending safety: warmup + throttle ---
WARMUP_START = _int("WARMUP_START", 20)
WARMUP_STEP = _int("WARMUP_STEP", 20)
SEND_DELAY_MIN = _int("SEND_DELAY_MIN", 90)
SEND_DELAY_MAX = _int("SEND_DELAY_MAX", 300)
SEND_HOUR_START = _int("SEND_HOUR_START", 8)
SEND_HOUR_END = _int("SEND_HOUR_END", 20)

# --- Booking ---
CALENDLY_LINK = os.getenv("CALENDLY_LINK", "")

# --- Optional ---
PAGESPEED_API_KEY = os.getenv("PAGESPEED_API_KEY", "")

# --- Lead sourcing ---
SCRAPE_NICHES = _list("SCRAPE_NICHES")
SCRAPE_CITIES = _list("SCRAPE_CITIES")

# --- Misc ---
DB_PATH = os.getenv("DB_PATH", "leads.db")
MANUAL_REVIEW_FILE = "leads_manual_review.txt"


if __name__ == "__main__":
    print("[config] loaded OK")
    print(f"[config] Gmail user: {GMAIL_USER or '(unset)'} limit {GMAIL_DAILY_LIMIT}")
    print(f"[config] Privatemail user: {PRIVATEMAIL_USER or '(unset)'} limit {PRIVATEMAIL_DAILY_LIMIT}")
    print(f"[config] Business: {BUSINESS_NAME} | unsub: {UNSUBSCRIBE_EMAIL or '(unset)'}")
    print(f"[config] Niches: {len(SCRAPE_NICHES)}  Cities: {len(SCRAPE_CITIES)}")
    miss = [k for k in ("OPENROUTER_API_KEY", "BUSINESS_MAILING_ADDRESS", "UNSUBSCRIBE_EMAIL") if not globals()[k]]
    if miss:
        print(f"[config] WARNING missing required values: {', '.join(miss)}")
