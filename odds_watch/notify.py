"""Αποστολή μηνυμάτων στο Telegram (ή απλή εκτύπωση αν δεν υπάρχουν κλειδιά)."""
import json
import os
import urllib.parse
import urllib.request

LIMIT = 3900  # το Telegram δέχεται έως 4096 χαρακτήρες ανά μήνυμα


def _chunks(messages):
    buf = ""
    for msg in messages:
        if buf and len(buf) + len(msg) + 2 > LIMIT:
            yield buf
            buf = ""
        buf = f"{buf}\n\n{msg}" if buf else msg
    if buf:
        yield buf


def send(messages):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not messages:
        return 0
    if not token or not chat:
        print("(Δεν υπάρχουν TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID: τα μηνύματα τυπώνονται μόνο.)")
        for msg in messages:
            print(msg, end="\n\n")
        return 0
    sent = 0
    for text in _chunks(messages):
        data = urllib.parse.urlencode({
            "chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true",
        }).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
        with urllib.request.urlopen(req, timeout=20) as r:
            if json.load(r).get("ok"):
                sent += 1
    return sent
