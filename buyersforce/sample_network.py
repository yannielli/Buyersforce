"""Made-up customers, partners and deals for Kj's test seller at CyberStar, so
the seller pages have something to show. Loaded once by migrate.py (guarded by
_data_patches). Every address ends in .example, which is never emailed. All
of it hangs off that one seller except the products and news, which sit on the
CyberStar listing.
"""
from datetime import date, timedelta

PATCH_NAME = "sample_network_cyberstar_2026_12_31"

# (company, city, state, industry, size, partner, terms, contacts, archived)
# A term is (days from today it starts, days from today it ends, price).
CUSTOMERS = [
    ("Harborview Logistics", "Long Beach", "CA", "Logistics", "1001-5000", "Summit Channel Group",
     [(-700, -336, 84000), (-335, 30, 92000)],
     [("Alicia Romero", "CISO", "(562) 555-0114"), ("Devin Park", "IT Director", "(562) 555-0188")], False),
    ("Pinecrest Credit Union", "Boise", "ID", "Banking", "201-500", "",
     [(-290, 75, 46500)], [("Morgan Ellis", "VP Technology", "(208) 555-0142")], False),
    ("Bluefield Health Partners", "Nashville", "TN", "Healthcare", "5001-10000", "Keystone Resellers",
     [(-120, 610, 215000)],
     [("Priyanka Shah", "Chief Security Officer", "(615) 555-0107"),
      ("Owen Clarke", "Procurement Lead", "(615) 555-0163")], False),
    ("Redwood Unified Schools", "Santa Rosa", "CA", "Education", "1001-5000", "",
     [(-200, 165, 38000)], [("Teresa Nguyen", "Director of IT", "(707) 555-0125")], False),
    ("Granite Peak Energy", "Denver", "CO", "Energy", "501-1000", "Summit Channel Group",
     [(-30, 335, 127500)], [("Luis Ortega", "CIO", "(303) 555-0191")], False),
    ("Old Mill Foods", "Des Moines", "IA", "Food & Beverage", "201-500", "",
     [(-800, -70, 29000)], [("Becky Lund", "IT Manager", "(515) 555-0133")], True),
]

# (kind, company, city, state, contacts)
PARTNERS = [
    ("channel", "Summit Channel Group", "Phoenix", "AZ", [("Carla Mendes", "Channel Manager", "(602) 555-0170")]),
    ("channel", "Keystone Resellers", "Pittsburgh", "PA", [("Nate Whitaker", "Sales Director", "(412) 555-0119")]),
    ("channel", "Bayline Solutions", "Tampa", "FL", [("Ivy Castro", "Account Executive", "(813) 555-0155")]),
    ("alliance", "Nimbus Cloud Alliance", "Seattle", "WA", [("Raj Patel", "Alliance Lead", "(206) 555-0148")]),
    ("alliance", "Ledgerline Integrators", "Chicago", "IL", [("Hannah Brooks", "Practice Lead", "(312) 555-0102")]),
    ("alliance", "Quartz Identity Labs", "Austin", "TX", [("Sean Doyle", "Partner Manager", "(512) 555-0176")]),
]

# (customer, deal name, value, stage, days until close, contact, title)
DEALS = [
    ("Ashford Insurance", "Endpoint refresh", 64000, "Lead", 120, "Kim Alvarez", "IT Director"),
    ("Copperline Transit", "Network monitoring", 38500, "Qualify", 95, "Victor Hale", "Security Manager"),
    ("Juniper Ridge Hospital", "Zero-trust rollout", 180000, "Discovery", 80, "Dana Okafor", "CISO"),
    ("Falcon Freight", "SIEM replacement", 142000, "Evaluation", 60, "Marta Silva", "VP IT"),
    ("Silver Lake Bank", "Identity platform", 210000, "Proposal", 45, "Grant Weller", "CTO"),
    ("Northgate Retail", "Cloud security bundle", 97000, "Negotiate", 14, "Elena Petrova", "CIO"),
    ("Bluefield Health Partners", "Multi-year platform", 215000, "Closed Won", -120,
     "Priyanka Shah", "Chief Security Officer"),
    ("Granite Peak Energy", "OT security", 127500, "Closed Won", -30, "Luis Ortega", "CIO"),
    ("Orchard Media", "Email security", 22000, "Closed Lost", -15, "Jon Reyes", "IT Manager"),
]

PRODUCTS = [
    ("StarShield Endpoint", "Per device, per year", "Protects laptops and servers against ransomware.",
     ["Behaviour-based detection", "One-click isolation", "Weekly risk report"]),
    ("StarWatch Monitoring", "Monthly subscription", "Round-the-clock alert triage for small teams.",
     ["24/7 analyst coverage", "Cloud and on-premises", "15-minute escalation"]),
    ("StarKey Access", "Per user, per year", "Single sign-on with multi-factor built in.",
     ["SSO", "Phishing-resistant MFA", "Joiner and leaver automation"]),
]
ANNOUNCEMENTS = [
    ("StarWatch adds cloud coverage", "Monitoring now includes the major public clouds."),
    ("New channel program for 2027", "Better margins and shared marketing for channel partners."),
]
AWARDS = [("Sample Security Innovator 2026", "Recognized for fast incident response.")]


def _email(person, company):
    return f"{person.split()[0].lower()}@{''.join(c for c in company.lower() if c.isalnum())}.example"


def _day(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


def _find_seller(cur):
    cur.execute(
        "SELECT id, name, company FROM users WHERE role = 'seller' AND account_status = 'active' "
        "AND REPLACE(LOWER(company), ' ', '') LIKE %s AND LOWER(name) LIKE %s ORDER BY id",
        ("cyberstar%", "%musk%"))
    found = cur.fetchall()
    tommy = [r for r in found if r[1].lower().startswith("tom")]
    pick = tommy or found
    return pick[0] if len(pick) == 1 else None


def _insert(cur, table, **values):
    cur.execute(
        f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join(['%s'] * len(values))}) "
        "RETURNING id", tuple(values.values()))
    return cur.fetchone()[0]


def load(cur):
    cur.execute("CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)")
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (PATCH_NAME,))
    if cur.fetchone():
        return
    seller = _find_seller(cur)
    if not seller:
        print("[sample_network] no single CyberStar seller named Musk; nothing loaded", flush=True)
        return  # try again next deploy
    owner, name, company = seller
    cur.execute("BEGIN")
    try:
        _load_for(cur, owner, company)
        cur.execute("INSERT INTO _data_patches (name, applied_at) "
                    "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))", (PATCH_NAME,))
        cur.execute("COMMIT")
        print(f"[sample_network] loaded sample data for {name} ({company})", flush=True)
    except Exception as exc:  # sample data must never block a deploy
        cur.execute("ROLLBACK")
        print(f"[sample_network] not loaded: {exc}", flush=True)


def _load_for(cur, owner, company):
    cur.execute(
        "SELECT id FROM users WHERE role = 'seller' AND account_status = 'active' AND id <> %s "
        "AND LOWER(TRIM(company)) = LOWER(TRIM(%s)) ORDER BY id LIMIT 1", (owner, company))
    mate = cur.fetchone()

    def contacts(key, item_id, org, people):
        for person, title, phone in people:
            _insert(cur, "tracked_contacts", **{key: item_id}, side="theirs", name=person,
                    title=title, phone=phone, email=_email(person, org))

    def share(table, key, item_id):
        if mate:
            cur.execute(f"INSERT INTO {table} ({key}, user_id) VALUES (%s, %s) "
                        "ON CONFLICT DO NOTHING", (item_id, mate[0]))

    partner_ids = {}
    for kind, org, city, state, people in PARTNERS:
        partner_ids[org] = _insert(
            cur, "seller_accounts", owner_user_id=owner, kind=kind, company_name=org, city=city,
            state=state, country="United States", website=f"{_email('x', org)[2:]}",
            notes="Sample data")
        contacts("account_id", partner_ids[org], org, people)

    for n, (org, city, state, industry, size, partner, terms, people, archived) in enumerate(CUSTOMERS):
        account = _insert(
            cur, "seller_accounts", owner_user_id=owner, kind="customer", company_name=org,
            city=city, state=state, country="United States", industry=industry, company_size=size,
            partner_id=partner_ids.get(partner), archived=1 if archived else 0, notes="Sample data")
        for start, end, price in terms:
            _insert(cur, "account_terms", account_id=account, start_date=_day(start),
                    end_date=_day(end), price=price)
        contacts("account_id", account, org, people)
        if n < 2:
            share("seller_account_shares", "account_id", account)

    for n, (org, title, value, stage, offset, person, role) in enumerate(DEALS):
        deal = _insert(
            cur, "deals", owner_user_id=owner, name=title, customer_company=org, value=value,
            stage=stage, close_date=_day(offset), archived=1 if stage == "Closed Lost" else 0,
            notes="Sample data")
        contacts("deal_id", deal, org, [(person, role, "")])
        if n in (4, 5):
            share("deal_shares", "deal_id", deal)

    cur.execute("SELECT id FROM vendors WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s)) "
                "AND status = 'active' ORDER BY id LIMIT 1", (company,))
    vendor = cur.fetchone()
    if not vendor:
        return

    def empty(table):  # leave anything already typed into the listing alone
        cur.execute(f"SELECT 1 FROM {table} WHERE vendor_id = %s LIMIT 1", (vendor[0],))
        return cur.fetchone() is None

    if empty("listings"):
        for product, pricing, about, features in PRODUCTS:
            listing = _insert(cur, "listings", vendor_id=vendor[0], name=product,
                              pricing_model=pricing, description=about)
            for feature in features:
                _insert(cur, "listing_features", listing_id=listing, feature_text=feature)
    for table, rows in (("vendor_announcements", ANNOUNCEMENTS), ("vendor_awards", AWARDS)):
        if empty(table):
            for heading, body in rows:
                _insert(cur, table, vendor_id=vendor[0], kind="text", title=heading, body=body)
