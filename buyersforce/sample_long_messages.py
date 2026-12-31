"""Two long sample conversations between the admin and the made-up BuyersForce
coworkers (see sample_admin_messages), so "Show earlier messages" has something
to show. Loaded once by migrate.py (guarded by _data_patches). Plain data only;
no emails are sent.
"""
from datetime import datetime, timedelta

PATCH_NAME = "sample_long_messages_2026_12_31"

# Each topic is one short exchange.
LAUNCH_TOPICS = [
    "the launch date", "the sign-up flow", "the welcome email", "the pricing page", "the soft launch group",
    "the help articles", "the demo video", "social posts", "the press note", "the support rota",
    "the mobile layout", "the launch checklist",
]
FEEDBACK_TOPICS = [
    "search in Messages", "calendar reminders", "file uploads", "the vendor profiles",
    "comparison scorecards", "notification choices", "the dashboard", "invite wording",
]
LINES = [
    "Starting on {t}. Who can take the first pass?",
    "I can. I'll have notes on {t} by tomorrow.",
    "Thanks. Anything that could hold it up?",
    "Only timing. I need one more answer from the vendor.",
    "Got the answer this morning, so we're unblocked.",
    "Great. Please add a short summary to the shared notes.",
    "Done. The draft on {t} is ready for review.",
    "Reviewed. Looks good to me.",
]
# (subject, coworker first names, topics)
THREADS = [
    ("Launch countdown (long sample)", ("maya", "jordan", "nina"), LAUNCH_TOPICS),
    ("Feedback backlog (long sample)", ("jordan", "maya"), FEEDBACK_TOPICS),
]


def _stamp(hours_ago):
    return (datetime.utcnow() - timedelta(hours=hours_ago)).strftime("%Y-%m-%d %H:%M:%S")


def load(cur):
    cur.execute("CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)")
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (PATCH_NAME,))
    if cur.fetchone():
        return
    # The same admin the other sample conversations belong to.
    cur.execute("SELECT id FROM users WHERE is_admin = 1 "
                "ORDER BY (LOWER(email) = 'kevin@buyersforce.io') DESC, id LIMIT 1")
    admin = cur.fetchone()
    if not admin:
        return  # nothing to attach them to; try again next deploy
    ids = {}
    for name in sorted({n for _, names, _ in THREADS for n in names}):
        cur.execute("SELECT id FROM users WHERE email = %s", (f"{name}@sample.buyersforce.example",))
        row = cur.fetchone()
        if not row:
            return  # no sample coworkers yet; try again next deploy
        ids[name] = row[0]
    cur.execute("BEGIN")
    try:
        for subject, names, topics in THREADS:
            _add_thread(cur, subject, [admin[0]] + [ids[n] for n in names], topics)
        cur.execute("INSERT INTO _data_patches (name, applied_at) VALUES (%s, %s)", (PATCH_NAME, _stamp(0)))
        cur.execute("COMMIT")
    except Exception as error:
        # Demo data must never stop a deploy.
        cur.execute("ROLLBACK")
        print(f"[{PATCH_NAME}] not loaded: {error}")


def _add_thread(cur, subject, ids, topics):
    total = len(topics) * len(LINES)
    hours = lambda n: (total - n) * 5 + 2
    cur.execute("INSERT INTO threads (type, subject, created_by, created_at) VALUES ('teammate', %s, %s, %s) RETURNING id",
                (subject, ids[0], _stamp(hours(0))))
    thread_id = cur.fetchone()[0]
    for user_id in ids:
        cur.execute("INSERT INTO thread_participants (thread_id, user_id) VALUES (%s, %s)", (thread_id, user_id))
    n, last = 0, 0
    for topic in topics:
        for line in LINES:
            text = line.format(t=topic)
            cur.execute(
                "INSERT INTO messages (thread_id, sender_user_id, body, created_at) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (thread_id, ids[n % len(ids)], text, _stamp(hours(n))))
            last = cur.fetchone()[0]
            n += 1
    # Already read, so nobody gets a pile of unread badges.
    for user_id in ids:
        cur.execute("INSERT INTO thread_reads (user_id, thread_id, last_read_message_id) VALUES (%s, %s, %s)",
                    (user_id, thread_id, last))
