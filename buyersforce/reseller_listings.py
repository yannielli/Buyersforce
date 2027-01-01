"""Channel Partner / Reseller listings Kj asked for (2027-01-01), loaded once
by migrate.py. Facts come from public web sources as of that date.

A company already listed only gains the reseller tag; nothing on it is
overwritten. None of these has a listing admin, so a seller can claim it.
"""

_ACCENTS = ("#2a78d6", "#1baa7a", "#eb6834", "#8a5cd6", "#d6336c", "#0b8a8f")

CYBER = ["Cybersecurity"]
BROAD = ["Cloud & Infrastructure", "Cybersecurity", "Networking/Technology Infrastructure"]

# Security areas shared by most of the large, full-range resellers.
_FULL = ["Cloud Security", "Network Security", "Endpoint Security", "Identity & Access Management",
         "Data Security & Privacy"]
_SERVICES = ["Managed Security Services (MSSP/MDR)", "Incident Response & Forensics"]

# name, initials, website, HQ, founded, size, ticker (None = private),
# categories, segments, tagline, description
LISTINGS = [
    ("ePlus", "EP", "https://www.eplus.com", "Herndon, VA", 1990, "1001-5000", "PLUS", BROAD,
     _FULL + _SERVICES,
     "Technology solutions across AI, security, cloud and networking",
     "Consultative technology solutions provider delivering security, cloud, collaboration, data "
     "center and networking products with advisory and managed services."),
    ("e360", "E3", "https://www.e360.com", "Irvine, CA", 1988, "201-500", None, BROAD,
     _FULL + _SERVICES,
     "Cybersecurity, cloud and digital workplace solutions",
     "Technology consultancy and systems integrator (formerly Entisys360) offering cybersecurity, "
     "cloud, digital workplace, modern infrastructure and managed services."),
    ("GuidePoint Security", "GS", "https://www.guidepointsecurity.com", "Reston, VA", 2011, "1001-5000",
     None, CYBER,
     _FULL + _SERVICES + ["Application Security", "GRC & Compliance", "Penetration Testing/Offensive Security",
                          "Threat Intelligence", "Vulnerability Management"],
     "Cybersecurity solutions for enterprise and government",
     "Cybersecurity-focused solution provider offering advisory, integration and managed services "
     "to enterprise and government organizations."),
    ("AHEAD", "AH", "https://www.ahead.com", "Chicago, IL", 2007, "1001-5000", None, BROAD,
     _FULL + _SERVICES,
     "Digital platforms engineered for modern enterprises",
     "Builds and runs cloud, data, infrastructure and security platforms for enterprises, with "
     "consulting and managed services."),
    ("Armature Systems", "AS", "https://www.armaturesystems.com", "Santa Clara, CA", 2010, "11-50", None, CYBER,
     ["Network Security", "Cloud Security", "Zero Trust/SASE", "Managed Security Services (MSSP/MDR)"],
     "Cybersecurity and network solutions, resale and managed detection",
     "Delivers cybersecurity and network solutions through professional services, technology resale "
     "and 24/7 managed detection and response."),
    ("Optiv", "OP", "https://www.optiv.com", "Denver, CO", 2015, "1001-5000", None, CYBER,
     _FULL + _SERVICES + ["Application Security", "GRC & Compliance", "Threat Intelligence",
                          "Vulnerability Management"],
     "Cybersecurity advisory services and solutions",
     "Cybersecurity solution provider offering advisory, integration and managed services. Formed "
     "in 2015 from Accuvant and FishNet Security; majority owned by KKR."),
    ("Trace3", "T3", "https://www.trace3.com", "Irvine, CA", 2002, "1001-5000", None, BROAD,
     _FULL + _SERVICES,
     "Technology consulting across AI, cloud, data and security",
     "IT consulting and solution provider covering cloud, data, security and infrastructure. Owned "
     "by funds managed by Apollo."),
    ("Presidio", "PR", "https://www.presidio.com", "New York, NY", 2003, "1001-5000", None, BROAD,
     _FULL + _SERVICES,
     "IT solutions for AI, cloud, security and networking",
     "IT solutions provider helping organizations invest in AI, cloud, security and networking."),
    ("SHI International", "SH", "https://www.shi.com", "Somerset, NJ", 1989, "5001-10000", None, BROAD,
     _FULL + _SERVICES,
     "Global IT products and solutions provider",
     "Privately held provider of technology products and services, including security, cloud, data "
     "center and end-user computing."),
    ("Sycomp", "SY", "https://www.sycomp.com", "Foster City, CA", 1994, "201-500", None, BROAD,
     ["Cloud Security", "Endpoint Security", "Network Security"],
     "Global IT services and logistics",
     "Global IT services and logistics provider with expertise in cloud, data center, endpoint "
     "management and security solutions."),
    ("Technologent", "TE", "https://www.technologent.com", "Irvine, CA", 2002, "201-500", None, BROAD,
     ["Cloud Security", "Data Security & Privacy", "GRC & Compliance", "Network Security"],
     "Data management, cybersecurity, cloud and automation",
     "IT solutions provider focused on data management, cybersecurity, modern cloud and digital "
     "automation for enterprises."),
    ("EVOTEK", "EV", "https://www.evotek.com", "San Diego, CA", 2014, "201-500", None, BROAD,
     ["Cloud Security", "Network Security", "Identity & Access Management", "Data Security & Privacy"],
     "The premier enabler of digital business",
     "Solution provider spanning cybersecurity, data center, cloud, mobility, platform engineering "
     "and AIOps."),
    ("TachTech", "TT", "https://tachtech.net", "San Francisco, CA", 2009, "11-50", None, CYBER,
     ["Cloud Security", "Network Security", "SIEM", "Zero Trust/SASE"],
     "Cybersecurity and AI consulting",
     "Engineering-led cybersecurity and AI consulting firm helping organizations build, secure and "
     "scale their technology."),
    ("World Wide Technology (WWT)", "WW", "https://www.wwt.com", "St. Louis, MO", 1990, "10000+", None, BROAD,
     _FULL + _SERVICES,
     "Global technology solutions provider",
     "One of the largest privately held US technology solution providers, covering security, cloud, "
     "networking, data center and AI."),
    ("BridgeIT", "BI", "https://www.bridgeitconsulting.com", "Danville, CA", 2016, "11-50", None, CYBER,
     ["Cloud Security", "Network Security", "Endpoint Security", "Identity & Access Management"],
     "Security-focused reseller in the Bay Area",
     "Bridge IT Consulting is a security-focused value-added reseller serving the San Francisco Bay "
     "Area and West Coast."),
    ("CDW", "CD", "https://www.cdw.com", "Vernon Hills, IL", 1984, "10000+", "CDW", BROAD,
     _FULL + _SERVICES,
     "IT solutions, hardware, software and services",
     "Large multi-brand provider of IT products, solutions and services for business, government, "
     "education and healthcare."),
    ("Defy Security", "DS", "https://defy.boozallen.com", "Canonsburg, PA", 2017, "51-200", "BAH", CYBER,
     _FULL + _SERVICES,
     "Cybersecurity solutions, now Booz Allen Defy",
     "Cybersecurity solutions provider serving enterprises. Acquired by Booz Allen Hamilton (NYSE: "
     "BAH) in April 2026 and now operating as Booz Allen Defy."),
    ("DataSec", "DA", "https://datasec-inc.com", "Fresno, CA", 2015, "1-10", None, CYBER,
     ["Cloud Security", "Data Security & Privacy", "Identity & Access Management", "Endpoint Security",
      "Network Security"],
     "Research, select, deploy and support cybersecurity solutions",
     "Helps organizations research, select, deploy and support cybersecurity solutions across AI, "
     "cloud, data, identity, endpoints and networks."),
]


def _existing(cur, name):
    # "WWT" or "SHI" may already be listed under the shorter or longer name.
    names = {"World Wide Technology (WWT)": ["World Wide Technology", "WWT"],
             "SHI International": ["SHI"], "BridgeIT": ["Bridge IT Consulting"],
             "Defy Security": ["Booz Allen Defy"], "ePlus": ["ePlus inc."]}.get(name, [])
    cur.execute("SELECT id FROM vendors WHERE LOWER(TRIM(company_name)) = ANY(%s) ORDER BY id LIMIT 1",
                ([n.lower() for n in [name] + names],))
    row = cur.fetchone()
    return row[0] if row else None


def load(cur):
    added = tagged = 0
    for i, (name, initials, website, hq, founded, size, ticker, categories, segments, tagline,
            description) in enumerate(LISTINGS):
        vendor_id = _existing(cur, name)
        if vendor_id:
            cur.execute("UPDATE vendors SET is_channel = 1 WHERE id = %s", (vendor_id,))
            tagged += 1
            continue
        cur.execute(
            "INSERT INTO vendors (seller_user_id, company_name, category, tagline, description, website, "
            "accent, initials, company_size, source, hq_location, founded_year, ownership_status, "
            "stock_ticker, is_oem, is_channel) "
            "VALUES (NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, 1) RETURNING id",
            (name, " / ".join(categories), tagline, description, website, _ACCENTS[i % len(_ACCENTS)],
             initials, size, "Reseller list from Kj, 2027-01-01", hq, founded,
             "public" if ticker else "private", ticker))
        vendor_id = cur.fetchone()[0]
        for segment in segments:
            cur.execute("INSERT INTO vendor_segments (vendor_id, segment) VALUES (%s, %s)", (vendor_id, segment))
        for category in categories:
            cur.execute("INSERT INTO vendor_technology_categories (vendor_id, category) VALUES (%s, %s)",
                        (vendor_id, category))
        added += 1
    print(f"reseller listings: {added} added, {tagged} already listed and tagged")
