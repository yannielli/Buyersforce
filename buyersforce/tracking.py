"""Buyer "Manage" (vendors under contract) and seller "Deals" pages.

Every record is private to the person who added it, plus any coworkers (same
company email domain, same role) they share it with. register() is called
from app.py and borrows its login, messaging and formatting helpers.
"""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from flask import abort, flash, g, redirect, render_template, request, url_for

import db as dbm

DEAL_STAGES = ["Lead", "Qualify", "Discovery", "Evaluation", "Proposal", "Negotiate", "Close"]
CLOSED_STAGE = "Close"
REMINDER_CHOICES = [30, 60, 90]

# kind -> (table, share table, key column)
KINDS = {
    "record": ("vendor_records", "vendor_record_shares", "record_id"),
    "deal": ("deals", "deal_shares", "deal_id"),
}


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
            vendor = core.seller_vendor(seller)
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
        for c in rows:
            person = None
            if c["user_id"]:
                person = dbm.query("SELECT * FROM users WHERE id=?", (c["user_id"],), one=True)
                c = {**c, "name": person["name"], "title": person["title"] or "",
                     "email": person["email"], "phone": person["phone"] or ""}
            message_url = thread_url = None
            blocked_reason = ""
            lookup = person or (c["email"] and dbm.query(
                "SELECT * FROM users WHERE LOWER(email)=LOWER(?)", (c["email"],), one=True))
            if (person and person["id"] == g.user["id"]) or (not lookup and not c["email"]):
                pass
            elif lookup and not core._can_message(g.user, lookup):
                blocked_reason = "Can't be messaged"
            elif (lookup and g.user["role"] == "seller" and lookup["role"] == "buyer"
                  and not core.seller_vendor(g.user)):
                blocked_reason = "Only your company's listing admin can message buyers"
            else:
                thread_id = existing_thread(other=lookup or None, email=c["email"])
                if thread_id:
                    thread_url = url_for(core._thread_route_for(g.user), thread_id=thread_id)
                elif lookup:
                    message_url = url_for("messages_new", to=lookup["id"])
                else:
                    message_url = url_for("messages_new", email=c["email"].lower())
            out.append({**c, "on_bf": bool(lookup), "message_url": message_url,
                        "thread_url": thread_url, "blocked_reason": blocked_reason})
        return out

    def engaged_buyers(vendor):
        """Sellers only ever see buyers who have engaged with their company."""
        if not vendor:
            return []
        return dbm.query(
            "SELECT * FROM users WHERE role='buyer' AND account_status='active' AND id IN ("
            "SELECT buyer_user_id FROM shortlist WHERE vendor_id=? "
            "UNION SELECT buyer_user_id FROM threads WHERE type='vendor' AND vendor_id=? "
            "UNION SELECT buyer_user_id FROM meetings WHERE vendor_id=?) ORDER BY company, name",
            (vendor["id"],) * 3,
        )

    def address_book(role):
        return dbm.query(
            "SELECT u.* FROM contacts c JOIN users u ON u.id = c.contact_user_id "
            "WHERE c.owner_user_id=? AND u.role=? AND u.account_status='active'",
            (g.user["id"], role),
        )

    def pickable(kind, item):
        """BuyersForce accounts that can be attached as contacts."""
        people = {}
        if kind == "record":
            found = address_book("seller")
            if item["vendor_id"]:
                found += dbm.query(
                    "SELECT u.* FROM users u JOIN vendors v ON v.id=? WHERE u.role='seller' "
                    "AND u.account_status='active' AND (u.id=v.seller_user_id "
                    "OR LOWER(TRIM(u.company))=LOWER(TRIM(v.company_name)))", (item["vendor_id"],),
                )
        else:
            vendor = core.seller_company_vendor(g.user)
            found = engaged_buyers(vendor) + [
                b for b in address_book("buyer") if not core.is_message_blocked(b["id"], g.user)]
        for u in found + coworkers():
            people[u["id"]] = u
        return sorted(people.values(), key=lambda u: (u["role"] == g.user["role"], u["name"].lower()))

    def shared_with(kind, item_id):
        _, shares, key = KINDS[kind]
        return dbm.query(
            f"SELECT u.id, u.name FROM {shares} s JOIN users u ON u.id=s.user_id "
            f"WHERE s.{key}=? ORDER BY u.name", (item_id,),
        )

    def detail_url(kind, item_id):
        if kind == "record":
            return url_for("buyer_manage_record", item_id=item_id)
        return url_for("seller_deal", item_id=item_id)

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

    def add_contact_from_form(kind, item):
        """Add the contact in the posted form. False if the form had none."""
        key = KINDS[kind][2]
        user_id = request.form.get("contact_user_id", type=int)
        if user_id:
            person = next((u for u in pickable(kind, item) if u["id"] == user_id), None)
            if not person:
                abort(403)
            side = "ours" if person["role"] == g.user["role"] else "theirs"
            if not dbm.query(f"SELECT 1 FROM tracked_contacts WHERE {key}=? AND user_id=?",
                             (item["id"], user_id), one=True):
                dbm.execute(f"INSERT INTO tracked_contacts ({key}, side, user_id) VALUES (?, ?, ?)",
                            (item["id"], side, user_id))
            return True
        name = field("contact_name", 120)
        if not name:
            return False
        side = "ours" if request.form.get("side") == "ours" else "theirs"
        dbm.execute(
            f"INSERT INTO tracked_contacts ({key}, side, name, title, phone, email) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (item["id"], side, name, field("contact_title", 120), field("contact_phone", 40),
             field("contact_email", 200)),
        )
        return True

    # ---- routes shared by both kinds --------------------------------------

    def tracked_action(kind, item_id, action):
        if g.user["role"] != ("buyer" if kind == "record" else "seller"):
            abort(403)
        item = load(kind, item_id)
        table, shares, key = KINDS[kind]
        is_owner = item["owner_user_id"] == g.user["id"]
        if action == "add-contact":
            if not add_contact_from_form(kind, item):
                flash("Pick a BuyersForce person or type a name.", "error")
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
            return redirect(url_for("buyer_manage" if kind == "record" else "seller_deals"))
        else:
            abort(403)
        return redirect(detail_url(kind, item_id))

    app.add_url_rule(
        "/app/tracked/<any(record, deal):kind>/<int:item_id>/<action>",
        "tracked_action", core.login_required(tracked_action), methods=("POST",),
    )

    # ---- buyer: Manage ----------------------------------------------------

    def with_terms(record):
        terms = dbm.query(
            "SELECT * FROM vendor_terms WHERE record_id=? ORDER BY start_date DESC, id DESC",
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

    def vendor_records(archived=False):
        rows = [with_terms(r) for r in visible("record", g.user, archived)]
        return sorted(rows, key=lambda r: (r["expires"] or "9999", r["vendor_name"].lower()))

    def directory_vendor(name):
        return dbm.query(
            "SELECT id, company_name FROM vendors WHERE LOWER(TRIM(company_name))=LOWER(?) "
            "AND status='active'", (name,), one=True,
        )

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

    def insert_term(record_id, term):
        dbm.execute(
            "INSERT INTO vendor_terms (record_id, start_date, end_date, price, notes) "
            "VALUES (?, ?, ?, ?, ?)", (record_id, *term),
        )

    @app.route("/app/buyer/manage", methods=("GET", "POST"))
    @core.role_required("buyer")
    def buyer_manage():
        if request.method == "POST":
            name = field("vendor_name", 120)
            term, error = form_term()
            if not name:
                error = "Enter the vendor's name."
            if error:
                flash(error, "error")
                return redirect(url_for("buyer_manage", add=1))
            vendor = directory_vendor(name)
            record_id = dbm.execute(
                "INSERT INTO vendor_records (owner_user_id, vendor_id, vendor_name, product, "
                "reminder_days, notes) VALUES (?, ?, ?, ?, ?, ?)",
                (g.user["id"], vendor["id"] if vendor else None,
                 vendor["company_name"] if vendor else name, field("product", 160),
                 form_reminder(), field("notes", 2000)),
            )
            insert_term(record_id, term)
            flash("Vendor added. Now add your sales rep below.", "success")
            return redirect(url_for("buyer_manage_record", item_id=record_id))
        archived = request.args.get("view") == "archived"
        records = vendor_records(archived)
        for r in records:
            theirs = [c for c in contacts_for("record", r["id"]) if c["side"] == "theirs"]
            r["rep"] = theirs[0] if theirs else None
        names = [v["company_name"] for v in dbm.query(
            "SELECT company_name FROM vendors WHERE status='active' ORDER BY LOWER(company_name)")]
        return render_template(
            "buyer/manage.html", records=records, archived=archived, vendor_names=names,
            reminder_choices=REMINDER_CHOICES, prefill=request.args.get("vendor", "")[:120],
            show_add=bool(request.args.get("add")),
        )

    @app.route("/app/buyer/manage/<int:item_id>", methods=("GET", "POST"))
    @core.role_required("buyer")
    def buyer_manage_record(item_id):
        record = load("record", item_id)
        if request.method == "POST":
            name = field("vendor_name", 120)
            if not name:
                flash("Enter the vendor's name.", "error")
            else:
                vendor = directory_vendor(name)
                dbm.execute(
                    "UPDATE vendor_records SET vendor_id=?, vendor_name=?, product=?, "
                    "reminder_days=?, notes=? WHERE id=?",
                    (vendor["id"] if vendor else None, vendor["company_name"] if vendor else name,
                     field("product", 160), form_reminder(), field("notes", 2000), item_id),
                )
                flash("Saved.", "success")
            return redirect(url_for("buyer_manage_record", item_id=item_id))
        record = with_terms(record)
        return render_template(
            "buyer/manage_record.html", record=record, reminder_choices=REMINDER_CHOICES,
            **people_context("record", record),
        )

    @app.route("/app/buyer/manage/<int:item_id>/terms", methods=("POST",))
    @core.role_required("buyer")
    def buyer_manage_term(item_id):
        load("record", item_id)
        term_id = request.form.get("term_id", type=int)
        if request.form.get("delete"):
            count = dbm.query("SELECT COUNT(*) c FROM vendor_terms WHERE record_id=?",
                              (item_id,), one=True)["c"]
            if count > 1:
                dbm.execute("DELETE FROM vendor_terms WHERE id=? AND record_id=?", (term_id, item_id))
            else:
                flash("A vendor needs at least one term. Edit it instead.", "error")
        else:
            term, error = form_term()
            if error:
                flash(error, "error")
            elif term_id:
                dbm.execute(
                    "UPDATE vendor_terms SET start_date=?, end_date=?, price=?, notes=? "
                    "WHERE id=? AND record_id=?", (*term, term_id, item_id),
                )
                flash("Term updated.", "success")
            else:
                insert_term(item_id, term)
                flash("Term added. Earlier terms are kept in the history.", "success")
        return redirect(url_for("buyer_manage_record", item_id=item_id))

    # ---- seller: Deals ----------------------------------------------------

    def stage_list(deals):
        custom = sorted({d["stage"] for d in deals if d["stage"] not in DEAL_STAGES}, key=str.lower)
        return DEAL_STAGES + custom

    def all_deals():
        return visible("deal", g.user)

    def form_deal():
        name, company = field("name", 160), field("customer_company", 160)
        value, ok_value = form_money("value")
        close_date, ok_date = form_date("close_date")
        custom = " ".join(field("custom_stage", 40).split())
        stage = custom or field("stage", 40) or DEAL_STAGES[0]
        stage = next((s for s in stage_list(all_deals()) if s.lower() == stage.lower()), stage)
        if not company:
            return None, "Enter the customer's company."
        if not ok_value:
            return None, "Enter the deal size as a number."
        if not ok_date:
            return None, "That close date doesn't look right."
        return (name or company, company, value, stage, close_date, field("notes", 2000)), None

    @app.route("/app/seller/deals", methods=("GET", "POST"))
    @core.role_required("seller")
    def seller_deals():
        vendor = core.seller_company_vendor(g.user)
        buyers = engaged_buyers(vendor)
        if request.method == "POST":
            deal, error = form_deal()
            if error:
                flash(error, "error")
                return redirect(url_for("seller_deals", add=1))
            deal_id = dbm.execute(
                "INSERT INTO deals (owner_user_id, name, customer_company, value, stage, "
                "close_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?)", (g.user["id"], *deal),
            )
            item = load("deal", deal_id)
            add_contact_from_form("deal", item)
            flash("Deal added.", "success")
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
            archived=archived, buyers=buyers, lead=lead,
            show_add=bool(request.args.get("add") or lead),
            total=sum((d["value"] or 0) for d in deals),
        )

    @app.route("/app/seller/deals/<int:item_id>", methods=("GET", "POST"))
    @core.role_required("seller")
    def seller_deal(item_id):
        item = load("deal", item_id)
        if request.method == "POST":
            deal, error = form_deal()
            if error:
                flash(error, "error")
            else:
                dbm.execute(
                    "UPDATE deals SET name=?, customer_company=?, value=?, stage=?, close_date=?, "
                    "notes=? WHERE id=?", (*deal, item_id),
                )
                flash("Saved.", "success")
            return redirect(url_for("seller_deal", item_id=item_id))
        return render_template(
            "seller/deal.html", deal=item, stages=stage_list(all_deals()),
            **people_context("deal", item),
        )

    # ---- Dashboard numbers and the Manage nav badge -----------------------

    @app.before_request
    def renewal_badge():
        g.renewal_alert_count = 0
        if request.endpoint != "static" and g.user and g.user["role"] == "buyer":
            g.renewal_alert_count = sum(1 for r in vendor_records() if r["alert"])

    def buyer_contract_summary():
        records = vendor_records()
        return {"current": len(records), "alerts": [r for r in records if r["alert"]]}

    def seller_pipeline_summary():
        deals = [d for d in all_deals() if not d["archived"]]
        stages = stage_list(deals)
        return {
            "active": sum(1 for d in deals if d["stage"] != CLOSED_STAGE),
            "stages": [(s, sum(1 for d in deals if d["stage"] == s)) for s in stages],
        }

    app.jinja_env.globals["buyer_contract_summary"] = buyer_contract_summary
    app.jinja_env.globals["seller_pipeline_summary"] = seller_pipeline_summary
