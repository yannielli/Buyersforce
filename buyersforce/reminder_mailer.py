"""Emails calendar reminders, for people who turned that on in Account.

Nobody has to have BuyersForce open: each web worker looks once a minute.
calendar_reminder_emails is what stops two workers (or two passes) sending
the same reminder twice.
"""

import os
import threading
import time
from datetime import datetime, timedelta

from flask import g

import db as dbm
import emailer

EVERY_SECONDS = 60
# A reminder this far past its moment is stale: don't send it after an outage,
# or for old items when someone first turns emails on.
GRACE = timedelta(minutes=15)


def base_url():
    host = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
    return os.environ.get("PUBLIC_BASE_URL") or (
        f"https://{host}" if host else "https://buyersforce-web-production.up.railway.app")


def send_due(app, due_alarms):
    """One pass. Returns how many emails went out."""
    sent = 0
    with app.app_context():
        people = dbm.query(
            "SELECT * FROM users WHERE notify_meetings=1 AND account_status='active'")
    for user in people:
        try:
            with app.test_request_context(base_url=base_url()):
                g.user = user
                sent += _send_for(user, due_alarms())
        except Exception as exc:
            print(f"[reminder_mailer] user {user['id']} failed: {exc}", flush=True)
    return sent


def _send_for(user, alarms):
    sent = 0
    for alarm in alarms:
        late = alarm["now"] - alarm["rings"]
        if late > GRACE:
            continue
        claimed = dbm.execute(
            "INSERT INTO calendar_reminder_emails (user_id, alarm_key, sent_at) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, alarm_key) DO NOTHING RETURNING user_id",
            (user["id"], alarm["key"], datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")),
        )
        if not claimed:
            continue
        if emailer.send_reminder(user["email"], alarm["title"], alarm["when"], alarm["kind"],
                                 alarm["join_url"], base_url() + alarm["url"]):
            sent += 1
        else:
            dbm.execute("DELETE FROM calendar_reminder_emails WHERE user_id=? AND alarm_key=?",
                        (user["id"], alarm["key"]))
    return sent


def start(app, due_alarms):
    def loop():
        while True:
            time.sleep(EVERY_SECONDS)
            try:
                send_due(app, due_alarms)
            except Exception as exc:
                print(f"[reminder_mailer] pass failed: {exc}", flush=True)

    threading.Thread(target=loop, name="reminder-mailer", daemon=True).start()
