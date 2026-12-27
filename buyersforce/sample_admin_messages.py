"""Sample conversations for the admin's own Messages page, plus three made-up
BuyersForce coworkers so the admin has Internal conversations to work with.

Loaded once by migrate.py (guarded by _data_patches), after sample_messages.
The coworkers are not admins and have no usable password. No emails are sent
(see emailer.SAMPLE_ADDRESSES).
"""
import secrets

from werkzeug.security import generate_password_hash

from sample_messages import NEVER_ALERT, PEOPLE, _attachment, _stamp

PATCH_NAME = "sample_admin_messages_2026_12_27"

# key: (first name, last name, work email, job title). ".example" addresses
# can never receive mail.
STAFF = {
    "maya": ("Maya", "Chen", "maya@sample.buyersforce.example", "Customer Success"),
    "jordan": ("Jordan", "Ellis", "jordan@sample.buyersforce.example", "Product Lead"),
    "nina": ("Nina", "Brooks", "nina@sample.buyersforce.example", "Marketing Lead"),
}

# Messages are (sender, hours ago, text[, attachment]); "me" is the admin.
# unread / saved / flagged / archived list whose view gets that state.
TEAM_THREADS = [
    dict(with_=["maya", "jordan", "nina"], name="Launch planning", saved=["me"], unread=["me"], msgs=[
        ("me", 120, "Let's keep a running list of what has to be true before we open the doors."),
        ("jordan", 116, "Messaging polish and the sign-up flow are my top two."),
        ("nina", 92, "I need a launch date range so I can plan the social posts."),
        ("me", 90, "Soft launch first with a small group, then we pick the date."),
        ("maya", 6, "I have three people willing to try the soft launch."),
    ]),
    dict(with_=["maya"], name="Support triage", flagged=["me"], msgs=[
        ("maya", 52, "Two sample tickets came in overnight. Both are about passwords."),
        ("me", 50, "Reply to both today. Flagging this so I check back."),
        ("maya", 27, "Both answered and closed."),
    ]),
    dict(with_=["nina"], name="Marketing calendar", unread=["me"], msgs=[
        ("me", 75, "What would a simple first month of posts look like?"),
        ("nina", 12, "Two posts a week: one buyer story, one product tip. Want a draft?"),
    ]),
    dict(with_=["jordan", "maya"], name="Product feedback", saved=["me"], msgs=[
        ("jordan", 98, "Summary of this week's feedback is attached.", "chart"),
        ("maya", 96, "Most requests are about finding old conversations quickly."),
        ("me", 95, "Search inside Messages goes on the list."),
    ]),
    dict(with_=["jordan"], name="", msgs=[
        ("jordan", 33, "Do you have a minute to look at the mobile layout?"),
        ("me", 31, "Yes, later this afternoon."),
    ]),
    dict(with_=[], name="Ideas to try in Messages", msgs=[
        ("me", 18, "Try: filter by flagged, search box above the list, drag to favorite."),
    ]),
    dict(with_=["nina"], name="Old logo options", archived=["me"], msgs=[
        ("nina", 400, "Here are the last two logo directions."),
        ("me", 396, "We're going with the current one. Closing this."),
    ]),
]

# 1:1 conversations, or small groups when "also" adds people.
DIRECT_THREADS = [
    dict(with_="maya", saved=["me"], msgs=[
        ("maya", 44, "Dana's team asked for a walkthrough. Can you join?"),
        ("me", 43, "Yes. Send me two times."),
        ("maya", 20, "Tuesday 10:00 or Wednesday 2:00."),
    ]),
    dict(with_="jordan", unread=["me"], msgs=[
        ("jordan", 5, "The flag button is easy to miss. Want me to sketch alternatives?"),
    ]),
    dict(with_="nina", msgs=[
        ("me", 140, "Can you draft the LinkedIn page description?"),
        ("nina", 130, "Draft is ready for you."),
        ("me", 128, "Looks good."),
    ]),
    dict(with_="dana", saved=["me"], unread=["me"], msgs=[
        ("me", 80, "Dana, how is your team finding the Messages page?"),
        ("dana", 76, "Good overall. Favorites is what I use most."),
        ("dana", 3, "One ask: could we search old conversations?"),
    ]),
    dict(with_="priya", flagged=["me"], msgs=[
        ("priya", 66, "Is there a way to see only unread conversations?"),
        ("me", 64, "Not yet. I've flagged this so it gets designed."),
    ]),
    dict(with_="marcus", unread=["marcus"], msgs=[
        ("marcus", 100, "Can I export a conversation for our procurement file?"),
        ("me", 14, "Not today. Would a PDF download cover it?"),
    ]),
    dict(with_="grace", saved=["me"], msgs=[
        ("grace", 58, "Northwind would like a short demo for two more people."),
        ("me", 56, "Happy to. Thursday works."),
        ("grace", 55, "Thursday it is."),
    ]),
    dict(with_="tomas", unread=["me"], msgs=[
        ("tomas", 9, "The checklist I tried to send before is attached now.", "checklist"),
        ("tomas", 8, "Let me know if it opens correctly on your side."),
    ]),
    dict(with_="sam", unread=["me"], msgs=[
        ("me", 40, "Sam, your Aegis Shield listing looks great."),
        ("sam", 2, "Thanks! Can I add a second product to it?"),
    ]),
    dict(with_="jen", flagged=["me"], msgs=[
        ("jen", 70, "Our logo looks small on the message list. Is there a preferred size?"),
        ("me", 68, "A square image works best. I'll check the spacing."),
    ]),
    dict(with_="omar", archived=["me"], msgs=[
        ("omar", 310, "Where do I change our company description?"),
        ("me", 305, "Under My Company. Let me know if anything is missing."),
    ]),
    dict(with_="lee", msgs=[
        ("lee", 160, "How will buyers find our listing?"),
        ("me", 150, "Through Discover, by category and search."),
    ]),
    dict(with_="dana", also=["marcus"], nickname="Meridian pilot group", saved=["me"], msgs=[
        ("me", 48, "Starting a group for pilot feedback from Meridian."),
        ("marcus", 46, "Count me in. Notifications are my main interest."),
        ("dana", 11, "Adding our first notes by Friday."),
    ]),
    dict(with_="grace", also=["tomas"], nickname="Northwind onboarding", unread=["me"], msgs=[
        ("me", 36, "Welcome both. Ask anything about setup here."),
        ("tomas", 34, "Can more than one of us manage evaluations?"),
        ("grace", 1, "And can we name these group chats?"),
    ]),
    dict(with_="sam", also=["jen"], nickname="Partner webinar", flagged=["me"], msgs=[
        ("me", 88, "Would you two co-host a short webinar for buyers?"),
        ("sam", 84, "Yes from Aegis."),
        ("jen", 30, "Yes from Ironclad. Next month suits us."),
    ]),
    dict(with_="dana", also=["omar"], nickname="Intro: Dana and Omar", msgs=[
        ("me", 62, "Dana, meet Omar at Sentinel Grid. Omar, Dana leads security engineering."),
        ("omar", 60, "Good to meet you, Dana."),
        ("dana", 59, "Likewise. I'll follow up directly."),
    ]),
]

INVITE_THREADS = [
    dict(name="Riley Stone", email="riley.stone@example.com", msgs=[
        ("me", 26, "Riley, here is your invitation to try BuyersForce."),
    ]),
]


def load(cur):
    """All or nothing. A failure is logged and rolled back rather than
    raised: sample data must never stop the app from deploying."""
    cur.execute("CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)")
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (PATCH_NAME,))
    if cur.fetchone():
        return
    cur.execute("BEGIN")
    try:
        added = _insert_all(cur)
        if added is None:
            cur.execute("ROLLBACK")
            print(f"[{PATCH_NAME}] no admin account found; nothing added")
            return
        cur.execute("INSERT INTO _data_patches (name, applied_at) VALUES (%s, %s)", (PATCH_NAME, _stamp(0)))
        cur.execute("COMMIT")
        print(f"[{PATCH_NAME}] added {added} admin sample conversations")
    except Exception as exc:
        cur.execute("ROLLBACK")
        print(f"[{PATCH_NAME}] FAILED, nothing added: {exc}")


def _insert_all(cur):
    def one(sql, params):
        cur.execute(sql, params)
        row = cur.fetchone()
        return row[0] if row else None

    cur.execute("SELECT id, company FROM users WHERE is_admin = 1 "
                "ORDER BY (LOWER(email) = 'kevin@buyersforce.io') DESC, id LIMIT 1")
    admin = cur.fetchone()
    if not admin:
        return None
    ids = {"me": admin[0]}
    company = admin[1]
    for key, email in PEOPLE.items():
        user_id = one("SELECT id FROM users WHERE email = %s", (email,))
        if user_id:
            ids[key] = user_id

    for key, (first, last, email, title) in STAFF.items():
        user_id = one("SELECT id FROM users WHERE email = %s", (email,))
        if not user_id:
            user_id = one(
                "INSERT INTO users (role, name, first_name, last_name, email, password_hash, company, title, "
                "is_admin) VALUES ('admin', %s, %s, %s, %s, %s, %s, %s, 0) RETURNING id",
                (f"{first} {last}", first, last, email,
                 generate_password_hash(secrets.token_urlsafe(32)), company, title))
        ids[key] = user_id

    def new_thread(columns, values, first_hours):
        cols = columns + ["created_at"]
        marks = ", ".join(["%s"] * len(cols))
        return one(f"INSERT INTO threads ({', '.join(cols)}) VALUES ({marks}) RETURNING id",
                   values + [_stamp(first_hours)])

    def add_messages(thread_id, msgs):
        for sender, hours, body, *extra in msgs:
            name, ctype, url, size = _attachment(extra[0]) if extra else (None, None, None, None)
            cur.execute(
                "INSERT INTO messages (thread_id, sender_user_id, body, created_at, attachment_filename, "
                "attachment_content_type, attachment_data_url, attachment_size_bytes) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (thread_id, ids[sender], body, _stamp(hours), name, ctype, url, size))

    def add_people(thread_id, keys):
        for key in keys:
            cur.execute("INSERT INTO thread_participants (thread_id, user_id) VALUES (%s, %s) "
                        "ON CONFLICT DO NOTHING", (thread_id, ids[key]))

    def set_states(thread_id, members, spec, alert=None):
        latest = one("SELECT COALESCE(MAX(id), 0) FROM messages WHERE thread_id = %s", (thread_id,))
        for key in members:
            cur.execute(
                "INSERT INTO thread_reads (user_id, thread_id, last_read_message_id, is_flagged, is_saved, "
                "deleted_at, last_alert_sent_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (ids[key], thread_id, 0 if key in spec.get("unread", []) else latest,
                 key in spec.get("flagged", []), key in spec.get("saved", []),
                 _stamp(1) if key in spec.get("archived", []) else None, alert))

    added = 0
    for spec in TEAM_THREADS:
        members = ["me"] + spec["with_"]
        tid = new_thread(["type", "subject", "created_by"], ["teammate", spec["name"], ids["me"]],
                         spec["msgs"][0][1])
        add_people(tid, members)
        add_messages(tid, spec["msgs"])
        set_states(tid, members, spec)
        added += 1

    for spec in DIRECT_THREADS:
        members = ["me", spec["with_"]] + spec.get("also", [])
        if not set(members) <= set(ids):
            continue
        lo, hi = sorted((ids["me"], ids[spec["with_"]]))
        group = bool(spec.get("also"))
        # The app reuses the one subject='' thread per pair for 1:1 chat, so
        # a group gets its name as its subject to stay separate from it.
        subject = spec["nickname"] if group else ""
        tid = None
        if not group:
            # Reuse an existing ordinary contact thread (not a support ticket).
            tid = one(
                "SELECT t.id FROM threads t WHERE t.type='direct' AND t.participant_a_id=%s "
                "AND t.participant_b_id=%s AND t.subject='' "
                "AND NOT EXISTS (SELECT 1 FROM support_requests s WHERE s.thread_id=t.id) "
                "AND NOT EXISTS (SELECT 1 FROM vendor_requests v WHERE v.thread_id=t.id) "
                "ORDER BY t.id LIMIT 1", (lo, hi))
        if tid:
            if one("SELECT 1 FROM messages WHERE thread_id=%s LIMIT 1", (tid,)):
                continue  # a real conversation already exists; leave it alone
        else:
            tid = new_thread(
                ["type", "participant_a_id", "participant_b_id", "subject", "created_by", "custom_name"],
                ["direct", lo, hi, subject, ids["me"], spec.get("nickname")], spec["msgs"][0][1])
        add_people(tid, spec.get("also", []))
        add_messages(tid, spec["msgs"])
        set_states(tid, members, spec, alert=NEVER_ALERT)
        added += 1

    for spec in INVITE_THREADS:
        tid = new_thread(
            ["type", "participant_a_id", "external_name", "external_email", "subject", "created_by",
             "pending_email_sent_at"],
            ["direct", ids["me"], spec["name"], spec["email"], "", ids["me"], NEVER_ALERT],
            spec["msgs"][0][1])
        add_messages(tid, spec["msgs"])
        set_states(tid, ["me"], spec)
        added += 1

    return added
