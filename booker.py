"""Auto-reply a Calendly link on a positive reply, from the same account that
contacted the lead. Still a commercial email, so the CASL footer is included."""
import config
import database as db
from personalizer import build_footer
from sender import send_via_smtp


def _first_word(name):
    name = (name or "").strip()
    return name.split()[0] if name else "there"


def _first_name(full):
    return (full or "").split()[0] if full else "Hello"


def send_booking_reply(to_email, lead_row, sender_account):
    biz = _first_word(lead_row["business_name"])
    last = db.get_last_subject(lead_row["id"]) or "quick question"
    subject = f"Re: {last}"
    if sender_account == "gmail":
        body = (f"Hey {biz},\n\n"
                "Sounds good! Here's a link to grab a quick 15-min call - pick "
                f"whatever works for you:\n\n{config.CALENDLY_LINK}\n\n"
                "Looking forward to it.\n\n"
                f"{_first_name(config.GMAIL_SENDER_NAME)}")
    else:
        body = (f"Hi {biz},\n\n"
                "Great to hear back! I'd love to show you what we can do.\n"
                "Here's a link to book a free 15-minute intro call:\n\n"
                f"{config.CALENDLY_LINK}\n\n"
                f"Talk soon,\n{config.PRIVATEMAIL_SENDER_NAME}")
    body += build_footer(sender_account)
    if send_via_smtp(to_email, subject, body, sender_account):
        db.log_call_booked(lead_row["id"])
        db.mark_lead_status(lead_row["id"], "booked")
        print(f"[booker:{sender_account}] Booking link sent -> {to_email}")
        return True
    print(f"[booker:{sender_account}] FAILED to send booking link -> {to_email}")
    return False


if __name__ == "__main__":
    print("[booker] module OK")
