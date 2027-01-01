"""Made-up data for Kj's test buyer (Kevin Jacavino), so every buyer page has
something to show. Loaded once by migrate.py (guarded by _data_patches).

Conversations, meetings, shortlist, evaluations and ratings use only the four
made-up sample vendors from sample_messages.py, so no real vendor or seller
sees anything. Addresses ending .example are never emailed.
"""
from datetime import date, datetime, timedelta

from sample_messages import NEVER_ALERT, PEOPLE, _attachment

PATCH_NAME = "sample_buyer_jacavino_2027_01_01"

# sample seller (see sample_messages.PEOPLE) -> their made-up company
VENDORS = {"sam": "Aegis Shield", "jen": "Ironclad Identity",
           "omar": "Sentinel Grid", "lee": "Vaultstream Data Security"}

# (kind, company, city, state, contact, title, phone)
PARTNERS = [
    ("channel", "Summit Channel Group", "Phoenix", "AZ", "Carla Mendes", "Account Manager", "(602) 555-0170"),
    ("channel", "Keystone Resellers", "Pittsburgh", "PA", "Nate Whitaker", "Sales Director", "(412) 555-0119"),
    ("channel", "Bayline Solutions", "Tampa", "FL", "Ivy Castro", "Account Executive", "(813) 555-0155"),
    ("alliance", "Nimbus Cloud Alliance", "Seattle", "WA", "Raj Patel", "Solutions Lead", "(206) 555-0148"),
    ("alliance", "Ledgerline Integrators", "Chicago", "IL", "Hannah Brooks", "Practice Lead", "(312) 555-0102"),
    ("alliance", "Quartz Identity Labs", "Austin", "TX", "Sean Doyle", "Consultant", "(512) 555-0176"),
]

# (vendor, product, partner, terms, rep, title, phone, archived)
# A term is (days from today it starts, days from today it ends, price).
RECORDS = [
    ("Aegis Shield", "Runtime protection", "Summit Channel Group",
     [(-705, -341, 58000), (-340, 25, 64500)], "Sam Rivera", "Account Executive", "(415) 555-0131", False),
    ("Ironclad Identity", "Single sign-on", "",
     [(-295, 70, 41000)], "Jen Whitfield", "Account Manager", "(617) 555-0147", False),
    ("Sentinel Grid", "XDR platform", "Keystone Resellers",
     [(-330, 400, 132000)], "Omar Haddad", "Sales Engineer", "(469) 555-0120", False),
    ("Vaultstream Data Security", "Data discovery", "",
     [(-165, 200, 27500)], "Lee Tanaka", "Account Executive", "(503) 555-0164", False),
    ("Blue Harbor Backup", "Cloud backup", "Bayline Solutions",
     [(-375, -10, 18900)], "Noor Aziz", "Renewals Manager", "(704) 555-0199", False),
    ("Cobalt Mail Filter", "Email security", "",
     [(-760, -395, 9600)], "Drew Fallon", "Sales Rep", "(801) 555-0108", True),
]

# seller, hours ago, text, optional attachment; None as sender means the buyer
THREADS = [
    ("sam", dict(flagged=True, category="Renewals", todo=3), [
        (None, 100, "Sam, our runtime protection term ends soon. Can you send renewal options?"),
        ("sam", 96, "Sure. One year or three, both at your current node count."),
        (None, 52, "Send both, please."),
        ("sam", 5, "Attached. Three years holds the price flat.", "pricing")]),
    ("jen", dict(saved=True, category="Evaluation"), [
        (None, 75, "Jen, can contractor access expire automatically?"),
        ("jen", 70, "Yes. Every grant has an end date and renewals need an approver."),
        (None, 69, "Great, please include that in the proposal.")]),
    ("omar", dict(unread=True, nickname="XDR rollout"), [
        (None, 40, "Omar, how are the playbook tests looking on the older servers?"),
        ("omar", 30, "Fixed with the new agent version."),
        ("omar", 2, "Do you have 30 minutes this week to review the results?")]),
    ("lee", dict(archived=True), [
        (None, 400, "Lee, thanks for the overview."),
        ("lee", 396, "Any time. The scan report is yours to keep.", "inventory")]),
]

# (name, options, notes the buyer wrote to themselves)
NOTES = [
    ("Renewal checklist", dict(saved=True), [
        (60, "Aegis first, then Ironclad. Confirm budget owner for each."),
        (20, "Ask partners for competing quotes.", "checklist")]),
    ("Questions for demos", dict(todo=1), [(28, "Export to SIEM? Break-glass access? Data residency?")]),
]

# (template, scale, [(criterion, weight)], project, {vendor: scores}, winner)
EVALUATIONS = [
    ("Security platform scorecard", 5,
     [("Detection quality", 4), ("Ease of use", 2), ("Integrations", 3), ("Price", 3)],
     "Endpoint and runtime refresh",
     {"sam": [5, 4, 4, 3], "omar": [4, 3, 5, 3], "lee": [3, 4, 3, 5]}, None),
    ("Identity scorecard", 10,
     [("Single sign-on", 4), ("Contractor access", 3), ("Audit trail", 3)],
     "Identity platform selection",
     {"jen": [9, 9, 8], "sam": [6, 5, 7]}, "jen"),
]

# (kind, days from today, start, end, title, colour, repeat, done)
CALENDAR = [
    ("meeting", -21, "10:00", "10:30", "Quarterly review with Summit", "blue", "none", False),
    ("task", -3, "09:00", "09:30", "Collect renewal quotes", "orange", "none", True),
    ("meeting", 1, "11:00", "11:45", "Aegis renewal call", "teal", "none", False),
    ("meeting", 4, "14:00", "15:00", "Sentinel Grid results review", "purple", "none", False),
    ("task", 6, "16:00", "16:30", "Score the identity vendors", "orange", "none", False),
    ("meeting", 7, "09:30", "10:00", "Weekly security stand-up", "green", "weekly", False),
    ("task", 20, "12:00", "12:30", "Decide on backup vendor", "red", "none", False),
    ("meeting", 45, "13:00", "14:00", "Budget planning", "blue", "none", False),
]


def _email(person, company):
    return f"{person.split()[0].lower()}@{''.join(c for c in company.lower() if c.isalnum())}.example"


def _day(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


def _stamp(hours_ago):
    return (datetime.utcnow() - timedelta(hours=hours_ago)).strftime("%Y-%m-%d %H:%M:%S")


def _insert(cur, table, returning="id", **values):
    cur.execute(
        f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join(['%s'] * len(values))}) "
        + (f"RETURNING {returning}" if returning else "ON CONFLICT DO NOTHING"), tuple(values.values()))
    return cur.fetchone()[0] if returning else None


def load(cur):
    cur.execute("CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)")
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (PATCH_NAME,))
    if cur.fetchone():
        return
    cur.execute(
        "SELECT id, name, company FROM users WHERE role = 'buyer' AND account_status = 'active' "
        "AND LOWER(name) LIKE %s ORDER BY id", ("%jacavino%",))
    found = cur.fetchall()
    pick = [r for r in found if r[1].lower().startswith("kev")] or found
    if len(pick) != 1:
        print("[sample_buyer] no single active buyer named Jacavino; nothing loaded", flush=True)
        return  # try again next deploy
    buyer, name, company = pick[0]
    cur.execute("BEGIN")
    try:
        _load_for(cur, buyer, company)
        _insert(cur, "_data_patches", returning="name", name=PATCH_NAME, applied_at=_stamp(0))
        cur.execute("COMMIT")
        print(f"[sample_buyer] loaded sample data for {name} ({company})", flush=True)
    except Exception as exc:  # sample data must never block a deploy
        cur.execute("ROLLBACK")
        print(f"[sample_buyer] not loaded: {exc!r}", flush=True)


def _sample_vendors(cur):
    """{key: (seller id, vendor id)} for the made-up vendors that exist."""
    out = {}
    for key, company in VENDORS.items():
        cur.execute(
            "SELECT u.id, v.id FROM users u JOIN vendors v ON v.seller_user_id = u.id "
            "WHERE u.email = %s AND LOWER(TRIM(v.company_name)) = LOWER(%s) AND v.status = 'active'",
            (PEOPLE[key], company))
        row = cur.fetchone()
        if row:
            out[key] = row
    return out


def _load_for(cur, buyer, company):
    vendors = _sample_vendors(cur)
    by_name = {VENDORS[k]: v for k, v in vendors.items()}
    _manage(cur, buyer, by_name)
    _messages(cur, buyer, vendors)
    _vendor_activity(cur, buyer, company, vendors)
    _calendar(cur, buyer)
    print(f"[sample_buyer] {len(vendors)} of {len(VENDORS)} sample vendors found", flush=True)


def _manage(cur, buyer, by_name):
    partners = {}
    for kind, org, city, state, person, title, phone in PARTNERS:
        partners[org] = _insert(
            cur, "vendor_records", owner_user_id=buyer, kind=kind, vendor_name=org, city=city,
            state=state, country="United States", website=_email("x", org)[2:], notes="Sample data")
        _insert(cur, "tracked_contacts", record_id=partners[org], side="theirs", name=person,
                title=title, phone=phone, email=_email(person, org))
    for org, product, partner, terms, rep, title, phone, archived in RECORDS:
        vendor = by_name.get(org)
        record = _insert(
            cur, "vendor_records", owner_user_id=buyer, vendor_id=vendor[1] if vendor else None,
            vendor_name=org, product=product, partner_id=partners.get(partner),
            archived=1 if archived else 0, notes="Sample data")
        for start, end, price in terms:
            _insert(cur, "vendor_terms", record_id=record, start_date=_day(start),
                    end_date=_day(end), price=price)
        _insert(cur, "tracked_contacts", record_id=record, side="theirs", name=rep, title=title,
                phone=phone, email=_email(rep, org))


def _new_thread(cur, msgs, hours, **values):
    thread = _insert(cur, "threads", created_at=_stamp(hours), **values)
    for sender, ago, body, *extra in msgs:
        file = {}
        if extra:
            name, ctype, url, size = _attachment(extra[0])
            file = dict(attachment_filename=name, attachment_content_type=ctype,
                        attachment_data_url=url, attachment_size_bytes=size)
        _insert(cur, "messages", thread_id=thread, sender_user_id=sender, body=body,
                created_at=_stamp(ago), **file)
    return thread


def _states(cur, buyer, thread, spec):
    cur.execute("SELECT COALESCE(MAX(id), 0) FROM messages WHERE thread_id = %s", (thread,))
    latest = cur.fetchone()[0]
    _insert(cur, "thread_reads", returning=None, user_id=buyer, thread_id=thread,
            last_read_message_id=0 if spec.get("unread") else latest,
            is_flagged=bool(spec.get("flagged")), is_saved=bool(spec.get("saved")),
            deleted_at=_stamp(1) if spec.get("archived") else None, last_alert_sent_at=NEVER_ALERT)
    if spec.get("category"):
        _insert(cur, "thread_categories", returning=None, user_id=buyer, thread_id=thread,
                name=spec["category"])
    if spec.get("todo"):
        _insert(cur, "thread_todos", returning=None, user_id=buyer, thread_id=thread,
                due_at=f"{_day(spec['todo'])} 23:00:00")


def _messages(cur, buyer, vendors):
    for key, spec, msgs in THREADS:
        if key not in vendors:
            continue
        seller, vendor = vendors[key]
        cur.execute("SELECT 1 FROM threads WHERE type='vendor' AND buyer_user_id=%s AND vendor_id=%s",
                    (buyer, vendor))
        if cur.fetchone():
            continue  # a real conversation already exists; leave it alone
        thread = _new_thread(
            cur, [(seller if m[0] else buyer, *m[1:]) for m in msgs], msgs[0][1],
            type="vendor", buyer_user_id=buyer, vendor_id=vendor,
            subject=f"Conversation with {VENDORS[key]}", created_by=buyer,
            custom_name=spec.get("nickname"))
        _states(cur, buyer, thread, spec)
        # keeps the sample seller's side quiet when the buyer replies
        _insert(cur, "thread_reads", returning=None, user_id=seller, thread_id=thread,
                last_alert_sent_at=NEVER_ALERT)
    for name, spec, msgs in NOTES:
        thread = _new_thread(cur, [(buyer, *m) for m in msgs], msgs[0][0],
                             type="teammate", subject=name, created_by=buyer)
        _insert(cur, "thread_participants", returning=None, thread_id=thread, user_id=buyer)
        _states(cur, buyer, thread, spec)
    thread = _new_thread(
        cur, [(buyer, 66, "Jordan, would you join us as an outside advisor on the endpoint refresh?")], 66,
        type="direct", participant_a_id=buyer, external_name="Jordan Ellis",
        external_email="jordan.ellis@advisors.example", created_by=buyer)
    _states(cur, buyer, thread, {})


def _vendor_activity(cur, buyer, company, vendors):
    """Shortlist, evaluations, ratings, meetings and the dashboard's activity."""
    def log(hours, verb):
        _insert(cur, "activity_log", user_id=buyer, verb=verb, created_at=_stamp(hours))

    for key, status in (("sam", "shortlisted"), ("omar", "evaluating"), ("jen", "selected"), ("lee", "passed")):
        if key in vendors:
            _insert(cur, "shortlist", returning=None, buyer_user_id=buyer,
                    vendor_id=vendors[key][1], status=status)

    for template_name, scale, criteria, project_name, scored, winner in EVALUATIONS:
        scored = {k: s for k, s in scored.items() if k in vendors}
        if not scored:
            continue
        template = _insert(cur, "eval_templates", owner_user_id=buyer, company=company,
                           name=template_name, description="Sample data", scale_max=scale)
        ids = [_insert(cur, "eval_criteria", template_id=template, label=label, weight=weight,
                       position=n) for n, (label, weight) in enumerate(criteria)]
        closed = {}
        if winner in scored:
            closed = dict(status="closed", closed_at=_stamp(48), closed_by=buyer,
                          selected_vendor_id=vendors[winner][1])
        project = _insert(cur, "eval_projects", template_id=template, company=company,
                          name=project_name, created_by=buyer, **closed)
        for key, scores in scored.items():
            evaluation = _insert(cur, "evaluations", template_id=template, vendor_id=vendors[key][1],
                                 company=company, created_by=buyer, project_id=project)
            for criterion, score in zip(ids, scores):
                _insert(cur, "eval_scores", evaluation_id=evaluation, criterion_id=criterion,
                        user_id=buyer, score=score)
        log(48 if closed else 120, f"{'closed' if closed else 'started'} the evaluation {project_name}")

    for key, phase, scores, comment in (
            ("sam", "production", (8, 9, 7, 8), "Solid protection, support answers quickly."),
            ("jen", "evaluation", (9, 9, 8, 8), "Contractor access controls stood out.")):
        if key in vendors:
            _insert(cur, "vendor_ratings", returning=None, vendor_id=vendors[key][1],
                    buyer_user_id=buyer, company=company, phase=phase, overall_score=scores[0],
                    product_score=scores[1], support_score=scores[2], sales_score=scores[3],
                    comment=comment)

    for key, offset, status, note in (("sam", 1, "confirmed", "Renewal options"),
                                      ("omar", 4, "requested", "Review test results")):
        if key in vendors:
            _insert(cur, "meetings", buyer_user_id=buyer, vendor_id=vendors[key][1],
                    proposed_time=f"{_day(offset)} 11:00:00", note=note, status=status)
            log(10 + offset, f"requested a meeting with {VENDORS[key]}")
    log(3, "added vendors and partners on the Manage page")


def _calendar(cur, buyer):
    cur.execute("SELECT timezone FROM users WHERE id = %s", (buyer,))
    zone = cur.fetchone()[0] or "America/Los_Angeles"
    for kind, offset, start, end, title, colour, repeat, done in CALENDAR:
        event = _insert(cur, "calendar_events", owner_user_id=buyer, kind=kind, title=title,
                        description="Sample data", start_date=_day(offset), start_time=start,
                        end_date=_day(offset), end_time=end, timezone=zone, color=colour, repeat=repeat,
                        repeat_days=str(date.fromisoformat(_day(offset)).weekday()) if repeat == "weekly" else "")
        if done:
            _insert(cur, "calendar_marks", returning=None, event_id=event, day=_day(offset), kind="done")
