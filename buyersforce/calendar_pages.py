"""The Calendar page for buyers, sellers and admin: month, week and day views,
meetings and tasks (with repeats), invitations and saved meeting rooms.

A meeting is visible to its organizer and the BuyersForce people invited to it;
a task only to its owner. register() is called from app.py and borrows its
login, messaging-permission and time-zone helpers.
"""
import base64
import re
import secrets
from datetime import date, datetime, time, timedelta
from urllib.parse import quote, urlencode

import pytz
from flask import Response, abort, flash, g, jsonify, redirect, render_template, request, url_for

import db as dbm
import emailer

COLORS = [
    ("teal", "#17948f"), ("blue", "#2f6fed"), ("green", "#1e7d3c"), ("sienna", "#a6431f"),
    ("red", "#c23b3b"), ("purple", "#7b3fc4"), ("mustard", "#8f6808"),
]
COLOR_HEX = dict(COLORS)
PROVIDERS = {"google_meet": "Google Meet", "teams": "Microsoft Teams", "zoom": "Zoom"}
REPEATS = {
    "none": "Does not repeat", "daily": "Daily", "weekdays": "Every weekday (Mon–Fri)",
    "weekly": "Weekly", "monthly_day": "Monthly, on the same date",
    "monthly_weekday": "Monthly, on the same weekday", "yearly": "Yearly",
}
# minutes before the start; all-day items count back from 9 AM
REMINDERS = [(0, "At the start time"), (5, "5 minutes before"), (10, "10 minutes before"),
             (15, "15 minutes before"), (30, "30 minutes before"), (60, "1 hour before"),
             (120, "2 hours before"), (1440, "1 day before"), (2880, "2 days before"),
             (10080, "1 week before")]
REMINDER_LABELS = dict(REMINDERS)
MAX_EMAIL_GUESTS = 30
MAX_SPAN_DAYS = 31
EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
URL_RE = re.compile(r"https?://[^\s<>\"']+")
ICS_DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


# ---------------------------------------------------------------- repeats

def _repeat_days(ev, start):
    days = {int(d) for d in (ev.get("repeat_days") or "").split(",") if d.isdigit()}
    days.add(start.weekday())
    return days


def _matches(ev, start, d):
    kind, every = ev["repeat"], max(ev.get("repeat_interval") or 1, 1)
    months = (d.year - start.year) * 12 + d.month - start.month
    if kind == "daily":
        return (d - start).days % every == 0
    if kind == "weekdays":
        return d.weekday() < 5
    if kind == "weekly":
        monday = start - timedelta(days=start.weekday())
        return ((d - monday).days // 7) % every == 0 and d.weekday() in _repeat_days(ev, start)
    if kind == "monthly_day":
        return d.day == start.day and months % every == 0
    if kind == "monthly_weekday":
        return (d.weekday() == start.weekday() and (d.day - 1) // 7 == (start.day - 1) // 7
                and months % every == 0)
    if kind == "yearly":
        return (d.month, d.day) == (start.month, start.day) and (d.year - start.year) % every == 0
    return False


def occurrence_days(ev, first, last):
    """Start dates (in the event's own time zone) between first and last."""
    start = date.fromisoformat(ev["start_date"])
    if ev["repeat"] == "none":
        return [start] if first <= start <= last else []
    until = date.fromisoformat(ev["repeat_until"]) if ev.get("repeat_until") else last
    until = min(until, last)
    limit, seen, out, d = ev.get("repeat_count"), 0, [], start
    while d <= until and (not limit or seen < limit):
        if d == start or _matches(ev, start, d):
            seen += 1
            if d >= first:
                out.append(d)
        d += timedelta(days=1)
    return out


def _wall(day_text, time_text):
    return datetime.combine(date.fromisoformat(day_text), time.fromisoformat(time_text or "00:00"))


def occurrence_times(ev, day, viewer_tz):
    """(start, end) of one occurrence as the viewer sees it. All-day items are
    plain calendar dates and never shift with the time zone; end is the last
    day, inclusive."""
    if ev["all_day"]:
        span = date.fromisoformat(ev["end_date"]) - date.fromisoformat(ev["start_date"])
        start = datetime.combine(day, time())
        return start, start + span
    length = _wall(ev["end_date"], ev["end_time"]) - _wall(ev["start_date"], ev["start_time"])
    zone = pytz.timezone(ev["timezone"])
    wall = datetime.combine(day, time.fromisoformat(ev["start_time"]))
    start = zone.localize(wall)
    end = zone.localize(wall + length)
    return (start.astimezone(viewer_tz).replace(tzinfo=None),
            end.astimezone(viewer_tz).replace(tzinfo=None))


# ---------------------------------------------------------------- words

def clock(dt):
    return dt.strftime("%-I:%M %p").replace(":00", "")


def long_day(d):
    return d.strftime("%a, %b %-d, %Y")


def when_text(start, end, all_day):
    if all_day:
        if end.date() == start.date():
            return f"{long_day(start)} · All day"
        return f"{long_day(start)} – {long_day(end)}"
    if end.date() == start.date():
        return f"{long_day(start)} · {clock(start)} – {clock(end)}"
    return f"{long_day(start)} {clock(start)} – {long_day(end)} {clock(end)}"


def repeat_text(ev):
    if ev["repeat"] == "none":
        return ""
    start = date.fromisoformat(ev["start_date"])
    every = ev.get("repeat_interval") or 1
    unit = {"daily": "day", "weekly": "week", "monthly_day": "month",
            "monthly_weekday": "month", "yearly": "year"}.get(ev["repeat"])
    text = REPEATS[ev["repeat"]]
    if unit and every > 1:
        text = f"Every {every} {unit}s"
    if ev["repeat"] == "weekly":
        text += " on " + ", ".join(
            ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][d] for d in sorted(_repeat_days(ev, start)))
    if ev.get("repeat_until"):
        text += f", until {long_day(date.fromisoformat(ev['repeat_until']))}"
    elif ev.get("repeat_count"):
        text += f", {ev['repeat_count']} times"
    return text


# ---------------------------------------------------------------- email file

def repeat_rule(ev):
    """The repeat in the standard wording calendar apps read."""
    kind, every = ev["repeat"], ev.get("repeat_interval") or 1
    start = date.fromisoformat(ev["start_date"])
    nth = f"{(start.day - 1) // 7 + 1}{ICS_DAYS[start.weekday()]}"
    rule = {
        "daily": f"FREQ=DAILY;INTERVAL={every}",
        "weekdays": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
        "weekly": f"FREQ=WEEKLY;INTERVAL={every};BYDAY="
                  + ",".join(ICS_DAYS[d] for d in sorted(_repeat_days(ev, start))),
        "monthly_day": f"FREQ=MONTHLY;INTERVAL={every}",
        "monthly_weekday": f"FREQ=MONTHLY;INTERVAL={every};BYDAY={nth}",
        "yearly": f"FREQ=YEARLY;INTERVAL={every}",
    }[kind]
    if ev.get("repeat_count"):
        rule += f";COUNT={ev['repeat_count']}"
    elif ev.get("repeat_until"):
        until = ev["repeat_until"].replace("-", "")
        rule += f";UNTIL={until}" if ev["all_day"] else f";UNTIL={until}T235959Z"
    return rule


def web_calendar_links(ev):
    """"Add to my calendar" addresses for Google and Outlook on the web."""
    zone = pytz.timezone(ev["timezone"])
    where = ev.get("join_url") or ev.get("location") or ""
    notes = "\n\n".join(x for x in (ev.get("description"), ev.get("invite_text")) if x)[:1200]
    if ev["all_day"]:
        first = date.fromisoformat(ev["start_date"])
        after = date.fromisoformat(ev["end_date"]) + timedelta(days=1)
        dates = f"{first:%Y%m%d}/{after:%Y%m%d}"
        begin, finish = first.isoformat(), after.isoformat()
    else:
        start = zone.localize(_wall(ev["start_date"], ev["start_time"])).astimezone(pytz.UTC)
        end = zone.localize(_wall(ev["end_date"], ev["end_time"])).astimezone(pytz.UTC)
        dates = f"{start:%Y%m%dT%H%M%SZ}/{end:%Y%m%dT%H%M%SZ}"
        begin, finish = f"{start:%Y-%m-%dT%H:%M:%SZ}", f"{end:%Y-%m-%dT%H:%M:%SZ}"
    google = {"action": "TEMPLATE", "text": ev["title"], "dates": dates, "details": notes,
              "location": where, "ctz": ev["timezone"]}
    if ev["repeat"] != "none":
        google["recur"] = f"RRULE:{repeat_rule(ev)}"
    outlook = {"path": "/calendar/action/compose", "rru": "addevent", "subject": ev["title"],
               "startdt": begin, "enddt": finish, "body": notes, "location": where}
    if ev["all_day"]:
        outlook["allday"] = "true"
    query = urlencode(outlook, quote_via=quote)
    return {
        "google": "https://calendar.google.com/calendar/render?" + urlencode(google),
        "outlook": "https://outlook.live.com/calendar/0/deeplink/compose?" + query,
        "office": "https://outlook.office.com/calendar/0/deeplink/compose?" + query,
    }

def _ics_escape(text):
    return (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,") \
        .replace("\r", "").replace("\n", "\\n")


def _ics_fold(line):
    out, size = "", 0
    for ch in line:
        width = len(ch.encode("utf-8"))
        if size + width > 73:
            out, size = out + "\r\n ", 1
        out, size = out + ch, size + width
    return out


def build_ics(ev, organizer, skipped=(), cancel=False, only_day=None):
    """The calendar file mailed with an invitation, so it lands in Outlook,
    Google Calendar or Apple Calendar."""
    def stamp(name, day_text, time_text):
        if ev["all_day"]:
            return f"{name};VALUE=DATE:{day_text.replace('-', '')}"
        value = _wall(day_text, time_text).strftime("%Y%m%dT%H%M%S")
        if ev["repeat"] == "none":
            zone = pytz.timezone(ev["timezone"])
            utc = zone.localize(_wall(day_text, time_text)).astimezone(pytz.UTC)
            return f"{name}:{utc:%Y%m%dT%H%M%SZ}"
        return f"{name};TZID={ev['timezone']}:{value}"

    end_date = ev["end_date"]
    if ev["all_day"]:
        end_date = (date.fromisoformat(end_date) + timedelta(days=1)).isoformat()
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//BuyersForce//Calendar//EN",
        f"METHOD:{'CANCEL' if cancel else 'PUBLISH'}", "BEGIN:VEVENT",
        f"UID:bf-event-{ev['id']}@buyersforce.io", f"SEQUENCE:{ev.get('sequence') or 0}",
        f"DTSTAMP:{datetime.utcnow():%Y%m%dT%H%M%SZ}",
        stamp("DTSTART", ev["start_date"], ev["start_time"]),
        stamp("DTEND", end_date, ev["end_time"]),
        f"SUMMARY:{_ics_escape(ev['title'])}",
        f"ORGANIZER;CN={_ics_escape(organizer['name']).replace(':', ' ')}:mailto:{organizer['email']}",
    ]
    place = ev.get("join_url") or ev.get("location")
    if place:
        lines.append(f"LOCATION:{_ics_escape(place)}")
    notes = "\n\n".join(x for x in (ev.get("description"), ev.get("invite_text")) if x)
    if notes:
        lines.append(f"DESCRIPTION:{_ics_escape(notes)}")
    if ev["repeat"] != "none":
        lines.append(f"RRULE:{repeat_rule(ev)}")
        for day_text in sorted(skipped):
            lines.append(stamp("EXDATE", day_text, ev["start_time"]))
    if ev.get("reminder_minutes") is not None and not cancel and not ev["all_day"]:
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_escape(ev['title'])}",
                  f"TRIGGER:-PT{ev['reminder_minutes']}M", "END:VALARM"]
    lines += [f"STATUS:{'CANCELLED' if cancel else 'CONFIRMED'}", "END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(_ics_fold(x) for x in lines) + "\r\n").encode("utf-8")


def feed_file(items, zone):
    """Everything on one person's calendar, for Outlook, Google or Apple to
    subscribe to. Each date is its own entry, so repeats, removed dates and
    time zones arrive exactly as BuyersForce shows them."""
    def utc(dt):
        return f"{zone.localize(dt).astimezone(pytz.UTC):%Y%m%dT%H%M%SZ}"

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//BuyersForce//Calendar//EN",
             "METHOD:PUBLISH", "X-WR-CALNAME:BuyersForce",
             "REFRESH-INTERVAL;VALUE=DURATION:PT15M", "X-PUBLISHED-TTL:PT15M"]
    stamp = f"{datetime.utcnow():%Y%m%dT%H%M%SZ}"
    for item in items:
        title = item["title"]
        if item["kind"] == "task" and item["source"] == "event":
            title = f"{'Done' if item.get('done') else 'Task'}: {title}"
        if item["all_day"]:
            times = [f"DTSTART;VALUE=DATE:{item['start']:%Y%m%d}",
                     f"DTEND;VALUE=DATE:{item['end'].date() + timedelta(days=1):%Y%m%d}"]
        else:
            times = [f"DTSTART:{utc(item['start'])}", f"DTEND:{utc(item['end'])}"]
        place = item.get("join_url") or item.get("location") or item.get("provider")
        organizer = item.get("organizer")
        notes = "\n\n".join(x for x in (
            item.get("description"), item.get("invite_text"),
            f"Organized by {organizer}" if organizer and organizer != "You" else "") if x)
        lines += ["BEGIN:VEVENT", f"UID:bf-{item['key']}@buyersforce.io", f"DTSTAMP:{stamp}", *times,
                  f"SUMMARY:{_ics_escape(title)}"]
        if place:
            lines.append(f"LOCATION:{_ics_escape(place)}")
        if notes:
            lines.append(f"DESCRIPTION:{_ics_escape(notes)}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return ("\r\n".join(_ics_fold(x) for x in lines) + "\r\n").encode("utf-8")


# ---------------------------------------------------------------- layout

def lay_out(blocks):
    """Side-by-side columns for timed items that overlap in one day."""
    blocks.sort(key=lambda b: (b["top"], -b["bottom"]))
    cluster, lanes, cluster_end = [], [], -1

    def close():
        for b in cluster:
            b["lanes"] = len(lanes)

    for b in blocks:
        if b["top"] >= cluster_end:
            close()
            cluster, lanes = [], []
        for i, free_at in enumerate(lanes):
            if b["top"] >= free_at:
                lanes[i], b["lane"] = b["bottom"], i
                break
        else:
            b["lane"] = len(lanes)
            lanes.append(b["bottom"])
        cluster.append(b)
        cluster_end = max(cluster_end, b["bottom"])
    close()
    return blocks


def shift_months(d, step):
    month = d.month - 1 + step
    year, month = d.year + month // 12, month % 12 + 1
    for day in range(min(d.day, 31), 0, -1):
        try:
            return date(year, month, day)
        except ValueError:
            continue


def register(app, core):
    def viewer_tz():
        return core._display_timezone()

    def today():
        return datetime.now(viewer_tz()).date()

    def field(name, limit=200):
        return request.form.get(name, "").strip()[:limit]

    def back():
        return redirect(core._safe_redirect_target(
            request.form.get("next"), url_for(schedule_endpoint(g.user))))

    def schedule_endpoint(user):
        return {"seller": "seller_schedule", "admin": "admin_schedule"}.get(user["role"], "buyer_schedule")

    # ------------------------------------------------------------ people

    def rows_by_id(table, ids):
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        return dbm.query(f"SELECT * FROM {table} WHERE id IN ({marks})", tuple(ids))

    def guest_lists(events):
        """event id -> [{user or email, response}] as this viewer may see it.
        A seller never learns the name of a buyer who hasn't connected, or
        the email addresses another company typed in."""
        out = {e["id"]: [] for e in events}
        if not events:
            return out
        marks = ",".join("?" * len(events))
        rows = dbm.query(f"SELECT * FROM calendar_attendees WHERE event_id IN ({marks}) ORDER BY id",
                         tuple(out))
        users = {u["id"]: u for u in rows_by_id("users", {r["user_id"] for r in rows if r["user_id"]}
                                                | {e["owner_user_id"] for e in events})}
        seller = g.user["role"] == "seller"
        connected = core.connected_buyer_ids(g.user) if seller else set()
        owners = {e["id"]: users.get(e["owner_user_id"]) for e in events}
        for r in rows:
            guest = {"response": r["response"], "user_id": r["user_id"], "email": r["email"]}
            if r["user_id"]:
                u = users[r["user_id"]]
                hidden = seller and u["role"] == "buyer" and u["id"] not in connected
                guest["name"] = "Private guest" if hidden else u["name"]
                guest["company"] = "" if hidden else u["company"]
                guest["email"] = None
                guest["value"] = f"u:{u['id']}"
            else:
                owner = owners[r["event_id"]]
                hidden = (seller and owner and owner["id"] != g.user["id"]
                          and not (owner["role"] == "seller" and owner["company"] == g.user["company"]))
                guest["name"] = "Email guest" if hidden else r["email"]
                guest["company"] = ""
                guest["value"] = "" if hidden else f"e:{r['email']}"
            out[r["event_id"]].append(guest)
        return out

    @app.route("/app/calendar/people")
    @core.login_required
    def calendar_people():
        q = request.args.get("q", "").strip()
        if len(q) < 2:
            return jsonify({"people": []})
        found = [r for r in core.search_recipients(g.user, q) if r["user_id"]]
        users = {u["id"]: u for u in rows_by_id("users", {r["user_id"] for r in found})}
        people = [{"value": f"u:{r['user_id']}", "name": r["name"], "company": r["company"] or ""}
                  for r in found
                  if r["user_id"] in users and core._can_message(g.user, users[r["user_id"]])]
        return jsonify({"people": people[:8]})

    def parse_guests(existing):
        """([(user_id, email)], error). Anyone already on the meeting stays
        allowed; new people must be someone this person may message."""
        guests, emails = [], 0
        had = {r["user_id"] for r in existing if r["user_id"]}
        for value in request.form.getlist("attendees"):
            kind, _, rest = value.partition(":")
            if kind == "u" and rest.isdigit():
                person = dbm.query("SELECT * FROM users WHERE id=?", (int(rest),), one=True)
                if not person or person["id"] == g.user["id"]:
                    continue
                if person["id"] not in had and not core._can_message(g.user, person):
                    return None, "One of the people you picked can't be invited."
                guest = (person["id"], None)
            elif kind == "e":
                address = rest.strip().lower()[:254]
                if not EMAIL_RE.match(address):
                    return None, f"\"{address}\" isn't a valid email address."
                if address == g.user["email"].lower():
                    continue
                person = dbm.query("SELECT * FROM users WHERE LOWER(email)=?", (address,), one=True)
                if person and not core.held_from(g.user, address):
                    if person["id"] not in had and not core._can_message(g.user, person):
                        return None, f"{address} belongs to a BuyersForce account you can't invite."
                    guest = (person["id"], None)
                else:
                    emails += 1
                    guest = (None, address)
            else:
                continue
            if guest not in guests:
                guests.append(guest)
        if emails > MAX_EMAIL_GUESTS:
            return None, f"A meeting can have up to {MAX_EMAIL_GUESTS} email guests."
        return guests, None

    # ------------------------------------------------------------ page data

    def my_events():
        return dbm.query(
            "SELECT e.*, u.name owner_name, u.company owner_company FROM calendar_events e "
            "JOIN users u ON u.id = e.owner_user_id "
            "WHERE e.owner_user_id=? OR (e.kind='meeting' AND EXISTS (SELECT 1 FROM calendar_attendees a "
            "WHERE a.event_id=e.id AND a.user_id=?))",
            (g.user["id"], g.user["id"]),
        )

    def request_rows():
        """Meeting requests made from a vendor's profile."""
        if g.user["role"] == "buyer":
            return dbm.query(
                "SELECT me.*, v.company_name other, u.timezone buyer_tz FROM meetings me "
                "JOIN vendors v ON v.id=me.vendor_id JOIN users u ON u.id=me.buyer_user_id "
                "WHERE me.buyer_user_id=? ORDER BY me.proposed_time", (g.user["id"],)), False
        if g.user["role"] != "seller":
            return [], False
        vendor = core.seller_company_vendor(g.user)
        if not vendor:
            return [], False
        rows = dbm.query(
            "SELECT me.*, u.name buyer_name, u.company buyer_company, u.timezone buyer_tz FROM meetings me "
            "JOIN users u ON u.id=me.buyer_user_id WHERE me.vendor_id=? ORDER BY me.proposed_time",
            (vendor["id"],))
        for r in rows:
            r["other"] = f"{r['buyer_name']} ({r['buyer_company']})"
        return rows, vendor["seller_user_id"] == g.user["id"]

    def request_time(row):
        """The time a buyer typed, in the buyer's zone, shown in the viewer's."""
        try:
            wall = datetime.strptime(row["proposed_time"], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
        name = row.get("buyer_tz")
        if "buyer_tz" not in row:
            buyer = dbm.query("SELECT timezone FROM users WHERE id=?", (row["buyer_user_id"],), one=True)
            name = buyer and buyer["timezone"]
        zone = pytz.timezone(name if name in core.WORLD_TIMEZONE_CODES else core.DISPLAY_TIMEZONE_FALLBACK)
        return zone.localize(wall).astimezone(viewer_tz()).replace(tzinfo=None)

    @app.template_filter("meeting_time")
    def meeting_time(row):
        """For pages outside the Calendar that list meeting requests."""
        start = request_time(row)
        return f"{start:%b %-d, %Y} · {start:%-I:%M %p}" if start else row["proposed_time"]

    def collect(first, last, requests_list, is_editor):
        """Everything on the calendar between two dates, as the viewer sees it."""
        items = []
        events = my_events()
        guests = guest_lists(events)
        marked = {}
        if events:
            marks = ",".join("?" * len(events))
            for r in dbm.query(f"SELECT * FROM calendar_marks WHERE event_id IN ({marks})",
                               tuple(e["id"] for e in events)):
                marked.setdefault((r["event_id"], r["kind"]), set()).add(r["day"])
        tz = viewer_tz()
        my_reminders = {r["event_id"]: r["reminder_minutes"] for r in dbm.query(
            "SELECT event_id, reminder_minutes FROM calendar_attendees WHERE user_id=?", (g.user["id"],))}
        for ev in events:
            mine = ev["owner_user_id"] == g.user["id"]
            # a little either side: other time zones and multi-day items
            for day in occurrence_days(ev, first - timedelta(days=MAX_SPAN_DAYS + 2),
                                       last + timedelta(days=2)):
                day_text = day.isoformat()
                if day_text in marked.get((ev["id"], "skip"), ()):
                    continue
                start, end = occurrence_times(ev, day, tz)
                item = {
                    "key": f"e{ev['id']}-{day_text}", "source": "event", "id": ev["id"], "day": day_text,
                    "kind": ev["kind"], "title": ev["title"], "start": start, "end": end,
                    "all_day": bool(ev["all_day"]), "color": COLOR_HEX.get(ev["color"], COLORS[0][1]),
                    "done": day_text in marked.get((ev["id"], "done"), ()), "mine": mine,
                    "repeat": repeat_text(ev), "description": ev["description"],
                    "location": ev["location"], "provider": PROVIDERS.get(ev["location_type"], ""),
                    "join_url": ev["join_url"], "invite_text": ev["invite_text"],
                    "organizer": "You" if mine else ev["owner_name"],
                    "guests": guests[ev["id"]],
                    "response": next((x["response"] for x in guests[ev["id"]]
                                      if x["user_id"] == g.user["id"]), None),
                }
                item["reminder"] = ev["reminder_minutes"] if mine else my_reminders.get(ev["id"])
                item["reminder_text"] = REMINDER_LABELS.get(item["reminder"], "")
                if mine:
                    item["edit"] = {k: ev[k] for k in (
                        "id", "kind", "title", "description", "start_date", "start_time", "end_date",
                        "end_time", "timezone", "all_day", "repeat", "repeat_interval", "repeat_days",
                        "repeat_until", "repeat_count", "color", "location_type", "location",
                        "invite_text", "reminder_minutes")}
                    item["edit"]["attendees"] = [
                        {"value": x["value"], "name": x["name"], "company": x["company"]}
                        for x in guests[ev["id"]] if x["value"]]
                items.append(item)

        for m in core.my_thread_meetings(g.user):
            if m["status"] == "cancelled":
                continue
            start = core.pytz.UTC.localize(
                datetime.strptime(m["starts_at"], "%Y-%m-%d %H:%M:%S")).astimezone(tz).replace(tzinfo=None)
            items.append({
                "key": f"t{m['id']}", "source": "thread", "id": m["id"], "kind": "meeting",
                "title": m["title"], "start": start, "end": start + timedelta(hours=1), "all_day": False,
                "color": COLORS[0][1], "mine": m["organizer_user_id"] == g.user["id"],
                "description": m["note"],
                "organizer": "You" if m["organizer_user_id"] == g.user["id"] else m["organizer_name"],
                "guests": [{"name": a["name"], "company": "", "response": a["response"],
                            "user_id": a["id"]} for a in m["attendees"]],
                "response": m["my_response"],
                "link": url_for(core._thread_route_for(g.user), thread_id=m["thread_id"]),
            })

        for r in requests_list:
            start = request_time(r)
            if r["status"] == "declined" or not start:
                continue
            items.append({
                "key": f"r{r['id']}", "source": "request", "id": r["id"], "kind": "meeting",
                "title": f"{'Requested: ' if r['status'] == 'requested' else ''}{r['other']}",
                "start": start, "end": start + timedelta(hours=1), "all_day": False,
                "color": COLOR_HEX["mustard" if r["status"] == "requested" else "green"],
                "description": r["note"], "status": r["status"],
                "can_answer": is_editor and r["status"] == "requested",
            })

        for t in dbm.query("SELECT * FROM thread_todos WHERE user_id=? AND due_at IS NOT NULL",
                           (g.user["id"],)):
            start = pytz.UTC.localize(
                datetime.strptime(t["due_at"], "%Y-%m-%d %H:%M:%S")).astimezone(tz).replace(tzinfo=None)
            items.append({
                "key": f"d{t['thread_id']}", "source": "todo", "id": t["thread_id"], "kind": "task",
                "title": "Message to-do", "start": start, "end": start + timedelta(minutes=30),
                "all_day": False, "color": COLOR_HEX["blue"],
                "link": url_for(core._thread_route_for(g.user), thread_id=t["thread_id"]),
            })

        now = datetime.now(tz).replace(tzinfo=None)
        shown = []
        for item in items:
            # dimmed on screen once it's over; an all-day item after its last day
            item["past"] = item["end"].date() < now.date() if item["all_day"] else item["end"] <= now
            if item["end"].date() >= first and item["start"].date() <= last:
                item["when"] = when_text(item["start"], item["end"], item["all_day"])
                item["time_label"] = "" if item["all_day"] else clock(item["start"])
                shown.append(item)
        shown.sort(key=lambda i: (not i["all_day"], i["start"], i["title"].lower()))
        return shown

    def waiting_invites():
        """Invitations still to be answered, soonest first."""
        out = []
        for ev in my_events():
            if ev["owner_user_id"] == g.user["id"]:
                continue
            mine = dbm.query("SELECT response FROM calendar_attendees WHERE event_id=? AND user_id=?",
                             (ev["id"], g.user["id"]), one=True)
            if not mine or mine["response"] != "invited":
                continue
            upcoming = next((d for d in occurrence_days(ev, today(), today() + timedelta(days=800))), None)
            if not upcoming:
                continue
            start, end = occurrence_times(ev, upcoming, viewer_tz())
            out.append({"url": url_for("calendar_respond", event_id=ev["id"], answer="accepted"),
                        "no_url": url_for("calendar_respond", event_id=ev["id"], answer="declined"),
                        "title": ev["title"], "from": ev["owner_name"], "start": start,
                        "when": when_text(start, end, ev["all_day"])})
        now = datetime.now(viewer_tz()).replace(tzinfo=None)
        for m in core.my_thread_meetings(g.user):
            if m["my_response"] != "invited" or m["status"] != "scheduled":
                continue
            start = pytz.UTC.localize(datetime.strptime(m["starts_at"], "%Y-%m-%d %H:%M:%S")) \
                .astimezone(viewer_tz()).replace(tzinfo=None)
            if start < now:
                continue
            out.append({"url": url_for("thread_meeting_action", meeting_id=m["id"], action="accepted"),
                        "no_url": url_for("thread_meeting_action", meeting_id=m["id"], action="declined"),
                        "title": m["title"], "from": m["organizer_name"], "start": start,
                        "when": when_text(start, start + timedelta(hours=1), False)})
        return sorted(out, key=lambda i: i["start"])

    # ------------------------------------------------------------ the page

    def calendar_page():
        view = request.args.get("view")
        view = view if view in ("month", "week", "day") else "month"
        try:
            anchor = date.fromisoformat(request.args.get("date", ""))
            if not 1990 <= anchor.year <= 2200:
                anchor = today()
        except ValueError:
            anchor = today()
        seven = request.args.get("days") == "7"

        if view == "month":
            first = anchor.replace(day=1)
            last = shift_months(first, 1) - timedelta(days=1)
            grid_first = first - timedelta(days=first.weekday())
            grid_last = last + timedelta(days=6 - last.weekday())
            title = anchor.strftime("%B %Y")
            previous, following = shift_months(anchor, -1), shift_months(anchor, 1)
        elif view == "week":
            grid_first = anchor - timedelta(days=anchor.weekday())
            grid_last = grid_first + timedelta(days=6)
            previous, following = anchor - timedelta(days=7), anchor + timedelta(days=7)
        else:
            grid_first = grid_last = anchor
            title = anchor.strftime("%A, %B %-d, %Y")
            previous, following = anchor - timedelta(days=1), anchor + timedelta(days=1)

        requests_list, is_editor = request_rows()
        items = collect(grid_first, grid_last, requests_list, is_editor)
        days = [grid_first + timedelta(days=n) for n in range((grid_last - grid_first).days + 1)]
        by_day = {d: [] for d in days}
        for item in items:
            d, final = item["start"].date(), item["end"].date()
            # a meeting ending at midnight doesn't spill into the next day
            if not item["all_day"] and item["end"].time() == time() and final > d:
                final -= timedelta(days=1)
            while d <= final:
                if d in by_day:
                    by_day[d].append(item)
                d += timedelta(days=1)

        # Mon–Fri unless asked for seven days, or the weekend has something on it
        weekend_busy = any(by_day[d] for d in days if d.weekday() > 4)
        show_weekend = view == "day" or seven or weekend_busy
        columns = [d for d in days if show_weekend or d.weekday() < 5]
        if view == "week":
            end_day = columns[-1]
            title = (f"{grid_first:%b %-d} – "
                     f"{end_day.strftime('%-d, %Y') if end_day.month == grid_first.month else end_day.strftime('%b %-d, %Y')}")

        grid = []
        if view != "month":
            for d in columns:
                blocks = []
                for item in by_day[d]:
                    if item["all_day"]:
                        continue
                    midnight = datetime.combine(d, time())
                    top = max(0, int((item["start"] - midnight).total_seconds() // 60))
                    bottom = min(1440, int((item["end"] - midnight).total_seconds() // 60))
                    bottom = min(1440, max(bottom, top + 30))
                    blocks.append({"item": item, "top": min(top, 1410), "bottom": bottom})
                grid.append({"day": d, "all_day": [i for i in by_day[d] if i["all_day"]],
                             "blocks": lay_out(blocks)})

        def link(**changes):
            args = {"view": view, "date": anchor.isoformat(), "days": "7" if seven else None}
            args.update(changes)
            return url_for(request.endpoint, **{k: v for k, v in args.items() if v})

        data = {i["key"]: {k: v for k, v in i.items() if k not in ("start", "end")} for i in items}
        tz_name = g.user.get("timezone")
        if tz_name not in core.WORLD_TIMEZONE_CODES:
            tz_name = core.DISPLAY_TIMEZONE_FALLBACK
        now = datetime.now(viewer_tz())
        return render_template(
            "calendar.html", wide=True, view=view, anchor=anchor, today=today(), title=title,
            seven=seven, show_weekend=show_weekend, weekend_busy=weekend_busy,
            weeks=[columns[i:i + (7 if show_weekend else 5)]
                   for i in range(0, len(columns), 7 if show_weekend else 5)],
            columns=columns, by_day=by_day, grid=grid, link=link, previous=previous, following=following,
            waiting=waiting_invites(), requests_list=requests_list, is_editor=is_editor,
            request_time=request_time, clock=clock, long_day=long_day, data=data,
            colors=COLORS, reminders=REMINDERS, providers=PROVIDERS, repeats=REPEATS, my_timezone=tz_name,
            world_timezones=core.world_timezones_for_picker(), scroll_hour=7,
            now_minutes=now.hour * 60 + now.minute,
            rooms=dbm.query("SELECT * FROM meeting_rooms WHERE user_id=? ORDER BY LOWER(label)",
                            (g.user["id"],)),
        )

    @app.route("/app/buyer/schedule")
    @core.role_required("buyer")
    def buyer_schedule():
        return calendar_page()

    @app.route("/app/seller/schedule")
    @core.role_required("seller")
    def seller_schedule():
        return calendar_page()

    @app.route("/app/admin/schedule")
    @core.admin_required
    def admin_schedule():
        return calendar_page()

    # ------------------------------------------------------------ emailed guests

    def public_url(endpoint, **values):
        local = request.host.split(":")[0] in ("localhost", "127.0.0.1")
        return url_for(endpoint, _external=True, _scheme="http" if local else "https", **values)

    def guest_token(event_id, user_id, address):
        """The secret in one guest's links, made the first time they're mailed."""
        column, value = ("user_id", user_id) if user_id else ("email", address)
        row = dbm.query(f"SELECT id, token FROM calendar_attendees WHERE event_id=? AND {column}=?",
                        (event_id, value), one=True)
        if row["token"]:
            return row["token"]
        token = secrets.token_urlsafe(24)
        dbm.execute("UPDATE calendar_attendees SET token=? WHERE id=?", (token, row["id"]))
        return token

    def _photo_bytes(user):
        found = re.match(r"data:(image/(?:png|jpeg|gif|webp));base64,(.+)$",
                         user.get("photo_data_url") or "", re.S)
        if not found:
            return None
        try:
            return found.group(1), base64.b64decode(found.group(2))
        except ValueError:
            return None

    def invited(token):
        """(attendee, event, organizer) for a link, or (None, None, None)."""
        guest = dbm.query("SELECT * FROM calendar_attendees WHERE token=?", (token,), one=True)
        if not guest:
            return None, None, None
        ev = dbm.query("SELECT * FROM calendar_events WHERE id=?", (guest["event_id"],), one=True)
        organizer = dbm.query("SELECT * FROM users WHERE id=?", (ev["owner_user_id"],), one=True)
        return guest, ev, organizer

    @app.route("/invite/<token>", methods=("GET", "POST"))
    def meeting_invite(token):
        """No sign-in: the link itself is the key. Opening it changes nothing,
        because email scanners open links; only the button records an answer."""
        guest, ev, organizer = invited(token)
        if not guest:
            return render_template("invite.html", ev=None), 404
        if request.method == "POST":
            answer = request.form.get("answer")
            if answer not in ("accepted", "declined"):
                abort(400)
            dbm.execute("UPDATE calendar_attendees SET response=? WHERE id=?", (answer, guest["id"]))
            return redirect(url_for("meeting_invite", token=token))
        zone = pytz.timezone(ev["timezone"])
        start, end = occurrence_times(ev, date.fromisoformat(ev["start_date"]), zone)
        when = when_text(start, end, ev["all_day"])
        if not ev["all_day"]:
            when += f" ({zone.localize(start).strftime('%Z')})"
        asked = request.args.get("answer")
        return render_template(
            "invite.html", ev=ev, organizer=organizer, guest=guest, token=token, when=when,
            repeats=repeat_text(ev), links=web_calendar_links(ev),
            provider=PROVIDERS.get(ev["location_type"], ""), photo=bool(_photo_bytes(organizer)),
            asked=asked if asked in ("accepted", "declined") else None)

    @app.route("/invite/<token>/invite.ics")
    def meeting_invite_file(token):
        guest, ev, organizer = invited(token)
        if not guest:
            abort(404)
        skipped = [r["day"] for r in dbm.query(
            "SELECT day FROM calendar_marks WHERE event_id=? AND kind='skip'", (ev["id"],))]
        return Response(build_ics(ev, organizer, skipped), mimetype="text/calendar",
                        headers={"Content-Disposition": "inline; filename=invite.ics"})

    @app.route("/invite/<token>/photo")
    def meeting_invite_photo(token):
        """The organizer's picture; email apps won't show one embedded."""
        guest, ev, organizer = invited(token)
        found = guest and _photo_bytes(organizer)
        if not found:
            abort(404)
        return Response(found[1], mimetype=found[0], headers={"X-Content-Type-Options": "nosniff"})

    # ------------------------------------------------------------ subscribe link

    @app.route("/app/calendar/feed", methods=("POST",))
    @core.login_required
    def calendar_feed_link():
        """This person's private subscribe address, made on first use.
        "reset" swaps it for a new one, which cuts off the old."""
        if g.impersonating:
            return fail("Only the account's owner can get this link.")
        row = dbm.query("SELECT token FROM calendar_feeds WHERE user_id=?", (g.user["id"],), one=True)
        token = row and row["token"]
        if not token or request.form.get("reset"):
            token = secrets.token_urlsafe(24)
            dbm.execute("INSERT INTO calendar_feeds (user_id, token) VALUES (?, ?) "
                        "ON CONFLICT (user_id) DO UPDATE SET token=EXCLUDED.token RETURNING user_id",
                        (g.user["id"], token))
        url = public_url("calendar_feed", token=token)
        return jsonify({"ok": True, "url": url, "webcal": "webcal://" + url.split("://", 1)[1]})

    @app.route("/calendar/feed/<token>.ics")
    def calendar_feed(token):
        """No sign-in, because calendar apps can't: the link is the key.
        Read-only, from three months back to a year and a bit ahead."""
        user = dbm.query("SELECT u.* FROM calendar_feeds f JOIN users u ON u.id = f.user_id "
                         "WHERE f.token=? AND u.account_status='active'", (token,), one=True)
        if not user:
            abort(404)
        g.user = user  # show exactly what this person's own calendar shows
        items = collect(shift_months(today(), -3).replace(day=1), today() + timedelta(days=400), request_rows()[0], False)
        items = [i for i in items if i.get("mine") or i.get("response") != "declined"]
        return Response(feed_file(items, viewer_tz()), mimetype="text/calendar",
                        headers={"Content-Disposition": "inline; filename=buyersforce.ics",
                                 "Cache-Control": "private, no-store"})

    # ------------------------------------------------------------ reminders

    def read_reminder():
        raw = field("reminder", 6)
        return int(raw) if raw.isdigit() and int(raw) in REMINDER_LABELS else None

    @app.route("/app/calendar/<int:event_id>/reminder", methods=("POST",))
    @core.login_required
    def calendar_reminder(event_id):
        """An invitee sets their own reminder; the organizer's is on the form."""
        dbm.execute("UPDATE calendar_attendees SET reminder_minutes=? WHERE event_id=? AND user_id=?",
                    (read_reminder(), event_id, g.user["id"]))
        flash("Reminder saved.", "success")
        return back()

    @app.route("/app/calendar/reminders")
    @core.login_required
    def calendar_reminders():
        """Alarms that are due now. Asked for by every open page."""
        return jsonify({"due": [{k: a[k] for k in ("key", "title", "when", "join_url", "url")}
                                for a in due_alarms()]})

    def due_alarms():
        """g.user's alarms that are due now (also used to email them)."""
        tz = viewer_tz()
        now = datetime.now(tz).replace(tzinfo=None)
        own = {r["event_id"]: r["reminder_minutes"] for r in dbm.query(
            "SELECT event_id, reminder_minutes FROM calendar_attendees "
            "WHERE user_id=? AND response <> 'declined'", (g.user["id"],))}
        due = []
        for ev in my_events():
            mine = ev["owner_user_id"] == g.user["id"]
            lead = ev["reminder_minutes"] if mine else own.get(ev["id"])
            if lead is None:
                continue
            marks = {(r["day"], r["kind"]) for r in dbm.query(
                "SELECT day, kind FROM calendar_marks WHERE event_id=?", (ev["id"],))}
            first = now.date() - timedelta(days=MAX_SPAN_DAYS + 2)
            for day in occurrence_days(ev, first, now.date() + timedelta(days=9)):
                day_text = day.isoformat()
                if (day_text, "skip") in marks or (day_text, "done") in marks:
                    continue
                start, end = occurrence_times(ev, day, tz)
                alarm_from = start.replace(hour=9) if ev["all_day"] else start
                # stays up until the meeting is over (a task, for a day)
                if ev["kind"] == "task":
                    over = alarm_from + timedelta(days=1)
                else:
                    over = end + timedelta(days=1) if ev["all_day"] else end
                if alarm_from - timedelta(minutes=lead) <= now < over:
                    due.append({
                        "key": f"{ev['id']}-{day_text}-{start:%H%M}-{lead}", "title": ev["title"],
                        "when": when_text(start, end, ev["all_day"]),
                        "join_url": ev["join_url"],
                        "url": url_for(schedule_endpoint(g.user), view="day",
                                       date=start.date().isoformat()),
                        "kind": ev["kind"], "now": now, "rings": alarm_from - timedelta(minutes=lead),
                    })
        return due

    # ------------------------------------------------------------ saving

    def fail(message):
        return jsonify({"ok": False, "message": message})

    def parse_day(name):
        try:
            d = date.fromisoformat(field(name, 10))
        except ValueError:
            return None
        return d if 1990 <= d.year <= 2200 else None

    def parse_clock(name):
        try:
            return time.fromisoformat(field(name, 5))
        except ValueError:
            return None

    def parse_event(kind):
        """(column values, error)"""
        title = field("title", 150)
        if not title:
            return None, "Give it a title."
        all_day = 1 if request.form.get("all_day") else 0
        zone = field("timezone", 60)
        if zone not in core.WORLD_TIMEZONE_CODES:
            return None, "Pick a time zone."
        start = parse_day("start_date")
        end = parse_day("end_date") if kind == "meeting" else start
        if not start or not end:
            return None, "Pick a date."
        start_time = end_time = None
        if not all_day:
            start_time = parse_clock("start_time")
            end_time = parse_clock("end_time") if kind == "meeting" else None
            if start_time is None or (kind == "meeting" and end_time is None):
                return None, "Pick a time, or tick \"All day\"."
            if kind == "task":
                finish = datetime.combine(start, start_time) + timedelta(minutes=30)
                end, end_time = finish.date(), finish.time()
            if datetime.combine(end, end_time) <= datetime.combine(start, start_time):
                return None, "The end has to be after the start."
        elif end < start:
            return None, "The end date can't be before the start date."
        if (end - start).days > MAX_SPAN_DAYS:
            return None, f"One entry can't run longer than {MAX_SPAN_DAYS} days. Use \"Repeats\" instead."

        repeat = field("repeat", 20) or "none"
        if repeat not in REPEATS:
            return None, "Pick how often it repeats."
        interval, days, until, count = 1, "", None, None
        if repeat != "none":
            every = field("repeat_interval", 3) or "1"
            if not every.isdigit() or not 1 <= int(every) <= 99:
                return None, "\"Every\" needs a number from 1 to 99."
            interval = 1 if repeat == "weekdays" else int(every)
            if repeat == "weekly":
                days = ",".join(sorted({d for d in request.form.getlist("repeat_days")
                                        if d in "0123456"} | {str(start.weekday())}))
            ends = field("repeat_ends", 10)
            if ends == "on":
                last = parse_day("repeat_until")
                if not last or last < start:
                    return None, "The repeat has to end on or after the first date."
                until = last.isoformat()
            elif ends == "after":
                times = field("repeat_count", 4)
                if not times.isdigit() or not 1 <= int(times) <= 500:
                    return None, "Enter how many times it repeats (1 to 500)."
                count = int(times)

        color = field("color", 20)
        values = {
            "title": title, "description": field("description", 4000), "start_date": start.isoformat(),
            "start_time": start_time.strftime("%H:%M") if start_time else None,
            "end_date": end.isoformat(), "end_time": end_time.strftime("%H:%M") if end_time else None,
            "timezone": zone, "all_day": all_day, "repeat": repeat, "repeat_interval": interval,
            "repeat_days": days, "repeat_until": until, "repeat_count": count,
            "color": color if color in COLOR_HEX else COLORS[0][0],
            "reminder_minutes": read_reminder(),
            "location_type": "place", "location": "", "invite_text": "", "join_url": "",
        }
        if kind == "meeting":
            where = field("location_type", 20)
            if where in PROVIDERS:
                invite = field("invite_text", 3000)
                found = URL_RE.search(invite)
                values.update(location_type=where, invite_text=invite,
                              join_url=found.group(0).rstrip(".,;)>")[:500] if found else "")
            else:
                values["location"] = field("location", 300)
        return values, None

    def email_guests(ev, guests, note, skipped=(), cancel=False, one_day=None):
        """Mails each guest (note: 'invite', 'update' or 'cancel'). Returns
        (sent, total)."""
        sent = total = 0
        zone = pytz.timezone(ev["timezone"])
        start, end = occurrence_times(ev, date.fromisoformat(one_day or ev["start_date"]), zone)
        when = when_text(start, end, ev["all_day"])
        if not ev["all_day"]:
            when += f" ({zone.localize(start).strftime('%Z')})"
        if repeat_text(ev) and not one_day:
            when += f"\nRepeats: {repeat_text(ev)}"
        ics = None if one_day else build_ics(ev, g.user, skipped, cancel=cancel)
        photo = bool(_photo_bytes(g.user))
        for user_id, address in guests:
            member = None
            if user_id:
                member = dbm.query("SELECT * FROM users WHERE id=?", (user_id,), one=True)
                if not member or not core._can_message(g.user, member):
                    continue
                address = member["email"]
            total += 1
            links = None
            if not cancel:
                token = guest_token(ev["id"], user_id, None if user_id else address)
                page = public_url("meeting_invite", token=token)
                links = {"page": page, "accept": page + "?answer=accepted",
                         "decline": page + "?answer=declined",
                         "ics": public_url("meeting_invite_file", token=token),
                         "photo": public_url("meeting_invite_photo", token=token) if photo else None}
                if ev["repeat"] == "none":
                    links.update(web_calendar_links(ev))
                else:  # Outlook's web link can't carry a repeat
                    links["google"] = web_calendar_links(ev)["google"]
            # held addresses count as sent, so the organizer can't tell
            sent += 1 if (not user_id and core.held_from(g.user, address)) or emailer.send_calendar_invite(
                address, g.user, ev["title"], when, note,
                where=ev["join_url"] or ev["location"] or PROVIDERS.get(ev["location_type"], ""),
                details="\n\n".join(x for x in (ev["description"], ev["invite_text"]) if x),
                links=links, ics=ics) else 0
        return sent, total

    def own_event(event_id):
        ev = dbm.query("SELECT * FROM calendar_events WHERE id=? AND owner_user_id=?",
                       (event_id, g.user["id"]), one=True)
        if not ev:
            abort(404)
        return ev

    def attendee_rows(event_id):
        return dbm.query("SELECT * FROM calendar_attendees WHERE event_id=? ORDER BY id", (event_id,))

    def skipped_days(event_id):
        return [r["day"] for r in dbm.query(
            "SELECT day FROM calendar_marks WHERE event_id=? AND kind='skip'", (event_id,))]

    @app.route("/app/calendar/save", methods=("POST",))
    @core.login_required
    def calendar_save():
        event_id = field("id", 12)
        old = own_event(int(event_id)) if event_id.isdigit() else None
        kind = old["kind"] if old else ("task" if field("kind") == "task" else "meeting")
        values, error = parse_event(kind)
        if error:
            return fail(error)
        existing = attendee_rows(old["id"]) if old else []
        guests = []
        if kind == "meeting":
            guests, error = parse_guests(existing)
            if error:
                return fail(error)

        columns = list(values)
        time_keys = ("start_date", "start_time", "end_date", "end_time", "timezone", "all_day", "repeat",
                     "repeat_interval", "repeat_days", "repeat_until", "repeat_count")
        moved = bool(old) and any(old[k] != values[k] for k in time_keys)
        if old:
            dbm.execute(
                f"UPDATE calendar_events SET {', '.join(c + '=?' for c in columns)}, "
                "sequence=sequence+1 WHERE id=?",
                tuple(values[c] for c in columns) + (old["id"],))
            event_id = old["id"]
            if moved:
                dbm.execute("DELETE FROM calendar_marks WHERE event_id=?", (event_id,))
        else:
            event_id = dbm.execute(
                f"INSERT INTO calendar_events (owner_user_id, kind, {', '.join(columns)}) "
                f"VALUES (?, ?, {', '.join('?' * len(columns))})",
                (g.user["id"], kind) + tuple(values[c] for c in columns))

        # keep each guest's answer unless the time changed
        answers = {(r["user_id"], r["email"]): r["response"] for r in existing}
        reminders = {(r["user_id"], r["email"]): r["reminder_minutes"] for r in existing}
        tokens = {(r["user_id"], r["email"]): r["token"] for r in existing}
        dbm.execute("DELETE FROM calendar_attendees WHERE event_id=?", (event_id,))
        for user_id, address in guests:
            answer = "invited" if moved else answers.get((user_id, address), "invited")
            dbm.execute(
                "INSERT INTO calendar_attendees (event_id, user_id, email, response, reminder_minutes, token) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (event_id, user_id, address, answer,
                 reminders.get((user_id, address), values["reminder_minutes"]),
                 tokens.get((user_id, address))))

        message = f"{'Task' if kind == 'task' else 'Meeting'} saved."
        if guests and request.form.get("send_email"):
            ev = dbm.query("SELECT * FROM calendar_events WHERE id=?", (event_id,), one=True)
            sent, total = email_guests(ev, guests, "update" if old and ev["emailed"] else "invite",
                                       skipped_days(event_id))
            if sent:
                dbm.execute("UPDATE calendar_events SET emailed=1 WHERE id=?", (event_id,))
            message += (f" Invitation emailed to {sent} of {total}." if total else "")
        flash(message, "success")
        view = field("view", 5)
        return jsonify({"ok": True, "url": url_for(
            schedule_endpoint(g.user), view=view if view in ("month", "week", "day") else "month",
            date=values["start_date"], days="7" if field("days") == "7" else None)})

    @app.route("/app/calendar/<int:event_id>/delete", methods=("POST",))
    @core.login_required
    def calendar_delete(event_id):
        ev = own_event(event_id)
        day = field("day", 10)
        one = field("scope") == "one" and ev["repeat"] != "none" and parse_day("day")
        guests = [(r["user_id"], r["email"]) for r in attendee_rows(event_id)]
        if ev["emailed"] and guests:
            email_guests(ev, guests, "cancel", skipped_days(event_id), cancel=True,
                         one_day=day if one else None)
        if one:
            dbm.execute("DELETE FROM calendar_marks WHERE event_id=? AND day=? AND kind='skip'",
                        (event_id, day))
            dbm.execute("INSERT INTO calendar_marks (event_id, day, kind) VALUES (?, ?, 'skip') "
                        "RETURNING event_id", (event_id, day))
            flash("That date was removed.", "success")
        else:
            dbm.execute("DELETE FROM calendar_events WHERE id=?", (event_id,))
            flash(f"{'Task' if ev['kind'] == 'task' else 'Meeting'} deleted.", "success")
        return back()

    @app.route("/app/calendar/<int:event_id>/done", methods=("POST",))
    @core.login_required
    def calendar_done(event_id):
        ev = own_event(event_id)
        if ev["kind"] != "task" or not parse_day("day"):
            abort(400)
        day = field("day", 10)
        was = dbm.query("SELECT 1 FROM calendar_marks WHERE event_id=? AND day=? AND kind='done'",
                        (event_id, day), one=True)
        if was:
            dbm.execute("DELETE FROM calendar_marks WHERE event_id=? AND day=? AND kind='done'",
                        (event_id, day))
        else:
            dbm.execute("INSERT INTO calendar_marks (event_id, day, kind) VALUES (?, ?, 'done') "
                        "RETURNING event_id", (event_id, day))
        return back()

    @app.route("/app/calendar/<int:event_id>/<any(accepted, declined):answer>", methods=("POST",))
    @core.login_required
    def calendar_respond(event_id, answer):
        row = dbm.query("SELECT * FROM calendar_attendees WHERE event_id=? AND user_id=?",
                        (event_id, g.user["id"]), one=True)
        if not row:
            abort(404)
        dbm.execute("UPDATE calendar_attendees SET response=? WHERE id=?", (answer, row["id"]))
        flash(f"Meeting {answer}.", "success")
        return back()

    @app.route("/app/calendar/rooms", methods=("POST",))
    @core.login_required
    def calendar_room_add():
        """Saves one of this person's own meeting links to their pick list."""
        provider = field("provider", 20)
        details = field("details", 3000)
        if provider not in PROVIDERS:
            return fail("Choose Google Meet, Teams or Zoom first.")
        if not URL_RE.search(details):
            return fail("Paste a link that starts with https://")
        label = field("label", 60) or f"My {PROVIDERS[provider]} link"
        room_id = dbm.execute(
            "INSERT INTO meeting_rooms (user_id, provider, label, details) VALUES (?, ?, ?, ?)",
            (g.user["id"], provider, label, details))
        return jsonify({"ok": True, "room": {"id": room_id, "user_id": g.user["id"],
                                             "provider": provider, "label": label, "details": details}})

    @app.route("/app/calendar/rooms/<int:room_id>/delete", methods=("POST",))
    @core.login_required
    def calendar_room_delete(room_id):
        dbm.execute("DELETE FROM meeting_rooms WHERE id=? AND user_id=?", (room_id, g.user["id"]))
        return jsonify({"ok": True})

    return due_alarms
