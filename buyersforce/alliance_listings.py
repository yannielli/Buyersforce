"""Alliance Partner / Consultant listings Kj asked for (2027-01-01), loaded once
by migrate.py. Facts come from public web sources as of that date.

A company already listed only gains the tag(s); nothing else on it changes.
"""

_ACCENTS = ("#2a78d6", "#1baa7a", "#eb6834", "#8a5cd6", "#d6336c", "#0b8a8f")

CYBER = ["Cybersecurity"]
BROAD = ["Cloud & Infrastructure", "Cybersecurity", "Data & Analytics"]

_ADVISORY = ["GRC & Compliance", "Data Security & Privacy", "Incident Response & Forensics",
             "Identity & Access Management", "Cloud Security", "Supply Chain/Third-Party Risk"]

# name, initials, website, HQ, founded, size, ticker (None = private),
# also a reseller, categories, segments, tagline, description
NEW = [
    ("Deloitte", "DE", "https://www.deloitte.com", "London, United Kingdom", 1845, "10000+", None, False, BROAD,
     _ADVISORY, "Global professional services and cyber consulting",
     "Global network of member firms providing audit, consulting, risk, tax and advisory services, "
     "including cybersecurity consulting."),
    ("Accenture", "AC", "https://www.accenture.com", "Dublin, Ireland", 1989, "10000+", "ACN", False, BROAD,
     _ADVISORY + ["Managed Security Services (MSSP/MDR)"], "Consulting, technology and security services",
     "Global professional services company offering strategy, consulting, technology and operations "
     "services, including cybersecurity."),
    ("PwC", "PW", "https://www.pwc.com", "London, United Kingdom", 1998, "10000+", None, False, BROAD,
     _ADVISORY, "Global professional services and cyber consulting",
     "Global network of member firms providing assurance, tax and consulting services, including "
     "cybersecurity and privacy."),
    ("EY", "EY", "https://www.ey.com", "London, United Kingdom", 1989, "10000+", None, False, BROAD,
     _ADVISORY, "Assurance, consulting and cybersecurity advisory",
     "Global network of member firms providing assurance, tax, strategy and consulting services, "
     "including cybersecurity and risk."),
    ("KPMG", "KP", "https://kpmg.com", "Amstelveen, Netherlands", 1987, "10000+", None, False, BROAD,
     _ADVISORY + ["Managed Security Services (MSSP/MDR)"], "Audit, tax and advisory with cyber services",
     "Global network of member firms providing audit, tax and advisory services, including cyber "
     "strategy, defense and incident response."),
    ("Bishop Fox", "BF", "https://bishopfox.com", "Tempe, AZ", 2005, "201-500", None, False, CYBER,
     ["Penetration Testing/Offensive Security", "Application Security", "Cloud Security",
      "Vulnerability Management"], "Offensive security and penetration testing",
     "Offensive security firm providing penetration testing, red teaming and continuous security testing."),
    ("NCC Group", "NC", "https://www.nccgroup.com", "Manchester, United Kingdom", 1999, "1001-5000", "NCC", False,
     CYBER,
     ["Penetration Testing/Offensive Security", "Incident Response & Forensics", "GRC & Compliance",
      "Managed Security Services (MSSP/MDR)", "Application Security"], "Cyber security and resilience services",
     "Independent cyber security provider offering technical assurance, consulting, managed services "
     "and incident response."),
    ("Booz Allen Hamilton", "BA", "https://www.boozallen.com", "McLean, VA", 1914, "10000+", "BAH", True, BROAD,
     _ADVISORY + ["Threat Intelligence", "Managed Security Services (MSSP/MDR)"],
     "Consulting and technology, with a large cyber practice",
     "Consulting and technology company serving government and commercial clients, with cybersecurity "
     "advisory and solutions. Owns Booz Allen Defy."),
    ("FTI Consulting", "FT", "https://www.fticonsulting.com", "Washington, DC", 1982, "5001-10000", "FCN", False,
     CYBER,
     ["Incident Response & Forensics", "Data Security & Privacy", "GRC & Compliance", "Threat Intelligence"],
     "Business advisory with cybersecurity and forensics",
     "Business advisory firm offering cyber risk, data privacy, information governance and forensic "
     "investigation services."),
]

# Already listed: name(s) to look for, and the tags to set.
EXISTING = [
    (["Optiv"], {"is_alliance": 1}),
    (["GuidePoint Security"], {"is_alliance": 1}),
    (["CrowdStrike"], {"is_alliance": 1}),
    (["Mandiant (Google)", "Mandiant"], {"is_alliance": 1}),
    # listed before company types existed, so it was marked OEM by default
    (["Coalfire"], {"is_alliance": 1, "is_oem": 0}),
]


def _find(cur, names):
    cur.execute("SELECT id FROM vendors WHERE LOWER(TRIM(company_name)) = ANY(%s) AND status = 'active' "
                "ORDER BY id LIMIT 1", ([n.lower() for n in names],))
    row = cur.fetchone()
    return row[0] if row else None


def _tag(cur, vendor_id, tags):
    cur.execute(f"UPDATE vendors SET {', '.join(f'{column} = %s' for column in tags)} WHERE id = %s",
                (*tags.values(), vendor_id))


def load(cur):
    added = tagged = 0
    missing = []
    for names, tags in EXISTING:
        vendor_id = _find(cur, names)
        if vendor_id:
            _tag(cur, vendor_id, tags)
            tagged += 1
        else:
            missing.append(names[0])

    for i, (name, initials, website, hq, founded, size, ticker, resells, categories, segments, tagline,
            description) in enumerate(NEW):
        vendor_id = _find(cur, [name])
        if vendor_id:
            _tag(cur, vendor_id, {"is_alliance": 1, **({"is_channel": 1} if resells else {})})
            tagged += 1
            continue
        cur.execute(
            "INSERT INTO vendors (seller_user_id, company_name, category, tagline, description, website, "
            "accent, initials, company_size, source, hq_location, founded_year, ownership_status, "
            "stock_ticker, is_oem, is_channel, is_alliance) "
            "VALUES (NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, %s, 1) "
            # a removed listing keeps its name; leave it removed
            "ON CONFLICT DO NOTHING RETURNING id",
            (name, " / ".join(categories), tagline, description, website, _ACCENTS[i % len(_ACCENTS)],
             initials, size, "Consultant list from Kj, 2027-01-01", hq, founded,
             "public" if ticker else "private", ticker, int(resells)))
        row = cur.fetchone()
        if not row:
            missing.append(name)
            continue
        for segment in segments:
            cur.execute("INSERT INTO vendor_segments (vendor_id, segment) VALUES (%s, %s)", (row[0], segment))
        for category in categories:
            cur.execute("INSERT INTO vendor_technology_categories (vendor_id, category) VALUES (%s, %s)",
                        (row[0], category))
        added += 1
    print(f"consultant listings: {added} added, {tagged} already listed and tagged; "
          f"not found: {', '.join(missing) or 'none'}")
