"""Sample conversations for the demo buyer and seller accounts, so the
Messages page has every state to look at while it's being redesigned:
unread, flagged, favorited, archived, group threads, attachments, long and
empty threads, direct messages and not-yet-joined invitees.

Loaded once by migrate.py (guarded by _data_patches). Plain data only, no
emails are sent. Timestamps are relative to the moment it loads.
"""
import base64
import struct
import zlib
from datetime import datetime, timedelta

PATCH_NAME = "sample_messages_2026_12_27"
# A "last alerted" time far in the future keeps notify_new_message quiet for
# sample direct threads, so test replies never email the made-up addresses.
NEVER_ALERT = "2099-01-01 00:00:00"

PEOPLE = {
    "dana": "dana@meridianhealth.com",
    "priya": "priya@meridianhealth.com",
    "marcus": "marcus@meridianhealth.com",
    "grace": "grace@northwindbank.com",
    "tomas": "tomas@northwindbank.com",
    "sam": "sam@aegisshield.io",
    "jen": "jen@ironcladid.com",
    "omar": "omar@sentinelgrid.ai",
    "lee": "lee@vaultstream.com",
}
VENDORS = {
    "sam": "Aegis Shield",
    "jen": "Ironclad Identity",
    "omar": "Sentinel Grid",
    "lee": "Vaultstream Data Security",
}

# Each thread: msgs are (sender, hours_ago, text[, attachment]). Per-person
# states: unread, flagged, saved (= Favorites), archived.

VENDOR_THREADS = [
    dict(buyer="dana", seller="omar", unread=["dana"], flagged=["omar"], msgs=[
        ("dana", 76, "Hi Omar, we have Sentinel Grid on our shortlist. Could we set up an intro to the XDR platform next week?"),
        ("omar", 72, "Absolutely. Tuesday at 2pm or Thursday at 10am both work on my side."),
        ("dana", 50, "Thursday at 10 is good. Please show how triage scoring explains itself."),
        ("omar", 3, "Booked. I'll walk through two real alert chains so you can see exactly why each was ranked where it was."),
    ]),
    dict(buyer="dana", seller="jen", archived=["dana"], msgs=[
        ("dana", 430, "Jen, we're parking the access broker review until next quarter."),
        ("jen", 425, "Understood. I'll check back in after your planning cycle."),
    ]),
    dict(buyer="priya", seller="sam", saved=["priya", "sam"], nickname="EKS pilot", msgs=[
        ("priya", 300, "Sam, I own container security at Meridian. Can we scope a pilot on two staging clusters?"),
        ("sam", 298, "Happy to. How many nodes, and which Kubernetes version?"),
        ("priya", 296, "About 40 nodes, 1.30. One cluster runs PCI workloads."),
        ("sam", 280, "That works. The admission controller can start in audit-only mode so nothing gets blocked."),
        ("priya", 250, "Good. What access does the sensor need?"),
        ("sam", 248, "A DaemonSet with eBPF capabilities. I'll send the Helm values and RBAC manifest."),
        ("priya", 190, "Installed on staging-a this morning. Overhead looks low so far."),
        ("sam", 188, "Great. Anything noisy in the first alerts?"),
        ("priya", 96, "Two false positives from our backup job."),
        ("sam", 94, "We can allowlist that job by image digest. I'll show you on Friday."),
        ("priya", 28, "Fixed. Let's talk about rolling into the PCI cluster."),
        ("sam", 26, "Perfect. I'll put together a rollout plan and a rollback step for each stage."),
    ]),
    dict(buyer="priya", seller="jen", unread=["jen"], msgs=[
        ("jen", 55, "Priya, here is the integration checklist for Okta and your SIEM.", "checklist"),
        ("priya", 6, "Thanks. Does just-in-time access cover our break-glass accounts too?"),
    ]),
    dict(buyer="marcus", seller="omar", flagged=["marcus"], saved=["omar"], msgs=[
        ("marcus", 140, "Omar, I need per-endpoint pricing for 2,500 and 4,000 endpoints, one and three year terms."),
        ("omar", 120, "Attached is a first pass with both tiers.", "pricing"),
        ("marcus", 118, "Three year is closer to budget. What does support include?"),
        ("omar", 100, "24/7 response with a one hour target on critical issues, plus a named engineer."),
    ]),
    dict(buyer="marcus", seller="lee", msgs=[]),
    dict(buyer="grace", seller="lee", unread=["lee"], saved=["grace"], nickname="PCI scope", msgs=[
        ("grace", 80, "Lee, can your classification demo focus on cardholder data in our warehouse?"),
        ("lee", 78, "Yes. I'll use a sample schema that mirrors card and account tables."),
        ("grace", 12, "Perfect. Please include how findings get routed to data owners."),
    ]),
    dict(buyer="grace", seller="jen", unread=["grace"], msgs=[
        ("grace", 60, "Jen, do you support short-lived database credentials for Postgres and Oracle?"),
        ("jen", 4, "Both. Secrets Vault issues them per session and rotates the root credential on a schedule."),
    ]),
    dict(buyer="grace", seller="sam", msgs=[
        ("sam", 210, "Hi Grace, I saw Northwind is reviewing cloud posture tools. Happy to help."),
        ("grace", 200, "Thanks Sam. We're focused on data security first, but send an overview."),
        ("sam", 199, "Will do. No rush."),
    ]),
    dict(buyer="tomas", seller="omar", unread=["omar"], msgs=[
        ("omar", 48, "Tomas, how did the playbook testing go?"),
        ("tomas", 20, "Mostly good. The isolate-host playbook timed out twice on our older servers."),
        ("tomas", 19, "Can someone on your side look at the logs?"),
    ]),
    dict(buyer="tomas", seller="sam", archived=["sam"], msgs=[
        ("tomas", 350, "Is there a free trial of Cloud Posture Manager?"),
        ("sam", 345, "Yes, 30 days, read-only access to your cloud accounts."),
        ("tomas", 340, "Noted. We'll come back to it after the data project."),
    ]),
    dict(buyer="tomas", seller="jen", unread=["jen"], msgs=[
        ("tomas", 2, "Jen, quick one: can the audit trail be exported to Splunk?"),
    ]),
    dict(buyer="tomas", seller="lee", flagged=["lee"], msgs=[
        ("tomas", 130, "Lee, our auditors need evidence of where sensitive data lives by the end of the month."),
        ("lee", 126, "We can produce that report from the first full scan. Can you grant read access this week?"),
        ("tomas", 104, "Access ticket is filed."),
    ]),
    dict(buyer="dana", seller="lee", unread=["dana"], msgs=[
        ("dana", 170, "Lee, how long does a first discovery scan take across three cloud accounts?"),
        ("lee", 165, "Usually a day or two. Large warehouses can run over a weekend."),
        ("lee", 9, "I can reserve a scan window for you next week if that helps."),
    ]),
    dict(buyer="priya", seller="omar", saved=["priya"], also=["marcus"], nickname="XDR trial", msgs=[
        ("priya", 120, "Omar, adding Marcus. We want to trial XDR on our build servers."),
        ("marcus", 116, "Main concern is agent impact during peak builds."),
        ("omar", 112, "Understood. We can start in monitor mode on five hosts and measure it."),
        ("priya", 44, "Five hosts are ready. Sending the list today."),
        ("omar", 8, "Got it. Agents go out tonight."),
    ]),
    dict(buyer="priya", seller="lee", msgs=[
        ("lee", 270, "Priya, following up on the data security overview."),
        ("priya", 265, "Thanks Lee. Dana is leading that one, I'll loop her in if we go further."),
    ]),
    dict(buyer="marcus", seller="sam", unread=["marcus"], msgs=[
        ("marcus", 58, "Sam, what would a two year license look like for Cloud Posture Manager?"),
        ("sam", 7, "I have two options for you. Want them on a call or in writing?"),
    ]),
    dict(buyer="marcus", seller="jen", flagged=["jen"], msgs=[
        ("marcus", 190, "Jen, we need contractor access to expire automatically. Is that standard?"),
        ("jen", 186, "Yes. Every grant has an end time, and renewals need an approver."),
        ("marcus", 182, "Good. Put that in the proposal."),
    ]),
    dict(buyer="grace", seller="omar", unread=["grace", "tomas"], also=["tomas"], nickname="Playbook review", msgs=[
        ("grace", 36, "Omar, Tomas and I want to review the playbook timeouts together."),
        ("omar", 30, "Happy to. I found the cause: an old agent version on those hosts."),
        ("tomas", 29, "We can upgrade those this week."),
        ("omar", 2, "Great. I'll send the upgrade steps and stay on call for it."),
    ]),
]

TEAM_THREADS = [
    dict(by="dana", with_=["marcus"], name="Budget approvals", flagged=["dana"], msgs=[
        ("dana", 90, "Marcus, the runtime protection pilot needs budget sign-off before quarter end."),
        ("marcus", 70, "Send me the one-pager and the three year number."),
        ("dana", 68, "Will do once Aegis confirms the rollout plan."),
    ]),
    dict(by="priya", with_=["dana", "marcus"], name="Identity vendor shortlist", unread=["dana", "marcus"], msgs=[
        ("dana", 40, "Who else should we look at besides Ironclad?"),
        ("marcus", 38, "Whoever handles contractors well. That's our gap."),
        ("priya", 5, "I added two more to Discover. Please take a look before Friday."),
    ]),
    dict(by="marcus", with_=["priya"], name="", msgs=[
        ("marcus", 160, "Can you sit in on the Sentinel pricing call?"),
        ("priya", 158, "Yes, send the invite."),
    ]),
    dict(by="grace", with_=["tomas"], name="PCI data discovery", saved=["grace"], msgs=[
        ("grace", 110, "Tomas, list every store that could hold card data before Lee's demo."),
        ("tomas", 100, "First draft attached.", "inventory"),
        ("grace", 98, "Good start. Add the reporting replica."),
    ]),
    dict(by="tomas", with_=["grace"], name="Sentinel Grid demo debrief", unread=["grace"], msgs=[
        ("tomas", 18, "Demo notes: strong correlation, but playbooks need work on legacy hosts.", "chart"),
        ("tomas", 17, "I'd keep them on the shortlist for now."),
    ]),
    dict(by="sam", with_=[], name="Follow-ups this week", saved=["sam"], msgs=[
        ("sam", 24, "Meridian rollout plan. Northwind overview. Renewal reminders."),
    ]),
    dict(by="jen", with_=[], name="Demo prep", msgs=[
        ("jen", 52, "Show break-glass flow and Splunk export first."),
    ]),
    dict(by="omar", with_=[], name="Pricing notes", flagged=["omar"], msgs=[
        ("omar", 101, "Marcus prefers three year. Check discount approval."),
    ]),
    dict(by="lee", with_=[], name="Audit report checklist", msgs=[
        ("lee", 103, "Scan, classify, export owner list, review with Tomas."),
    ]),
    dict(by="dana", with_=["priya", "marcus"], name="Q1 security roadmap", saved=["priya"], unread=["marcus"], msgs=[
        ("dana", 200, "Draft priorities: runtime protection, identity, then data discovery."),
        ("priya", 196, "Agree on the order. Data discovery could move up if the audit date slips."),
        ("marcus", 150, "Budget supports two of the three this half."),
        ("dana", 149, "Then runtime and identity."),
        ("priya", 75, "I'll update the evaluation projects to match."),
        ("dana", 13, "Please also note which vendors we are dropping."),
    ]),
    dict(by="dana", with_=["priya"], name="Aegis pilot results", unread=["dana"], flagged=["priya"], msgs=[
        ("priya", 23, "Staging results are in. Overhead stayed under one percent.", "chart"),
        ("priya", 22, "Two false positives, both explained."),
    ]),
    dict(by="marcus", with_=["dana"], name="Contract redlines", archived=["marcus"], msgs=[
        ("marcus", 400, "Legal returned the redlines."),
        ("dana", 396, "Closing this out, they're accepted."),
    ]),
    dict(by="grace", with_=["tomas"], name="Vendor scorecard weights", flagged=["tomas"], msgs=[
        ("grace", 140, "Should integration effort weigh more than price?"),
        ("tomas", 138, "For data tools, yes."),
        ("grace", 136, "Set it to 30 percent."),
    ]),
    dict(by="tomas", with_=["grace"], name="", unread=["tomas"], msgs=[
        ("tomas", 9, "Jen's trial invite arrived."),
        ("grace", 5, "Accept it. Use the sandbox only."),
    ]),
    dict(by="sam", with_=[], name="Demo prep", msgs=[
        ("sam", 14, "Meridian demo: show the runtime alerts first, pricing last."),
    ]),
]

DIRECT_THREADS = [
    dict(a="priya", b="marcus", also=["dana"], unread=["priya"], msgs=[
        ("priya", 33, "Lunch before the vendor review?"),
        ("dana", 31, "Count me in."),
        ("marcus", 1, "Noon works. I'll book the small room."),
    ]),
    dict(a="grace", b="tomas", msgs=[
        ("grace", 15, "Can you cover the Vaultstream call if I run late?"),
        ("tomas", 14, "Sure."),
    ]),
    dict(a="dana", b="priya", saved=["dana"], msgs=[
        ("dana", 46, "Great work on the pilot plan."),
        ("priya", 45, "Thanks. I'll have results by Friday."),
    ]),
    dict(a="dana", b="marcus", unread=["dana"], msgs=[
        ("dana", 11, "Do you have ten minutes on the budget today?"),
        ("marcus", 4, "After three works."),
    ]),
    dict(a="sam", b="jen", unread=["sam"], msgs=[
        ("sam", 62, "Two customers asked whether our alerts can trigger your access revocation."),
        ("jen", 16, "They can, through our webhook. Want to document it together?"),
    ]),
    dict(a="omar", b="lee", saved=["omar"], msgs=[
        ("lee", 90, "Could your XDR ingest our data exposure findings?"),
        ("omar", 85, "Yes. Send me a sample event and I'll map it."),
    ]),
]

INVITE_THREADS = [
    dict(by="dana", name="Jordan Ellis", email="jordan.ellis@example.com", msgs=[
        ("dana", 66, "Jordan, we'd value your view as an outside advisor on the runtime evaluation."),
    ]),
    dict(by="sam", name="Casey Morgan", email="casey.morgan@example.com", msgs=[
        ("sam", 44, "Casey, joining BuyersForce would make it easier to co-sell with our team."),
    ]),
]


def _png_chart():
    """A tiny bar chart, so there's an inline image preview to look at."""
    w, h, bars = 240, 130, [(20, 100), (80, 70), (140, 45), (200, 85)]
    rows = b""
    for y in range(h):
        row = bytearray(b"\xf4\xf6\xf6" * w)
        for x0, bh in bars:
            if y >= h - 10 - bh and y < h - 10:
                row[x0 * 3:(x0 + 28) * 3] = b"\x17\x94\x8f" * 28
        rows += b"\x00" + bytes(row)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _attachment(kind):
    name, ctype, raw = {
        "checklist": ("integration-checklist.txt", "text/plain",
                      b"1. Connect Okta\n2. Map groups\n3. Export audit log to SIEM\n"),
        "pricing": ("sentinel-pricing-sample.csv", "text/csv",
                    b"endpoints,term_years,note\n2500,1,sample\n4000,3,sample\n"),
        "inventory": ("card-data-inventory.csv", "text/csv",
                      b"store,holds_card_data\nwarehouse,yes\ncrm,no\n"),
        "chart": ("scorecard-summary.png", "image/png", None),
    }[kind]
    raw = raw if raw is not None else _png_chart()
    url = f"data:{ctype};base64,{base64.b64encode(raw).decode('ascii')}"
    return name, ctype, url, len(raw)


# Made-up marks for the made-up sample companies.
LOGOS = {
    "dana": ("MH", "#0f766e"), "priya": ("MH", "#0f766e"), "marcus": ("MH", "#0f766e"),
    "grace": ("NB", "#1e3a8a"), "tomas": ("NB", "#1e3a8a"),
    "sam": ("AS", "#2a78d6"), "jen": ("II", "#1baf7a"), "omar": ("SG", "#eb6834"), "lee": ("VD", "#4a3aa7"),
}


def _logo(initials, colour):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
           f'<rect width="64" height="64" rx="14" fill="{colour}"/>'
           f'<text x="32" y="42" font-family="Arial, sans-serif" font-size="26" font-weight="700" '
           f'text-anchor="middle" fill="#fff">{initials}</text></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode("ascii")


def _add_logos(cur, ids, vendor_ids):
    for key, (initials, colour) in LOGOS.items():
        if key in vendor_ids:
            cur.execute("UPDATE vendors SET logo_upload_data_url = %s WHERE id = %s "
                        "AND logo_upload_data_url IS NULL AND logo_link_url IS NULL",
                        (_logo(initials, colour), vendor_ids[key]))
        elif key in ids and key not in VENDORS:
            cur.execute("UPDATE users SET company_logo_data_url = %s WHERE id = %s "
                        "AND company_logo_data_url IS NULL", (_logo(initials, colour), ids[key]))


def _stamp(hours_ago):
    return (datetime.utcnow() - timedelta(hours=hours_ago)).strftime("%Y-%m-%d %H:%M:%S")


def load(cur):
    """Insert the sample conversations once, all or nothing. A failure is
    logged and rolled back rather than raised: sample data must never stop
    the app from deploying."""
    cur.execute("CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)")
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (PATCH_NAME,))
    if cur.fetchone():
        return
    cur.execute("BEGIN")
    try:
        added = _insert_all(cur)
        cur.execute("INSERT INTO _data_patches (name, applied_at) VALUES (%s, %s)", (PATCH_NAME, _stamp(0)))
        cur.execute("COMMIT")
        print(f"[{PATCH_NAME}] added {added} sample conversations")
    except Exception as exc:
        cur.execute("ROLLBACK")
        print(f"[{PATCH_NAME}] skipped, nothing changed: {exc!r}")


def _insert_all(cur):
    def one(sql, params):
        cur.execute(sql, params)
        row = cur.fetchone()
        return row[0] if row else None

    ids = {k: one("SELECT id FROM users WHERE email = %s", (email,)) for k, email in PEOPLE.items()}
    ids = {k: v for k, v in ids.items() if v}
    if len(ids) < len(PEOPLE):
        print(f"[{PATCH_NAME}] missing sample accounts: {sorted(set(PEOPLE) - set(ids))}")

    # A seller only sees buyer conversations when their listing is linked to
    # them. Link each sample seller, only if the listing has no one else.
    vendor_ids = {}
    for key, company in VENDORS.items():
        if key not in ids:
            continue
        cur.execute(
            "UPDATE vendors SET seller_user_id = %s WHERE LOWER(TRIM(company_name)) = LOWER(%s) "
            "AND seller_user_id IS NULL AND NOT EXISTS (SELECT 1 FROM vendors v2 WHERE v2.seller_user_id = %s)",
            (ids[key], company, ids[key]),
        )
        vendor_id = one("SELECT id FROM vendors WHERE seller_user_id = %s AND LOWER(TRIM(company_name)) = LOWER(%s)",
                        (ids[key], company))
        if vendor_id:
            vendor_ids[key] = vendor_id
        else:
            print(f"[{PATCH_NAME}] {company} is linked to someone else; its conversations are skipped")

    _add_logos(cur, ids, vendor_ids)

    def add_messages(thread_id, msgs):
        for sender, hours, body, *extra in msgs:
            name, ctype, url, size = _attachment(extra[0]) if extra else (None, None, None, None)
            cur.execute(
                "INSERT INTO messages (thread_id, sender_user_id, body, created_at, attachment_filename, "
                "attachment_content_type, attachment_data_url, attachment_size_bytes) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (thread_id, ids[sender], body, _stamp(hours), name, ctype, url, size),
            )

    def add_people(thread_id, keys):
        for key in keys:
            cur.execute("INSERT INTO thread_participants (thread_id, user_id) VALUES (%s, %s) "
                        "ON CONFLICT DO NOTHING", (thread_id, ids[key]))

    def set_states(thread_id, members, spec, alert=None):
        latest = one("SELECT COALESCE(MAX(id), 0) FROM messages WHERE thread_id = %s", (thread_id,))
        for key in members:
            cur.execute(
                "INSERT INTO thread_reads (user_id, thread_id, last_read_message_id, is_flagged, is_saved, "
                "deleted_at, last_alert_sent_at) VALUES (%s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (user_id, thread_id) DO UPDATE SET "
                "last_read_message_id = EXCLUDED.last_read_message_id, is_flagged = EXCLUDED.is_flagged, "
                "is_saved = EXCLUDED.is_saved, deleted_at = EXCLUDED.deleted_at, "
                "last_alert_sent_at = EXCLUDED.last_alert_sent_at",
                (ids[key], thread_id, 0 if key in spec.get("unread", []) else latest,
                 key in spec.get("flagged", []), key in spec.get("saved", []),
                 _stamp(1) if key in spec.get("archived", []) else None, alert),
            )

    def new_thread(columns, values, first_hours):
        cols = columns + ["created_at"]
        marks = ", ".join(["%s"] * len(cols))
        return one(f"INSERT INTO threads ({', '.join(cols)}) VALUES ({marks}) RETURNING id",
                   values + [_stamp(first_hours)])

    added = 0
    for spec in VENDOR_THREADS:
        buyer, seller = spec["buyer"], spec["seller"]
        if buyer not in ids or seller not in vendor_ids:
            continue
        if one("SELECT id FROM threads WHERE type='vendor' AND buyer_user_id=%s AND vendor_id=%s",
               (ids[buyer], vendor_ids[seller])):
            continue  # a real conversation already exists; leave it alone
        first = spec["msgs"][0][1] if spec["msgs"] else 9
        tid = new_thread(["type", "buyer_user_id", "vendor_id", "subject", "created_by", "custom_name"],
                         ["vendor", ids[buyer], vendor_ids[seller], f"Conversation with {VENDORS[seller]}",
                          ids[buyer], spec.get("nickname")], first)
        also = [k for k in spec.get("also", []) if k in ids]
        add_people(tid, also)
        add_messages(tid, spec["msgs"])
        set_states(tid, [buyer, seller] + also, spec)
        added += 1

    # The original Dana <-> Aegis Shield conversation: add Priya (a group
    # thread, as Dana said she'd join) and a couple of replies.
    if {"dana", "priya", "sam"} <= set(ids) and "sam" in vendor_ids:
        tid = one("SELECT id FROM threads WHERE type='vendor' AND buyer_user_id=%s AND vendor_id=%s "
                  "ORDER BY id LIMIT 1", (ids["dana"], vendor_ids["sam"]))
        if tid:
            add_people(tid, ["priya"])
            add_messages(tid, [
                ("priya", 30, "Joining here. Can you share the benchmark method as well as the numbers?"),
                ("sam", 10, "Of course. I'll send the test setup so you can reproduce it."),
            ])
            set_states(tid, ["dana", "priya", "sam"], dict(unread=["dana"], saved=["dana"]))

    for spec in TEAM_THREADS:
        members = [spec["by"]] + spec["with_"]
        if not set(members) <= set(ids):
            continue
        tid = new_thread(["type", "subject", "created_by"], ["teammate", spec["name"], ids[spec["by"]]],
                         spec["msgs"][0][1])
        add_people(tid, members)
        add_messages(tid, spec["msgs"])
        set_states(tid, members, spec)
        added += 1

    # The original Meridian team thread goes into Dana's Favorites.
    tid = one("SELECT id FROM threads WHERE type='teammate' AND subject LIKE %s ORDER BY id LIMIT 1",
              ("%Runtime security shortlist",))
    if tid and "dana" in ids:
        cur.execute("INSERT INTO thread_reads (user_id, thread_id, is_saved) VALUES (%s, %s, true) "
                    "ON CONFLICT (user_id, thread_id) DO UPDATE SET is_saved = true", (ids["dana"], tid))

    for spec in DIRECT_THREADS:
        members = [spec["a"], spec["b"]] + spec.get("also", [])
        if not set(members) <= set(ids):
            continue
        lo, hi = sorted((ids[spec["a"]], ids[spec["b"]]))
        if one("SELECT id FROM threads WHERE type='direct' AND participant_a_id=%s AND participant_b_id=%s "
               "AND subject=''", (lo, hi)):
            continue
        tid = new_thread(["type", "participant_a_id", "participant_b_id", "subject", "created_by"],
                         ["direct", lo, hi, "", ids[spec["a"]]], spec["msgs"][0][1])
        add_people(tid, spec.get("also", []))
        add_messages(tid, spec["msgs"])
        set_states(tid, members, spec, alert=NEVER_ALERT)
        added += 1

    for spec in INVITE_THREADS:
        if spec["by"] not in ids:
            continue
        if one("SELECT id FROM threads WHERE type='direct' AND participant_a_id=%s AND participant_b_id IS NULL "
               "AND external_email=%s", (ids[spec["by"]], spec["email"])):
            continue
        tid = new_thread(
            ["type", "participant_a_id", "external_name", "external_email", "subject", "created_by",
             "pending_email_sent_at"],
            ["direct", ids[spec["by"]], spec["name"], spec["email"], "", ids[spec["by"]], NEVER_ALERT],
            spec["msgs"][0][1])
        add_messages(tid, spec["msgs"])
        set_states(tid, [spec["by"]], spec)
        added += 1

    return added
