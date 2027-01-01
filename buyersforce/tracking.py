"""Buyer "Manage" (vendors under contract), seller "Deals" and seller
"My Network" pages.

Every record is private to the person who added it, plus any coworkers (same
company email domain, same role) they share it with. register() is called
from app.py and borrows its login, messaging and formatting helpers.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import abort, flash, g, redirect, render_template, request, url_for

import db as dbm

DEAL_STAGES = ["Lead", "Qualify", "Discovery", "Evaluation", "Proposal", "Negotiate", "Closed Won", "Closed Lost"]
WON_STAGE, LOST_STAGE = "Closed Won", "Closed Lost"
# plain "Closed": deals closed before won and lost were told apart
CLOSED_STAGES = (WON_STAGE, LOST_STAGE, "Closed")
REMINDER_CHOICES = [30, 60, 90]

# kind -> (table, share table, key column)
KINDS = {
    "record": ("vendor_records", "vendor_record_shares", "record_id"),
    "deal": ("deals", "deal_shares", "deal_id"),
    "account": ("seller_accounts", "seller_account_shares", "account_id"),
}
ROLES = {"record": "buyer", "deal": "seller", "account": "seller"}
# tab -> (seller_accounts.kind, heading, singular)
ACCOUNT_TABS = {
    "customers": ("customer", "Customers", "customer"),
    "channel": ("channel", "Channel Partners", "channel partner"),
    "alliance": ("alliance", "Alliance Partners", "alliance partner"),
}
# buyer Manage tab -> (vendor_records.kind, heading, singular)
RECORD_TABS = {
    "vendors": ("vendor", "My Vendors", "vendor"),
    "channel": ("channel", "Channel Partners", "channel partner"),
    "alliance": ("alliance", "Alliance Partners", "alliance partner"),
}
PARTNER_FIELDS = (("website", 300), ("phone", 40), ("address", 200), ("city", 100),
                  ("state", 100), ("postal_code", 20), ("country", 100))
INVITE_AGAIN_DAYS = 7
INVITES_PER_DAY = 25


def money(value):
    if value is None:
        return "—"
    return f"${value:,.0f}" if value == int(value) else f"${value:,.2f}"


def day(value):
    if not value:
        return "—"
    d = date.fromisoformat(value)
    return f"{d:%b} {d.day}, {d.year}"


def register(app, core):
    app.jinja_env.filters["money"] = money
    app.jinja_env.filters["day"] = day

    def today():
        return datetime.now(core._display_timezone()).date()

    def field(name, limit=200):
        return request.form.get(name, "").strip()[:limit]

    def form_money(name):
        """(amount or None, ok)"""
        raw = field(name, 30).replace("$", "").replace(",", "")
        if not raw:
            return None, True
        try:
            amount = Decimal(raw)
        except InvalidOperation:
            return None, False
        if not amount.is_finite() or amount < 0 or amount >= Decimal("1e12"):
            return None, False
        return amount.quantize(Decimal("0.01")), True

    def form_date(name):
        """(YYYY-MM-DD or None, ok)"""
        raw = field(name, 10)
        if not raw:
            return None, True
        try:
            d = date.fromisoformat(raw)
        except ValueError:
            return None, False
        return (d.isoformat(), True) if 1990 <= d.year <= 2200 else (None, False)

    def form_reminder():
        raw = field("reminder_days", 10)
        if raw == "custom":
            raw = field("reminder_custom", 10)
        return int(raw) if raw.isdigit() and 1 <= int(raw) <= 730 else 90

    # ---- who can see what -------------------------------------------------

    def coworkers():
        rows = dbm.query(
            "SELECT * FROM users WHERE role=? AND id<>? AND account_status='active' ORDER BY name",
            (g.user["role"], g.user["id"]),
        )
        return [u for u in rows if core._is_coworker(u, g.user)]

    def visible(kind, user, archived=None):
        table, shares, key = KINDS[kind]
        rows = dbm.query(
            f"SELECT t.*, u.name owner_name, u.email owner_email, u.role owner_role "
            f"FROM {table} t JOIN users u ON u.id = t.owner_user_id "
            f"WHERE t.owner_user_id=? OR EXISTS "
            f"(SELECT 1 FROM {shares} s WHERE s.{key}=t.id AND s.user_id=?)",
            (user["id"], user["id"]),
        )
        return [
            r for r in rows
            if r["owner_role"] == user["role"]
            and (r["owner_user_id"] == user["id"]
                 or core._is_coworker({"email": r["owner_email"], "role": r["owner_role"]}, user))
            and (archived is None or bool(r["archived"]) == archived)
        ]

    def load(kind, item_id):
        for row in visible(kind, g.user):
            if row["id"] == item_id:
                return row
        abort(404)

    # ---- contacts and messaging -------------------------------------------

    def existing_thread(other=None, email=None):
        """A conversation the viewer already has with this person, if any."""
        me = g.user["id"]
        thread = None
        if other and {g.user["role"], other["role"]} == {"buyer", "seller"}:
            buyer, seller = (g.user, other) if g.user["role"] == "buyer" else (other, g.user)
            vendor = core.seller_company_vendor(seller)
            if vendor:
                thread = dbm.query(
                    "SELECT id FROM threads WHERE type='vendor' AND buyer_user_id=? AND vendor_id=?",
                    (buyer["id"], vendor["id"]), one=True,
                )
        elif other:
            lo, hi = sorted((me, other["id"]))
            thread = dbm.query(
                "SELECT id FROM threads WHERE type='direct' AND participant_a_id=? "
                "AND participant_b_id=? AND subject=''", (lo, hi), one=True,
            )
        elif email:
            thread = dbm.query(
                "SELECT id FROM threads WHERE type='direct' AND participant_a_id=? "
                "AND participant_b_id IS NULL AND LOWER(external_email)=LOWER(?)", (me, email), one=True,
            )
        if thread and thread["id"] in core.visible_thread_ids(g.user):
            return thread["id"]
        return None

    def contacts_for(kind, item_id):
        key = KINDS[kind][2]
        rows = dbm.query(
            f"SELECT * FROM tracked_contacts WHERE {key}=? ORDER BY side DESC, id", (item_id,)
        )
        out = []
        connected = core.connected_buyer_ids(g.user) if g.user["role"] == "seller" else None
        for c in rows:
            person = None
            if c["user_id"]:
                person = dbm.query("SELECT * FROM users WHERE id=?", (c["user_id"],), one=True)
                if connected is not None and person["role"] == "buyer" and person["id"] not in connected:
                    continue
                c = {**c, "name": person["name"], "title": person["title"] or "",
                     "email": person["email"], "phone": person["phone"] or ""}
            message_url = thread_url = None
            blocked_reason = ""
            lookup = person or (c["email"] and dbm.query(
                "SELECT * FROM users WHERE LOWER(email)=LOWER(?)", (c["email"],), one=True))
            hidden = bool(connected is not None and lookup and lookup["role"] == "buyer"
                          and lookup["id"] not in connected)
            # A seller gets the same "Invite" for someone with no account as
            # for a buyer who hasn't connected, so neither can be told apart.
            stranger = (g.user["role"] == "seller" and c["side"] == "theirs"
                        and (not lookup or hidden))
            if (person and person["id"] == g.user["id"]) or (not lookup and not c["email"]) or hidden:
                pass
            elif lookup and not core._can_message(g.user, lookup):
                blocked_reason = "Can't be messaged"
            elif (lookup and g.user["role"] == "seller" and lookup["role"] == "buyer"
                  and not core.seller_vendor(g.user) and not existing_thread(other=lookup)):
                blocked_reason = "Only your company's listing admin can message buyers"
            else:
                thread_id = existing_thread(other=lookup or None, email=c["email"])
                if thread_id:
                    thread_url = url_for(core._thread_route_for(g.user), thread_id=thread_id)
                elif stranger:
                    pass
                elif lookup:
                    message_url = url_for("messages_new", to=lookup["id"])
                else:
                    message_url = url_for("messages_new", email=c["email"].lower())
            invited = None
            if stranger and c["email"]:
                last = last_invite(c["email"])
                invited = last[:10] if last else None
            out.append({**c, "stranger": stranger, "invited": invited,
                        "on_bf": bool(lookup) and not hidden, "message_url": message_url,
                        "thread_url": thread_url, "blocked_reason": blocked_reason})
        return out

    def last_invite(email):
        """When anyone at the viewer's company last invited this address."""
        row = dbm.query(
            "SELECT MAX(i.sent_at) sent_at FROM seller_invites i JOIN users u ON u.id = i.seller_user_id "
            "WHERE LOWER(TRIM(u.company))=LOWER(TRIM(?)) AND i.email=LOWER(?)",
            (g.user["company"], email.strip()), one=True)
        return row["sent_at"] if row else None

    def invite_to_join(email, partner=False):
        """Email a sign-up invitation. It connects nobody: the buyer still
        decides that. Says nothing about whether the address has an account."""
        email = email.strip().lower()
        now = datetime.utcnow()
        stamp = "%Y-%m-%d %H:%M:%S"
        last = last_invite(email)
        if "@" not in email:
            return flash("Add an email address for this contact first.", "error")
        if last and last > (now - timedelta(days=INVITE_AGAIN_DAYS)).strftime(stamp):
            return flash(f"{email} was already invited on {day(last[:10])}. "
                         f"You can send another after {INVITE_AGAIN_DAYS} days.", "error")
        today_count = dbm.query(
            "SELECT COUNT(*) c FROM seller_invites WHERE seller_user_id=? AND sent_at>?",
            (g.user["id"], (now - timedelta(days=1)).strftime(stamp)), one=True)["c"]
        if today_count >= INVITES_PER_DAY:
            return flash(f"You've sent {INVITES_PER_DAY} invitations today. Try again tomorrow.", "error")
        account = dbm.query("SELECT id, role FROM users WHERE LOWER(email)=?", (email,), one=True)
        blocked = bool(account and account["role"] == "buyer"
                       and core.is_message_blocked(account["id"], g.user))
        if not blocked and not core.emailer.send_join_invite(
                email, g.user, url_for("signup", _external=True), partner):
            return flash(f"We couldn't send the email to {email}. Email sending may not be set up.", "error")
        dbm.execute("INSERT INTO seller_invites (seller_user_id, email, sent_at) VALUES (?, ?, ?)",
                    (g.user["id"], email, now.strftime(stamp)))
        flash(f"Invitation sent to {email}. If they've chosen not to hear from your company, "
              "it won't reach them.", "success")

    def same(a, b):
        return (a or "").strip().lower() == (b or "").strip().lower()

    def connected_buyers():
        """The only buyers a seller may name (see connected_buyer_ids)."""
        ids = sorted(core.connected_buyer_ids(g.user))
        if not ids:
            return []
        return dbm.query(
            f"SELECT * FROM users WHERE account_status='active' AND id IN ({','.join('?' * len(ids))}) "
            "ORDER BY company, name", tuple(ids),
        )

    def customer_companies():
        names = {}
        for b in connected_buyers():
            names.setdefault(b["company"].strip().lower(), b["company"].strip())
        return sorted(names.values(), key=str.lower)

    def vendor_sellers():
        """Sellers on BuyersForce, each tagged with their vendor's name."""
        return dbm.query(
            "SELECT u.*, v.company_name vendor_name FROM users u JOIN vendors v "
            "ON v.status='active' AND (u.id=v.seller_user_id "
            "OR LOWER(TRIM(u.company))=LOWER(TRIM(v.company_name))) "
            "WHERE u.role='seller' AND u.account_status='active' ORDER BY u.name"
        )

    def pickable(kind, item):
        """BuyersForce accounts that can be attached as contacts."""
        if kind == "record":
            found = dbm.query(
                "SELECT u.* FROM contacts c JOIN users u ON u.id = c.contact_user_id "
                "WHERE c.owner_user_id=? AND u.role='seller' AND u.account_status='active'", (g.user["id"],))
            found += [u for u in vendor_sellers() if same(u["vendor_name"], item["vendor_name"])]
        elif kind == "deal":
            found = [b for b in connected_buyers() if same(b["company"], item["customer_company"])]
        elif item["kind"] == "customer":
            found = [b for b in connected_buyers() if same(b["company"], item["company_name"])]
        else:
            found = [u for u in vendor_sellers() if same(u["vendor_name"], item["company_name"])]
        people = {u["id"]: u for u in found + coworkers()}
        return sorted(people.values(), key=lambda u: (u["role"] == g.user["role"], u["name"].lower()))

    def shared_with(kind, item_id):
        _, shares, key = KINDS[kind]
        return dbm.query(
            f"SELECT u.id, u.name FROM {shares} s JOIN users u ON u.id=s.user_id "
            f"WHERE s.{key}=? ORDER BY u.name", (item_id,),
        )

    def detail_url(kind, item_id):
        endpoint = {"record": "buyer_manage_record", "deal": "seller_deal", "account": "seller_customer"}
        return url_for(endpoint[kind], item_id=item_id)

    def people_context(kind, item):
        shared = shared_with(kind, item["id"])
        ids = {s["id"] for s in shared}
        return {
            "kind": kind,
            "item": item,
            "contacts": contacts_for(kind, item["id"]),
            "pickable": pickable(kind, item),
            "shared": shared,
            "can_share_with": [u for u in coworkers() if u["id"] not in ids],
            "is_owner": item["owner_user_id"] == g.user["id"],
        }

    def add_person(kind, item, user_id):
        key = KINDS[kind][2]
        person = next((u for u in pickable(kind, item) if u["id"] == user_id), None)
        if not person:
            return False
        side = "ours" if person["role"] == g.user["role"] else "theirs"
        if not dbm.query(f"SELECT 1 FROM tracked_contacts WHERE {key}=? AND user_id=?",
                         (item["id"], user_id), one=True):
            dbm.execute(f"INSERT INTO tracked_contacts ({key}, side, user_id) VALUES (?, ?, ?)",
                        (item["id"], side, user_id))
        return True

    def add_typed(kind, item, name, title, phone, email, side="theirs"):
        key = KINDS[kind][2]
        dbm.execute(
            f"INSERT INTO tracked_contacts ({key}, side, name, title, phone, email) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (item["id"], side, name[:120], title[:120], phone[:40], email[:200]),
        )

    def add_contacts_from_form(kind, item):
        """Add every contact in the posted form. False if any was refused."""
        ok, added = True, 0
        for raw in request.form.getlist("contact_user_id"):
            if raw.isdigit():
                if add_person(kind, item, int(raw)):
                    added += 1
                else:
                    ok = False
        side = "ours" if request.form.get("side") == "ours" else "theirs"
        columns = [request.form.getlist(f"contact_{n}") for n in ("name", "title", "phone", "email")]
        for i, name in enumerate(columns[0]):
            values = [c[i].strip() if i < len(c) else "" for c in columns]
            if values[0]:
                add_typed(kind, item, *values, side=side)
                added += 1
        return ok and added > 0

    def share_from_form(kind, item_id):
        _, shares, key = KINDS[kind]
        allowed = {u["id"] for u in coworkers()}
        for raw in request.form.getlist("share_with"):
            if raw.isdigit() and int(raw) in allowed:
                dbm.execute(f"INSERT INTO {shares} ({key}, user_id) VALUES (?, ?) "
                            "ON CONFLICT DO NOTHING RETURNING user_id", (item_id, int(raw)))

    def company_domain():
        """The viewer's work email domain, or "" for a personal address."""
        domain = core._email_domain(g.user["email"])
        return "" if domain in core.PERSONAL_EMAIL_DOMAINS else domain

    @app.route("/app/invite-coworker", methods=("POST",))
    @core.login_required
    def invite_coworker():
        email = field("email", 200).lower()
        back = core._safe_redirect_target(request.form.get("next"), url_for("account"))
        domain = company_domain()
        if not domain or core._email_domain(email) != domain or "@" not in email:
            flash(f"Enter a coworker's work email ending in @{domain}." if domain else
                  "Coworker invites need a work email address on your own account.", "error")
        elif dbm.query("SELECT 1 FROM users WHERE LOWER(email)=?", (email,), one=True):
            flash(f"{email} already has a BuyersForce account. If they aren't in your list, "
                  "their account is a different role or not yet approved.", "error")
        elif core.emailer.send_message_notification(
                email, g.user, "Please join me on BuyersForce so we can work on this together.",
                url_for("signup", _external=True)):
            flash(f"Invitation emailed to {email}. They'll appear in your coworker list once approved.", "success")
        else:
            flash(f"We couldn't send the email to {email}. Email sending may not be set up.", "error")
        return redirect(back)

    def buyer_vendor_connect(vendor_id):
        """"Invite vendor to evaluation": the one thing that makes a lead."""
        vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
        if not vendor:
            abort(404)
        nxt = field("next")
        back = redirect(nxt if nxt.startswith("/app/buyer/evaluations/")
                        else url_for("buyer_vendor", vendor_id=vendor_id))
        key = (g.user["id"], vendor_id)
        if request.form.get("withdraw"):
            dbm.execute("DELETE FROM vendor_connections WHERE buyer_user_id=? AND vendor_id=?", key)
            dbm.execute("DELETE FROM lead_acceptances WHERE buyer_user_id=? AND vendor_id=?", key)
            flash("Invitation withdrawn. If you've messaged or met with them they can still see your "
                  "name; use Account > Blocked vendors to cut that off.", "success")
            return back
        has_account = core.vendor_has_account(vendor)
        email = field("vendor_email").lower()
        if not has_account and "@" not in email:
            flash(f"Enter an email address for someone at {vendor['company_name']}.", "error")
            return back
        note = field("note", 1000)
        added = dbm.execute(
            "INSERT INTO vendor_connections (buyer_user_id, vendor_id, note) VALUES (?, ?, ?) "
            "ON CONFLICT DO NOTHING RETURNING vendor_id", (*key, note))
        if not added:
            flash("You've already invited them.", "error")
            return back
        thread = core.vendor_thread_for_outreach(g.user["id"], vendor)
        message = note or (f"We'd like {vendor['company_name']} to take part in an evaluation "
                           "for consideration as a vendor.")
        core._insert_thread_message(thread["id"], g.user["id"], f"{core.INVITATION_PREFIX} {message}", None)
        core.log_activity(g.user["id"], f"invited {vendor['company_name']} to an evaluation")
        flash(f"Invitation sent. {vendor['company_name']} can see your contact details.", "success")
        if not has_account:
            core._email_vendor(email, vendor, message, invitation=True)
        return back

    app.add_url_rule("/app/buyer/vendor/<int:vendor_id>/connect", "buyer_vendor_connect",
                     core.role_required("buyer")(buyer_vendor_connect), methods=("POST",))

    app.extensions["my_deal_ids"] = lambda user: {d["id"] for d in visible("deal", user)}

    def accept_lead(buyer_id):
        """Turn a buyer's reach-out into a deal in the Lead stage."""
        vendor = core.seller_company_vendor(g.user)
        lead = next((l for l in core.seller_lead_list(g.user) if l["id"] == buyer_id), None)
        if not vendor or not lead:
            abort(404)
        if lead["accepted"]:
            flash(f"{lead['accepted']['accepted_by_name']} already accepted this lead.", "error")
            return redirect(url_for("seller_leads"))
        deal_id = dbm.execute(
            "INSERT INTO deals (owner_user_id, name, customer_company, stage, notes) "
            "VALUES (?, ?, ?, ?, ?)",
            (g.user["id"], f"New opportunity: {lead['name']}", lead["company"], DEAL_STAGES[0], lead["note"]),
        )
        add_person("deal", load("deal", deal_id), buyer_id)
        thread = core.get_or_create_vendor_thread(buyer_id, vendor["id"])
        dbm.execute("INSERT INTO thread_participants (thread_id, user_id) VALUES (?, ?) "
                    "ON CONFLICT DO NOTHING RETURNING user_id", (thread["id"], g.user["id"]))
        dbm.execute(
            "INSERT INTO lead_acceptances (buyer_user_id, vendor_id, accepted_by, deal_id) "
            "VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING RETURNING deal_id",
            (buyer_id, vendor["id"], g.user["id"], deal_id),
        )
        flash("Lead accepted. It's now a deal in your pipeline.", "success")
        return redirect(url_for("seller_deal", item_id=deal_id))

    app.add_url_rule("/app/seller/leads/<int:buyer_id>/accept", "accept_lead",
                     core.role_required("seller")(accept_lead), methods=("POST",))

    def vendor_connection(vendor):
        invite = dbm.query(
            "SELECT note FROM vendor_connections WHERE buyer_user_id=? AND vendor_id=?",
            (g.user["id"], vendor["id"]), one=True)
        return {
            "has_account": core.vendor_has_account(vendor),
            "invited": bool(invite),
            "note": invite["note"] if invite else "",
        }

    app.jinja_env.globals["vendor_connection"] = vendor_connection
    app.jinja_env.globals["company_domain"] = company_domain

    # ---- routes shared by both kinds --------------------------------------

    def tracked_action(kind, item_id, action):
        if g.user["role"] != ROLES[kind]:
            abort(403)
        item = load(kind, item_id)
        table, shares, key = KINDS[kind]
        is_owner = item["owner_user_id"] == g.user["id"]
        if action == "add-contact":
            if not add_contacts_from_form(kind, item):
                flash("Pick a BuyersForce person or type a name.", "error")
        elif action == "invite" and kind != "record":
            contact_id = request.form.get("contact_id", type=int)
            contact = next((c for c in contacts_for(kind, item_id) if c["id"] == contact_id), None)
            if not contact or not contact["stranger"]:
                abort(404)
            invite_to_join(contact["email"], kind == "account" and item["kind"] != "customer")
        elif action == "edit-contact":
            # Only typed-in people: a BuyersForce account's details are its own.
            name = field("contact_name", 120)
            if not name:
                flash("Enter the contact's name.", "error")
            else:
                dbm.execute(
                    f"UPDATE tracked_contacts SET name=?, title=?, phone=?, email=?, side=? "
                    f"WHERE id=? AND {key}=? AND user_id IS NULL",
                    (name, field("contact_title", 120), field("contact_phone", 40),
                     field("contact_email", 200), "ours" if field("side") == "ours" else "theirs",
                     request.form.get("contact_id", type=int), item_id))
                flash("Contact saved.", "success")
        elif action == "remove-contact":
            dbm.execute(f"DELETE FROM tracked_contacts WHERE id=? AND {key}=?",
                        (request.form.get("contact_id", type=int), item_id))
        elif action == "share" and is_owner:
            user_id = request.form.get("user_id", type=int)
            if user_id not in {u["id"] for u in coworkers()}:
                abort(403)
            dbm.execute(f"INSERT INTO {shares} ({key}, user_id) VALUES (?, ?) "
                        "ON CONFLICT DO NOTHING RETURNING user_id", (item_id, user_id))
        elif action == "unshare" and is_owner:
            dbm.execute(f"DELETE FROM {shares} WHERE {key}=? AND user_id=?",
                        (item_id, request.form.get("user_id", type=int)))
        elif action in ("archive", "restore"):
            dbm.execute(f"UPDATE {table} SET archived=? WHERE id=?",
                        (1 if action == "archive" else 0, item_id))
            flash("Archived." if action == "archive" else "Restored.", "success")
        elif action == "delete" and is_owner:
            dbm.execute(f"DELETE FROM {table} WHERE id=?", (item_id,))
            flash("Deleted.", "success")
            if kind == "account":
                return redirect(url_for("seller_customers", tab=tab_for(item["kind"])))
            if kind == "record":
                return redirect(url_for("buyer_manage", tab=record_tab(item["kind"])))
            return redirect(url_for("seller_deals"))
        else:
            abort(403)
        return redirect(core._safe_redirect_target(request.form.get("next"), detail_url(kind, item_id)))

    app.add_url_rule(
        "/app/tracked/<any(record, deal, account):kind>/<int:item_id>/<action>",
        "tracked_action", core.login_required(tracked_action), methods=("POST",),
    )

    # ---- buyer: Manage ----------------------------------------------------

    def with_terms(record, table="vendor_terms", key="record_id"):
        terms = dbm.query(
            f"SELECT * FROM {table} WHERE {key}=? ORDER BY start_date DESC, id DESC",
            (record["id"],),
        )
        now = today().isoformat()
        started = [t for t in terms if t["start_date"] <= now]
        current = started[0] if started else (terms[-1] if terms else None)
        upcoming = [t for t in terms if current and t["start_date"] > current["start_date"]]
        expires = max((t["end_date"] for t in terms), default=None)
        days_left = (date.fromisoformat(expires) - today()).days if expires else None
        alert = (not record["archived"] and days_left is not None
                 and days_left <= record["reminder_days"])
        return {**record, "terms": terms, "current": current,
                "next_term": upcoming[-1] if upcoming else None,
                "expires": expires, "days_left": days_left, "alert": alert}

    def current_vendor_ids():
        """Directory vendors this buyer currently has under contract."""
        ids = set()
        for r in visible("record", g.user, False):
            if r["kind"] != "vendor":
                continue
            match = directory_vendor(r["vendor_name"])
            if match or r["vendor_id"]:
                ids.add(match["id"] if match else r["vendor_id"])
        return ids

    app.extensions["current_vendor_ids"] = current_vendor_ids

    def vendor_records(archived=False):
        rows = [with_terms(r) for r in visible("record", g.user, archived) if r["kind"] == "vendor"]
        return sorted(rows, key=lambda r: (r["expires"] or "9999", r["vendor_name"].lower()))

    def directory_vendor(name):
        return dbm.query(
            "SELECT id, company_name FROM vendors WHERE LOWER(TRIM(company_name))=LOWER(?) "
            "AND status='active'", (name,), one=True,
        )

    def record_tab(kind):
        return next(t for t, v in RECORD_TABS.items() if v[0] == kind)

    def my_partners(archived=False):
        rows = [r for r in visible("record", g.user, archived) if r["kind"] != "vendor"]
        return sorted(rows, key=lambda r: r["vendor_name"].lower())

    def form_partner_id(current=None):
        """The partner a vendor is bought through; only one the buyer can see."""
        if current and field("partner_id", 10) == "keep":
            return current["partner_id"]
        partner_id = request.form.get("partner_id", type=int)
        return partner_id if partner_id in {p["id"] for p in my_partners()} else None

    def form_term():
        start, ok_start = form_date("start_date")
        end, ok_end = form_date("end_date")
        price, ok_price = form_money("price")
        if not (ok_start and ok_end and start and end):
            return None, "Enter a start date and an expiration date."
        if end < start:
            return None, "The expiration date is before the start date."
        if not ok_price:
            return None, "Enter the price as a number."
        return (start, end, price, field("term_notes", 500)), None

    def insert_term(record_id, term, table="vendor_terms", key="record_id"):
        dbm.execute(
            f"INSERT INTO {table} ({key}, start_date, end_date, price, notes) "
            "VALUES (?, ?, ?, ?, ?)", (record_id, *term),
        )

    def save_term(item_id, table, key, what):
        """Add, edit or delete one contract term from the posted form."""
        term_id = request.form.get("term_id", type=int)
        if request.form.get("delete"):
            count = dbm.query(f"SELECT COUNT(*) c FROM {table} WHERE {key}=?", (item_id,), one=True)["c"]
            if count > 1 or what == "customer":
                dbm.execute(f"DELETE FROM {table} WHERE id=? AND {key}=?", (term_id, item_id))
            else:
                flash(f"A {what} needs at least one term. Edit it instead.", "error")
            return
        term, error = form_term()
        if error:
            flash(error, "error")
        elif term_id:
            dbm.execute(
                f"UPDATE {table} SET start_date=?, end_date=?, price=?, notes=? "
                f"WHERE id=? AND {key}=?", (*term, term_id, item_id),
            )
            flash("Term updated.", "success")
        else:
            insert_term(item_id, term, table, key)
            flash("Term added. Earlier terms are kept in the history.", "success")

    @app.route("/app/buyer/manage", methods=("GET", "POST"))
    @core.role_required("buyer")
    def buyer_manage():
        tab = request.args.get("tab")
        tab = tab if tab in RECORD_TABS else "vendors"
        kind = RECORD_TABS[tab][0]
        if request.method == "POST" and kind != "vendor":
            name = field("vendor_name", 120)
            if not name:
                flash("Enter the company's name.", "error")
                return redirect(url_for("buyer_manage", tab=tab, add=1))
            if not listed_or_requested(name):
                flash(f"{name} isn't on BuyersForce yet. Click \"Request they be added\", then save.", "error")
                return redirect(url_for("buyer_manage", tab=tab, add=1))
            vendor = directory_vendor(name)
            values = {"kind": kind, "vendor_id": vendor["id"] if vendor else None,
                      "vendor_name": vendor["company_name"] if vendor else name,
                      "notes": field("notes", 2000),
                      **{n: field(n, limit) for n, limit in PARTNER_FIELDS}}
            record_id = dbm.execute(
                f"INSERT INTO vendor_records (owner_user_id, {', '.join(values)}) "
                f"VALUES (?, {', '.join('?' * len(values))})", (g.user["id"], *values.values()))
            add_contacts_from_form("record", load("record", record_id))
            share_from_form("record", record_id)
            flash(f"{values['vendor_name']} added.", "success")
            return redirect(url_for("buyer_manage_record", item_id=record_id))
        if request.method == "POST":
            name = field("vendor_name", 120)
            term, error = form_term()
            if not name:
                error = "Enter the vendor's name."
            if error:
                flash(error, "error")
                return redirect(url_for("buyer_manage", add=1))
            vendor = directory_vendor(name)
            # the form holds Save until this is done; this is the backstop
            if not listed_or_requested(name):
                flash(f"{name} isn't on BuyersForce yet. Click \"Request they be added\", then save.", "error")
                return redirect(url_for("buyer_manage", add=1, vendor=name))
            record_id = dbm.execute(
                "INSERT INTO vendor_records (owner_user_id, vendor_id, vendor_name, product, "
                "reminder_days, notes, partner_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (g.user["id"], vendor["id"] if vendor else None,
                 vendor["company_name"] if vendor else name, field("product", 160),
                 form_reminder(), field("notes", 2000), form_partner_id()),
            )
            insert_term(record_id, term)
            add_contacts_from_form("record", load("record", record_id))
            share_from_form("record", record_id)
            flash("Vendor added.", "success")
            return redirect(url_for("buyer_manage_record", item_id=record_id))
        archived = request.args.get("view") == "archived"
        partners = my_partners()
        if kind == "vendor":
            records = vendor_records(archived)
            partner_names = {p["id"]: p["vendor_name"] for p in partners}
        else:
            records = [r for r in my_partners(archived) if r["kind"] == kind]
            bought = vendor_records()
        for r in records:
            theirs = [c for c in contacts_for("record", r["id"]) if c["side"] == "theirs"]
            r["rep"] = theirs[0] if theirs else None
            if kind == "vendor":
                r["partner_name"] = partner_names.get(r["partner_id"])
            else:
                r["vendor_count"] = sum(1 for v in bought if v["partner_id"] == r["id"])
        names = [v["company_name"] for v in dbm.query(
            "SELECT company_name FROM vendors WHERE status='active' ORDER BY LOWER(company_name)")]
        return render_template(
            "buyer/manage.html", records=records, archived=archived, vendor_names=names,
            tab=tab, tabs=RECORD_TABS, kind=kind, partners=partners,
            reminder_choices=REMINDER_CHOICES, prefill=request.args.get("vendor", "")[:120],
            sellers=vendor_sellers(), coworkers=coworkers(),
            show_add=bool(request.args.get("add")),
        )

    def request_listing(name, website, page, kind):
        """Ask the admin to list a company, sent from an add form."""
        if not name:
            return {"ok": False, "message": "Type the company's name first."}
        if directory_vendor(name):
            return {"ok": True, "message": f"{name} is already on BuyersForce."}
        if website and "://" not in website:
            website = "https://" + website
        if dbm.query("SELECT 1 FROM vendor_requests WHERE requested_by_user_id=? AND status='pending' "
                     "AND LOWER(TRIM(company_name))=LOWER(?)", (g.user["id"], name), one=True):
            return {"ok": True, "message": f"You've already requested {name}. It's waiting for review."}
        admin = core.get_admin_user()
        if not admin:
            return {"ok": False, "message": "Requests aren't set up yet."}
        types = core._parse_company_types([field("company_type", 20)]) or ["oem"]
        core.submit_vendor_referral(admin, name, website, types=types, kind=kind,
                                    notes=f"Sent while adding this company on the {page} page.")
        return {"ok": True, "message": f"Request sent for {name}. Keep filling in the form and save."}

    def listed_or_requested(name):
        return bool(directory_vendor(name) or dbm.query(
            "SELECT 1 FROM vendor_requests WHERE requested_by_user_id=? "
            "AND LOWER(TRIM(company_name))=LOWER(?)", (g.user["id"], name), one=True))

    @app.route("/app/seller/customers/request-company", methods=("POST",))
    @core.role_required("seller")
    def seller_network_request():
        return request_listing(field("company_name", 120), field("website", 300),
                               "My Network", "seller_referral")

    @app.route("/app/buyer/manage/request-vendor", methods=("POST",))
    @core.role_required("buyer")
    def buyer_manage_request_vendor():
        """"Request they be added", sent from a Manage add form without leaving it."""
        return request_listing(field("company_name", 120), field("website", 300),
                               "Manage", "buyer_referral")

    @app.route("/app/buyer/manage/<int:item_id>", methods=("GET", "POST"))
    @core.role_required("buyer")
    def buyer_manage_record(item_id):
        record = load("record", item_id)
        if request.method == "POST" and record["kind"] != "vendor":
            name = field("vendor_name", 120)
            if not name:
                flash("Enter the company's name.", "error")
            else:
                vendor = directory_vendor(name)
                kind = field("record_kind", 20)
                values = {"kind": kind if kind in ("channel", "alliance") else record["kind"],
                          "vendor_id": vendor["id"] if vendor else None,
                          "vendor_name": vendor["company_name"] if vendor else name,
                          "notes": field("notes", 2000),
                          **{n: field(n, limit) for n, limit in PARTNER_FIELDS}}
                dbm.execute(
                    f"UPDATE vendor_records SET {', '.join(k + '=?' for k in values)} WHERE id=?",
                    (*values.values(), item_id))
                flash("Saved.", "success")
            return redirect(url_for("buyer_manage_record", item_id=item_id))
        if request.method == "POST":
            name = field("vendor_name", 120)
            if not name:
                flash("Enter the vendor's name.", "error")
            else:
                vendor = directory_vendor(name)
                dbm.execute(
                    "UPDATE vendor_records SET vendor_id=?, vendor_name=?, product=?, "
                    "reminder_days=?, notes=?, partner_id=? WHERE id=?",
                    (vendor["id"] if vendor else None, vendor["company_name"] if vendor else name,
                     field("product", 160), form_reminder(), field("notes", 2000),
                     form_partner_id(record), item_id),
                )
                flash("Saved.", "success")
            return redirect(url_for("buyer_manage_record", item_id=item_id))
        record = with_terms(record)
        partners = my_partners()
        return render_template(
            "buyer/manage_record.html", record=record, reminder_choices=REMINDER_CHOICES,
            tab=record_tab(record["kind"]), tabs=RECORD_TABS, partners=partners,
            hidden_partner=bool(record["partner_id"])
            and record["partner_id"] not in {p["id"] for p in partners},
            their_vendors=[v for v in vendor_records() if v["partner_id"] == item_id],
            in_directory=bool(directory_vendor(record["vendor_name"])),
            requested=dbm.query(
                "SELECT status FROM vendor_requests WHERE requested_by_user_id=? "
                "AND LOWER(TRIM(company_name))=LOWER(TRIM(?)) ORDER BY id DESC LIMIT 1",
                (g.user["id"], record["vendor_name"]), one=True),
            **people_context("record", record),
        )

    @app.route("/app/buyer/manage/<int:item_id>/terms", methods=("POST",))
    @core.role_required("buyer")
    def buyer_manage_term(item_id):
        if load("record", item_id)["kind"] != "vendor":
            abort(404)
        save_term(item_id, "vendor_terms", "record_id", "vendor")
        return redirect(url_for("buyer_manage_record", item_id=item_id))

    # ---- seller: Deals ----------------------------------------------------

    def stage_list(deals):
        custom = sorted({d["stage"] for d in deals if d["stage"] not in DEAL_STAGES}, key=str.lower)
        return DEAL_STAGES + custom

    def all_deals():
        return visible("deal", g.user)

    def form_deal(current=None):
        name, company = field("name", 160), field("customer_company", 160)
        allowed = customer_companies() + ([current] if current else [])
        company = next((c for c in allowed if same(c, company)), "")
        value, ok_value = form_money("value")
        close_date, ok_date = form_date("close_date")
        custom = " ".join(field("custom_stage", 40).split())
        stage = custom or field("stage", 40) or DEAL_STAGES[0]
        stage = next((s for s in stage_list(all_deals()) if s.lower() == stage.lower()), stage)
        if not company:
            return None, "Pick the customer's company."
        if not ok_value:
            return None, "Enter the deal size as a number."
        if not ok_date:
            return None, "That close date doesn't look right."
        return (name or company, company, value, stage, close_date, field("notes", 2000)), None

    @app.route("/app/seller/deals", methods=("GET", "POST"))
    @core.role_required("seller")
    def seller_deals():
        buyers = connected_buyers()
        if request.method == "POST":
            deal, error = form_deal()
            if error:
                flash(error, "error")
                return redirect(url_for("seller_deals", add=1))
            deal_id = dbm.execute(
                "INSERT INTO deals (owner_user_id, name, customer_company, value, stage, "
                "close_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?)", (g.user["id"], *deal),
            )
            add_contacts_from_form("deal", load("deal", deal_id))
            share_from_form("deal", deal_id)
            flash("Deal added.", "success")
            stage_changed(deal_id, deal[3])
            return redirect(url_for("seller_deal", item_id=deal_id))
        archived = request.args.get("view") == "archived"
        everything = all_deals()
        deals = [d for d in everything if bool(d["archived"]) == archived]
        stages = stage_list(everything)
        counts = {s: sum(1 for d in deals if d["stage"] == s) for s in stages}
        stage = request.args.get("stage", "")
        if stage:
            deals = [d for d in deals if d["stage"] == stage]
        deals.sort(key=lambda d: (d["close_date"] or "9999", d["customer_company"].lower()))
        for d in deals:
            theirs = [c for c in contacts_for("deal", d["id"]) if c["side"] == "theirs"]
            d["contact"] = theirs[0] if theirs else None
        lead = next((b for b in buyers if b["id"] == request.args.get("lead", type=int)), None)
        return render_template(
            "seller/deals.html", deals=deals, stages=stages, counts=counts, stage=stage,
            archived=archived, buyers=buyers, lead=lead, companies=customer_companies(),
            coworkers=coworkers(),
            show_add=bool(request.args.get("add") or lead),
            total=sum((d["value"] or 0) for d in deals),
        )

    @app.route("/app/seller/deals/<int:item_id>", methods=("GET", "POST"))
    @core.role_required("seller")
    def seller_deal(item_id):
        item = load("deal", item_id)
        if request.method == "POST":
            deal, error = form_deal(item["customer_company"])
            if error:
                flash(error, "error")
            else:
                if not same(deal[1], item["customer_company"]):
                    # Buyer contacts belong to the old customer.
                    dbm.execute(
                        "DELETE FROM tracked_contacts WHERE deal_id=? AND user_id IN "
                        "(SELECT id FROM users WHERE role='buyer')", (item_id,))
                dbm.execute(
                    "UPDATE deals SET name=?, customer_company=?, value=?, stage=?, close_date=?, "
                    "notes=? WHERE id=?", (*deal, item_id),
                )
                flash("Saved.", "success")
                stage_changed(item_id, deal[3], item["stage"])
            return redirect(url_for("seller_deal", item_id=item_id))
        return render_template(
            "seller/deal.html", customer=customer_for(item["customer_company"]),
            closed_stages=(WON_STAGE, "Closed"), deal=item, stages=stage_list(all_deals()),
            companies=sorted(set(customer_companies()) | {item["customer_company"]}, key=str.lower),
            **people_context("deal", item),
        )

    # ---- seller: My Network ---------------------------------------
    # Never shown to buyers: nothing on the buyer side reads these tables.

    def tab_for(account_kind):
        return next(t for t, v in ACCOUNT_TABS.items() if v[0] == account_kind)

    def accounts(account_kind=None, archived=False):
        rows = [with_terms(r, "account_terms", "account_id")
                for r in visible("account", g.user, archived)
                if account_kind is None or r["kind"] == account_kind]
        return sorted(rows, key=lambda r: (r["expires"] or "9999", r["company_name"].lower()))

    def customer_for(company):
        return next((a for a in visible("account", g.user)
                     if a["kind"] == "customer" and same(a["company_name"], company)), None)

    def partner_choices():
        rows = [a for a in visible("account", g.user, False) if a["kind"] != "customer"]
        return sorted(rows, key=lambda a: a["company_name"].lower())

    def form_account(current=None):
        """(values by column, error)"""
        choice = field("account_kind", 20)
        kind = choice if choice in ("customer", "channel", "alliance") else "customer"
        values = {"kind": kind, "company_name": field("company_name", 160)}
        for name, limit in (("website", 300), ("phone", 40), ("address", 200), ("city", 100),
                            ("state", 100), ("postal_code", 20), ("country", 100),
                            ("industry", 100), ("notes", 2000)):
            values[name] = field(name, limit)
        size = field("company_size", 30)
        values["company_size"] = size if size in core.COMPANY_SIZE_BANDS else ""
        values["reminder_days"] = form_reminder()
        if not (current and field("partner_id", 10) == "keep"):
            partner_id = request.form.get("partner_id", type=int)
            allowed = {p["id"] for p in partner_choices()}
            values["partner_id"] = partner_id if kind == "customer" and partner_id in allowed else None
        if not values["company_name"]:
            return None, "Enter the company's name."
        return values, None

    def account_form_context():
        return {
            "partners": partner_choices(),
            "company_sizes": core.COMPANY_SIZE_BANDS,
            "reminder_choices": REMINDER_CHOICES,
        }

    @app.route("/app/seller/customers", methods=("GET", "POST"))
    @core.role_required("seller")
    def seller_customers():
        tab = request.args.get("tab")
        tab = tab if tab in ACCOUNT_TABS else "customers"
        kind = ACCOUNT_TABS[tab][0]
        if request.method == "POST":
            values, error = form_account()
            term = None
            if not error and kind == "customer" and (field("start_date") or field("end_date") or field("price")):
                term, error = form_term()
            if not error and values["kind"] != "customer" and not listed_or_requested(values["company_name"]):
                error = f"{values['company_name']} isn't on BuyersForce yet. Click \"Request they be added\", then save."
            if error:
                flash(error, "error")
                return redirect(url_for("seller_customers", tab=tab, add=1))
            account_id = dbm.execute(
                f"INSERT INTO seller_accounts (owner_user_id, {', '.join(values)}) "
                f"VALUES (?, {', '.join('?' * len(values))})", (g.user["id"], *values.values()),
            )
            if term:
                insert_term(account_id, term, "account_terms", "account_id")
            add_contacts_from_form("account", load("account", account_id))
            share_from_form("account", account_id)
            flash(f"{values['company_name']} added.", "success")
            return redirect(url_for("seller_customer", item_id=account_id))

        archived = request.args.get("view") == "archived"
        rows = accounts(kind, archived)
        partner_names = {p["id"]: p["company_name"] for p in partner_choices()}
        customers = accounts("customer")
        for r in rows:
            theirs = [c for c in contacts_for("account", r["id"]) if c["side"] == "theirs"]
            r["contact"] = theirs[0] if theirs else None
            r["partner_name"] = partner_names.get(r["partner_id"])
            r["customer_count"] = sum(1 for c in customers if c["partner_id"] == r["id"])
        if kind == "customer":
            names = customer_companies()
            people = [{**b, "match": b["company"]} for b in connected_buyers()]
        else:
            names = [v["company_name"] for v in dbm.query(
                "SELECT company_name FROM vendors WHERE status='active' ORDER BY LOWER(company_name)")]
            people = [{**u, "match": u["vendor_name"]} for u in vendor_sellers() if u["id"] != g.user["id"]]
        return render_template(
            "seller/customers.html", tab=tab, tabs=ACCOUNT_TABS, kind=kind, rows=rows,
            archived=archived, company_names=names, people=people, coworkers=coworkers(),
            show_add=bool(request.args.get("add")), **account_form_context(),
        )

    @app.route("/app/seller/customers/<int:item_id>", methods=("GET", "POST"))
    @core.role_required("seller")
    def seller_customer(item_id):
        item = load("account", item_id)
        if request.method == "POST":
            values, error = form_account(item)
            if error:
                flash(error, "error")
            else:
                if not same(values["company_name"], item["company_name"]):
                    # Buyer contacts belong to the old company.
                    dbm.execute(
                        "DELETE FROM tracked_contacts WHERE account_id=? AND user_id IN "
                        "(SELECT id FROM users WHERE role='buyer')", (item_id,))
                dbm.execute(
                    f"UPDATE seller_accounts SET {', '.join(k + '=?' for k in values)} WHERE id=?",
                    (*values.values(), item_id),
                )
                flash("Saved.", "success")
            return redirect(url_for("seller_customer", item_id=item_id))
        item = with_terms(item, "account_terms", "account_id")
        context = account_form_context()
        context["partners"] = [p for p in context["partners"] if p["id"] != item_id]
        return render_template(
            "seller/customer.html", record=item, tab=tab_for(item["kind"]), tabs=ACCOUNT_TABS,
            in_directory=bool(directory_vendor(item["company_name"])),
            requested=dbm.query(
                "SELECT status FROM vendor_requests WHERE requested_by_user_id=? "
                "AND LOWER(TRIM(company_name))=LOWER(TRIM(?)) ORDER BY id DESC LIMIT 1",
                (g.user["id"], item["company_name"]), one=True),
            hidden_partner=bool(item["partner_id"])
            and item["partner_id"] not in {p["id"] for p in context["partners"]},
            their_customers=[c for c in accounts("customer") if c["partner_id"] == item_id],
            price=request.args.get("price", "")[:20], **context, **people_context("account", item),
        )

    @app.route("/app/seller/customers/<int:item_id>/terms", methods=("POST",))
    @core.role_required("seller")
    def seller_customer_term(item_id):
        load("account", item_id)
        save_term(item_id, "account_terms", "account_id", "customer")
        return redirect(url_for("seller_customer", item_id=item_id))

    def customer_from_deal(deal):
        """The customer record for a won deal, made if the deal's owner has
        none for that company. It belongs to the owner and is shared as the
        deal is. Returns (id or None, made): None if the owner keeps one that
        the viewer can't see."""
        owner = dbm.query("SELECT * FROM users WHERE id=?", (deal["owner_user_id"],), one=True)
        existing = next((a for a in visible("account", owner) if a["kind"] == "customer"
                         and same(a["company_name"], deal["customer_company"])), None)
        if existing:
            if existing["archived"]:
                dbm.execute("UPDATE seller_accounts SET archived=0 WHERE id=?", (existing["id"],))
            seen = any(a["id"] == existing["id"] for a in visible("account", g.user))
            return (existing["id"] if seen else None), False
        account_id = dbm.execute(
            "INSERT INTO seller_accounts (owner_user_id, kind, company_name, notes) "
            "VALUES (?, 'customer', ?, ?)", (owner["id"], deal["customer_company"], deal["notes"]),
        )
        dbm.execute(
            "INSERT INTO tracked_contacts (account_id, side, user_id, name, title, phone, email) "
            "SELECT ?, side, user_id, name, title, phone, email FROM tracked_contacts "
            "WHERE deal_id=? ORDER BY id RETURNING id", (account_id, deal["id"]),
        )
        dbm.execute(
            "INSERT INTO seller_account_shares (account_id, user_id) "
            "SELECT ?, user_id FROM deal_shares WHERE deal_id=? RETURNING user_id",
            (account_id, deal["id"]))
        return account_id, True

    def stage_changed(deal_id, stage, before=None):
        """Won deals join My Network; lost ones are archived."""
        if stage == before:
            return
        if stage == LOST_STAGE:
            dbm.execute("UPDATE deals SET archived=1 WHERE id=?", (deal_id,))
            flash("Marked lost and moved to Archived.", "success")
            return
        if before == LOST_STAGE:
            dbm.execute("UPDATE deals SET archived=0 WHERE id=?", (deal_id,))
        if stage == WON_STAGE:
            deal = load("deal", deal_id)
            account_id, made = customer_from_deal(deal)
            if made:
                flash(f"Won! {deal['customer_company']} is now under My Network, Customers. "
                      "Add the contract dates and price there.", "success")

    @app.route("/app/seller/deals/<int:item_id>/make-customer", methods=("POST",))
    @core.role_required("seller")
    def seller_deal_to_customer(item_id):
        deal = load("deal", item_id)
        account_id, made = customer_from_deal(deal)
        if not account_id:
            flash("The deal's owner already has this customer and hasn't shared it with you.", "error")
            return redirect(url_for("seller_deal", item_id=item_id))
        price = None
        if made:
            flash("Added to your customers. Add the contract dates and price next.", "success")
            price = f"{deal['value']}" if deal["value"] is not None else None
        return redirect(url_for("seller_customer", item_id=account_id, price=price))

    # ---- Dashboard numbers and the Manage nav badge -----------------------

    @app.before_request
    def renewal_badge():
        g.renewal_alert_count = 0
        if request.endpoint != "static" and g.user and g.user["role"] == "buyer":
            g.renewal_alert_count = sum(1 for r in vendor_records() if r["alert"])
        elif request.endpoint != "static" and g.user and g.user["role"] == "seller":
            g.renewal_alert_count = sum(1 for r in accounts("customer") if r["alert"])

    def buyer_contract_summary():
        records = vendor_records()
        return {"current": len(records), "alerts": [r for r in records if r["alert"]]}

    def seller_pipeline_summary():
        deals = [d for d in all_deals() if not d["archived"]]
        stages = stage_list(deals)
        return {
            "active": sum(1 for d in deals if d["stage"] not in CLOSED_STAGES),
            "stages": [(s, sum(1 for d in deals if d["stage"] == s)) for s in stages if s != LOST_STAGE],
        }

    app.jinja_env.globals["buyer_contract_summary"] = buyer_contract_summary
    app.jinja_env.globals["seller_pipeline_summary"] = seller_pipeline_summary
