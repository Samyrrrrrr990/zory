"""Dual-inbox watcher. Gmail via Gmail API (token.json), Privatemail via IMAP.
Classifies each reply and routes it: positive -> booking, negative/unsubscribe ->
suppression + dead, question -> manual review file."""
import base64
import imaplib
import email as emaillib
from datetime import datetime
from email.utils import parseaddr

import config
import database as db
from personalizer import classify_reply
from booker import send_booking_reply

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/gmail.send"]


# --- shared routing --------------------------------------------------------

def _plain_body(msg):
    """Extract a text/plain body from an email.message.Message."""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                try:
                    return part.get_payload(decode=True).decode(
                        part.get_content_charset() or "utf-8", "ignore")
                except Exception:
                    continue
        return ""
    try:
        return msg.get_payload(decode=True).decode(
            msg.get_content_charset() or "utf-8", "ignore")
    except Exception:
        return msg.get_payload() or ""


def handle_reply(lead_row, classification, reply_from_email, sender_account, body=""):
    tag = f"[monitor:{sender_account}]"
    if classification == "positive":
        db.mark_email_replied(lead_row["id"])
        db.mark_lead_status(lead_row["id"], "replied")
        send_booking_reply(reply_from_email, lead_row, sender_account)
        print(f"{tag} Positive -> booking sent to {reply_from_email}")
    elif classification in ("negative", "unsubscribe"):
        db.add_suppression(reply_from_email, classification, sender_account)
        db.mark_email_replied(lead_row["id"])
        db.mark_lead_status(lead_row["id"], "dead")
        print(f"{tag} Unsubscribed/negative: {reply_from_email}")
    else:  # question
        db.mark_email_replied(lead_row["id"])
        print(f"{tag} ⚠ MANUAL REPLY NEEDED: {reply_from_email}")
        with open(config.MANUAL_REVIEW_FILE, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat()} | {sender_account} | "
                    f"{reply_from_email} | {body[:300].strip()}\n")


def _process(sender_email, body, sender_account):
    addr = (sender_email or "").lower()
    lead = db.get_lead_by_email(addr)
    if not lead:
        return False  # not one of ours
    handle_reply(lead, classify_reply(body), addr, sender_account, body)
    return True


# --- Gmail (API) -----------------------------------------------------------

def check_gmail_inbox():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    import os
    if not os.path.exists("token.json"):
        print("[monitor:gmail] token.json missing - run python auth_gmail.py")
        return
    creds = Credentials.from_authorized_user_file("token.json", GMAIL_SCOPES)
    service = build("gmail", "v1", credentials=creds)
    res = service.users().messages().list(userId="me", q="is:unread", maxResults=50).execute()
    for ref in res.get("messages", []):
        try:
            msg = service.users().messages().get(userId="me", id=ref["id"], format="raw").execute()
            raw = base64.urlsafe_b64decode(msg["raw"].encode("ASCII"))
            parsed = emaillib.message_from_bytes(raw)
            frm = parseaddr(parsed.get("From", ""))[1]
            _process(frm, _plain_body(parsed), "gmail")
        except Exception as e:
            print(f"[monitor:gmail] message error: {e}")
        finally:
            try:
                service.users().messages().modify(
                    userId="me", id=ref["id"], body={"removeLabelIds": ["UNREAD"]}).execute()
            except Exception:
                pass


# --- Privatemail (IMAP) ----------------------------------------------------

def check_privatemail_inbox():
    try:
        M = imaplib.IMAP4_SSL(config.PRIVATEMAIL_IMAP_HOST, config.PRIVATEMAIL_IMAP_PORT)
        M.login(config.PRIVATEMAIL_USER, config.PRIVATEMAIL_PASSWORD)
    except Exception as e:
        print(f"[monitor:privatemail] connect failed: {e}")
        return
    try:
        M.select("INBOX")
        _typ, data = M.search(None, "UNSEEN")
        for num in data[0].split():
            try:
                _t, msg_data = M.fetch(num, "(RFC822)")
                parsed = emaillib.message_from_bytes(msg_data[0][1])
                frm = parseaddr(parsed.get("From", ""))[1]
                _process(frm, _plain_body(parsed), "privatemail")
                M.store(num, "+FLAGS", "\\Seen")
            except Exception as e:
                print(f"[monitor:privatemail] message error: {e}")
    finally:
        try:
            M.logout()
        except Exception:
            pass


def check_all_inboxes():
    for fn in (check_gmail_inbox, check_privatemail_inbox):
        try:
            fn()
        except Exception as e:
            print(f"[monitor] {fn.__name__} failed: {e}")


if __name__ == "__main__":
    db.init_db()
    check_all_inboxes()
