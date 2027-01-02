import os
import sys
import re
import io
import base64
import html
import json
import sqlite3
import secrets
from functools import wraps
from datetime import datetime, timedelta
from urllib.parse import quote as urlquote

import pytz
from flask import (
    Flask, g, render_template, request, redirect, url_for, session, flash, abort, jsonify, Response,
    send_file
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import HTTPException
from markupsafe import Markup

import db as dbm
import calendar_pages
import team_eval
import tracking
import emailer
import ai_assistant
import richtext
import reminder_mailer

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "buyersforce-dev-secret-key-demo-only")
dbm.init_app(app)


# ---------------------------------------------------------------------------
# Profile fields
# ---------------------------------------------------------------------------

US_STATES = [
    # Pinned first, ahead of the alphabetical list below, for a buyer or
    # seller outside the US (Kj's ask, 2026-11-08, once the Country field
    # made that a real, common case rather than an edge case State never
    # had an honest answer for): "N/A" is a real, required selection --
    # same as every other US_STATE_CODES value -- not a blank/skippable
    # option, so the field still always has *something* on file.
    ("N/A", "Not Applicable"),
    ("AL", "Alabama"), ("AK", "Alaska"), ("AZ", "Arizona"), ("AR", "Arkansas"),
    ("CA", "California"), ("CO", "Colorado"), ("CT", "Connecticut"), ("DE", "Delaware"),
    ("DC", "District of Columbia"), ("FL", "Florida"), ("GA", "Georgia"), ("HI", "Hawaii"),
    ("ID", "Idaho"), ("IL", "Illinois"), ("IN", "Indiana"), ("IA", "Iowa"),
    ("KS", "Kansas"), ("KY", "Kentucky"), ("LA", "Louisiana"), ("ME", "Maine"),
    ("MD", "Maryland"), ("MA", "Massachusetts"), ("MI", "Michigan"), ("MN", "Minnesota"),
    ("MS", "Mississippi"), ("MO", "Missouri"), ("MT", "Montana"), ("NE", "Nebraska"),
    ("NV", "Nevada"), ("NH", "New Hampshire"), ("NJ", "New Jersey"), ("NM", "New Mexico"),
    ("NY", "New York"), ("NC", "North Carolina"), ("ND", "North Dakota"), ("OH", "Ohio"),
    ("OK", "Oklahoma"), ("OR", "Oregon"), ("PA", "Pennsylvania"), ("RI", "Rhode Island"),
    ("SC", "South Carolina"), ("SD", "South Dakota"), ("TN", "Tennessee"), ("TX", "Texas"),
    ("UT", "Utah"), ("VT", "Vermont"), ("VA", "Virginia"), ("WA", "Washington"),
    ("WV", "West Virginia"), ("WI", "Wisconsin"), ("WY", "Wyoming"),
]
US_STATE_CODES = {code for code, _ in US_STATES}

# (ISO 3166-1 alpha-2, name, calling code) for the phone-number country
# picker. Not exhaustive -- covers the countries a B2B tech buyer/seller
# audience is realistically based in. Sorted alphabetically by name, with
# the US pinned first (most of this audience) and "XX" -- a catch-all for
# anyone else, no dial code prefixed, digits just lightly grouped -- pinned
# last since it isn't a real country.
PHONE_COUNTRIES = [
    ("US", "United States", "1"), ("AR", "Argentina", "54"), ("AU", "Australia", "61"),
    ("AT", "Austria", "43"), ("BH", "Bahrain", "973"), ("BD", "Bangladesh", "880"),
    ("BE", "Belgium", "32"), ("BR", "Brazil", "55"), ("BG", "Bulgaria", "359"),
    ("CA", "Canada", "1"), ("CL", "Chile", "56"), ("CN", "China", "86"),
    ("CO", "Colombia", "57"), ("HR", "Croatia", "385"), ("CZ", "Czech Republic", "420"),
    ("DK", "Denmark", "45"), ("EG", "Egypt", "20"), ("EE", "Estonia", "372"),
    ("FI", "Finland", "358"), ("FR", "France", "33"), ("DE", "Germany", "49"),
    ("GH", "Ghana", "233"), ("GR", "Greece", "30"), ("HK", "Hong Kong", "852"),
    ("HU", "Hungary", "36"), ("IS", "Iceland", "354"), ("IN", "India", "91"),
    ("ID", "Indonesia", "62"), ("IE", "Ireland", "353"), ("IL", "Israel", "972"),
    ("IT", "Italy", "39"), ("JP", "Japan", "81"), ("KE", "Kenya", "254"),
    ("KW", "Kuwait", "965"), ("LV", "Latvia", "371"), ("LT", "Lithuania", "370"),
    ("LU", "Luxembourg", "352"), ("MY", "Malaysia", "60"), ("MX", "Mexico", "52"),
    ("NL", "Netherlands", "31"), ("NZ", "New Zealand", "64"), ("NG", "Nigeria", "234"),
    ("NO", "Norway", "47"), ("OM", "Oman", "968"), ("PK", "Pakistan", "92"),
    ("PE", "Peru", "51"), ("PH", "Philippines", "63"), ("PL", "Poland", "48"),
    ("PT", "Portugal", "351"), ("QA", "Qatar", "974"), ("RO", "Romania", "40"),
    ("RU", "Russia", "7"), ("SA", "Saudi Arabia", "966"), ("SG", "Singapore", "65"),
    ("SK", "Slovakia", "421"), ("SI", "Slovenia", "386"), ("ZA", "South Africa", "27"),
    ("KR", "South Korea", "82"), ("ES", "Spain", "34"), ("LK", "Sri Lanka", "94"),
    ("SE", "Sweden", "46"), ("CH", "Switzerland", "41"), ("TW", "Taiwan", "886"),
    ("TH", "Thailand", "66"), ("TR", "Turkey", "90"), ("UA", "Ukraine", "380"),
    ("AE", "United Arab Emirates", "971"), ("GB", "United Kingdom", "44"),
    ("UY", "Uruguay", "598"), ("VN", "Vietnam", "84"), ("XX", "Other / not listed", "")
]


# pytz.country_names uses a handful of short/informal labels rather than
# the commonly recognized name -- GB in particular comes back as
# "Britain (UK)", which Kj flagged (2026-11-08) as reading like the
# United Kingdom was missing from the Country list rather than just
# oddly labeled. Overridden here to "United Kingdom" -- the standard
# short name for that ISO entry ("Great Britain" alone is only the
# island of England/Scotland/Wales, excluding Northern Ireland, so it
# isn't actually the right "full name" for a GB-coded country field --
# this also matches how PHONE_COUNTRIES above already spells GB out.
_COUNTRY_NAME_OVERRIDES = {
    "GB": "United Kingdom",
}


def _build_world_countries():
    """The full ISO 3166-1 country/territory list, for the mandatory
    "Country" field on signup.html / _profile_form.html (added
    2026-11-08, Kj's ask for "an alphabetical country listing... have
    United States always at the top" now that worldwide signups are
    allowed). Sourced from pytz.country_names -- pytz is already a
    dependency (used for the time zone picker below), and its ISO list
    is more complete than the ~70-country PHONE_COUNTRIES shortlist
    above, which only needs to cover common dial codes, not every
    territory. Returns [(code, name), ...], alphabetical by name except
    United States pinned first -- same convention as
    world_timezones_for_picker()'s pinned US zone group. A few of
    pytz's own labels are corrected via _COUNTRY_NAME_OVERRIDES above
    before sorting, so overridden names land alphabetically by their
    corrected spelling, not pytz's."""
    rest = sorted(
        (
            (code, _COUNTRY_NAME_OVERRIDES.get(code, name))
            for code, name in pytz.country_names.items()
            if code != "US"
        ),
        key=lambda item: item[1],
    )
    return [("US", "United States")] + rest


# [(code, name), ...] -- see _build_world_countries. Static, so computed
# once at import time, same as WORLD_TIMEZONES below.
WORLD_COUNTRIES = _build_world_countries()
WORLD_COUNTRY_CODES = {code for code, _ in WORLD_COUNTRIES}
# For displaying a stored country code as a name (e.g. admin's pending-
# signups queue) without a per-template lookup list.
app.jinja_env.globals["WORLD_COUNTRY_NAMES"] = dict(WORLD_COUNTRIES)


def _build_world_timezones():
    """Groups pytz's curated ~430-zone "common_timezones" list by region
    (the part before the first "/") for a worldwide, DST-safe time zone
    picker -- using real IANA identifiers (e.g. "America/New_York") rather
    than the old US-only "Eastern"/"Central"/... labels, which don't mean
    anything outside the US and had no room to grow as BuyersForce expands.
    Returns [(region, [(iana_name, display_label), ...]), ...]."""
    # pytz.common_timezones also includes a few old-style aliases
    # ("US/Eastern", "Canada/Atlantic", ...) for the same cities that
    # already appear under "America/..." -- skip those groups so each
    # zone shows up exactly once instead of twice under different names.
    alias_regions = {"US", "Canada"}
    groups = {}
    standalone = []
    for tz in sorted(pytz.common_timezones):
        label = tz.split("/")[-1].replace("_", " ")
        if "/" in tz:
            region = tz.split("/", 1)[0]
            if region in alias_regions:
                continue
            groups.setdefault(region, []).append((tz, label))
        else:
            standalone.append((tz, label))
    grouped = [(region, groups[region]) for region in sorted(groups)]
    if standalone:
        grouped.append(("Other", standalone))
    return grouped


# [(region, [(iana_name, display_label), ...]), ...] -- see
# _build_world_timezones. The region groupings and city names are static,
# so this is computed once at import time; each option's GMT offset is
# NOT baked in here since it can flip across a DST boundary while the
# server keeps running -- see world_timezones_for_picker().
WORLD_TIMEZONES = _build_world_timezones()
WORLD_TIMEZONE_CODES = set(pytz.common_timezones)

# The four continental US zones, pinned at the top of the time zone picker
# ahead of the alphabetical region groups -- most of BuyersForce's early
# users are US-based, so Eastern/Central/Mountain/Pacific are what most
# people will be looking for first. Same IANA zones as LEGACY_TIMEZONE_MAP
# below (minus Alaska/Hawaii, which aren't pinned).
US_QUICK_TIMEZONES = [
    ("America/New_York", "Eastern"),
    ("America/Chicago", "Central"),
    ("America/Denver", "Mountain"),
    ("America/Los_Angeles", "Pacific"),
]


def _gmt_offset_label(iana_name):
    """Current UTC offset for an IANA zone, formatted like "GMT-4" or
    "GMT+5:30" -- computed fresh per call (not cached) so it's always
    correct even right after a DST transition, without needing a deploy."""
    offset = datetime.now(pytz.timezone(iana_name)).utcoffset()
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    hours, minutes = divmod(abs(total_minutes), 60)
    return f"GMT{sign}{hours}" + (f":{minutes:02d}" if minutes else "")


def world_timezones_for_picker():
    """WORLD_TIMEZONES, with a "United States" group of the four pinned
    zones prepended and every option's label annotated with its current
    GMT offset -- e.g. "Eastern (GMT-4)", "New York (GMT-4)". Called per
    request (not cached at import time) so offsets stay accurate."""
    us_group = ("United States", [
        (iana, f"{label} ({_gmt_offset_label(iana)})") for iana, label in US_QUICK_TIMEZONES
    ])
    rest = [
        (region, [(iana, f"{label} ({_gmt_offset_label(iana)})") for iana, label in zones])
        for region, zones in WORLD_TIMEZONES
    ]
    return [us_group] + rest

# Old pre-worldwide values, migrated to real IANA zones by migrate.py's
# _migrate_legacy_timezones -- kept here only so nothing else has to guess
# at the mapping if it's ever needed again.
LEGACY_TIMEZONE_MAP = {
    "Eastern": "America/New_York",
    "Central": "America/Chicago",
    "Mountain": "America/Denver",
    "Pacific": "America/Los_Angeles",
    "Alaska": "America/Anchorage",
    "Hawaii": "Pacific/Honolulu",
}

# Starting vocabulary for "Sub-Categories / Segments" -- matches the
# categories used when compiling seed_data/vendor_seed_list.json from
# GitHub's awesome-cybersecurity list, CB Insights market maps, and
# Momentum Cyber's Cybersecurity Almanac. This list is now HISTORICAL: it's
# only read by migrate.py's one-time seed of the technology_segments table
# (mirrored there, not imported, since migrate.py is a standalone script).
# The live, seller/admin-extensible source of truth is that DB table --
# see all_technology_segments() -- so a value added there after launch
# won't appear in this constant, and nothing in this file should validate
# against CYBERSECURITY_SEGMENTS anymore.
CYBERSECURITY_SEGMENTS = [
    "API Security",
    "Application Security",
    "Backup & Ransomware Recovery",
    "Cloud Security",
    "Data Security & Privacy",
    "Email Security",
    "Endpoint Security",
    "Fraud & Identity Management",
    "GRC & Compliance",
    "Identity & Access Management",
    "Incident Response & Forensics",
    "IoT/OT Security",
    "Managed Security Services (MSSP/MDR)",
    "Mobile Security",
    "Network Security",
    "Penetration Testing/Offensive Security",
    "Security Awareness Training",
    "SIEM",
    "SOAR",
    "Supply Chain/Third-Party Risk",
    "Threat Intelligence",
    "Vulnerability Management",
    "Zero Trust/SASE",
]

# Company-size bands used for both the seed data (see the research agent's
# bucketing) and the buyer directory's size filter -- ordered smallest to
# largest rather than alphabetically (a plain DISTINCT+ORDER BY on the text
# values would put "10000+" before "51-200").
COMPANY_SIZE_BANDS = [
    "1-10", "11-50", "51-200", "201-500", "501-1000",
    "1001-5000", "5001-10000", "10000+",
]


# Support request categories -- shown as a select on the Support page and
# used to badge/filter requests on the admin side. Values are stored on
# support_requests.category; labels are what the user sees.
SUPPORT_CATEGORIES = [
    ("tech_support", "Technical support"),
    ("bug_report", "Report a bug or issue"),
    ("feature_request", "Feature enhancement request"),
    ("other", "Something else"),
]
SUPPORT_CATEGORY_LABELS = dict(SUPPORT_CATEGORIES)

# Shared label + color per engineering_status, used wherever a ticket's
# disposition needs to show as a colored badge: Engineering Queue's own
# section list (support_engineering.html) and, as of Kj's 2026-11-07
# request, the status badge on each ticket row in Support Queue's "All
# tickets" (support_body() in support_queue.html) -- once a ticket's
# been dispositioned, the badge shows what was done (Queued for Claude,
# Deferred, etc.) instead of just "Open". 'none' has no entry on
# purpose: that case falls back to the ticket's own status (open / in
# progress / resolved) instead.
ENGINEERING_STATUS_META = {
    "action_requested": {"label": "Queued for Claude", "color": "var(--critical)"},
    "build_ready": {"label": "Build ready", "color": "var(--brand-mcm-coral)"},
    "approved_to_ship": {"label": "Approved to ship", "color": "var(--brand-mcm-mustard)"},
    "shipped": {"label": "Shipped", "color": "var(--good)"},
    "admin_completed": {"label": "Completed by admin", "color": "var(--good)"},
    "deferred": {"label": "Deferred", "color": "var(--brand)"},
    "rejected": {"label": "Rejected", "color": "var(--ink-muted)"},
}
app.jinja_env.globals["ENGINEERING_STATUS_META"] = ENGINEERING_STATUS_META

# A reserved, never-shown thread subject that marks a thread as one
# dedicated support ticket's own conversation (see
# create_support_ticket_thread below). Tagging it this way -- rather than
# adding a new thread type -- is what lets get_or_create_direct_thread's
# lookup (used by vendor-suggestion flows, eval shares, etc.) keep working
# unchanged: it only ever matches the ordinary subject='' contact thread,
# never one of these one-ticket-only threads.
SUPPORT_TICKET_THREAD_SUBJECT = "__support_ticket__"


# "Technology Category" -- BuyersForce's top-level vendor classification,
# shown ahead of "Sub-Categories / Segments" everywhere a vendor is
# classified or a buyer filters. Multi-select, seller/admin-extensible;
# see the technology_categories DB table and all_technology_categories().
# (Replaces the old single-value, cybersecurity-only technology_category
# column/select -- that column is left in place but no longer read or
# written, kept only for any historical row that still has it.)

# Vendor-directory listing requests -- see the vendor_requests table.
VENDOR_REQUEST_KIND_LABELS = {
    "buyer_referral": "Buyer suggestion",
    "seller_referral": "Seller suggestion",
    "seller_signup": "Vendor self-listing",
}


# Discover-page sort options -- "alphabetically" (company name) or
# "numerically" (company size band / founded year) so buyers can jump
# straight to a vendor while scanning a long, filtered list.
DISCOVER_SORT_OPTIONS = [
    ("name_asc", "Name (A-Z)"),
    ("name_desc", "Name (Z-A)"),
    ("size_desc", "Company size (largest first)"),
    ("size_asc", "Company size (smallest first)"),
    ("founded_desc", "Founded year (newest first)"),
    ("founded_asc", "Founded year (oldest first)"),
]
DISCOVER_SORT_KEYS = {key for key, _label in DISCOVER_SORT_OPTIONS}

# Jump-to-letter strip on Discover -- "#" buckets any company name that
# doesn't start with A-Z (a digit or symbol), so every vendor always has a
# bucket even before the taxonomy grows.
DISCOVER_JUMP_LETTERS = ["#"] + [chr(c) for c in range(ord("A"), ord("Z") + 1)]

# BuyersForce-native crowdsourced vendor ratings. Two phases per buyer per
# vendor: an "evaluation" rating (submitted any time a buyer is actively
# evaluating/shortlisting/has selected a vendor) and a "production" check-in
# rating, which only opens up RATING_CHECKIN_DAYS after the buyer marks a
# vendor "selected" -- the idea being the initial read on a vendor may not
# hold up once a team has actually lived with it. Both phases score the same
# three underlying dimensions (plus an overall) so aggregates are directly
# comparable, but the QUESTION WORDING differs by phase -- pre-sales framing
# for evaluation, lived-with-it framing for production -- since Kevin wants
# the production questions to reflect what only becomes apparent after go-live.
RATING_PHASES = ("evaluation", "production")
RATING_PHASE_LABELS = {"evaluation": "Evaluation", "production": "90-Day Check-in"}
RATING_DIMENSIONS = [
    ("product_score", "Product & technical fit"),
    ("support_score", "Customer service & support"),
    ("sales_score", "Sales team & buying experience"),
]
RATING_PHASE_QUESTIONS = {
    "evaluation": {
        "product_score": "How well did the product meet your technical requirements during evaluation?",
        "support_score": "How responsive and helpful was their team during the sales process?",
        "sales_score": "How was the sales experience -- transparency, pricing, negotiation?",
        "overall_score": "Overall, how would you rate this vendor based on your evaluation?",
    },
    "production": {
        "product_score": "Now that it's deployed, how well does the product perform in production?",
        "support_score": "How has their customer support/service been since go-live?",
        "sales_score": "How has the ongoing account relationship been -- renewals, upsells, responsiveness?",
        "overall_score": "Overall, now that you've lived with it, how would you rate this vendor?",
    },
}
# How many days after "selected" the production check-in becomes available.
# No scheduled-job/reminder-email infrastructure exists yet (see emailer.py --
# it's used for invites only), so eligibility is computed on-page-load
# instead of via a proactive reminder: buyer_dashboard() surfaces a banner
# for any selected vendor that has crossed this threshold without a
# check-in yet, whenever the buyer happens to visit.
RATING_CHECKIN_DAYS = 90

# Discover lets a buyer select up to this many vendors to research
# side-by-side on Compare; Compare's own "Short List" checkboxes then let
# them down-select to a smaller set to actually move into Evaluations.
DISCOVER_COMPARE_MAX = 5
SHORTLIST_MOVE_MAX = 3

# Pipeline order for shortlist.status, used by bump_shortlist_forward() below
# so a bulk action (like Compare's "Move to Evaluation") only ever advances a
# vendor's status, never regresses one a buyer already pushed further along
# (e.g. already 'selected'). 'passed' is intentionally left out -- a buyer
# who passed on a vendor has to bring it back manually, not via a bulk action.
SHORTLIST_PIPELINE_ORDER = {"discovered": 0, "shortlisted": 1, "evaluating": 2, "selected": 3}


def vendor_favicon_url(website):
    """Best-effort logo image for a vendor card, derived from their
    website via Google's public favicon service -- no API key or account
    needed (Clearbit's old free logo API was shut down in Dec 2025, and
    every modern replacement requires a signup). Quality varies -- some
    domains only have a small/generic icon -- so callers always keep the
    initials/accent badge as a fallback (see the vendor-logo-wrap markup)
    for when this doesn't load or doesn't look right."""
    if not website:
        return None
    domain = website.strip()
    domain = re.sub(r"^https?://", "", domain, flags=re.IGNORECASE)
    domain = domain.split("/")[0]
    domain = re.sub(r"^www\.", "", domain, flags=re.IGNORECASE)
    if not domain:
        return None
    return f"https://www.google.com/s2/favicons?domain={domain}&sz=128"


app.jinja_env.globals["vendor_favicon_url"] = vendor_favicon_url


def vendor_display_logo_url(v):
    """Precedence for a vendor's displayed logo, given a row/dict that
    includes logo_upload_data_url, logo_link_url, wiki_logo_url, and
    website: a seller-uploaded image wins, then a seller-provided direct
    link, then the admin-curated Wikipedia logo, then a favicon guess from
    the website. None means the caller falls back to the initials badge
    (every logo-wrap template already does this)."""
    return (
        v.get("logo_upload_data_url")
        or v.get("logo_link_url")
        or v.get("wiki_logo_url")
        or vendor_favicon_url(v.get("website"))
    )


def company_logo_url(user_id):
    """The company logo to show beside a person on the Messages pages, or
    None. A seller's comes from their vendor listing; a buyer's from their
    own profile, else a buyer colleague's at the same company."""
    if not user_id:
        return None
    cache = g.setdefault("company_logos", {})
    if user_id in cache:
        return cache[user_id]
    person = g.get("user_rows", {}).get(user_id) or dbm.query(
        "SELECT id, role, company, is_admin, company_logo_data_url FROM users WHERE id=?",
        (user_id,), one=True,
    )
    logo = None
    if person:
        company = (person["company"] or "").strip()
        if person["is_admin"] or person["role"] == "admin":
            logo = url_for("static", filename="img/favicon.svg")
        elif person["role"] == "seller":
            vendor = seller_company_vendor(person)
            logo = vendor_display_logo_url(vendor) if vendor else None
        else:
            logo = person["company_logo_data_url"]
            if not logo and company:
                by_company = g.setdefault("colleague_logos", {})
                key = company.lower()
                if key not in by_company:
                    colleague = dbm.query(
                        "SELECT company_logo_data_url FROM users WHERE role='buyer' "
                        "AND company_logo_data_url IS NOT NULL AND LOWER(TRIM(company))=LOWER(?) "
                        "ORDER BY id LIMIT 1",
                        (company,), one=True,
                    )
                    by_company[key] = colleague["company_logo_data_url"] if colleague else None
                logo = by_company[key]
    cache[user_id] = logo
    return logo


app.jinja_env.globals["company_logo_url"] = company_logo_url


def buyer_outreach_badge(row, prefix=""):
    """The single badge shown to sellers for a buyer's "Open to Outreach"
    setting -- leads dashboard, conversation header. `row` is a user row
    (or an aliased projection of one, e.g. seller_leads()'s buyer_-prefixed
    columns -- pass prefix="buyer_" for that shape). Shows the strongest
    signal only when more than one sub-option is checked, in this order:
    Open to Buy > Marketing & Events > Informational Only > Not Seeking
    Outreach. Returns None (no badge) when outreach isn't enabled at all,
    matching today's "no badge" look for anyone who hasn't opted in."""
    if not row or not row.get(prefix + "outreach_enabled"):
        return None
    if row.get(prefix + "open_to_buy"):
        return {"label": "Open to Buy", "css_class": "badge-brand"}
    if row.get(prefix + "outreach_marketing_events"):
        return {"label": "Marketing & Events", "css_class": "badge-good"}
    if row.get(prefix + "outreach_informational"):
        return {"label": "Informational Only", "css_class": "badge-neutral"}
    if row.get(prefix + "outreach_none"):
        return {"label": "Not Seeking Outreach", "css_class": "badge-warning"}
    return None


app.jinja_env.globals["buyer_outreach_badge"] = buyer_outreach_badge

# Shown wherever a buyer-facing screen links out to a vendor's own website
# (Discover's vendor profile, Compare, and an evaluation's header) --
# BuyersForce doesn't control what happens after that click, and most
# vendor sites run their own analytics, so buyers should know they may be
# tracked (clicks, time on page, etc.) once they leave. A single constant
# so the wording can't drift between the three places it appears.
EXTERNAL_LINK_PRIVACY_NOTE = (
    "Leaving BuyersForce — the vendor's site may track this visit (clicks, time on page, and more)."
)
app.jinja_env.globals["EXTERNAL_LINK_PRIVACY_NOTE"] = EXTERNAL_LINK_PRIVACY_NOTE

# The EULA/Privacy Policy text version (templates/legal_eula.html,
# legal_privacy.html) that a new signup is agreeing to. Bump the date
# string here (and the matching "Effective Date" line atop each
# document) whenever those documents materially change -- signup()
# and accept_invite() stamp this exact value onto users.legal_version
# at the moment of acceptance, so we always know which text version
# a given person agreed to. New signups only (Kj's call, 2026-11-08):
# there's no retroactive consent gate for already-active users.
LEGAL_DOC_VERSION = "2026-11-08"
LEGAL_DOC_EFFECTIVE_DATE = "November 8, 2026"
app.jinja_env.globals["LEGAL_DOC_EFFECTIVE_DATE"] = LEGAL_DOC_EFFECTIVE_DATE

# Checked dynamically against the user row rather than tracked with a
# stored flag, so there's nothing that can drift out of sync. role,
# company, and email are guaranteed non-blank by the users table itself
# (set by an admin at invite time), so they aren't re-checked here.
PROFILE_REQUIRED_FIELDS = (
    "first_name", "last_name", "personal_email", "phone", "state", "title", "timezone", "country",
)

# Endpoints reachable even with an incomplete profile: auth/public pages
# and the completion screen itself. Everything else redirects a buyer or
# seller with a missing required field to complete_profile.
PROFILE_EXEMPT_ENDPOINTS = {"static", "landing", "login", "logout", "signup", "accept_invite", "complete_profile",
                            "meeting_invite", "meeting_invite_file", "meeting_invite_photo",
                            "calendar_feed"}


def profile_is_complete(user):
    if not all((user.get(f) or "").strip() for f in PROFILE_REQUIRED_FIELDS):
        return False
    # LinkedIn is required too, unless they've told us they don't have one --
    # see the no_linkedin checkbox in _profile_form.html / signup.html.
    if not user.get("no_linkedin") and not (user.get("linkedin_url") or "").strip():
        return False
    return True


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

@app.before_request
def load_logged_in_user():
    user_id = session.get("user_id")
    if user_id is None:
        g.user = None
    else:
        g.user = dbm.query("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    # "View as" mode: an admin can look at the platform through a buyer's or
    # seller's eyes without a separate login. While this is set, g.user is
    # the account being viewed (so every existing buyer/seller page just
    # works, unchanged) and impersonator_id remembers who to snap back to.
    g.impersonating = session.get("impersonator_id") is not None
    g.unread_count = unread_count_for(g.user) if g.user and g.user["role"] in ("buyer", "seller", "admin") else 0
    # Nav badges for the two admin-only queue pages (Kj's request,
    # 2026-11-07; redefined 2026-11-07 per his follow-up on what "new"
    # should mean for each), same spirit as g.unread_count above: a
    # cheap count computed on every request so the badge is right no
    # matter which page admin is actually on.
    # Support Queue: ticket-shaped threads admin hasn't read yet (same
    # unread tracking g.unread_count itself uses) -- clicking a ticket's
    # mark-as-read toggle, replying, or dispositioning it (any of the
    # engineering-decide/status/decide routes below all call
    # mark_thread_read too) clears it, exactly like Messages' own badge.
    # This replaced an earlier version keyed off support_requests.status
    # == 'open', which never moved just by looking at a ticket.
    # Engineering Queue: tickets freshly queued for Claude to build
    # (engineering_status='action_requested', "Queued for Claude") --
    # i.e. something NEW just entered the build pipeline. This replaced
    # an earlier version keyed off engineering_status='none', which
    # only duplicated Support Queue's own "not yet decided" set instead
    # of meaning anything distinct about Engineering Queue itself.
    g.calendar_count = dbm.query(
        "SELECT COUNT(*) AS n FROM thread_meeting_attendees a JOIN thread_meetings m ON m.id = a.meeting_id "
        "WHERE a.user_id=? AND a.response='invited' AND m.status='scheduled' AND m.starts_at >= ?",
        (g.user["id"], datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")), one=True
    )["n"] if g.user else 0
    if g.user:
        today_text = datetime.utcnow().strftime("%Y-%m-%d")
        g.calendar_count += dbm.query(
            "SELECT COUNT(*) AS n FROM calendar_attendees a JOIN calendar_events e ON e.id = a.event_id "
            "WHERE a.user_id=? AND a.response='invited' AND (e.end_date >= ? OR "
            "(e.repeat <> 'none' AND (e.repeat_until IS NULL OR e.repeat_until >= ?)))",
            (g.user["id"], today_text, today_text), one=True
        )["n"]
    if g.user and g.user["role"] == "admin":
        g.support_queue_count = dbm.query(
            "SELECT COUNT(*) AS n FROM threads t " + thread_reads_join_sql() + " "
            "WHERE t.type='direct' AND (t.participant_a_id=? OR t.participant_b_id=?) "
            "AND (COALESCE(tr.manually_unread, false) OR EXISTS ("
            "SELECT 1 FROM messages um WHERE um.thread_id=t.id AND um.sender_user_id <> ? "
            "AND um.id > COALESCE(tr.last_read_message_id, 0))) "
            "AND (EXISTS (SELECT 1 FROM support_requests sr WHERE sr.thread_id=t.id) "
            "OR EXISTS (SELECT 1 FROM vendor_requests vr WHERE vr.thread_id=t.id))",
            (g.user["id"], g.user["id"], g.user["id"], g.user["id"]), one=True
        )["n"]
        g.engineering_queue_count = dbm.query(
            "SELECT COUNT(*) AS n FROM support_requests WHERE engineering_status = 'action_requested'", one=True
        )["n"]
    else:
        g.support_queue_count = 0
        g.engineering_queue_count = 0


@app.before_request
def enforce_profile_completion():
    # Forces buyers/sellers -- including accounts that existed before this
    # feature shipped -- through a mandatory profile screen the first time
    # they hit any real page with a required field still missing. Admins
    # and "view as" sessions are exempt: an admin looking through a buyer's
    # eyes shouldn't get stuck filling out that buyer's profile for them.
    if not g.user or g.user["role"] not in ("buyer", "seller"):
        return
    if g.impersonating:
        return
    if request.endpoint in PROFILE_EXEMPT_ENDPOINTS:
        return
    if not profile_is_complete(g.user):
        return redirect(url_for("complete_profile"))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please sign in to continue.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(role):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                flash("Please sign in to continue.", "error")
                return redirect(url_for("login"))
            # Super-admin override: Kevin's own admin account (is_admin=1)
            # can reach any buyer/seller-gated view directly, and so can he
            # while impersonating someone via "View as" (session's
            # impersonator_id survives the session-user-id swap in
            # admin_view_as) -- otherwise viewing as a buyer would still
            # block him from seller-only pages and vice versa.
            is_super_admin = bool(g.user["is_admin"]) or bool(session.get("impersonator_id"))
            if g.user["role"] != role and not is_super_admin:
                flash(f"That area is for {role}s.", "error")
                return redirect(home_for_role(g.user["role"]))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please sign in to continue.", "error")
            return redirect(url_for("login"))
        if not g.user["is_admin"]:
            flash("That area is for administrators.", "error")
            return redirect(home_for_role(g.user["role"]))
        return view(*args, **kwargs)
    return wrapped


def home_for_role(role):
    if role == "admin":
        return url_for("admin_dashboard")
    return url_for("buyer_dashboard" if role == "buyer" else "seller_dashboard")


def get_admin_user():
    """The BuyersForce admin account that support requests (and, in the
    future, listing-claim approvals) route to. There's exactly one today
    (Kevin) -- SELECT ... LIMIT 1 rather than hardcoding the id so this
    keeps working if a second admin is ever seeded."""
    return dbm.query("SELECT * FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1", one=True)


def log_activity(user_id, verb, detail=""):
    dbm.execute(
        "INSERT INTO activity_log (user_id, verb, detail) VALUES (?, ?, ?)",
        (user_id, verb, detail),
    )


# Every created_at/resolved_at/etc. timestamp in the database is stored in
# UTC -- Postgres's now() (via to_char(now(), ...)) and Python's
# datetime.utcnow() both are. fmt_time below converts that into whatever
# timezone the page's viewer should see, instead of just printing the raw
# UTC clock as if it were already local (which is what it did before, and
# is why support-ticket times looked wrong on the admin side). BuyersForce
# itself is based in the Pacific timezone, so that's the fallback for
# anyone who hasn't set their own timezone in Account settings.
DISPLAY_TIMEZONE_FALLBACK = "America/Los_Angeles"


def _display_timezone():
    user = g.get("user")
    tz_name = user["timezone"] if user and user.get("timezone") else None
    if tz_name and tz_name in WORLD_TIMEZONE_CODES:
        return pytz.timezone(tz_name)
    return pytz.timezone(DISPLAY_TIMEZONE_FALLBACK)


def fmt_time(value):
    if not value:
        return ""
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            dt = datetime.strptime(value, pattern)
            local_dt = pytz.UTC.localize(dt).astimezone(_display_timezone())
            return local_dt.strftime("%b %-d, %Y · %-I:%M %p")
        except ValueError:
            continue
    return value


app.jinja_env.filters["fmt_time"] = fmt_time


def fmt_date(value):
    """Same parsing as fmt_time, but date only -- for places like "started"
    / "closed" on the Evaluate page where a backdated closed_at (a user
    picking just a day, not a time, when closing an evaluation) always
    carries a midnight 00:00:00 that isn't meaningful and shouldn't be
    shown as if it were the actual time of day."""
    if not value:
        return ""
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(value, pattern)
            return dt.strftime("%b %-d, %Y")
        except ValueError:
            continue
    return value


app.jinja_env.filters["fmt_date"] = fmt_date


def fmt_filesize(num_bytes):
    """Human-readable file size for a project artifact's listing (e.g.
    "240 KB", "3.1 MB") -- num_bytes is the original upload size
    (eval_project_artifacts.size_bytes), not the base64-inflated
    stored length."""
    if not num_bytes:
        return "0 B"
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


app.jinja_env.filters["fmt_filesize"] = fmt_filesize


def fmt_ordinal(n):
    """1 -> "1st", 2 -> "2nd", 3 -> "3rd", 4 -> "4th", 11-13 -> "th" (not
    "st"/"nd"/"rd") -- used for both the weighted-score rank tag and the
    "Your pick" dropdown on project_detail.html, so every place that
    shows a vendor's standing uses the exact same wording."""
    n = int(n)
    if 11 <= n % 100 <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


app.jinja_env.filters["fmt_ordinal"] = fmt_ordinal


# ---------------------------------------------------------------------------
# Public / marketing
# ---------------------------------------------------------------------------

@app.route("/")
def landing():
    if g.user:
        return redirect(home_for_role(g.user["role"]))
    return render_template("landing.html")


# Public, no-login-required: linked (each as its own page, opened in a
# new tab) from signup.html's and accept_invite.html's new-account
# consent checkbox, and from the site footer. See LEGAL_DOC_VERSION
# above for the versioning convention.
@app.route("/legal/eula")
def legal_eula():
    return render_template("legal_eula.html")


@app.route("/legal/privacy")
def legal_privacy():
    return render_template("legal_privacy.html")


def _send_work_email_verification(user_id, work_email, first_name):
    """Generates a fresh verify token for a just-submitted (or
    re-sent -- see admin_resend_work_email_verification) signup
    request, stores it, and emails the link. Informational only on
    Access Control (Kj's explicit call, 2026-11-08) -- never blocks
    admin_approve_signup."""
    token = secrets.token_urlsafe(32)
    dbm.execute(
        "UPDATE users SET work_email_verify_token=?, work_email_verify_sent_at=? WHERE id=?",
        (token, datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), user_id),
    )
    emailer.send_work_email_verification(
        work_email, first_name, url_for("verify_work_email", token=token, _external=True)
    )


@app.route("/verify-work-email/<token>")
def verify_work_email(token):
    """Public, no login required -- the link from
    emailer.send_work_email_verification. Marks work_email_verified_at
    so the badge on Access Control's pending-signups list (templates/
    admin/dashboard.html) flips to verified; doesn't touch
    account_status, and never blocks or auto-approves anything -- Kj
    still reviews and decides every request himself."""
    user = dbm.query(
        "SELECT * FROM users WHERE work_email_verify_token = ? AND work_email_verify_token IS NOT NULL",
        (token,), one=True,
    )
    already_verified = bool(user and user["work_email_verified_at"])
    if user and not already_verified:
        dbm.execute(
            "UPDATE users SET work_email_verified_at=? WHERE id=?",
            (datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), user["id"]),
        )
    return render_template(
        "verify_work_email.html", valid=bool(user), already_verified=already_verified,
    )


@app.route("/signup", methods=("GET", "POST"))
def signup():
    # Self-signup: anyone can request an account, but it starts 'pending'
    # and can't log in until a BuyersForce admin approves it (see
    # admin_approve_signup / admin_deny_signup) -- Kj reviews each one,
    # including the required LinkedIn link, before granting access.
    if g.user:
        return redirect(home_for_role(g.user["role"]))
    if request.method == "POST":
        role = request.form.get("role", "").strip()
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        company = request.form.get("company", "").strip()
        title = request.form.get("title", "").strip()
        work_email = request.form.get("email", "").strip().lower()
        personal_email = request.form.get("personal_email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        phone_country = (request.form.get("phone_country", "US").strip().upper() or "US")[:2]
        country = request.form.get("country", "").strip().upper()
        state = request.form.get("state", "").strip().upper()
        linkedin_url = request.form.get("linkedin_url", "").strip()
        no_linkedin = request.form.get("no_linkedin") == "on"
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        agree_legal = request.form.get("agree_legal") == "on"
        types = _parse_company_types(request.form.getlist("company_types")) if role == "seller" else []

        if no_linkedin:
            # Some people genuinely don't have a LinkedIn account. We still
            # want to know that explicitly (rather than a blank field that
            # could just be someone skipping a required field), so it's
            # stored as its own flag and linkedin_url is cleared regardless
            # of what was submitted for it.
            linkedin_url = ""

        error = None
        if role not in ("buyer", "seller"):
            error = "Choose whether you're a buyer or a seller."
        elif not all((first_name, last_name, company, title, work_email, personal_email,
                      phone, country, state, password)):
            error = "All fields are required."
        elif role == "seller" and not types:
            error = "Choose at least one company type."
        elif "@" not in work_email:
            error = "Work email doesn't look like a valid email address."
        elif "@" not in personal_email:
            error = "Personal email doesn't look like a valid email address."
        elif country not in WORLD_COUNTRY_CODES:
            error = "Choose a valid country."
        elif state not in US_STATE_CODES:
            error = "Choose a valid US state."
        elif not no_linkedin and not linkedin_url:
            error = "LinkedIn is required, or check \"I don't have a LinkedIn account.\""
        elif not no_linkedin and "linkedin.com" not in linkedin_url.lower():
            error = "That doesn't look like a LinkedIn URL -- we need it to verify your request."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != confirm:
            error = "Passwords don't match."
        elif not agree_legal:
            error = "You must agree to the End User License Agreement and Privacy Policy to request an account."
        elif dbm.query("SELECT id FROM users WHERE email = ?", (work_email,), one=True):
            error = "An account already exists (or is pending review) for that email."

        if error:
            flash(error, "error")
            form_data = request.form.to_dict()
            form_data["no_linkedin"] = no_linkedin
            form_data["agree_legal"] = agree_legal
            form_data["company_types"] = types
            return render_template(
                "signup.html", us_states=US_STATES, phone_countries=PHONE_COUNTRIES,
                world_countries=WORLD_COUNTRIES, form_data=form_data,
            )

        new_user_id = dbm.execute(
            "INSERT INTO users (role, name, first_name, last_name, email, password_hash, company, "
            "title, personal_email, phone, phone_country, country, state, linkedin_url, no_linkedin, "
            "account_status, legal_accepted_at, legal_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
            (role, f"{first_name} {last_name}", first_name, last_name, work_email,
             generate_password_hash(password), company, title, personal_email, phone, phone_country,
             country, state, linkedin_url, int(no_linkedin),
             datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), LEGAL_DOC_VERSION),
        )
        if types:
            # reaches the listing when the account is approved
            dbm.execute("UPDATE users SET company_types=? WHERE id=?", (",".join(types), new_user_id))
        _send_work_email_verification(new_user_id, work_email, first_name)
        return render_template("signup_pending.html")
    return render_template(
        "signup.html", us_states=US_STATES, phone_countries=PHONE_COUNTRIES,
        world_countries=WORLD_COUNTRIES, form_data={},
    )


@app.route("/join-as-vendor", methods=("GET", "POST"))
def vendor_signup():
    """Public, no-login-required: how a vendor who isn't a BuyersForce
    member yet -- and so can't reach the buyer-only Discover page or its
    "suggest a vendor" form -- gets their own company listed. Reachable
    from the landing page's Sellers section and from a link on Discover's
    "Don't see a company here?" box. Approving the resulting vendor_requests
    row (see admin_vendor_request_decide) is what actually creates their
    seller account and vendor listing."""
    if request.method == "POST":
        company_name = request.form.get("company_name", "").strip()
        website = request.form.get("website", "").strip()
        contact_name = request.form.get("contact_name", "").strip()
        contact_title = request.form.get("contact_title", "").strip()
        contact_email = request.form.get("contact_email", "").strip().lower()
        contact_phone = request.form.get("contact_phone", "").strip()
        types = _parse_company_types(request.form.getlist("company_types"))
        if not types:
            flash("Choose at least one company type.", "error")
        if not types or not all((company_name, website, contact_name, contact_title, contact_email, contact_phone)):
            flash(
                "Company type, company name, website, and your name/title/email/phone are all required "
                "so a BuyersForce admin can reach you.", "error",
            )
            form_data = request.form.to_dict()
            form_data["segments"] = request.form.getlist("segments")
            form_data["technology_categories"] = request.form.getlist("technology_categories")
            form_data["company_types"] = types
            return render_template(
                "vendor_signup.html", all_segments=all_technology_segments(),
                all_technology_categories=all_technology_categories(),
                company_sizes=COMPANY_SIZE_BANDS, form_data=form_data,
            )

        new_category = _ensure_technology_category(request.form.get("new_technology_category", ""))
        technology_categories = _parse_proposed_technology_categories(
            ",".join(request.form.getlist("technology_categories"))
        )
        if new_category and new_category not in technology_categories:
            technology_categories.append(new_category)

        new_segment = _ensure_technology_segment(request.form.get("new_segment", ""))
        segments = _parse_proposed_segments(",".join(request.form.getlist("segments")))
        if new_segment and new_segment not in segments:
            segments.append(new_segment)

        company_size = request.form.get("company_size", "").strip()
        if company_size not in COMPANY_SIZE_BANDS:
            company_size = None
        founded_year = request.form.get("founded_year", "").strip()
        founded_year = int(founded_year) if founded_year.isdigit() else None
        hq_location = request.form.get("hq_location", "").strip()
        tagline = request.form.get("tagline", "").strip()
        description = request.form.get("description", "").strip()

        dbm.execute(
            "INSERT INTO vendor_requests (kind, company_name, website, tagline, description, "
            "proposed_segments, proposed_technology_categories, company_size, founded_year, "
            "hq_location, contact_name, contact_title, contact_email, contact_phone, proposed_types) "
            "VALUES ('seller_signup', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (company_name, website, tagline, description, ",".join(segments),
             ",".join(technology_categories), company_size, founded_year, hq_location,
             contact_name, contact_title, contact_email, contact_phone, ",".join(types)),
        )

        admin = get_admin_user()
        if admin:
            emailer.send_email(
                admin["email"],
                subject=f"New vendor wants to list on BuyersForce: {company_name}",
                text=(
                    f"{contact_name} ({contact_title}) submitted {company_name} to be listed on "
                    f"BuyersForce.\n\nWebsite: {website}\nContact: {contact_email} · {contact_phone}\n\n"
                    f"Review it in your admin dashboard: {url_for('admin_access_control', _external=True)}"
                ),
                reply_to=contact_email,
            )
        return render_template("vendor_signup_pending.html", company_name=company_name)

    return render_template(
        "vendor_signup.html", all_segments=all_technology_segments(),
        all_technology_categories=all_technology_categories(),
        company_sizes=COMPANY_SIZE_BANDS, form_data={},
    )


@app.route("/login", methods=("GET", "POST"))
def login():
    if g.user:
        return redirect(home_for_role(g.user["role"]))
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        user = dbm.query("SELECT * FROM users WHERE email = ?", (email,), one=True)
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Incorrect email or password.", "error")
        elif user["account_status"] == "pending":
            flash(
                "Your account request is still pending BuyersForce approval. "
                "We'll email you once it's been reviewed.", "error",
            )
        elif user["account_status"] == "denied":
            flash("This account request wasn't approved. Contact BuyersForce if you believe this is an error.", "error")
        elif user["account_status"] == "revoked":
            flash("Your BuyersForce access has been removed. Contact your BuyersForce admin if you believe this is an error.", "error")
        else:
            session.clear()
            session["user_id"] = user["id"]
            return redirect(home_for_role(user["role"]))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/accept-invite/<token>", methods=("GET", "POST"))
def accept_invite(token):
    invite = dbm.query("SELECT * FROM invites WHERE token = ?", (token,), one=True)
    if invite is None:
        return render_template("invite_invalid.html", reason="not_found")
    if invite["used_at"] is not None:
        return render_template("invite_invalid.html", reason="used")
    if datetime.strptime(invite["expires_at"], "%Y-%m-%d %H:%M:%S") < datetime.utcnow():
        return render_template("invite_invalid.html", reason="expired")

    existing_user = dbm.query("SELECT * FROM users WHERE email = ?", (invite["email"],), one=True)
    if existing_user and existing_user["is_admin"]:
        # Safety net: an invite link should never be able to reset the master
        # admin account's password. This shouldn't normally be reachable
        # since admin_invite() blocks creating such an invite in the first
        # place, but a defensive check here costs nothing.
        return render_template("invite_invalid.html", reason="not_found")

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        name = request.form.get("name", "").strip() or invite["name"] or invite["email"].split("@")[0]
        agree_legal = request.form.get("agree_legal") == "on"
        types = _parse_company_types(request.form.getlist("company_types"))
        error = None
        if (not existing_user and invite["role"] == "seller" and request.form.get("company_types_shown")
                and not types):
            error = "Choose at least one company type."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != confirm:
            error = "Passwords don't match."
        elif not existing_user and not agree_legal:
            # Only a brand-new account needs this -- an existing active
            # user resetting their password already agreed when their
            # account was created. New signups only (Kj's call,
            # 2026-11-08): no retroactive gate for existing users.
            error = "You must agree to the End User License Agreement and Privacy Policy to activate your account."

        if error is None:
            pw_hash = generate_password_hash(password)
            now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            if existing_user:
                dbm.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (pw_hash, existing_user["id"]),
                )
                user_id = existing_user["id"]
            else:
                user_id = dbm.execute(
                    "INSERT INTO users (role, name, email, password_hash, company, "
                    "legal_accepted_at, legal_version) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (invite["role"], name, invite["email"], pw_hash, invite["company"],
                     now_str, LEGAL_DOC_VERSION),
                )
                if invite["role"] == "seller":
                    # Accepting an invite only creates the BuyersForce account --
                    # see _ensure_unclaimed_vendor_for_company for why it never
                    # grants edit access to the company's listing.
                    _ensure_unclaimed_vendor_for_company(invite["company"])
                    if types:
                        save_seller_types(user_id, invite["company"], types)
            dbm.execute("UPDATE invites SET used_at = ? WHERE id = ?", (now_str, invite["id"]))
            # Backfill any evaluation(s) this person was added to as a
            # brand-new teammate before they had an account -- see
            # eval_project_collaborators in schema.sql. Keyed by email,
            # not this one invite's id: a pending invite can be reused
            # across several project invites (buyer_project_invite_
            # collaborator) before it's ever accepted, so more than one
            # collaborator row can be waiting on it.
            dbm.execute(
                "UPDATE eval_project_collaborators SET user_id=?, accepted_at=? "
                "WHERE email=? AND user_id IS NULL",
                (user_id, now_str, invite["email"]),
            )
            session.clear()
            session["user_id"] = user_id
            flash("Your account is ready.", "success")
            return redirect(home_for_role(invite["role"]))
        flash(error, "error")

    return render_template("accept_invite.html", invite=invite, is_reset=existing_user is not None)


def _safe_redirect_target(value, fallback):
    """Only follow an internal, same-app relative path -- never an
    absolute URL or protocol-relative "//host/..." one -- so a form's
    "next" field can't be turned into an open redirect."""
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return fallback


MAX_PHOTO_BYTES = 2 * 1024 * 1024  # 2MB -- stored inline in the database (see _add_account_status_and_photo)


def _read_uploaded_photo(files):
    """Validates and base64-encodes an uploaded profile photo. Returns
    (data_url, error) -- data_url is None if no file was chosen (leave
    the existing photo alone) and error is None on success."""
    photo = files.get("photo")
    if not photo or not photo.filename:
        return None, None
    raw = photo.read(MAX_PHOTO_BYTES + 1)
    if len(raw) > MAX_PHOTO_BYTES:
        return None, "Profile photo must be 2MB or smaller."
    mimetype = photo.mimetype or ""
    if not mimetype.startswith("image/"):
        return None, "Profile photo must be an image file."
    import base64
    return f"data:{mimetype};base64,{base64.b64encode(raw).decode('ascii')}", None


MAX_LOGO_BYTES = 2 * 1024 * 1024  # 2MB -- same limit as MAX_PHOTO_BYTES, stored inline


def _read_uploaded_vendor_logo(files):
    """Same validation/encoding as _read_uploaded_photo, for a vendor's
    logo upload on My Company. Returns (data_url, error) -- data_url is
    None if no file was chosen (leave the existing logo alone)."""
    logo = files.get("logo_upload")
    if not logo or not logo.filename:
        return None, None
    raw = logo.read(MAX_LOGO_BYTES + 1)
    if len(raw) > MAX_LOGO_BYTES:
        return None, "Logo image must be 2MB or smaller."
    mimetype = logo.mimetype or ""
    if not mimetype.startswith("image/"):
        return None, "Logo must be an image file."
    import base64
    return f"data:{mimetype};base64,{base64.b64encode(raw).decode('ascii')}", None


# Project artifacts -- supporting documents (RFP responses, proposals,
# contracts) uploaded to an evaluation project. A bigger cap than a logo
# since these are real documents, not thumbnails, but still small
# enough to store inline (see eval_project_artifacts in schema.sql).
MAX_PROJECT_ARTIFACT_BYTES = 15 * 1024 * 1024  # 15MB per file
MAX_PROJECT_ARTIFACTS_PER_PROJECT = 40


def _read_uploaded_project_artifact(file_storage):
    """Validates and base64-encodes one uploaded project artifact (a
    werkzeug FileStorage, e.g. from request.files.getlist(...)). Returns
    (data_url, size_bytes, error) -- error is a message to show the user,
    and the other two are None when it's set. Unlike the logo/photo
    uploads above, any file type is accepted here (RFP responses,
    proposals, and contracts aren't images), so there's no mimetype
    check -- the one real risk of storing an arbitrary file (an uploaded
    HTML/SVG rendering as if it were this site) is defended against in
    the download route instead, by always sending the file back as a
    forced download rather than inline.
    """
    if not file_storage or not file_storage.filename:
        return None, None, "Choose a file to upload."
    raw = file_storage.read(MAX_PROJECT_ARTIFACT_BYTES + 1)
    if len(raw) > MAX_PROJECT_ARTIFACT_BYTES:
        return None, None, f"{file_storage.filename} is larger than 15MB."
    if not raw:
        return None, None, f"{file_storage.filename} is empty."
    import base64
    mimetype = file_storage.mimetype or "application/octet-stream"
    data_url = f"data:{mimetype};base64,{base64.b64encode(raw).decode('ascii')}"
    return data_url, len(raw), None


# An optional screenshot or file on a support request (see support_new) --
# smaller than MAX_PROJECT_ARTIFACT_BYTES since this is normally a single
# screenshot, not a document, but still generous enough for a short screen
# recording or a log file.
MAX_SUPPORT_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10MB


def _send_decoded_attachment(data_url, content_type, filename):
    """Decodes a "data:<mimetype>;base64,<payload>" string back into bytes
    and sends it as a forced download. Always routed through Flask's own
    send_file (never a hand-built Content-Disposition header) specifically
    because of filename encoding: an HTTP header can only hold ASCII/
    Latin-1 text, and a hand-built f'attachment; filename="{name}"' blows
    up with "Invalid HTTP Header" the moment the real filename has a
    non-ASCII character in it -- which is exactly what happens with a
    macOS screenshot, whose default name ("Screenshot 2026-10-24 at
    1.49.35 PM.png") has a Unicode narrow no-break space baked in before
    "PM". send_file knows how to encode a non-ASCII download_name
    properly (RFC 6266's filename*=UTF-8''... form, with an ASCII
    fallback) so the exact same attachment that used to 400 on click now
    just downloads.

    Returns None (the caller should flash+redirect instead) when the
    data URL can't be decoded -- a corrupted or malformed attachment.
    """
    try:
        _header, b64 = data_url.split(",", 1)
        raw = base64.b64decode(b64)
    except Exception:
        return None
    resp = send_file(
        io.BytesIO(raw),
        mimetype=content_type or "application/octet-stream",
        as_attachment=True,
        download_name=filename or "attachment",
    )
    # Always a forced download, never rendered inline -- an uploaded HTML
    # or SVG file must never execute as if it were this site.
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


def _read_uploaded_support_attachment(file_storage):
    """Validates and base64-encodes an optional support-request attachment.
    Returns (filename, content_type, data_url, size_bytes, error) -- the
    first four are all None when nothing was attached (file_storage has no
    filename, i.e. the field was left empty), and error is set when
    something was attached but rejected. Any file type is accepted, same
    reasoning as _read_uploaded_project_artifact: the XSS risk of an
    uploaded HTML/SVG file is defended against in the download route
    instead, never by trusting the mimetype here.
    """
    if not file_storage or not file_storage.filename:
        return None, None, None, None, None
    raw = file_storage.read(MAX_SUPPORT_ATTACHMENT_BYTES + 1)
    if len(raw) > MAX_SUPPORT_ATTACHMENT_BYTES:
        return None, None, None, None, f"{file_storage.filename} is larger than 10MB."
    if not raw:
        return None, None, None, None, f"{file_storage.filename} is empty."
    import base64
    mimetype = file_storage.mimetype or "application/octet-stream"
    data_url = f"data:{mimetype};base64,{base64.b64encode(raw).decode('ascii')}"
    return file_storage.filename, mimetype, data_url, len(raw), None


def _composed_message():
    """(body, body_html) from a message box. body is always plain text (search,
    emails and previews use it); body_html is set only if it was formatted."""
    body_html, plain = richtext.clean(request.form.get("body_html"))
    return (plain or request.form.get("body", "").strip()), body_html


app.jinja_env.filters["rich_html"] = lambda s: Markup(richtext.clean(s)[0] or "")


def _insert_thread_message(thread_id, sender_id, body, file_storage, body_html=None):
    """Shared by every thread POST handler (buyer/seller/admin): inserts a
    reply with an optional attachment, reusing the same encode/validate
    helper the initial support-ticket submission uses -- so anyone in an
    ongoing conversation (not just the person who opened it) can keep
    attaching screenshots/files to it, no new thread required. Returns an
    error string to flash, or None on success (including the no-op case
    where neither a body nor a file was actually given)."""
    body = (body or "").strip()
    (attachment_filename, attachment_content_type, attachment_data_url,
     attachment_size_bytes, attachment_error) = _read_uploaded_support_attachment(file_storage)
    if attachment_error:
        return attachment_error
    if not body and not attachment_data_url:
        return None
    dbm.execute(
        "INSERT INTO messages (thread_id, sender_user_id, body, attachment_filename, "
        "attachment_content_type, attachment_data_url, attachment_size_bytes, body_html) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (thread_id, sender_id, body, attachment_filename, attachment_content_type,
         attachment_data_url, attachment_size_bytes, body_html),
    )
    notify_new_message(thread_id, sender_id, body or "(sent an attachment, no additional message)")
    return None


@app.route("/app/messages/attachment/<int:message_id>")
@login_required
def message_attachment(message_id):
    msg = dbm.query("SELECT * FROM messages WHERE id=?", (message_id,), one=True)
    if not msg or not msg["attachment_data_url"]:
        flash("That attachment couldn't be found -- it may have been removed.", "error")
        return redirect(url_for(_messages_route_for(g.user)))
    # _load_thread_for_user 403s/404s if g.user isn't actually a party to
    # this message's thread -- same access rule as reading the thread at
    # all, so there's no separate check to keep in sync here.
    _load_thread_for_user(msg["thread_id"], g.user)
    if msg["id"] < history_start(g.user["id"], msg["thread_id"]):
        abort(403)
    resp = _send_decoded_attachment(
        msg["attachment_data_url"], msg["attachment_content_type"], msg["attachment_filename"]
    )
    if resp is None:
        flash("That attachment is corrupted and can't be opened.", "error")
        return redirect(url_for(_thread_route_for(g.user), thread_id=msg["thread_id"]))
    return resp


def _apply_profile_form(user, form, files=None):
    """Validates and saves the shared profile fields (used by both the
    mandatory first-completion screen and later edits from Account >
    Profile). Returns None on success, or an error message to flash.
    role is never handled here -- it's permanent, admin-only. Company
    and work email ARE user-editable (Kj: people do change companies),
    but changing company requires an explicit confirmation checkbox,
    since it's a shared teammate-grouping key -- changing it drops
    access to the old company's team threads and shared evaluation
    templates (not a data loss, just no longer visible to this account)."""
    files = files or {}
    first_name = form.get("first_name", "").strip()
    last_name = form.get("last_name", "").strip()
    work_email = form.get("email", "").strip().lower()
    personal_email = form.get("personal_email", "").strip().lower()
    phone = form.get("phone", "").strip()
    phone_country = (form.get("phone_country", "US").strip().upper() or "US")[:2]
    country = form.get("country", "").strip().upper()
    state = form.get("state", "").strip().upper()
    title = form.get("title", "").strip()
    company = form.get("company", "").strip()
    timezone = form.get("timezone", "").strip()

    if not all((first_name, last_name, work_email, personal_email, phone, country, state, title, company, timezone)):
        return ("First name, last name, company, work email, personal email, phone, country, job "
                "title, state, and time zone are all required.")
    if "@" not in work_email:
        return "Work email doesn't look like a valid email address."
    if "@" not in personal_email:
        return "Personal email doesn't look like a valid email address."
    if country not in WORLD_COUNTRY_CODES:
        return "Choose a valid country."
    if state not in US_STATE_CODES:
        return "Choose a valid US state."
    if timezone not in WORLD_TIMEZONE_CODES:
        return "Choose a valid time zone."
    if work_email != user["email"]:
        taken = dbm.query("SELECT id FROM users WHERE email = ? AND id != ?", (work_email, user["id"]), one=True)
        if taken:
            return "Another account already uses that work email."

    company_changed = company != user["company"]
    if company_changed and form.get("confirm_company_change") != "on":
        return (
            "Changing your company means you'll lose access to your current team's message "
            "threads and shared evaluation templates (your own shortlist and evaluations stay "
            "yours). Check the confirmation box below to continue."
        )

    no_linkedin = form.get("no_linkedin") == "on"
    linkedin_url = form.get("linkedin_url", "").strip()
    if no_linkedin:
        linkedin_url = ""
    elif not linkedin_url:
        return "LinkedIn is required, or check \"I don't have a LinkedIn account.\""
    elif "linkedin.com" not in linkedin_url.lower():
        return "That doesn't look like a LinkedIn URL."

    photo_data_url, photo_error = _read_uploaded_photo(files)
    if photo_error:
        return photo_error
    remove_photo = form.get("remove_photo") == "on"

    types = _parse_company_types(form.getlist("company_types")) if user["role"] == "seller" else []
    if user["role"] == "seller" and form.get("company_types_shown") and not types:
        return "Choose at least one company type."

    company_logo, company_logo_error = None, None
    if user["role"] == "buyer":
        company_logo, company_logo_error = _read_uploaded_vendor_logo(
            {"logo_upload": files.get("company_logo")}
        )
    if company_logo_error:
        return company_logo_error

    address_line1 = form.get("address_line1", "").strip()
    address_line2 = form.get("address_line2", "").strip()
    city = form.get("city", "").strip()
    zip_code = form.get("zip", "").strip()
    secondary_phone = form.get("secondary_phone", "").strip()
    secondary_phone_country = (form.get("secondary_phone_country", "US").strip().upper() or "US")[:2]
    # "Open to Outreach" -- buyer-only. The parent toggle gates three
    # independent sub-options (open_to_buy, informational, marketing &
    # events); "Not seeking outreach" says the opposite of all three, so
    # it wins over them here even if the profile form's JS (which mirrors
    # this exclusivity client-side) was bypassed.
    if user["role"] == "buyer":
        outreach_enabled = form.get("outreach_enabled") == "on"
        outreach_none = outreach_enabled and form.get("outreach_none") == "on"
        if outreach_none:
            outreach_informational = False
            outreach_marketing_events = False
            open_to_buy = False
        else:
            outreach_informational = outreach_enabled and form.get("outreach_informational") == "on"
            outreach_marketing_events = outreach_enabled and form.get("outreach_marketing_events") == "on"
            open_to_buy = outreach_enabled and form.get("open_to_buy") == "on"
    else:
        outreach_enabled = outreach_none = outreach_informational = outreach_marketing_events = False
        open_to_buy = False

    dbm.execute(
        "UPDATE users SET first_name=?, last_name=?, name=?, email=?, company=?, personal_email=?, "
        "phone=?, phone_country=?, country=?, state=?, title=?, address_line1=?, address_line2=?, city=?, zip=?, "
        "secondary_phone=?, secondary_phone_country=?, linkedin_url=?, no_linkedin=?, timezone=?, "
        "open_to_buy=?, outreach_enabled=?, outreach_informational=?, outreach_marketing_events=?, "
        "outreach_none=? WHERE id=?",
        (first_name, last_name, f"{first_name} {last_name}", work_email, company, personal_email,
         phone, phone_country, country, state, title, address_line1, address_line2, city, zip_code,
         secondary_phone, secondary_phone_country, linkedin_url, int(no_linkedin), timezone,
         int(open_to_buy), int(outreach_enabled), int(outreach_informational),
         int(outreach_marketing_events), int(outreach_none), user["id"]),
    )
    if photo_data_url:
        dbm.execute("UPDATE users SET photo_data_url=? WHERE id=?", (photo_data_url, user["id"]))
    elif remove_photo:
        dbm.execute("UPDATE users SET photo_data_url=NULL WHERE id=?", (user["id"],))
    if company_logo:
        dbm.execute("UPDATE users SET company_logo_data_url=? WHERE id=?", (company_logo, user["id"]))
    elif form.get("remove_company_logo") == "on" or company_changed:
        # A new company shouldn't keep showing the old one's logo.
        dbm.execute("UPDATE users SET company_logo_data_url=NULL WHERE id=?", (user["id"],))

    if company_changed and user["role"] == "seller":
        # A seller's vendor listing is 1:1 with them, so this is safe --
        # unlike team threads, nobody else's data is affected.
        vendor = dbm.query("SELECT * FROM vendors WHERE seller_user_id = ?", (user["id"],), one=True)
        if vendor:
            dbm.execute("UPDATE vendors SET company_name=? WHERE id=?", (company, vendor["id"]))
    # the boxes showed the old company's types, so they don't carry to a new one
    if types and not company_changed:
        save_seller_types(user["id"], company, types)
    if company_changed:
        log_activity(user["id"], f"changed their own company from {user['company']} to {company}")
    return None


@app.route("/app/complete-profile", methods=("GET", "POST"))
@login_required
def complete_profile():
    if g.user["role"] not in ("buyer", "seller"):
        return redirect(home_for_role(g.user["role"]))
    if profile_is_complete(g.user):
        return redirect(home_for_role(g.user["role"]))
    if request.method == "POST":
        error = _apply_profile_form(g.user, request.form, request.files)
        if error:
            flash(error, "error")
        else:
            flash("Profile complete -- welcome to BuyersForce.", "success")
            return redirect(home_for_role(g.user["role"]))
        # Re-fetch so the form reflects whatever partial edits are valid,
        # and so we're not rendering a stale g.user from before the (failed) update.
        g.user = dbm.query("SELECT * FROM users WHERE id=?", (g.user["id"],), one=True)
    return render_template(
        "complete_profile.html", us_states=US_STATES, phone_countries=PHONE_COUNTRIES,
        world_timezones=world_timezones_for_picker(), world_countries=WORLD_COUNTRIES, user=g.user,
    )


@app.route("/app/account")
@login_required
def account():
    tab = request.args.get("tab", "profile")
    if tab not in ("profile", "password", "notifications", "blocked") or (tab == "blocked" and g.user["role"] != "buyer"):
        tab = "profile"
    blocked = []
    if g.user["role"] == "buyer":
        blocked = dbm.query(
            "SELECT b.*, u.name blocked_name, u.company blocked_user_company FROM blocked_vendors b "
            "LEFT JOIN users u ON u.id = b.blocked_user_id WHERE b.buyer_user_id=? ORDER BY b.created_at DESC",
            (g.user["id"],),
        )
    pending_role_request = None
    if g.user["role"] in ("buyer", "seller"):
        pending_role_request = dbm.query(
            "SELECT * FROM role_change_requests WHERE user_id=? AND status='pending'",
            (g.user["id"],), one=True,
        )
    return render_template(
        "account.html", tab=tab, us_states=US_STATES, phone_countries=PHONE_COUNTRIES,
        world_timezones=world_timezones_for_picker(), world_countries=WORLD_COUNTRIES,
        blocked=blocked, user=g.user, pending_role_request=pending_role_request, show_role_change=True,
    )


@app.route("/app/account/profile", methods=("POST",))
@login_required
def account_profile():
    error = _apply_profile_form(g.user, request.form, request.files)
    if error:
        flash(error, "error")
    else:
        flash("Profile updated.", "success")
    return redirect(url_for("account", tab="profile"))


@app.route("/app/account/notifications", methods=("POST",))
@login_required
def account_notifications():
    dbm.execute(
        "UPDATE users SET notify_messages=?, notify_message_text=?, notify_meetings=? WHERE id=?",
        (*(1 if request.form.get(name) else 0
           for name in ("notify_messages", "notify_message_text", "notify_meetings")), g.user["id"]),
    )
    flash("Notification choices saved.", "success")
    return redirect(url_for("account", tab="notifications"))


@app.route("/app/account/theme", methods=("POST",))
@login_required
def account_theme():
    theme = request.form.get("theme_preference")
    if theme not in ("light", "dark"):
        flash("Invalid appearance selection.", "error")
    else:
        dbm.execute("UPDATE users SET theme_preference = ? WHERE id = ?", (theme, g.user["id"]))
        flash(f"Switched to {theme} mode.", "success")
    return redirect(url_for("account", tab="profile"))


@app.route("/app/account/password", methods=("POST",))
@login_required
def account_password():
    current = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm = request.form.get("confirm", "")
    error = None
    if not check_password_hash(g.user["password_hash"], current):
        error = "Current password is incorrect."
    elif len(new_password) < 8:
        error = "New password must be at least 8 characters."
    elif new_password != confirm:
        error = "New passwords don't match."
    if error is None:
        dbm.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_password), g.user["id"]),
        )
        flash("Password updated.", "success")
    else:
        flash(error, "error")
    return redirect(url_for("account", tab="password"))


@app.route("/app/account/role-change-request", methods=("POST",))
@login_required
def request_role_change():
    if g.user["role"] not in ("buyer", "seller"):
        flash("Only buyer and seller accounts can request a role change.", "error")
        return redirect(url_for("account", tab="profile"))
    existing = dbm.query(
        "SELECT id FROM role_change_requests WHERE user_id=? AND status='pending'",
        (g.user["id"],), one=True,
    )
    if existing:
        flash("You already have a role-change request pending review.", "error")
        return redirect(url_for("account", tab="profile"))
    other_role = "seller" if g.user["role"] == "buyer" else "buyer"
    dbm.execute(
        "INSERT INTO role_change_requests (user_id, previous_role, requested_role) VALUES (?, ?, ?)",
        (g.user["id"], g.user["role"], other_role),
    )
    log_activity(g.user["id"], f"requested a role change from {g.user['role']} to {other_role}")
    flash("Request sent -- a BuyersForce admin will review it.", "success")
    return redirect(url_for("account", tab="profile"))


@app.route("/app/account/blocked/add", methods=("POST",))
@role_required("buyer")
def block_vendor():
    blocked_user_id = request.form.get("blocked_user_id", type=int)
    blocked_email = request.form.get("blocked_email", "").strip().lower()
    blocked_company = request.form.get("blocked_company", "").strip()
    next_url = _safe_redirect_target(request.form.get("next"), url_for("account", tab="blocked"))

    if not blocked_user_id and not blocked_email and not blocked_company:
        flash("Enter an email or company name, or block someone from one of your conversations.", "error")
        return redirect(next_url)

    if blocked_user_id:
        existing = dbm.query(
            "SELECT 1 FROM blocked_vendors WHERE buyer_user_id=? AND blocked_user_id=?",
            (g.user["id"], blocked_user_id), one=True,
        )
        if existing:
            flash("Already blocked.", "error")
            return redirect(next_url)

    dbm.execute(
        "INSERT INTO blocked_vendors (buyer_user_id, blocked_user_id, blocked_email, blocked_company) "
        "VALUES (?, ?, ?, ?)",
        (g.user["id"], blocked_user_id or None, blocked_email or None, blocked_company or None),
    )
    flash("Blocked -- they won't be able to message you anymore.", "success")
    return redirect(next_url)


@app.route("/app/account/blocked/<int:block_id>/remove", methods=("POST",))
@role_required("buyer")
def unblock_vendor(block_id):
    dbm.execute(
        "DELETE FROM blocked_vendors WHERE id=? AND buyer_user_id=?",
        (block_id, g.user["id"]),
    )
    flash("Unblocked.", "success")
    return redirect(url_for("account", tab="blocked"))


# ---------------------------------------------------------------------------
# Admin area -- invite-only access control
# ---------------------------------------------------------------------------

def _viewer_is_super_admin():
    """True for Kevin's own admin account, and for anyone he's impersonating
    via "View as" (session's impersonator_id survives admin_view_as's
    session-user-id swap -- see role_required's matching bypass). Used so a
    removed vendor listing stays reachable by an admin (to review or
    restore it) while staying hidden from everyone else."""
    return bool(g.user["is_admin"]) or bool(session.get("impersonator_id"))


def _admin_access_control_context():
    q = request.args.get("q", "").strip()
    sort = request.args.get("sort", "name_asc")
    letter = request.args.get("letter", "").strip().upper()[:1]
    users, company_counts = _admin_user_query(role=None, q=q, sort=sort, letter=letter)
    revoked_users = dbm.query(
        "SELECT * FROM users WHERE is_admin = 0 AND account_status = 'revoked' ORDER BY name"
    )
    pending_invites = dbm.query(
        "SELECT i.*, u.name invited_by_name FROM invites i JOIN users u ON u.id = i.invited_by "
        "WHERE i.used_at IS NULL ORDER BY i.created_at DESC"
    )
    _now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    pending_invites = [
        {**dict(inv), "is_expired": inv["expires_at"] < _now_str} for inv in pending_invites
    ]
    pending_signups = dbm.query(
        "SELECT * FROM users WHERE account_status = 'pending' ORDER BY created_at DESC"
    )
    pending_role_changes = dbm.query(
        "SELECT rcr.*, u.name, u.email, u.title, u.company FROM role_change_requests rcr "
        "JOIN users u ON u.id = rcr.user_id WHERE rcr.status = 'pending' ORDER BY rcr.created_at DESC"
    )
    pending_vendor_requests = dbm.query(
        "SELECT vr.*, u.name requester_name, u.company requester_company "
        "FROM vendor_requests vr LEFT JOIN users u ON u.id = vr.requested_by_user_id "
        "WHERE vr.status = 'pending' ORDER BY vr.created_at DESC"
    )
    known_segments = all_technology_segments()
    known_categories = all_technology_categories()
    pending_vendor_requests = [
        {
            **dict(r),
            "proposed_types_list": _parse_company_types((r["proposed_types"] or "oem").split(",")),
            "proposed_segments_list": _parse_proposed_segments(r["proposed_segments"], known_segments),
            "proposed_technology_categories_list": _parse_proposed_technology_categories(
                r["proposed_technology_categories"], known_categories
            ),
        }
        for r in pending_vendor_requests
    ]
    pending_vendor_claims = dbm.query(
        "SELECT vc.*, v.company_name, u.name requester_name, u.email requester_email, "
        "u.title requester_title "
        "FROM vendor_claim_requests vc "
        "JOIN vendors v ON v.id = vc.vendor_id "
        "JOIN users u ON u.id = vc.requested_by_user_id "
        "WHERE vc.status = 'pending' ORDER BY vc.created_at DESC"
    )
    open_listing_reports = dbm.query(
        "SELECT lr.*, v.company_name, u.name reporter_name, u.email reporter_email "
        "FROM vendor_listing_reports lr "
        "JOIN vendors v ON v.id = lr.vendor_id "
        "LEFT JOIN users u ON u.id = lr.reported_by_user_id "
        "WHERE lr.status = 'open' ORDER BY lr.created_at DESC"
    )
    new_invite_link = None
    new_invite_expires_at = None
    new_invite_id = request.args.get("new_invite", type=int)
    if new_invite_id:
        inv = dbm.query("SELECT * FROM invites WHERE id = ?", (new_invite_id,), one=True)
        if inv:
            new_invite_link = url_for("accept_invite", token=inv["token"], _external=True)
            new_invite_expires_at = inv["expires_at"]
    return dict(
        users=users, company_counts=company_counts, q=q, sort=sort,
        sort_options=ADMIN_USER_SORT_OPTIONS, jump_letters=DISCOVER_JUMP_LETTERS, letter=letter,
        revoked_users=revoked_users,
        pending_invites=pending_invites,
        pending_signups=pending_signups, pending_role_changes=pending_role_changes,
        pending_vendor_requests=pending_vendor_requests, vendor_request_kind_labels=VENDOR_REQUEST_KIND_LABELS,
        pending_vendor_claims=pending_vendor_claims, open_listing_reports=open_listing_reports,
        all_segments=known_segments, all_technology_categories=known_categories,
        company_sizes=COMPANY_SIZE_BANDS,
        new_invite_link=new_invite_link, new_invite_expires_at=new_invite_expires_at,
    )


@app.route("/app/admin/access-control")
@admin_required
def admin_access_control():
    return render_template("admin/dashboard.html", **_admin_access_control_context())


def _admin_dashboard_context():
    # Running totals for the stat tiles at the top of the Dashboard (Kj's
    # request): companies, not just people -- a company with three signed-
    # up buyers is one "buyer company" but three "buyer users". Seller
    # Companies/Users both come from seller headcount (users table), same
    # shape as the buyer counts, so "Seller Companies" reads as companies
    # that actually have an assigned seller on BuyersForce -- NOT every
    # company with a vendor listing, since an admin-seeded listing nobody's
    # claimed yet has no seller behind it. That broader vendor-directory
    # count (claimed and unclaimed alike) is its own pair of tiles below
    # instead (Kj's follow-up request): total vendor listings, and how
    # many of those have actually been claimed by a seller
    # (vendors.seller_user_id IS NOT NULL -- same definition buyer_vendor
    # uses for is_claimed).
    buyer_company_count = dbm.query(
        "SELECT COUNT(DISTINCT company) AS n FROM users "
        "WHERE is_admin = 0 AND role = 'buyer' AND account_status = 'active'", one=True
    )["n"]
    buyer_user_count = dbm.query(
        "SELECT COUNT(*) AS n FROM users WHERE is_admin = 0 AND role = 'buyer' AND account_status = 'active'",
        one=True,
    )["n"]
    seller_company_count = dbm.query(
        "SELECT COUNT(DISTINCT company) AS n FROM users "
        "WHERE is_admin = 0 AND role = 'seller' AND account_status = 'active'", one=True
    )["n"]
    seller_user_count = dbm.query(
        "SELECT COUNT(*) AS n FROM users WHERE is_admin = 0 AND role = 'seller' AND account_status = 'active'",
        one=True,
    )["n"]
    total_vendor_count = dbm.query(
        "SELECT COUNT(*) AS n FROM vendors WHERE status = 'active'", one=True
    )["n"]
    claimed_vendor_count = dbm.query(
        "SELECT COUNT(*) AS n FROM vendors WHERE status = 'active' AND seller_user_id IS NOT NULL", one=True
    )["n"]
    # Just counts here -- the full lists (and the ability to act on any one
    # of them) live on Access Control; these are "you have N things to
    # action" pointers, same spirit as the Engineering Queue tiles below
    # (open support tickets themselves moved to their own Support Queue
    # page, Kj's request 2026-11-07 -- see admin_support_queue).
    pending_invites_count = dbm.query(
        "SELECT COUNT(*) AS n FROM invites WHERE used_at IS NULL", one=True
    )["n"]
    pending_vendor_claims_count = dbm.query(
        "SELECT COUNT(*) AS n FROM vendor_claim_requests WHERE status = 'pending'", one=True
    )["n"]
    pending_signups_count = dbm.query(
        "SELECT COUNT(*) AS n FROM users WHERE account_status = 'pending'", one=True
    )["n"]
    # Small count tiles for the Engineering Queue section (Kj's request,
    # 2026-11-07) -- one per engineering_status bucket on
    # admin_support_engineering_queue, so the Dashboard shows at a glance
    # how many tickets sit in each stage without having to open that page.
    engineering_counts_rows = dbm.query(
        "SELECT engineering_status, COUNT(*) AS n FROM support_requests "
        "WHERE engineering_status != 'none' GROUP BY engineering_status"
    )
    engineering_counts = {
        "action_requested": 0, "build_ready": 0, "approved_to_ship": 0,
        "shipped": 0, "deferred": 0, "rejected": 0, "admin_completed": 0,
    }
    for row in engineering_counts_rows:
        engineering_counts[row["engineering_status"]] = row["n"]
    # The 8th tile (Kj's request, 2026-11-07): tickets still sitting at
    # the 'none' default -- brand new, not yet dispositioned with
    # Action/Defer/Reject at all. Kept separate from the GROUP BY above
    # since 'none' is deliberately excluded there (the Engineering Queue
    # page itself only ever lists tickets someone's actually made a call
    # on).
    engineering_counts["pending"] = dbm.query(
        "SELECT COUNT(*) AS n FROM support_requests "
        "WHERE engineering_status = 'none' AND status != 'resolved'", one=True
    )["n"]
    return dict(
        buyer_company_count=buyer_company_count, buyer_user_count=buyer_user_count,
        seller_company_count=seller_company_count, seller_user_count=seller_user_count,
        total_vendor_count=total_vendor_count, claimed_vendor_count=claimed_vendor_count,
        pending_invites_count=pending_invites_count,
        pending_vendor_claims_count=pending_vendor_claims_count,
        pending_signups_count=pending_signups_count,
        engineering_counts=engineering_counts,
    )


@app.route("/app/admin")
@admin_required
def admin_dashboard():
    return render_template("admin/home.html", **_admin_dashboard_context())


def _parse_bulk_vendor_names(raw_text):
    """Split a pasted list of company names on newlines or commas, trim
    each, and drop case-insensitive duplicates (keeping the first spelling
    seen) -- so a name pasted twice by mistake is only looked up once."""
    seen = set()
    names = []
    for line in raw_text.replace(",", "\n").split("\n"):
        name = line.strip()
        if not name:
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


@app.route("/app/admin/vendors/remove", methods=("POST",))
@admin_required
def admin_vendors_remove():
    """Bulk-hide vendor listings from Discover/All Vendors (soft delete --
    see the vendors.status column). Two-step: a first submit (no
    "confirmed" field) only previews which pasted names matched an active
    listing and which didn't, without changing anything; the template then
    re-shows the same list with a hidden confirmed=1 field so a second
    submit actually removes the matched ones. Reversible any time from the
    "Recently removed" list (admin_vendor_restore)."""
    raw_text = request.form.get("names", "")
    confirmed = request.form.get("confirmed") == "1"
    names = _parse_bulk_vendor_names(raw_text)

    matched = []
    not_found = []
    for name in names:
        vendor = dbm.query(
            "SELECT * FROM vendors WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(?)) AND status = 'active'",
            (name,), one=True,
        )
        if vendor:
            matched.append(vendor)
        else:
            not_found.append(name)

    if confirmed:
        for vendor in matched:
            dbm.execute(
                "UPDATE vendors SET status='removed', "
                "removed_at=to_char(now(), 'YYYY-MM-DD HH24:MI:SS') WHERE id=?",
                (vendor["id"],),
            )
            log_activity(g.user["id"], f"removed vendor listing: {vendor['company_name']}")
        if matched:
            flash(f"Removed {len(matched)} listing(s) from BuyersForce.", "success")
        if not_found:
            flash(
                "Not found (already removed, or the name didn't match exactly): "
                + ", ".join(not_found),
                "error",
            )
        return redirect(url_for("admin_vendors_page"))

    removal_preview = {"raw_text": raw_text, "matched": matched, "not_found": not_found}
    return render_template("admin/vendors.html", **_admin_vendors_context(removal_preview=removal_preview))


@app.route("/app/admin/vendors/<int:vendor_id>/restore", methods=("POST",))
@admin_required
def admin_vendor_restore(vendor_id):
    vendor = dbm.query("SELECT * FROM vendors WHERE id=? AND status='removed'", (vendor_id,), one=True)
    if vendor:
        dbm.execute("UPDATE vendors SET status='active', removed_at=NULL WHERE id=?", (vendor_id,))
        log_activity(g.user["id"], f"restored vendor listing: {vendor['company_name']}")
        flash(f"{vendor['company_name']} restored.", "success")
    return redirect(url_for("admin_vendors_page"))


@app.route("/app/admin/vendors/<int:vendor_id>/remove", methods=("POST",))
@admin_required
def admin_vendor_remove_one(vendor_id):
    """Single-listing remove, for the per-row button on the Vendors page --
    the pasted-names bulk tool above is still there for removing several at
    once; this is the quick one-off version. Same reversible soft delete
    either way (vendors.status = 'removed')."""
    vendor = dbm.query("SELECT * FROM vendors WHERE id=? AND status='active'", (vendor_id,), one=True)
    if vendor:
        dbm.execute(
            "UPDATE vendors SET status='removed', "
            "removed_at=to_char(now(), 'YYYY-MM-DD HH24:MI:SS') WHERE id=?",
            (vendor_id,),
        )
        log_activity(g.user["id"], f"removed vendor listing: {vendor['company_name']}")
        flash(f"{vendor['company_name']} removed from BuyersForce.", "success")
    return redirect(url_for("admin_vendors_page"))


# A blank vendor "row" for the Add-vendor form's GET render -- keeps
# admin/vendor_form.html's field bindings (vendor.company_name, etc.)
# uniform between "new" and "edit" instead of special-casing None
# everywhere in the template.
_BLANK_ADMIN_VENDOR = {
    "id": None, "company_name": "", "tagline": "", "description": "", "website": "",
    "company_size": "", "founded_year": "", "hq_location": "", "contact_name": "",
    "contact_email": "", "contact_phone": "", "contact_phone_country": "US",
    "ownership_status": "", "stock_ticker": "", "accent": "#2a78d6", "initials": "VN",
    "logo_upload_data_url": None, "logo_link_url": "", "is_oem": 1,
}


def _admin_vendors_context(removal_preview=None):
    """Query builder for the admin Vendors page -- same search/sort/letter-
    jump shape as buyer_discover/seller_all_vendors (see DISCOVER_SORT_*/
    DISCOVER_JUMP_LETTERS), plus a show_removed toggle and the pasted-names
    bulk-remove tool this page inherited from the old Access Control
    "Manage vendor listings" section. Kj's request: the same technology
    category / sub-category-segment / company-size filters buyer_discover
    has, so finding a vendor to edit doesn't rely on search text alone."""
    q = request.args.get("q", "").strip()
    known_segments = all_technology_segments()
    segments = [s for s in request.args.getlist("segment") if s in known_segments]
    known_categories = all_technology_categories()
    technology_categories = [
        c for c in request.args.getlist("technology_category") if c in known_categories
    ]
    company_size = request.args.get("company_size", "")
    show_removed = request.args.get("show_removed") == "1"
    sql = "SELECT * FROM vendors WHERE status = ?"
    args = ["removed" if show_removed else "active"]
    if q:
        # Matches every field a vendor can be found by, same breadth as
        # Bob/Frankie's search_vendors (see _ai_search_vendors) -- Kevin
        # searching here should have just as good a shot at finding a
        # match as a buyer does on Discover.
        sql += (
            " AND (company_name ILIKE ? OR tagline ILIKE ? OR description ILIKE ? "
            "OR hq_location ILIKE ? OR category ILIKE ? "
            "OR id IN (SELECT vendor_id FROM vendor_segments WHERE segment ILIKE ?) "
            "OR id IN (SELECT vendor_id FROM vendor_technology_categories WHERE category ILIKE ?) "
            "OR id IN (SELECT vendor_id FROM vendor_tags WHERE tag ILIKE ?))"
        )
        args += [f"%{q}%"] * 7
    if technology_categories:
        placeholders = ",".join(["?"] * len(technology_categories))
        sql += (
            f" AND id IN (SELECT vendor_id FROM vendor_technology_categories WHERE category IN ({placeholders}))"
        )
        args += technology_categories
    if segments:
        placeholders = ",".join(["?"] * len(segments))
        sql += (
            f" AND id IN (SELECT vendor_id FROM vendor_segments WHERE segment IN ({placeholders}))"
        )
        args += segments
    if company_size:
        sql += " AND company_size = ?"
        args.append(company_size)
    letter = request.args.get("letter", "").strip().upper()[:1]
    if letter and letter not in DISCOVER_JUMP_LETTERS:
        letter = ""
    if letter == "#":
        sql += " AND company_name !~* '^[a-z]'"
    elif letter:
        sql += " AND company_name ILIKE ?"
        args.append(letter + "%")
    sort = request.args.get("sort", "name_asc")
    if sort not in DISCOVER_SORT_KEYS:
        sort = "name_asc"
    if sort in ("size_asc", "size_desc"):
        case_when = " ".join(
            f"WHEN company_size = ? THEN {idx}" for idx, _band in enumerate(COMPANY_SIZE_BANDS)
        )
        size_rank = f"CASE {case_when} ELSE {len(COMPANY_SIZE_BANDS)} END"
        sql += f" ORDER BY {size_rank} {'DESC' if sort == 'size_desc' else 'ASC'}, company_name"
        args += list(COMPANY_SIZE_BANDS)
    elif sort in ("founded_asc", "founded_desc"):
        direction = "DESC" if sort == "founded_desc" else "ASC"
        sql += f" ORDER BY founded_year IS NULL, founded_year {direction}, company_name"
    else:
        sql += f" ORDER BY company_name {'DESC' if sort == 'name_desc' else 'ASC'}"
    rows = dbm.query(sql, args)
    vendors = []
    for v in rows:
        vendors.append({
            **dict(v),
            "tags": vendor_tags(v["id"]),
            "segments": vendor_segments(v["id"]),
            "logo_url": vendor_display_logo_url(v),
        })
    return dict(
        vendors=vendors, q=q, sort=sort, sort_options=DISCOVER_SORT_OPTIONS,
        jump_letters=DISCOVER_JUMP_LETTERS, letter=letter, show_removed=show_removed,
        all_segments=known_segments, selected_segments=segments,
        all_technology_categories=known_categories, selected_technology_categories=technology_categories,
        company_sizes=COMPANY_SIZE_BANDS, company_size=company_size,
        removal_preview=removal_preview,
    )


@app.route("/app/admin/vendors")
@admin_required
def admin_vendors_page():
    return render_template("admin/vendors.html", **_admin_vendors_context())


@app.route("/app/admin/vendors/new", methods=("GET", "POST"))
@admin_required
def admin_vendor_new():
    if request.method == "POST":
        company_name = request.form.get("company_name", "").strip()
        if not company_name:
            flash("Company name is required.", "error")
            return redirect(url_for("admin_vendor_new"))
        # Bare minimum row first (accent/initials assigned the same way
        # admin_approve_signup does for a brand-new company), then the
        # shared helper below fills in everything else from the form --
        # same path admin_vendor_edit uses, so "add" and "edit" can never
        # quietly save a vendor differently.
        accent, initials = _derive_vendor_accent_initials(company_name)
        vendor_id = dbm.execute(
            "INSERT INTO vendors (company_name, category, accent, initials, source) "
            "VALUES (?, 'Uncategorized', ?, ?, 'admin')",
            (company_name, accent, initials),
        )
        vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
        error = _save_vendor_fields_from_form(vendor, request.form, request.files)
        if error:
            flash(error, "error")
            return redirect(url_for("admin_vendor_edit", vendor_id=vendor_id))
        log_activity(g.user["id"], f"added a new vendor listing: {company_name}")
        flash(f"{company_name} added to BuyersForce.", "success")
        return redirect(url_for("admin_vendor_edit", vendor_id=vendor_id))
    return render_template(
        "admin/vendor_form.html", vendor=_BLANK_ADMIN_VENDOR, mode="new", tags="",
        all_segments=all_technology_segments(), selected_segments=[],
        all_technology_categories=all_technology_categories(), selected_technology_categories=[],
        company_sizes=COMPANY_SIZE_BANDS, phone_countries=PHONE_COUNTRIES, logo_url=None,
    )


@app.route("/app/admin/vendors/<int:vendor_id>/edit", methods=("GET", "POST"))
@admin_required
def admin_vendor_edit(vendor_id):
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
    if not vendor:
        abort(404)
    if request.method == "POST":
        error = _save_vendor_fields_from_form(vendor, request.form, request.files)
        if error:
            flash(error, "error")
            return redirect(url_for("admin_vendor_edit", vendor_id=vendor_id))
        log_activity(g.user["id"], f"edited vendor listing: {vendor['company_name']}")
        flash("Vendor listing updated.", "success")
        return redirect(url_for("admin_vendor_edit", vendor_id=vendor_id))
    tags = ", ".join(vendor_tags(vendor["id"]))
    site_admin = None
    if vendor["seller_user_id"]:
        site_admin = dbm.query(
            "SELECT id, name, title, email FROM users WHERE id=?", (vendor["seller_user_id"],), one=True
        )
    assignable_sellers = company_seller_users(vendor["company_name"])
    pending_claims_for_vendor = dbm.query(
        "SELECT COUNT(*) AS n FROM vendor_claim_requests WHERE vendor_id=? AND status='pending'",
        (vendor["id"],), one=True,
    )["n"]
    return render_template(
        "admin/vendor_form.html", vendor=vendor, mode="edit", tags=tags,
        all_segments=all_technology_segments(), selected_segments=vendor_segments(vendor["id"]),
        all_technology_categories=all_technology_categories(),
        selected_technology_categories=vendor_technology_categories(vendor["id"]),
        company_sizes=COMPANY_SIZE_BANDS, phone_countries=PHONE_COUNTRIES,
        logo_url=vendor_display_logo_url(vendor),
        site_admin=site_admin, assignable_sellers=assignable_sellers,
        pending_claims_for_vendor=pending_claims_for_vendor,
    )


# ---------------------------------------------------------------------------
# Admin > Buyers / Sellers -- a searchable, sortable directory of
# BuyersForce's own users (Kevin's request: quick search, amend access,
# see company headcount at a glance), plus a per-user detail/edit page.
# The Access Control page's own "All accounts" table shares this same
# query builder (see _admin_access_control_context above) rather than
# having its own copy.
# ---------------------------------------------------------------------------

ADMIN_USER_SORT_OPTIONS = [
    ("name_asc", "Name (A-Z)"),
    ("name_desc", "Name (Z-A)"),
    ("company_asc", "Company (A-Z)"),
    ("company_desc", "Company (Z-A)"),
    ("newest", "Newest first"),
    ("oldest", "Oldest first"),
]
ADMIN_USER_SORT_KEYS = {key for key, _label in ADMIN_USER_SORT_OPTIONS}


def _admin_user_query(role=None, q="", sort="name_asc", letter=""):
    """Shared search/sort for the Access Control, Buyers, and Sellers admin
    pages, plus a company_counts map ({company: how many active users
    there} -- Kevin's "at a glance" ask) computed over that same filtered
    set. Never includes admins or an already-revoked account (revoked
    users get their own list -- see admin_users_revoke/_restore, mirroring
    vendors.status='removed'/admin_vendor_restore)."""
    sql = "SELECT * FROM users WHERE is_admin = 0 AND account_status = 'active'"
    args = []
    if role in ("buyer", "seller"):
        sql += " AND role = ?"
        args.append(role)
    if q:
        sql += " AND (name ILIKE ? OR email ILIKE ? OR company ILIKE ?)"
        args += [f"%{q}%"] * 3
    if letter and letter in DISCOVER_JUMP_LETTERS:
        if letter == "#":
            sql += " AND name !~* '^[a-z]'"
        else:
            sql += " AND name ILIKE ?"
            args.append(letter + "%")
    if sort not in ADMIN_USER_SORT_KEYS:
        sort = "name_asc"
    if sort == "company_asc":
        sql += " ORDER BY company ASC, name ASC"
    elif sort == "company_desc":
        sql += " ORDER BY company DESC, name ASC"
    elif sort == "newest":
        sql += " ORDER BY created_at DESC"
    elif sort == "oldest":
        sql += " ORDER BY created_at ASC"
    else:
        sql += f" ORDER BY name {'DESC' if sort == 'name_desc' else 'ASC'}"
    users = dbm.query(sql, args)
    company_counts = {}
    for u in users:
        company_counts[u["company"]] = company_counts.get(u["company"], 0) + 1
    return users, company_counts


@app.route("/app/admin/buyers")
@admin_required
def admin_buyers_page():
    q = request.args.get("q", "").strip()
    sort = request.args.get("sort", "name_asc")
    letter = request.args.get("letter", "").strip().upper()[:1]
    users, company_counts = _admin_user_query(role="buyer", q=q, sort=sort, letter=letter)
    return render_template(
        "admin/user_list.html", role="buyer", page_title="Buyers", users=users,
        company_counts=company_counts, q=q, sort=sort, sort_options=ADMIN_USER_SORT_OPTIONS,
        jump_letters=DISCOVER_JUMP_LETTERS, letter=letter, vendor_by_company=None,
    )


@app.route("/app/admin/sellers")
@admin_required
def admin_sellers_page():
    q = request.args.get("q", "").strip()
    sort = request.args.get("sort", "name_asc")
    letter = request.args.get("letter", "").strip().upper()[:1]
    users, company_counts = _admin_user_query(role="seller", q=q, sort=sort, letter=letter)
    # Map each seller's company to its vendor listing (if any) so the page
    # can link straight to the Vendors editor instead of making Kevin go
    # find it separately.
    vendor_by_company = {}
    for u in users:
        key = (u["company"] or "").strip().lower()
        if key and key not in vendor_by_company:
            vendor_by_company[key] = dbm.query(
                "SELECT id, company_name FROM vendors WHERE LOWER(TRIM(company_name)) = ? AND status='active'",
                (key,), one=True,
            )
    return render_template(
        "admin/user_list.html", role="seller", page_title="Sellers", users=users,
        company_counts=company_counts, q=q, sort=sort, sort_options=ADMIN_USER_SORT_OPTIONS,
        jump_letters=DISCOVER_JUMP_LETTERS, letter=letter, vendor_by_company=vendor_by_company,
    )


@app.route("/app/admin/users/<int:user_id>")
@admin_required
def admin_user_detail(user_id):
    user = dbm.query("SELECT * FROM users WHERE id=? AND is_admin=0", (user_id,), one=True)
    if not user:
        abort(404)
    recent_activity = dbm.query(
        "SELECT * FROM activity_log WHERE user_id=? ORDER BY created_at DESC LIMIT 20", (user_id,)
    )
    vendor = None
    if user["role"] == "seller" and user["company"]:
        vendor = dbm.query(
            "SELECT * FROM vendors WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(?)) AND status='active'",
            (user["company"],), one=True,
        )
    return render_template("admin/user_detail.html", u=user, recent_activity=recent_activity, vendor=vendor)


@app.route("/app/admin/users/<int:user_id>/edit", methods=("GET", "POST"))
@admin_required
def admin_user_edit(user_id):
    user = dbm.query("SELECT * FROM users WHERE id=? AND is_admin=0", (user_id,), one=True)
    if not user:
        abort(404)
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        company = request.form.get("company", "").strip()
        title = request.form.get("title", "").strip()
        if not name or not email or not company:
            flash("Name, email, and company are required.", "error")
            return redirect(url_for("admin_user_edit", user_id=user_id))
        existing = dbm.query("SELECT id FROM users WHERE email=? AND id != ?", (email, user_id), one=True)
        if existing:
            flash(f"{email} is already in use by another account.", "error")
            return redirect(url_for("admin_user_edit", user_id=user_id))
        dbm.execute(
            "UPDATE users SET name=?, email=?, company=?, title=? WHERE id=?",
            (name, email, company, title, user_id),
        )
        log_activity(g.user["id"], f"edited account details for {name} ({email})")
        flash("Account details updated.", "success")
        return redirect(url_for("admin_user_detail", user_id=user_id))
    return render_template("admin/user_edit.html", u=user)


@app.route("/app/admin/users/<int:user_id>/revoke", methods=("POST",))
@admin_required
def admin_users_revoke(user_id):
    user = dbm.query(
        "SELECT * FROM users WHERE id=? AND is_admin=0 AND account_status='active'", (user_id,), one=True
    )
    if user:
        dbm.execute("UPDATE users SET account_status='revoked' WHERE id=?", (user_id,))
        log_activity(g.user["id"], f"revoked BuyersForce access for {user['name']} ({user['email']})")
        flash(f"Access removed for {user['name']}.", "success")
    return redirect(request.referrer or url_for("admin_dashboard"))


@app.route("/app/admin/users/<int:user_id>/restore", methods=("POST",))
@admin_required
def admin_users_restore(user_id):
    user = dbm.query(
        "SELECT * FROM users WHERE id=? AND is_admin=0 AND account_status='revoked'", (user_id,), one=True
    )
    if user:
        dbm.execute("UPDATE users SET account_status='active' WHERE id=?", (user_id,))
        log_activity(g.user["id"], f"restored BuyersForce access for {user['name']} ({user['email']})")
        flash(f"Access restored for {user['name']}.", "success")
    return redirect(request.referrer or url_for("admin_dashboard"))


@app.route("/app/admin/signups/<int:user_id>/approve", methods=("POST",))
@admin_required
def admin_approve_signup(user_id):
    user = dbm.query("SELECT * FROM users WHERE id=? AND account_status='pending'", (user_id,), one=True)
    if not user:
        abort(404)
    # A typo in name/title/company on this request is exactly what causes
    # a mismatched company-name match (see seller_company_vendor) -- the
    # Approve form lets Kevin correct these before they're saved, rather
    # than approving a typo and having to fix it after the fact.
    name = request.form.get("name", "").strip() or user["name"]
    company = request.form.get("company", "").strip() or user["company"]
    title = request.form.get("title", "").strip()
    dbm.execute(
        "UPDATE users SET account_status='active', name=?, company=?, title=? WHERE id=?",
        (name, company, title, user_id),
    )
    if user["role"] == "seller":
        # Approving a seller signup only activates their BuyersForce account
        # -- it never makes them the editor of their company's listing (see
        # _ensure_unclaimed_vendor_for_company). Every listing starts (or
        # stays) unclaimed until its verified company admin claims it from
        # My Company ("I am the company admin...") and Kevin approves the
        # request, or Kevin assigns one directly from the admin Vendors page.
        _ensure_unclaimed_vendor_for_company(company)
        types = _parse_company_types((user["company_types"] or "").split(","))
        if types:
            save_seller_types(user_id, company, types)
    log_activity(user_id, "account approved by admin")
    emailer.send_signup_decision(user["email"], approved=True, login_url=url_for("login", _external=True))
    flash(f"{name} approved.", "success")
    return redirect(url_for("admin_access_control"))


@app.route("/app/admin/signups/<int:user_id>/deny", methods=("POST",))
@admin_required
def admin_deny_signup(user_id):
    user = dbm.query("SELECT * FROM users WHERE id=? AND account_status='pending'", (user_id,), one=True)
    if not user:
        abort(404)
    dbm.execute("UPDATE users SET account_status='denied' WHERE id=?", (user_id,))
    log_activity(user_id, "account denied by admin")
    emailer.send_signup_decision(user["email"], approved=False)
    flash(f"{user['name']}'s request denied.", "success")
    return redirect(url_for("admin_access_control"))


@app.route("/app/admin/signups/<int:user_id>/resend-verification", methods=("POST",))
@admin_required
def admin_resend_work_email_verification(user_id):
    """Access Control's "Resend" button next to an unverified pending
    signup -- covers a verification email that landed in spam, expired
    attention, or just hasn't been clicked yet. Generates a fresh token
    rather than reusing the old one, same as _send_work_email_verification
    does from signup() itself."""
    user = dbm.query("SELECT * FROM users WHERE id=? AND account_status='pending'", (user_id,), one=True)
    if not user:
        abort(404)
    _send_work_email_verification(user_id, user["email"], user["first_name"])
    flash(f"Verification email resent to {user['email']}.", "success")
    return redirect(url_for("admin_access_control"))


@app.route("/app/admin/vendors/<int:vendor_id>/site-admin", methods=("POST",))
@admin_required
def admin_assign_vendor_admin(vendor_id):
    """Kevin's bypass: assign (or remove) a listing's site admin directly,
    without a claim request in the queue -- e.g. when he already knows who
    should administer a company's listing. Restricted to active seller
    accounts registered at that company (company_seller_users), same pool
    a claim request would have to come from."""
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
    if not vendor:
        abort(404)
    raw_user_id = request.form.get("user_id", "").strip()
    if not raw_user_id:
        dbm.execute("UPDATE vendors SET seller_user_id=NULL WHERE id=?", (vendor_id,))
        log_activity(g.user["id"], f"removed the site admin for {vendor['company_name']}")
        flash(f"Site admin removed for {vendor['company_name']}.", "success")
        return redirect(url_for("admin_vendor_edit", vendor_id=vendor_id))
    try:
        user_id = int(raw_user_id)
    except ValueError:
        abort(400)
    user = dbm.query(
        "SELECT * FROM users WHERE id=? AND role='seller' AND account_status='active' "
        "AND LOWER(TRIM(company)) = LOWER(TRIM(?))",
        (user_id, vendor["company_name"]),
        one=True,
    )
    if not user:
        flash("That account isn't an active seller registered at this company.", "error")
        return redirect(url_for("admin_vendor_edit", vendor_id=vendor_id))
    dbm.execute("UPDATE vendors SET seller_user_id=? WHERE id=?", (user_id, vendor_id))
    # Same as approving a claim -- settle any other pending requests for
    # this listing since the decision's been made.
    dbm.execute(
        "UPDATE vendor_claim_requests SET status='denied', "
        "resolved_at=to_char(now(), 'YYYY-MM-DD HH24:MI:SS'), resolved_by=? "
        "WHERE vendor_id=? AND status='pending'",
        (g.user["id"], vendor_id),
    )
    log_activity(g.user["id"], f"set {user['name']} as site admin for {vendor['company_name']}")
    flash(f"{user['name']} is now the site admin for {vendor['company_name']}.", "success")
    return redirect(url_for("admin_vendor_edit", vendor_id=vendor_id))


@app.route("/app/admin/vendor-claims/<int:claim_id>/approve", methods=("POST",))
@admin_required
def admin_approve_vendor_claim(claim_id):
    claim = dbm.query(
        "SELECT * FROM vendor_claim_requests WHERE id=? AND status='pending'", (claim_id,), one=True
    )
    if not claim:
        abort(404)
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (claim["vendor_id"],), one=True)
    requester = dbm.query("SELECT * FROM users WHERE id=?", (claim["requested_by_user_id"],), one=True)
    dbm.execute("UPDATE vendors SET seller_user_id=? WHERE id=?", (claim["requested_by_user_id"], vendor["id"]))
    dbm.execute(
        "UPDATE vendor_claim_requests SET status='approved', "
        "resolved_at=to_char(now(), 'YYYY-MM-DD HH24:MI:SS'), resolved_by=? WHERE id=?",
        (g.user["id"], claim_id),
    )
    # Only one site admin per listing -- approving this one settles any other
    # still-pending requests for the same vendor instead of leaving them in
    # the queue for Kevin to deny by hand.
    dbm.execute(
        "UPDATE vendor_claim_requests SET status='denied', "
        "resolved_at=to_char(now(), 'YYYY-MM-DD HH24:MI:SS'), resolved_by=? "
        "WHERE vendor_id=? AND status='pending'",
        (g.user["id"], vendor["id"]),
    )
    log_activity(g.user["id"], f"approved a company-listing claim on {vendor['company_name']}")
    if requester:
        emailer.send_email(
            requester["email"],
            subject=f"You're now the editor for {vendor['company_name']} on BuyersForce",
            text=(
                f"Hi {requester['name']},\n\nYour request to claim the {vendor['company_name']} "
                f"listing has been approved. You can now edit it from My Company."
            ),
        )
    flash(f"{requester['name'] if requester else 'Requester'} now has edit access to {vendor['company_name']}.", "success")
    return redirect(url_for("admin_access_control"))


@app.route("/app/admin/vendor-claims/<int:claim_id>/deny", methods=("POST",))
@admin_required
def admin_deny_vendor_claim(claim_id):
    claim = dbm.query(
        "SELECT * FROM vendor_claim_requests WHERE id=? AND status='pending'", (claim_id,), one=True
    )
    if not claim:
        abort(404)
    dbm.execute(
        "UPDATE vendor_claim_requests SET status='denied', "
        "resolved_at=to_char(now(), 'YYYY-MM-DD HH24:MI:SS'), resolved_by=? WHERE id=?",
        (g.user["id"], claim_id),
    )
    log_activity(g.user["id"], f"denied company-listing claim request {claim_id}")
    flash("Claim request denied.", "success")
    return redirect(url_for("admin_access_control"))


@app.route("/app/admin/listing-reports/<int:report_id>/resolve", methods=("POST",))
@admin_required
def admin_resolve_listing_report(report_id):
    report = dbm.query("SELECT * FROM vendor_listing_reports WHERE id=?", (report_id,), one=True)
    if not report:
        abort(404)
    dbm.execute(
        "UPDATE vendor_listing_reports SET status='resolved', "
        "resolved_at=to_char(now(), 'YYYY-MM-DD HH24:MI:SS'), resolved_by=? WHERE id=?",
        (g.user["id"], report_id),
    )
    log_activity(g.user["id"], f"resolved listing report {report_id}")
    flash("Marked resolved.", "success")
    return redirect(url_for("admin_access_control"))


def _create_invite(email, role, company, name, invited_by, days=7):
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.utcnow() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    invite_id = dbm.execute(
        "INSERT INTO invites (email, role, company, name, token, invited_by, expires_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (email, role, company, name, token, invited_by, expires_at),
    )
    return invite_id, token


@app.route("/app/admin/invite", methods=("POST",))
@admin_required
def admin_invite():
    email = request.form.get("email", "").strip().lower()
    role = request.form.get("role", "buyer")
    company = request.form.get("company", "").strip()
    name = request.form.get("name", "").strip()
    if not email or role not in ("buyer", "seller") or not company:
        flash("Email, account type, and company are required.", "error")
        return redirect(url_for("admin_access_control"))

    existing = dbm.query("SELECT * FROM users WHERE email = ?", (email,), one=True)
    if existing and existing["is_admin"]:
        flash("That email belongs to an administrator account and can't be invited "
              "as a buyer or seller.", "error")
        return redirect(url_for("admin_access_control"))

    try:
        expires_days = int(request.form.get("expires_days", "7"))
    except ValueError:
        expires_days = 7
    expires_days = max(1, min(expires_days, 90))

    dbm.execute("DELETE FROM invites WHERE email = ? AND used_at IS NULL", (email,))
    invite_id, token = _create_invite(email, role, company, name, g.user["id"], days=expires_days)
    flash(f"Invite link created for {email}. Copy it below and send it to them.", "success")
    return redirect(url_for("admin_access_control", new_invite=invite_id))


@app.route("/app/admin/users/<int:user_id>/grant-access", methods=("POST",))
@admin_required
def admin_grant_access(user_id):
    user = dbm.query("SELECT * FROM users WHERE id = ? AND is_admin = 0", (user_id,), one=True)
    if not user:
        abort(404)
    dbm.execute("DELETE FROM invites WHERE email = ? AND used_at IS NULL", (user["email"],))
    invite_id, token = _create_invite(
        user["email"], user["role"], user["company"], user["name"], g.user["id"]
    )
    flash(f"New access link generated for {user['name']}.", "success")
    return redirect(url_for("admin_access_control", new_invite=invite_id))


@app.route("/app/admin/invites/<int:invite_id>/revoke", methods=("POST",))
@admin_required
def admin_revoke_invite(invite_id):
    dbm.execute("DELETE FROM invites WHERE id = ? AND used_at IS NULL", (invite_id,))
    flash("Invite revoked.", "success")
    return redirect(url_for("admin_access_control"))


@app.route("/app/admin/invites/<int:invite_id>/resend", methods=("POST",))
@admin_required
def admin_resend_invite(invite_id):
    invite = dbm.query(
        "SELECT * FROM invites WHERE id = ? AND used_at IS NULL", (invite_id,), one=True
    )
    if not invite:
        abort(404)
    dbm.execute("DELETE FROM invites WHERE id = ?", (invite_id,))
    new_invite_id, token = _create_invite(
        invite["email"], invite["role"], invite["company"], invite["name"], g.user["id"]
    )
    flash(f"New access link created for {invite['email']}. Copy it below and send it to them.", "success")
    return redirect(url_for("admin_access_control", new_invite=new_invite_id))


@app.route("/app/admin/users/<int:user_id>/company", methods=("POST",))
@admin_required
def admin_change_company(user_id):
    # Company is admin-only (not user-editable) because it's a shared
    # teammate-grouping key, not a personal field -- see the note on
    # _apply_profile_form. A seller's own vendor listing is 1:1 with
    # them, so updating its company_name here is safe. Team-thread
    # subjects are deliberately left alone: they embed the OLD company
    # name, so this user will naturally lose access to their old team's
    # threads (correct -- they've left) without disturbing teammates who
    # are still there and haven't been moved.
    user = dbm.query("SELECT * FROM users WHERE id = ? AND is_admin = 0", (user_id,), one=True)
    if not user:
        abort(404)
    new_company = request.form.get("company", "").strip()
    if not new_company:
        flash("Company name can't be blank.", "error")
        return redirect(url_for("admin_access_control"))
    if new_company == user["company"]:
        return redirect(url_for("admin_access_control"))

    dbm.execute("UPDATE users SET company = ? WHERE id = ?", (new_company, user_id))
    if user["role"] == "seller":
        vendor = dbm.query("SELECT * FROM vendors WHERE seller_user_id = ?", (user_id,), one=True)
        if vendor:
            dbm.execute("UPDATE vendors SET company_name = ? WHERE id = ?", (new_company, vendor["id"]))
    log_activity(user_id, f"company changed from {user['company']} to {new_company} by admin")
    flash(f"{user['name']}'s company changed to {new_company}.", "success")
    return redirect(url_for("admin_access_control"))


@app.route("/app/admin/role-changes/<int:request_id>/approve", methods=("POST",))
@admin_required
def admin_approve_role_change(request_id):
    req = dbm.query(
        "SELECT * FROM role_change_requests WHERE id=? AND status='pending'", (request_id,), one=True
    )
    if not req:
        abort(404)
    user = dbm.query("SELECT * FROM users WHERE id=?", (req["user_id"],), one=True)
    if not user:
        abort(404)

    dbm.execute("UPDATE users SET role=? WHERE id=?", (req["requested_role"], user["id"]))
    if req["requested_role"] == "seller":
        _ensure_unclaimed_vendor_for_company(user["company"])
    # Moving FROM seller deliberately doesn't touch their existing vendor
    # listing -- deleting it would take its listings/evaluations with it.
    # It's just no longer reachable from a buyer-role account; clean it up
    # by hand if it should actually go away.

    resolved_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    dbm.execute(
        "UPDATE role_change_requests SET status='approved', resolved_at=?, resolved_by=? WHERE id=?",
        (resolved_at, g.user["id"], request_id),
    )
    log_activity(user["id"], f"role changed from {req['previous_role']} to {req['requested_role']} by admin")
    emailer.send_role_change_decision(
        user["email"], approved=True, new_role=req["requested_role"],
        login_url=url_for("login", _external=True),
    )
    flash(f"{user['name']}'s account type changed to {req['requested_role']}.", "success")
    return redirect(url_for("admin_access_control"))


@app.route("/app/admin/role-changes/<int:request_id>/deny", methods=("POST",))
@admin_required
def admin_deny_role_change(request_id):
    req = dbm.query(
        "SELECT * FROM role_change_requests WHERE id=? AND status='pending'", (request_id,), one=True
    )
    if not req:
        abort(404)
    resolved_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    dbm.execute(
        "UPDATE role_change_requests SET status='denied', resolved_at=?, resolved_by=? WHERE id=?",
        (resolved_at, g.user["id"], request_id),
    )
    log_activity(req["user_id"], "role change request denied by admin")
    user = dbm.query("SELECT * FROM users WHERE id=?", (req["user_id"],), one=True)
    if user:
        emailer.send_role_change_decision(user["email"], approved=False)
    flash("Request denied.", "success")
    return redirect(url_for("admin_access_control"))


@app.route("/app/admin/view-as/<int:user_id>", methods=("POST",))
@admin_required
def admin_view_as(user_id):
    if session.get("impersonator_id"):
        flash("Return to your admin account before switching to someone else.", "error")
        return redirect(url_for("admin_dashboard"))
    target = dbm.query("SELECT * FROM users WHERE id = ? AND is_admin = 0", (user_id,), one=True)
    if not target:
        abort(404)
    if target["role"] == "admin":
        flash("Sample BuyersForce coworkers don't have their own screens. "
              "Your conversations with them are under Messages.", "error")
        return redirect(url_for("admin_dashboard"))
    log_activity(g.user["id"], f"started viewing as {target['name']} ({target['role']})")
    session["impersonator_id"] = g.user["id"]
    session["user_id"] = target["id"]
    flash(f"You're now viewing BuyersForce as {target['name']}.", "success")
    return redirect(home_for_role(target["role"]))


@app.route("/app/admin/stop-view-as", methods=("POST",))
def admin_stop_view_as():
    # Deliberately not @admin_required: while impersonating, g.user IS the
    # buyer/seller being viewed, so an admin-only check would lock the real
    # admin out of their own "return to admin" button. The session's
    # impersonator_id is the actual guard here.
    admin_id = session.get("impersonator_id")
    if not admin_id:
        abort(404)
    viewed_user = g.user
    session["user_id"] = admin_id
    session.pop("impersonator_id", None)
    if viewed_user:
        log_activity(admin_id, f"stopped viewing as {viewed_user['name']} ({viewed_user['role']})")
    flash("You're back in your admin account.", "success")
    return redirect(url_for("admin_dashboard"))


# ---------------------------------------------------------------------------
# Shared helpers for buyer/seller areas
# ---------------------------------------------------------------------------

def teammates_of(user):
    return dbm.query(
        "SELECT * FROM users WHERE company = ? AND role = ? AND id != ? ORDER BY name",
        (user["company"], user["role"], user["id"]),
    )


# ---------------------------------------------------------------------------
# Direct messaging: "message anyone" (contacts, directory search, and
# messaging someone who isn't a BuyersForce member yet)
# ---------------------------------------------------------------------------

def is_message_blocked(buyer_id, seller):
    """True if the buyer identified by buyer_id has blocked this seller
    specifically, or has blocked every seller at the seller's company."""
    row = dbm.query(
        "SELECT 1 FROM blocked_vendors WHERE buyer_user_id = ? AND "
        "(blocked_user_id = ? OR LOWER(blocked_email) = LOWER(?) OR LOWER(blocked_company) = LOWER(?)) "
        "LIMIT 1",
        (buyer_id, seller["id"], seller["email"], seller["company"]),
        one=True,
    )
    return row is not None


INVITATION_PREFIX = "Invitation to evaluation:"


def connected_buyer_ids(seller):
    """Buyers whose names this seller may see: ones who invited the seller's
    company to an evaluation, sent it a message, or asked it for a meeting.
    A block always wins."""
    vendor = seller_company_vendor(seller)
    vendor_id = vendor["id"] if vendor else 0
    who = (seller["id"], seller["company"])
    rows = dbm.query(
        "SELECT buyer_user_id id FROM vendor_connections WHERE vendor_id=? "
        "UNION SELECT buyer_user_id FROM meetings WHERE vendor_id=? "
        "UNION SELECT m.sender_user_id FROM messages m JOIN threads t ON t.id=m.thread_id "
        "  WHERE t.type='vendor' AND t.vendor_id=? AND m.body NOT LIKE ? "
        "UNION SELECT m.sender_user_id FROM messages m JOIN threads t ON t.id=m.thread_id "
        "  JOIN users s ON s.id IN (t.participant_a_id, t.participant_b_id) "
        "  WHERE t.type='direct' AND s.role='seller' AND (s.id=? OR LOWER(TRIM(s.company))=LOWER(TRIM(?))) "
        "UNION SELECT tm.organizer_user_id FROM thread_meetings tm "
        "  JOIN thread_meeting_attendees a ON a.meeting_id=tm.id JOIN users s ON s.id=a.user_id "
        "  WHERE s.role='seller' AND (s.id=? OR LOWER(TRIM(s.company))=LOWER(TRIM(?))) "
        "UNION SELECT ce.owner_user_id FROM calendar_events ce "
        "  JOIN calendar_attendees a ON a.event_id=ce.id JOIN users s ON s.id=a.user_id "
        "  WHERE s.role='seller' AND (s.id=? OR LOWER(TRIM(s.company))=LOWER(TRIM(?)))",
        # the invitation's own message doesn't count, so withdrawing it works
        (vendor_id, vendor_id, vendor_id, INVITATION_PREFIX + "%", *who, *who, *who),
    )
    ids = [r["id"] for r in rows]
    if not ids:
        return set()
    buyers = dbm.query(
        f"SELECT id FROM users WHERE role='buyer' AND id IN ({','.join('?' * len(ids))})", tuple(ids))
    return {b["id"] for b in buyers if not is_message_blocked(b["id"], seller)}


def seller_lead_list(seller):
    """The Leads page: buyers who invited this vendor to an evaluation,
    newest first. Messages and meeting requests alone are not leads."""
    vendor = seller_company_vendor(seller)
    if not vendor:
        return []
    accepted = {r["buyer_user_id"]: r for r in dbm.query(
        "SELECT l.*, u.name accepted_by_name FROM lead_acceptances l JOIN users u ON u.id=l.accepted_by "
        "WHERE l.vendor_id=?", (vendor["id"],))}
    buyers = dbm.query(
        "SELECT u.*, c.created_at invited_at, c.note FROM vendor_connections c "
        "JOIN users u ON u.id=c.buyer_user_id WHERE c.vendor_id=? AND u.role='buyer' "
        "AND u.account_status='active' ORDER BY c.created_at DESC, u.id DESC", (vendor["id"],))
    rows = dbm.query("SELECT id, buyer_user_id FROM threads WHERE type='vendor' AND vendor_id=?", (vendor["id"],))
    if not vendor["seller_user_id"]:
        # someone who joined after the invitation went out by email
        invited = {b["id"] for b in buyers}
        for t in rows:
            if t["buyer_user_id"] in invited:
                dbm.execute("INSERT INTO thread_participants (thread_id, user_id) VALUES (?, ?) "
                            "ON CONFLICT DO NOTHING RETURNING user_id", (t["id"], seller["id"]))
    visible = visible_thread_ids(seller)
    threads = {t["buyer_user_id"]: t["id"] for t in rows if t["id"] in visible}
    return [{**b, "accepted": accepted.get(b["id"]), "thread_id": threads.get(b["id"])}
            for b in buyers if not is_message_blocked(b["id"], seller)]


def vendor_has_account(vendor):
    return bool(vendor["seller_user_id"] or company_seller_users(vendor["company_name"]))


def vendor_thread_for_outreach(buyer_id, vendor):
    """The buyer's conversation with a vendor. A listing nobody administers
    yet would hide it from that company's sellers, so add them to it."""
    thread = get_or_create_vendor_thread(buyer_id, vendor["id"])
    if not vendor["seller_user_id"]:
        for seller in company_seller_users(vendor["company_name"]):
            dbm.execute("INSERT INTO thread_participants (thread_id, user_id) VALUES (?, ?) "
                        "ON CONFLICT DO NOTHING RETURNING user_id", (thread["id"], seller["id"]))
    return thread


def _can_message(user, candidate):
    """Buyers and sellers can message their own teammates and anyone on
    the other side of the marketplace. Buyers can additionally message
    any other buyer, at any company -- peer buyers often want a second
    opinion on a vendor or a referral, and that's worth more than the
    company boundary here. Sellers still can't reach competing sellers
    at another company. Admin is reachable from EITHER direction (Kj's
    2026-11-08 request: "anyone with a BuyersForce account can message
    anyone... including me") -- admin can message anyone, and anyone can
    message admin, on top of the existing support-ticket/vendor-
    suggestion paths to reach them. A seller can never reach a buyer who
    has blocked them (or their whole company) via Account > Blocked
    Vendors."""
    if candidate["id"] == user["id"]:
        return False
    if user["role"] == "admin" or candidate["role"] == "admin":
        return True
    opposite = "seller" if user["role"] == "buyer" else "buyer"
    if candidate["role"] == opposite:
        if user["role"] == "seller":
            return candidate["id"] in connected_buyer_ids(user)
        return True
    if user["role"] == "buyer" and candidate["role"] == "buyer":
        return True
    return candidate["role"] == user["role"] and candidate["company"] == user["company"]


def held_from(sender, address):
    """True if a seller typed the address of an account they can't message: a
    buyer who hasn't connected or has blocked them, or a competing seller. The
    seller must see exactly what they'd see for a stranger's address (so this
    never reveals that an account exists), and nothing is delivered."""
    if sender["role"] != "seller":
        return False
    account = dbm.query("SELECT * FROM users WHERE LOWER(email)=LOWER(?)",
                        ((address or "").strip(),), one=True)
    return bool(account) and account["id"] != sender["id"] and not _can_message(sender, account)


def search_recipients(user, q):
    """Contacts (always shown) plus a directory search (only once the
    viewer has typed something) -- teammates and anyone on the other
    side of the marketplace, matched by name, company, or email."""
    results = []
    seen_user_ids = set()

    contact_rows = dbm.query(
        "SELECT c.*, u.name u_name, u.company u_company, u.role u_role, u.email u_email, "
        "u.photo_data_url u_photo "
        "FROM contacts c LEFT JOIN users u ON u.id = c.contact_user_id "
        "WHERE c.owner_user_id = ? ORDER BY COALESCE(u.name, c.external_name)",
        (user["id"],),
    )
    needle = q.lower().strip()
    for c in contact_rows:
        if c["contact_user_id"]:
            name, company, role, email, photo = c["u_name"], c["u_company"], c["u_role"], c["u_email"], c["u_photo"]
        else:
            name, company, role, email, photo = (
                c["external_name"] or c["external_email"], "", None, c["external_email"], None,
            )
        if needle and needle not in (name or "").lower() and needle not in (company or "").lower() \
                and needle not in (email or "").lower():
            continue
        results.append({
            "source": "contact", "user_id": c["contact_user_id"], "name": name,
            "company": company, "role": role, "email": email, "photo": photo,
        })
        if c["contact_user_id"]:
            seen_user_ids.add(c["contact_user_id"])

    if len(needle) >= 2:
        if user["role"] == "admin":
            # Admin's Messages is a full-featured inbox, not bound by the
            # marketplace's buyer/seller matching rules -- anyone at all
            # (including another admin/teammate, once there is one).
            directory_rows = dbm.query(
                "SELECT * FROM users WHERE id != ? "
                "AND (LOWER(name) LIKE ? OR LOWER(company) LIKE ? OR LOWER(email) LIKE ?) "
                "ORDER BY name LIMIT 25",
                (user["id"], f"%{needle}%", f"%{needle}%", f"%{needle}%"),
            )
        elif user["role"] == "buyer":
            # Any other buyer (any company), any seller, or any admin --
            # mirrors the widened _can_message rule above (Kj's
            # 2026-11-08 request: admin should be findable from a
            # buyer/seller's own search too, not just reachable via a
            # support ticket).
            directory_rows = dbm.query(
                "SELECT * FROM users WHERE role IN ('buyer', 'seller', 'admin') "
                "AND id != ? AND (LOWER(name) LIKE ? OR LOWER(company) LIKE ? OR LOWER(email) LIKE ?) "
                "ORDER BY name LIMIT 25",
                (user["id"], f"%{needle}%", f"%{needle}%", f"%{needle}%"),
            )
        else:
            connected = sorted(connected_buyer_ids(user)) or [0]
            directory_rows = dbm.query(
                f"SELECT * FROM users WHERE ((role = 'buyer' AND id IN ({','.join('?' * len(connected))})) OR (role = 'seller' AND company = ?) OR role = 'admin') "
                "AND id != ? AND (LOWER(name) LIKE ? OR LOWER(company) LIKE ? OR LOWER(email) LIKE ?) "
                "ORDER BY name LIMIT 25",
                (*connected, user["company"], user["id"], f"%{needle}%", f"%{needle}%", f"%{needle}%"),
            )
        for r in directory_rows:
            if r["id"] in seen_user_ids:
                continue
            results.append({
                "source": "directory", "user_id": r["id"], "name": r["name"],
                "company": r["company"], "role": r["role"], "email": r["email"],
                "photo": r["photo_data_url"],
            })

    if user["role"] == "seller":
        # Don't surface a buyer who's blocked this seller (or their whole
        # company) -- mirrors the enforcement in _can_message, so a
        # blocked buyer just quietly doesn't show up in search rather
        # than showing up and then failing when messaged.
        connected = connected_buyer_ids(user)
        results = [
            r for r in results
            if not (r["role"] == "buyer" and r["user_id"] and r["user_id"] not in connected)
        ]
    return results


def ensure_contact(owner_id, contact_user_id=None, external_name=None, external_email=None):
    if contact_user_id:
        dbm.execute(
            "INSERT INTO contacts (owner_user_id, contact_user_id) VALUES (?, ?) "
            "ON CONFLICT (owner_user_id, contact_user_id) WHERE contact_user_id IS NOT NULL DO NOTHING",
            (owner_id, contact_user_id),
        )
    elif external_email:
        dbm.execute(
            "INSERT INTO contacts (owner_user_id, external_name, external_email) VALUES (?, ?, ?) "
            "ON CONFLICT (owner_user_id, external_email) "
            "WHERE contact_user_id IS NULL AND external_email IS NOT NULL DO NOTHING",
            (owner_id, external_name, external_email),
        )


def get_or_create_direct_thread(a_id, b_id):
    lo, hi = sorted((a_id, b_id))
    # subject='' excludes dedicated support-ticket threads (see
    # create_support_ticket_thread) -- without it, once someone has filed a
    # few tickets with admin this lookup could resolve to an arbitrary past
    # ticket's thread instead of their one ongoing contact thread.
    thread = dbm.query(
        "SELECT * FROM threads WHERE type='direct' AND participant_a_id=? AND participant_b_id=? "
        "AND subject=''",
        (lo, hi), one=True,
    )
    if thread:
        return thread
    thread_id = dbm.execute(
        "INSERT INTO threads (type, participant_a_id, participant_b_id, subject, created_by) "
        "VALUES ('direct', ?, ?, '', ?)",
        (lo, hi, a_id),
    )
    return dbm.query("SELECT * FROM threads WHERE id=?", (thread_id,), one=True)


def create_support_ticket_thread(user_id, admin_id):
    """Every support request gets its own brand-new thread -- unlike
    get_or_create_direct_thread (which looks for, and reuses, an existing
    conversation), this always INSERTs a fresh one. That's what keeps a
    person's support tickets from running together into a single merged
    conversation: each submission is its own thread, with its own
    reference number, its own timestamp, and its own message -- never
    mixed with an older or newer ticket."""
    thread_id = dbm.execute(
        "INSERT INTO threads (type, participant_a_id, participant_b_id, subject, created_by) "
        "VALUES ('direct', ?, ?, ?, ?)",
        (user_id, admin_id, SUPPORT_TICKET_THREAD_SUBJECT, user_id),
    )
    return dbm.query("SELECT * FROM threads WHERE id=?", (thread_id,), one=True)


def get_or_create_external_thread(sender_id, email, name=None):
    thread = dbm.query(
        "SELECT * FROM threads WHERE type='direct' AND participant_a_id=? "
        "AND participant_b_id IS NULL AND external_email=?",
        (sender_id, email), one=True,
    )
    if thread:
        return thread
    thread_id = dbm.execute(
        "INSERT INTO threads (type, participant_a_id, external_name, external_email, subject, created_by) "
        "VALUES ('direct', ?, ?, ?, '', ?)",
        (sender_id, name or email.split("@")[0], email, sender_id),
    )
    return dbm.query("SELECT * FROM threads WHERE id=?", (thread_id,), one=True)


def thread_with_user(user, other):
    """Route a "message this person" click to the right kind of thread:
    the existing buyer<->vendor thread when the other side is a seller,
    or a new 1:1 direct thread for a teammate."""
    opposite = "seller" if user["role"] == "buyer" else "buyer"
    if other["role"] == opposite:
        buyer, seller = (user, other) if user["role"] == "buyer" else (other, user)
        vendor = seller_vendor(seller)
        if not vendor:
            abort(400)
        return get_or_create_vendor_thread(buyer["id"], vendor["id"])
    return get_or_create_direct_thread(user["id"], other["id"])


# Messages lists show many conversations at once. Rather than ask the database
# about each one in turn, the list builders call _preload_threads() and the
# helpers below answer from it (falling back to a lookup for anything else).
def _preload_threads(user):
    ids = visible_thread_ids(user)
    if not ids:
        return
    marks = ",".join("?" * len(ids))
    mine = [user["id"]] + ids
    cache = {i: {"members": [], "categories": [], "todo": None, "flag": None} for i in ids}
    people = dbm.query(
        "SELECT * FROM users WHERE id IN ("
        f"SELECT user_id FROM thread_participants WHERE thread_id IN ({marks}) "
        f"UNION SELECT participant_a_id FROM threads WHERE id IN ({marks}) "
        f"UNION SELECT participant_b_id FROM threads WHERE id IN ({marks}) "
        f"UNION SELECT buyer_user_id FROM threads WHERE id IN ({marks}) "
        "UNION SELECT v.seller_user_id FROM threads t JOIN vendors v ON v.id=t.vendor_id "
        f"WHERE t.id IN ({marks})) ORDER BY name", ids * 5,
    )
    g.user_rows = {p["id"]: p for p in people}
    for r in dbm.query(
        f"SELECT tp.thread_id, tp.user_id FROM thread_participants tp JOIN users u ON u.id=tp.user_id "
        f"WHERE tp.thread_id IN ({marks}) ORDER BY u.name", ids,
    ):
        cache[r["thread_id"]]["members"].append(r["user_id"])
    for r in dbm.query(
        f"SELECT thread_id, name FROM thread_categories WHERE user_id=? AND thread_id IN ({marks}) "
        "ORDER BY LOWER(name)", mine,
    ):
        cache[r["thread_id"]]["categories"].append(r["name"])
    for r in dbm.query(
        f"SELECT thread_id, due_at FROM thread_todos WHERE user_id=? AND thread_id IN ({marks})", mine,
    ):
        cache[r["thread_id"]]["todo"] = r
    for r in dbm.query(
        f"SELECT thread_id, is_flagged, flag_color FROM thread_reads WHERE user_id=? AND thread_id IN ({marks})", mine,
    ):
        cache[r["thread_id"]]["flag"] = r
    g.thread_cache = cache
    g.vendor_sellers = {r["id"]: r["seller_user_id"] for r in dbm.query(
        f"SELECT v.id, v.seller_user_id FROM vendors v JOIN threads t ON t.vendor_id=v.id WHERE t.id IN ({marks})", ids,
    )}


def _cached_thread(thread_id):
    return g.get("thread_cache", {}).get(thread_id)


def _users_by_name(ids):
    """User rows for these ids, in name order."""
    known = g.get("user_rows", {})
    ids = list(ids)
    if not ids:
        return []
    if all(i in known for i in ids):
        order = {key: n for n, key in enumerate(known)}
        return [known[i] for i in sorted(ids, key=order.get)]
    marks = ",".join("?" * len(ids))
    return dbm.query(f"SELECT * FROM users WHERE id IN ({marks}) ORDER BY name", tuple(ids))


def _member_ids(thread_id):
    """Ids in thread_participants for this conversation."""
    cached = _cached_thread(thread_id)
    if cached is not None:
        return list(cached["members"])
    return [r["user_id"] for r in dbm.query(
        "SELECT user_id FROM thread_participants WHERE thread_id=?", (thread_id,))]


def _member_rows(thread_id):
    if _cached_thread(thread_id) is not None:
        return _users_by_name(_member_ids(thread_id))
    return dbm.query(
        "SELECT u.* FROM thread_participants tp JOIN users u ON u.id = tp.user_id "
        "WHERE tp.thread_id=? ORDER BY u.name", (thread_id,),
    )


def _extra_participants(thread_id, exclude_user_id=None):
    """Everyone added to this thread later via 'Add people' --
    thread_participants rows -- regardless of type. thread_display_info
    folds these into vendor/direct (on top of each type's own natural
    one or two people) the same way it already builds 'teammate'
    threads entirely from this table. (2026-11-15 follow-up.)"""
    rows = _member_rows(thread_id)
    if exclude_user_id is None:
        return rows
    return [r for r in rows if r["id"] != exclude_user_id]


def thread_display_info(thread, viewer):
    """Describes who/what a thread is with, regardless of its type, so
    buyer/thread.html and seller/thread.html can render one consistent
    header instead of special-casing every thread shape. For a 'vendor'
    thread the "other side" depends on which of the two is looking: a
    seller sees the buyer they're talking to, a buyer sees the vendor.
    extra_participants (anyone added later via 'Add people', beyond a
    vendor/direct thread's own natural one or two people) is always
    present on vendor/direct, even as an empty list, so callers never
    have to special-case its absence."""
    if thread["type"] == "vendor":
        extra = _extra_participants(thread["id"], exclude_user_id=viewer["id"])
        if viewer["role"] == "seller":
            buyer = dbm.query("SELECT * FROM users WHERE id=?", (thread["buyer_user_id"],), one=True)
            return {"kind": "vendor", "buyer": buyer, "extra_participants": extra}
        vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (thread["vendor_id"],), one=True)
        return {"kind": "vendor", "vendor": vendor, "extra_participants": extra}
    if thread["type"] == "teammate":
        participants = _member_rows(thread["id"])
        return {"kind": "teammate", "participants": participants}
    if thread["type"] == "direct":
        if thread["participant_b_id"]:
            # Normally just the other one of the original pair; anyone
            # added later via 'Add people' shows up too (after the
            # original other person), so a direct 1:1 can grow into a
            # small group without becoming a different thread type.
            ids = [i for i in (thread["participant_a_id"], thread["participant_b_id"]) if i]
            for member_id in _member_ids(thread["id"]):
                if member_id not in ids:
                    ids.append(member_id)
            other_ids = [i for i in ids if i != viewer["id"]]
            by_id = {r["id"]: r for r in _users_by_name(other_ids)}
            others = [by_id[i] for i in other_ids if i in by_id]
            return {
                "kind": "direct",
                "other_user": others[0] if others else None,
                "extra_participants": others[1:],
            }
        return {
            "kind": "pending_email",
            "external_name": thread["external_name"],
            "external_email": thread["external_email"],
            "email_sent": bool(thread["pending_email_sent_at"]),
        }
    return {"kind": "unknown"}


def _people_at_company(company, role, exclude_id=None):
    """Everyone with an account at a given company in a given role --
    the 'other side' pool for Add People on an External thread (the
    vendor's other reps, or the other company's other buyers/sellers),
    the same company-name match company_teammates/seller_company_vendor
    already use elsewhere."""
    company = (company or "").strip()
    if not company or not role:
        return []
    rows = dbm.query(
        "SELECT id, name, company FROM users WHERE LOWER(TRIM(company))=LOWER(TRIM(?)) AND role=? ORDER BY name",
        (company, role),
    )
    if exclude_id is None:
        return rows
    return [r for r in rows if r["id"] != exclude_id]


def _addable_people_for(info, viewer):
    """Who 'Add people' can offer to add to this thread right now --
    always viewer's own company teammates (not already on it) plus,
    for a vendor/direct thread, whoever's on 'the other side' of this
    specific conversation (the vendor's other reps, or the other
    person's teammates) -- excluding everyone already on the thread
    either way. Returns {'team': [...], 'other': [...], 'other_label':
    str|None}; nobody left to add (or no 'add people' concept at all,
    e.g. a not-yet-joined pending invite) comes back with empty lists
    and a None label."""
    kind = info.get("kind")
    if kind == "teammate":
        current_ids = {p["id"] for p in info.get("participants") or []}
        team = [p for p in company_teammates(viewer) if p["id"] not in current_ids]
        return {"team": team, "other": [], "other_label": None}
    if kind == "vendor":
        current_ids = {p["id"] for p in info.get("extra_participants") or []}
        current_ids.add(viewer["id"])
        if viewer["role"] == "seller":
            buyer = info.get("buyer") or {}
            if buyer.get("id"):
                current_ids.add(buyer["id"])
            other = _people_at_company(buyer.get("company"), "buyer", exclude_id=buyer.get("id"))
            other_label = buyer.get("company") or "the buyer's team"
        else:
            vendor = info.get("vendor") or {}
            if vendor.get("seller_user_id"):
                current_ids.add(vendor["seller_user_id"])
            other = _people_at_company(vendor.get("company_name"), "seller")
            other_label = vendor.get("company_name") or "the vendor"
        team = [p for p in company_teammates(viewer) if p["id"] not in current_ids]
        other = [p for p in other if p["id"] not in current_ids]
        return {"team": team, "other": other, "other_label": other_label if other else None}
    if kind == "direct":
        other_user = info.get("other_user")
        if not other_user:
            return {"team": [], "other": [], "other_label": None}
        current_ids = {viewer["id"], other_user["id"]}
        current_ids |= {p["id"] for p in info.get("extra_participants") or []}
        team = [p for p in company_teammates(viewer) if p["id"] not in current_ids]
        other, other_label = [], None
        if other_user.get("company") and other_user.get("role"):
            other = [
                p for p in _people_at_company(other_user["company"], other_user["role"], exclude_id=other_user["id"])
                if p["id"] not in current_ids
            ]
            other_label = other_user["company"] if other else None
        return {"team": team, "other": other, "other_label": other_label}
    return {"team": [], "other": [], "other_label": None}


def _addable_for_thread(thread, info, viewer):
    """_addable_people_for, narrowed to coworkers on an Internal thread so
    that adding people can never turn it External."""
    addable = _addable_people_for(info, viewer)
    if viewer["role"] == "seller":
        connected = connected_buyer_ids(viewer)
        buyer_ids = {r["id"] for r in dbm.query("SELECT id FROM users WHERE role='buyer'")}
        other = [p for p in addable["other"] if p["id"] not in buyer_ids or p["id"] in connected]
        addable = {**addable, "other": other, "other_label": addable["other_label"] if other else None}
    if thread_is_internal(thread, viewer):
        ids = [p["id"] for p in addable["team"] + addable["other"]]
        allowed = set()
        for uid in ids:
            person = dbm.query("SELECT email, role FROM users WHERE id=?", (uid,), one=True)
            if person and _is_coworker(person, viewer):
                allowed.add(uid)
        addable = {
            "team": [p for p in addable["team"] if p["id"] in allowed],
            "other": [p for p in addable["other"] if p["id"] in allowed],
            "other_label": addable["other_label"],
        }
    return addable


def _shape_vendor_row(t, viewer):
    """Normalizes a buyer's or seller's type='vendor' thread row into the
    common shape the single-line External row (and the open-thread
    header) render from, regardless of which side is looking: a buyer's
    vendor_rows carries company_name/initials/accent from its own JOIN
    against vendors; a seller's carries buyer_name/buyer_company/
    buyer_photo from its JOIN against users instead. (2026-11-15,
    Internal/External Messages redesign.)"""
    if viewer["role"] == "seller":
        name = t.get("buyer_name") or "Buyer"
        return {
            **t, "ext_kind": "vendor", "ext_title": name,
            "ext_subtitle": t.get("buyer_company"),
            "ext_logo_url": company_logo_url(t.get("buyer_user_id")) or t.get("buyer_photo"), "ext_initials": name[0].upper(),
            "ext_accent": "var(--brand)",
        }
    return {
        **t, "ext_kind": "vendor", "ext_title": t["company_name"], "ext_subtitle": None,
        "ext_logo_url": vendor_display_logo_url(t), "ext_initials": t["initials"],
        "ext_accent": t["accent"],
    }


def _shape_direct_row(t, viewer):
    """Normalizes a 1:1 'direct' thread row -- already run through
    thread_display_info by _direct_threads_for / admin_messages, so it
    carries 'other_user' (a real counterpart) or the pending-email
    fields (someone invited who hasn't joined yet) -- into the same
    shape _shape_vendor_row produces, so every External row across
    buyer, seller, and admin renders off one set of fields."""
    if t.get("kind") == "pending_email":
        title = t.get("external_name") or t.get("external_email") or "Pending invite"
        return {
            **t, "ext_kind": "pending_email", "ext_title": title,
            "ext_subtitle": "Not on BuyersForce yet",
            "ext_logo_url": None, "ext_initials": "@", "ext_accent": "var(--brand-mcm-mustard)",
            "ext_custom_name": t.get("custom_name") or None,
        }
    other = t.get("other_user") or {}
    name = other.get("name") or "Someone"
    extra = t.get("extra_participants") or []
    title = f"{name} +{len(extra)}" if extra else name
    sub = None
    if other.get("company"):
        sub = f"{(other.get('role') or '').capitalize()} · {other['company']}"
    elif other.get("role"):
        sub = other["role"].capitalize()
    return {
        **t, "ext_kind": "direct", "ext_title": title, "ext_subtitle": sub,
        "ext_logo_url": company_logo_url(other.get("id")) or other.get("photo_data_url"), "ext_initials": name[0].upper(),
        "ext_accent": "var(--brand)", "ext_custom_name": t.get("custom_name") or None,
    }


def _shape_team_row(t, viewer):
    """Normalizes a 'teammate' (Internal) thread row -- already carrying
    thread_display_info's 'participants' list -- the same way: the
    thread's own subject is its display name (every team thread has
    one; the "Subject" field is required when starting one), and who
    else is on it is the secondary line, so a thread reads as "what
    it's about, who's in it" at a glance -- the free-text NAME buyers/
    sellers asked for, for spotting group threads."""
    participants = t.get("participants") or []
    others = [p for p in participants if p["id"] != viewer["id"]]
    names = [p["name"] for p in others]
    display_names = ", ".join(names) if names else "Just you"
    seed = (names[0] if names else viewer["name"]) or "T"
    return {
        **t, "ext_kind": "teammate", "ext_title": t.get("subject") or display_names,
        "ext_subtitle": display_names,
        "ext_logo_url": company_logo_url((others[0] if others else viewer)["id"]),
        "ext_initials": seed[0].upper(), "ext_accent": "var(--brand)",
        "participant_names": names,
    }


def _shape_team_rows(rows, user):
    """Shapes a list of raw 'teammate' thread rows for the sidebar,
    first enriching each with its real participant list (team_rows
    comes straight off a plain SQL join with no participants attached
    yet, unlike direct/vendor rows -- without this an unnamed group
    thread's title falls back to "Just you" instead of who's actually
    on it)."""
    enriched = [{**dict(t), **thread_display_info(t, user)} for t in rows]
    return [_shape_team_row(t, user) for t in enriched]


def _thread_header_view(thread, info, viewer):
    """Same idea as the sidebar-row shapers above, but for the single
    OPEN thread's header (buyer/seller/admin thread.html) -- built from
    thread_display_info's return value, which already has the right
    "other side" for this viewer. block_user_id, when set, is who the
    "Block this vendor" button (shown by the shared detail macro)
    targets; None means don't show that button at all.

    Also carries the two generic, kind-aware actions every open thread
    (other than a not-yet-joined pending invite) offers: renaming it
    (can_rename / rename_label / rename_value -- a teammate thread's
    own 'subject', or an External thread's optional nickname, shown
    after the vendor/person's real name, never instead of it) and
    adding more people to it (addable_team / addable_other /
    addable_other_label -- see _addable_people_for). 2026-11-15
    follow-up."""
    kind = info.get("kind")
    extra = info.get("extra_participants") or []
    if kind == "vendor":
        if viewer["role"] == "seller":
            buyer = info["buyer"]
            sub = " \u00b7 ".join(p for p in [buyer.get("title"), buyer.get("company")] if p)
            base = {
                "kind": "vendor", "title": buyer["name"], "subtitle": sub or None,
                "logo_url": company_logo_url(buyer["id"]) or buyer.get("photo_data_url"), "initials": buyer["name"][0].upper(),
                "accent": "var(--brand)", "block_user_id": None,
            }
        else:
            vendor = info["vendor"]
            base = {
                "kind": "vendor", "title": vendor["company_name"], "subtitle": vendor.get("category"),
                "logo_url": vendor_display_logo_url(vendor), "initials": vendor["initials"],
                "accent": vendor["accent"], "block_user_id": vendor.get("seller_user_id"),
            }
        base["participants"] = extra or None
    elif kind == "direct":
        other = info["other_user"]
        sub = " \u00b7 ".join(p for p in [(other.get("role") or "").capitalize(), other.get("company")] if p)
        base = {
            "kind": "direct", "title": other["name"], "subtitle": sub or None,
            "logo_url": company_logo_url(other["id"]) or other.get("photo_data_url"), "initials": other["name"][0].upper(),
            "accent": "var(--brand)",
            "block_user_id": other["id"] if other.get("role") == "seller" else None,
            "participants": extra or None,
        }
    elif kind == "pending_email":
        title = info.get("external_name") or info.get("external_email")
        base = {
            "kind": "pending_email", "title": title,
            "subtitle": info.get("external_email") if info.get("external_name") else None,
            "logo_url": None, "initials": "@", "accent": "var(--brand-mcm-mustard)",
            "block_user_id": None, "participants": None,
        }
    elif kind == "teammate":
        participants = info.get("participants") or []
        others = [p for p in participants if p["id"] != viewer["id"]]
        names = [p["name"] for p in others]
        seed = (names[0] if names else viewer["name"]) or "T"
        base = {
            "kind": "teammate", "title": thread.get("subject") or (", ".join(names) or "Just you"),
            "subtitle": ", ".join(names) if names else "Just you",
            "logo_url": company_logo_url((others[0] if others else viewer)["id"]),
            "initials": seed[0].upper(), "accent": "var(--brand)",
            "block_user_id": None, "participants": participants,
        }
    else:
        base = {
            "kind": "unknown", "title": thread.get("subject") or "Conversation", "subtitle": None,
            "logo_url": None, "initials": "?", "accent": "var(--brand)", "block_user_id": None,
            "participants": None,
        }

    if kind == "teammate":
        base["custom_name"] = None
        base["can_rename"] = True
        base["rename_label"] = "Thread name"
        base["rename_value"] = thread.get("subject") or ""
    elif kind in ("vendor", "direct", "pending_email"):
        base["custom_name"] = thread.get("custom_name") or None
        base["can_rename"] = True
        base["rename_label"] = "Nickname for this conversation"
        base["rename_value"] = thread.get("custom_name") or ""
    else:
        base["custom_name"] = None
        base["can_rename"] = False
        base["rename_label"] = None
        base["rename_value"] = ""

    if kind in ("teammate", "vendor", "direct"):
        addable = _addable_for_thread(thread, info, viewer)
        base["addable_team"] = addable["team"]
        base["addable_other"] = addable["other"]
        base["addable_other_label"] = addable["other_label"]
        base["can_add_people"] = True
    else:
        base["addable_team"] = []
        base["addable_other"] = []
        base["addable_other_label"] = None
        base["can_add_people"] = False

    people = thread_people(thread, viewer)
    base["internal"] = thread_is_internal(thread, viewer, people)
    base["menu"] = thread_menu_data(thread, viewer, people)
    base["outsiders"] = [p["name"] for p in people if not _is_coworker(p, viewer)]
    base["partial_history"] = history_start(viewer["id"], thread["id"]) > 0
    name = _given_name(thread)
    if name:
        base["subtitle"] = ", ".join(p["name"] for p in people) or base["title"]
        base["title"] = name
        base["custom_name"] = None
        base["participants"] = None
    return base


def _sort_alpha_unread_pinned(rows):
    """Sidebar ordering for Messages (2026-11-16, Teams/Slack-style
    redesign): alphabetical by display title (ext_title) within a
    section, except unread/new threads are pinned to the top --
    newest-first among themselves -- until they're opened and marked
    read. Works across a list merged from more than one query (so a
    plain SQL ORDER BY can't do it alone)."""
    unread = [r for r in rows if r.get("is_unread")]
    read = [r for r in rows if not r.get("is_unread")]
    unread.sort(key=lambda r: r.get("last_at") or "", reverse=True)
    read.sort(key=lambda r: (r.get("ext_title") or "").lower())
    return unread + read


# Personal email providers never count as "a company": two gmail.com
# addresses are not coworkers.
PERSONAL_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "outlook.com", "hotmail.com", "live.com",
    "msn.com", "icloud.com", "me.com", "mac.com", "aol.com", "proton.me", "protonmail.com",
    "gmx.com", "mail.com", "zoho.com", "comcast.net",
}


def _email_domain(email):
    return (email or "").rsplit("@", 1)[-1].strip().lower() if "@" in (email or "") else ""


def _is_coworker(person, viewer):
    """Internal means same company email domain. BuyersForce's own admin
    accounts are all coworkers of each other, whatever email they use."""
    if person["role"] == "admin" and viewer["role"] == "admin":
        return True
    domain = _email_domain(viewer["email"])
    return bool(domain) and domain not in PERSONAL_EMAIL_DOMAINS and _email_domain(person["email"]) == domain


def thread_people(thread, viewer):
    """Every real account on a thread other than the viewer."""
    ids = set(_member_ids(thread["id"]))
    if thread["type"] == "vendor":
        ids.add(thread["buyer_user_id"])
        sellers = g.get("vendor_sellers", {})
        if thread["vendor_id"] in sellers:
            ids.add(sellers[thread["vendor_id"]])
        else:
            vendor = dbm.query("SELECT seller_user_id FROM vendors WHERE id=?", (thread["vendor_id"],), one=True)
            if vendor:
                ids.add(vendor["seller_user_id"])
    elif thread["type"] == "direct":
        ids.update((thread["participant_a_id"], thread["participant_b_id"]))
    ids.discard(None)
    ids.discard(viewer["id"])
    return _users_by_name(ids)


def thread_is_internal(thread, viewer, people=None):
    """Computed every time from who is actually on the thread, so nobody
    can switch it by hand: one outside person makes it External."""
    if thread["type"] not in ("teammate", "direct"):
        return False
    people = thread_people(thread, viewer) if people is None else people
    if not all(_is_coworker(p, viewer) for p in people):
        return False
    invited = thread.get("external_email")
    if thread["type"] == "direct" and thread.get("participant_b_id") is None and invited:
        return _is_coworker({"email": invited, "role": None}, viewer)
    return True


def _category_names(user_id, thread_id):
    cached = _cached_thread(thread_id)
    if cached is not None and user_id == g.user["id"]:
        return list(cached["categories"])
    return [r["name"] for r in dbm.query(
        "SELECT name FROM thread_categories WHERE user_id=? AND thread_id=? ORDER BY LOWER(name)",
        (user_id, thread_id),
    )]


def _local_input_value(utc_str):
    """A stored UTC time as the value of a <input type=datetime-local>."""
    if not utc_str:
        return ""
    dt = pytz.UTC.localize(datetime.strptime(utc_str, "%Y-%m-%d %H:%M:%S"))
    return dt.astimezone(_display_timezone()).strftime("%Y-%m-%dT%H:%M")


def _utc_from_input(value):
    """The reverse: a datetime-local value in the viewer's time zone to a
    stored UTC string, or None if empty or unreadable."""
    try:
        dt = datetime.strptime(value or "", "%Y-%m-%dT%H:%M")
    except ValueError:
        return None
    return _display_timezone().localize(dt).astimezone(pytz.UTC).strftime("%Y-%m-%d %H:%M:%S")


def thread_menu_data(row, viewer, people=None):
    """What a conversation's right-click menu, category filter, search box
    and meeting picker need to know about it."""
    people = thread_people(row, viewer) if people is None else people
    cached = _cached_thread(row["id"]) if viewer["id"] == g.user["id"] else None
    if cached is not None:
        todo, flag = cached["todo"], cached["flag"]
    else:
        todo = dbm.query(
            "SELECT due_at FROM thread_todos WHERE user_id=? AND thread_id=?", (viewer["id"], row["id"]), one=True
        )
        flag = dbm.query(
            "SELECT is_flagged, flag_color FROM thread_reads WHERE user_id=? AND thread_id=?",
            (viewer["id"], row["id"]), one=True,
        )
    categories = _category_names(viewer["id"], row["id"])
    return {
        # Flags set before colors existed are red.
        "flag_color": (flag["flag_color"] or "red") if flag and flag["is_flagged"] else "",
        "categories": categories,
        "has_todo": bool(todo),
        "todo_due": todo["due_at"] if todo else None,
        "todo_input": _local_input_value(todo["due_at"]) if todo else "",
        "people": [{"id": p["id"], "name": p["name"], "company": p["company"] or ""} for p in people],
    }


def _given_name(row):
    """The name someone typed for a conversation, if any."""
    column = "subject" if row.get("type") == "teammate" else "custom_name"
    return (row.get(column) or "").strip()


def _decorate(shaped, viewer):
    out = []
    for r in shaped:
        people = thread_people(r, viewer)
        data = thread_menu_data(r, viewer, people)
        words = [r.get("ext_title"), r.get("ext_subtitle"), r.get("subject"), r.get("custom_name"),
                 r.get("external_email")] + data["categories"]
        for p in people:
            words += [p["name"], p["company"], p["email"]]
        internal = thread_is_internal(r, viewer, people)
        row = {**r, **data, "ext_internal": internal,
               "search_text": " ".join(w for w in words if w).lower()}
        # A renamed conversation is listed (and alphabetized) under that
        # name, with who's on it on the line below.
        name = _given_name(r)
        if name:
            row["ext_title"] = name
            row["ext_custom_name"] = None
            row["people_line"] = ", ".join(p["name"] for p in people) or r["ext_title"]
        out.append(row)
    return out


def _message_sections(user, open_rows, saved_rows):
    """Internal / External / Favorites for all three Messages pages.
    open_rows and saved_rows are (vendor_rows, team_rows, direct_rows)."""
    def shape(vendor_rows, team_rows, direct_rows):
        return _decorate(
            [_shape_vendor_row(t, user) for t in vendor_rows]
            + _shape_team_rows(team_rows, user)
            + [_shape_direct_row(t, user) for t in direct_rows],
            user,
        )
    rows = shape(*open_rows)
    return {
        "internal_threads": _sort_alpha_unread_pinned([r for r in rows if r["ext_internal"]]),
        "external_threads": _sort_alpha_unread_pinned([r for r in rows if not r["ext_internal"]]),
        "favorites": _sort_alpha_unread_pinned(shape(*saved_rows)),
    }


def visible_thread_ids(user):
    """Every thread id this user is a party to, across all thread
    shapes -- used to compute the unread-messages badge."""
    ids = []
    if user["role"] == "seller":
        vendor = seller_vendor(user)
        if vendor:
            ids += [r["id"] for r in dbm.query(
                "SELECT id FROM threads WHERE type='vendor' AND vendor_id=?", (vendor["id"],)
            )]
    else:
        ids += [r["id"] for r in dbm.query(
            "SELECT id FROM threads WHERE type='vendor' AND buyer_user_id=?", (user["id"],)
        )]
    # 'teammate' (Internal) visibility is by explicit participant row,
    # not company membership -- see thread_participants / the 2026-11-15
    # privacy fix. The same table now also covers anyone added later to
    # a vendor/direct thread via "Add people" (2026-11-15 follow-up), on
    # top of each type's own natural relationship above/below.
    ids += [r["id"] for r in dbm.query(
        "SELECT t.id FROM threads t JOIN thread_participants tp ON tp.thread_id=t.id "
        "WHERE t.type IN ('teammate', 'vendor', 'direct') AND tp.user_id=?", (user["id"],)
    )]
    ids += [r["id"] for r in dbm.query(
        "SELECT id FROM threads WHERE type='direct' AND (participant_a_id=? OR participant_b_id=?)",
        (user["id"], user["id"]),
    )]
    return list(set(ids))


def unread_count_for(user):
    # Compares message ids rather than timestamps: this app's timestamps
    # only have one-second resolution, so a message posted in the same
    # second as a "mark as read" could otherwise tie and be missed.
    # Matches THREAD_UNREAD_SQL's two ways a thread counts as unread:
    # an actual newer message from someone else, OR this user manually
    # pushed it back into "unread" as a follow-up flag.
    ids = visible_thread_ids(user)
    if not ids:
        return 0
    placeholders = ",".join("?" for _ in ids)
    others_messages = dbm.query(
        f"SELECT thread_id, MAX(id) AS id FROM messages "
        f"WHERE thread_id IN ({placeholders}) AND sender_user_id != ? GROUP BY thread_id",
        list(ids) + [user["id"]],
    )
    read_rows = dbm.query(
        f"SELECT thread_id, last_read_message_id, manually_unread FROM thread_reads "
        f"WHERE user_id=? AND thread_id IN ({placeholders})",
        [user["id"]] + list(ids),
    )
    last_read = {r["thread_id"]: r["last_read_message_id"] for r in read_rows}
    unread = {r["thread_id"] for r in read_rows if r["manually_unread"]}
    for m in others_messages:
        if m["id"] > last_read.get(m["thread_id"], 0):
            unread.add(m["thread_id"])
    return len(unread)


def last_read_message_id(user_id, thread_id):
    row = dbm.query(
        "SELECT last_read_message_id FROM thread_reads WHERE user_id=? AND thread_id=?",
        (user_id, thread_id), one=True,
    )
    return row["last_read_message_id"] if row else 0


def history_start(user_id, thread_id):
    """The first message id this person may see on a thread. 0 (everything)
    unless they were added with "just the latest message". Every place that
    shows message text or files must respect it."""
    row = dbm.query(
        "SELECT history_from_message_id FROM thread_participants WHERE thread_id=? AND user_id=?",
        (thread_id, user_id), one=True,
    )
    return row["history_from_message_id"] if row else 0


def mark_thread_read(user_id, thread_id):
    """Also clears manually_unread -- opening a thread that was pushed
    back into "unread" as a follow-up flag naturally reads it again,
    same as any other thread (see toggle_thread_unread)."""
    latest = dbm.query(
        "SELECT MAX(id) AS max_id FROM messages WHERE thread_id=?", (thread_id,), one=True
    )
    latest_id = (latest["max_id"] if latest else 0) or 0
    dbm.execute(
        "INSERT INTO thread_reads (user_id, thread_id, last_read_message_id, manually_unread) "
        "VALUES (?, ?, ?, false) "
        "ON CONFLICT (user_id, thread_id) DO UPDATE SET "
        "last_read_message_id = EXCLUDED.last_read_message_id, manually_unread = false "
        "RETURNING user_id",
        (user_id, thread_id, latest_id),
    )


# ---------------------------------------------------------------------------
# Conversation-thread listings -- every Messages page (buyer/seller/admin)
# lists threads newest-message-first, like a chat app rather than an email
# inbox: no Inbox/Sent split. Two things are still computed per-viewer
# (never stored on the thread itself, since it's shared with the other
# party):
#
#   Archived: this viewer archived the thread (thread_reads.deleted_at is
#     set). Every query below also checks it's within the last
#     THREAD_DELETE_RETENTION_DAYS days -- once that window passes, the
#     row simply stops being selected by either view, which is what makes
#     it "gone for good" without a separate purge job. Archiving (or
#     restoring) a thread only ever touches the archiver's own row here;
#     the other party's view of the thread never changes.
#   Unread: this viewer has at least one message in the thread, from
#     someone else, newer than the last one they've read (thread_reads.
#     last_read_message_id, bumped by mark_thread_read on every visit),
#     OR this viewer manually pushed it back into "unread" as a
#     follow-up flag (thread_reads.manually_unread -- see
#     toggle_thread_unread). Drives the bold row styling and the
#     unread counters either way.
#   Flagged / Saved: two more per-viewer toggles (thread_reads.
#     is_flagged, is_saved) with no computed component -- a plain
#     on/off this viewer controls directly. Flagged highlights the row;
#     Saved pulls it out of its normal section into a separate Saved
#     bucket (see split_saved).
#
# Every thread-listing query needs a LEFT JOIN against thread_reads (for
# THIS viewer, via thread_reads_join_sql) plus the SELECT-list fragments
# below, which read off that join.
# ---------------------------------------------------------------------------

THREAD_DELETE_RETENTION_DAYS = 30

THREAD_UNREAD_SQL = (
    "(COALESCE(tr.manually_unread, false) OR EXISTS ("
    "SELECT 1 FROM messages um WHERE um.thread_id=t.id AND um.sender_user_id <> ? "
    "AND um.id > COALESCE(tr.last_read_message_id, 0))) is_unread"
)

THREAD_ARCHIVED_SQL = (
    "(tr.deleted_at IS NOT NULL AND tr.deleted_at::timestamp > "
    f"(now() - interval '{THREAD_DELETE_RETENTION_DAYS} days')) is_archived"
)

THREAD_FLAGGED_SQL = "COALESCE(tr.is_flagged, false) is_flagged"
THREAD_SAVED_SQL = "COALESCE(tr.is_saved, false) is_saved"

FLAG_COLORS = ["red", "orange", "yellow", "green", "blue", "purple"]
app.jinja_env.globals["FLAG_COLORS"] = FLAG_COLORS
# Kj asked for 2027 from 2026-12-31; it moves on by itself after that.
app.jinja_env.globals["footer_year"] = lambda: max(2027, datetime.utcnow().year)


def thread_reads_join_sql(alias="tr"):
    """A plain LEFT JOIN against thread_reads for ONE viewer (bind the
    viewer's id as the next '?' after this fragment's own placeholder) --
    unconditional, so both THREAD_UNREAD_SQL (last_read_message_id) and
    THREAD_ARCHIVED_SQL (deleted_at) can read off the same join."""
    return f"LEFT JOIN thread_reads {alias} ON {alias}.thread_id=t.id AND {alias}.user_id=?"


def current_view():
    """Which of the two views a Messages page is showing -- 'active'
    (the default) or 'archived'."""
    view = request.args.get("view", "active")
    return view if view in ("active", "archived") else "active"


def split_by_archived(rows):
    """Buckets already-annotated thread rows (each carrying is_archived,
    from THREAD_ARCHIVED_SQL) into (active_rows, archived_rows), each
    still in the caller's original order."""
    active, archived = [], []
    for row in rows:
        (archived if row.get("is_archived") else active).append(row)
    return active, archived


def split_saved(rows):
    """Pulls this viewer's saved rows (is_saved, from THREAD_SAVED_SQL)
    out of a list of thread rows -- (rest, saved), each still in the
    caller's original order -- so a Messages page can show Saved as its
    own bucket instead of wherever the thread would normally land."""
    rest, saved = [], []
    for row in rows:
        (saved if row.get("is_saved") else rest).append(row)
    return rest, saved


def split_resolved(rows):
    """Pulls resolved support-ticket rows (latest_ticket.status ==
    'resolved') out of a list of support-thread rows -- (rest,
    resolved), each still in the caller's original order -- so a
    Messages page can show Resolved as its own collapsed bucket
    instead of mixed in with tickets that still need attention. A row
    with no ticket at all (a vendor suggestion) never counts as
    resolved."""
    rest, resolved = [], []
    for row in rows:
        is_resolved = row.get("latest_ticket") and row["latest_ticket"]["status"] == "resolved"
        (resolved if is_resolved else rest).append(row)
    return rest, resolved


SUPPORT_STATUS_ORDER = {"open": 0, "in_progress": 1, "resolved": 2}


def sort_support_rows(rows):
    """Support-ticket thread rows (each carrying a 'latest_ticket' dict or
    None, set by whoever enriched them) ordered open-first, then in
    progress, then resolved -- a thread with no ticket at all (a vendor
    suggestion) sorts last. A stable sort, so rows that share a status
    keep their original newest-first order."""
    return sorted(
        rows,
        key=lambda r: SUPPORT_STATUS_ORDER.get(
            (r.get("latest_ticket") or {}).get("status"), 3
        ),
    )


def set_thread_deleted(user_id, thread_id, deleted):
    """Soft-deletes (or restores) a thread for ONE person only -- the
    other party keeps seeing it completely normally, exactly like
    deleting an email out of your own mailbox never touches anyone
    else's copy of it."""
    if deleted:
        dbm.execute(
            "INSERT INTO thread_reads (user_id, thread_id, deleted_at) "
            "VALUES (?, ?, to_char(now(), 'YYYY-MM-DD HH24:MI:SS')) "
            "ON CONFLICT (user_id, thread_id) DO UPDATE SET deleted_at = EXCLUDED.deleted_at "
            "RETURNING user_id",
            (user_id, thread_id),
        )
    else:
        dbm.execute(
            "INSERT INTO thread_reads (user_id, thread_id, deleted_at) VALUES (?, ?, NULL) "
            "ON CONFLICT (user_id, thread_id) DO UPDATE SET deleted_at = NULL "
            "RETURNING user_id",
            (user_id, thread_id),
        )


def thread_is_deleted(user_id, thread_id):
    """Despite the name (kept to match thread_reads.deleted_at and avoid
    a wider rename), this is the "is this conversation in the Archived
    view for this person" check -- the user-facing term for the same
    mechanism is "Archived", never "Deleted"."""
    row = dbm.query(
        "SELECT deleted_at FROM thread_reads WHERE user_id=? AND thread_id=? "
        f"AND deleted_at IS NOT NULL AND deleted_at::timestamp > (now() - interval '{THREAD_DELETE_RETENTION_DAYS} days')",
        (user_id, thread_id), one=True,
    )
    return bool(row)


@app.route("/app/messages/<int:thread_id>/delete", methods=("POST",))
@login_required
def delete_thread(thread_id):
    _load_thread_for_user(thread_id, g.user)  # 403s if g.user isn't a party to it
    set_thread_deleted(g.user["id"], thread_id, True)
    flash("Conversation archived -- it's kept for 30 days in case you want it back.", "success")
    return redirect(_safe_redirect_target(request.form.get("next"), url_for(_messages_route_for(g.user))))


@app.route("/app/messages/<int:thread_id>/restore", methods=("POST",))
@login_required
def restore_thread(thread_id):
    _load_thread_for_user(thread_id, g.user)
    set_thread_deleted(g.user["id"], thread_id, False)
    flash("Conversation restored.", "success")
    return redirect(_safe_redirect_target(request.form.get("next"), url_for(_messages_route_for(g.user))))


def thread_is_unread(user_id, thread_id):
    """Live is_unread check for one thread (same logic as THREAD_UNREAD_SQL
    in a listing query) -- used by toggle_thread_unread to decide which
    way to flip."""
    row = dbm.query(
        f"SELECT {THREAD_UNREAD_SQL} FROM threads t " + thread_reads_join_sql() + " WHERE t.id=?",
        (user_id, user_id, thread_id), one=True,
    )
    return bool(row and row["is_unread"])


def set_thread_manually_unread(user_id, thread_id, value):
    dbm.execute(
        "INSERT INTO thread_reads (user_id, thread_id, manually_unread) VALUES (?, ?, ?) "
        "ON CONFLICT (user_id, thread_id) DO UPDATE SET manually_unread = EXCLUDED.manually_unread "
        "RETURNING user_id",
        (user_id, thread_id, value),
    )


def thread_flag_value(user_id, thread_id, column):
    """Reads one of the plain on/off thread_reads columns (is_flagged,
    is_saved) for one viewer -- a bare SELECT rather than the
    COALESCE'd SQL fragments, since there's no listing query involved
    here, just a single row."""
    assert column in ("is_flagged", "is_saved")
    row = dbm.query(
        f"SELECT {column} FROM thread_reads WHERE user_id=? AND thread_id=?",
        (user_id, thread_id), one=True,
    )
    return bool(row and row[column])


def set_thread_flag(user_id, thread_id, column, value):
    assert column in ("is_flagged", "is_saved")
    dbm.execute(
        f"INSERT INTO thread_reads (user_id, thread_id, {column}) VALUES (?, ?, ?) "
        f"ON CONFLICT (user_id, thread_id) DO UPDATE SET {column} = EXCLUDED.{column} "
        "RETURNING user_id",
        (user_id, thread_id, value),
    )
    if column == "is_flagged" and not value:
        dbm.execute(
            "UPDATE thread_reads SET flag_color=NULL WHERE user_id=? AND thread_id=? RETURNING user_id",
            (user_id, thread_id),
        )


@app.route("/app/messages/<int:thread_id>/flag", methods=("POST",))
@login_required
def set_thread_flag_color(thread_id):
    """Flag a conversation in one of the colors, or remove it (blank)."""
    _load_thread_for_user(thread_id, g.user)
    color = request.form.get("color", "")
    if color and color not in FLAG_COLORS:
        abort(400)
    set_thread_flag(g.user["id"], thread_id, "is_flagged", bool(color))
    if color:
        dbm.execute(
            "UPDATE thread_reads SET flag_color=? WHERE user_id=? AND thread_id=? RETURNING user_id",
            (color, g.user["id"], thread_id),
        )
    flash(f"Flagged {color}." if color else "Flag removed.", "success")
    return redirect(_safe_redirect_target(request.form.get("next"), url_for(_messages_route_for(g.user))))


@app.route("/app/messages/<int:thread_id>/toggle-unread", methods=("POST",))
@login_required
def toggle_thread_unread(thread_id):
    """Mirrors a mail client's "mark unread": if the thread currently
    shows unread (computed or manually flagged), reading it clears both
    at once via mark_thread_read; otherwise it's pushed back into
    unread as a personal follow-up flag, without touching
    last_read_message_id, so re-opening it later still reads it
    normally."""
    _load_thread_for_user(thread_id, g.user)
    if thread_is_unread(g.user["id"], thread_id):
        mark_thread_read(g.user["id"], thread_id)
        flash("Marked as read.", "success")
    else:
        set_thread_manually_unread(g.user["id"], thread_id, True)
        flash("Marked as unread.", "success")
    return redirect(_safe_redirect_target(request.form.get("next"), url_for(_messages_route_for(g.user))))


@app.route("/app/messages/<int:thread_id>/toggle-flag", methods=("POST",))
@login_required
def toggle_thread_flag(thread_id):
    _load_thread_for_user(thread_id, g.user)
    new_value = not thread_flag_value(g.user["id"], thread_id, "is_flagged")
    set_thread_flag(g.user["id"], thread_id, "is_flagged", new_value)
    flash("Flagged as important." if new_value else "Flag removed.", "success")
    return redirect(_safe_redirect_target(request.form.get("next"), url_for(_messages_route_for(g.user))))


@app.route("/app/messages/<int:thread_id>/toggle-save", methods=("POST",))
@login_required
def toggle_thread_save(thread_id):
    _load_thread_for_user(thread_id, g.user)
    new_value = not thread_flag_value(g.user["id"], thread_id, "is_saved")
    set_thread_flag(g.user["id"], thread_id, "is_saved", new_value)
    flash("Saved." if new_value else "Removed from Saved.", "success")
    return redirect(_safe_redirect_target(request.form.get("next"), url_for(_messages_route_for(g.user))))


@app.route("/app/messages/<int:thread_id>/add-participants", methods=("POST",))
@login_required
def add_thread_participants(thread_id):
    """Add more people to an existing thread -- group-DM-style for an
    Internal (teammate) thread, same idea now generalized to External
    (vendor/direct) threads too (2026-11-15 follow-up): loop in another
    teammate, or someone from 'the other side' of that specific
    conversation (the vendor's other reps, or the other person's
    teammates). _addable_people_for is the single source of truth for
    who's actually offered -- never an arbitrary user id someone
    tampered into the form. A not-yet-joined pending-email thread has
    nobody real to add yet, so it's excluded."""
    thread = _load_thread_for_user(thread_id, g.user)
    if thread["type"] not in ("teammate", "vendor", "direct"):
        flash("You can't add people to this conversation.", "error")
        return redirect(_safe_redirect_target(request.form.get("next"), url_for(_messages_route_for(g.user))))
    info = thread_display_info(thread, g.user)
    addable = _addable_for_thread(thread, info, g.user)
    valid_ids = {p["id"] for p in addable["team"] + addable["other"]}
    new_ids = {int(v) for v in request.form.getlist("participant_ids") if v.isdigit()}
    new_ids &= valid_ids
    # Nobody can hand out more history than they can see themselves.
    start = history_start(g.user["id"], thread_id)
    if request.form.get("history") != "all":
        latest = dbm.query("SELECT MAX(id) AS id FROM messages WHERE thread_id=?", (thread_id,), one=True)
        start = max(start, latest["id"] or 0)
    added = 0
    for pid in new_ids:
        dbm.execute(
            "INSERT INTO thread_participants (thread_id, user_id, history_from_message_id) VALUES (?, ?, ?) "
            "ON CONFLICT DO NOTHING RETURNING user_id",
            (thread_id, pid, start),
        )
        added += 1
    flash(f"Added {added} {'person' if added == 1 else 'people'} to the thread." if added
          else "Nobody was added.", "success" if added else "error")
    return redirect(_safe_redirect_target(request.form.get("next"), url_for(_thread_route_for(g.user), thread_id=thread_id)))


@app.route("/app/messages/<int:thread_id>/rename", methods=("POST",))
@login_required
def rename_thread(thread_id):
    """Name (or rename, or clear the name of) any thread, any time --
    optional either way (Kj's 2026-11-15 follow-up ask). A teammate
    (Internal) thread's name IS its 'subject' -- already shown as the
    thread's title with no vendor/person name ahead of it, so renaming
    just updates that column directly. An External (vendor/direct)
    thread instead gets an optional nickname in the new 'custom_name'
    column, always shown AFTER the vendor/person's real name, never in
    place of it -- that real name isn't something the user can rename."""
    thread = _load_thread_for_user(thread_id, g.user)
    name = (request.form.get("name") or "").strip()[:80]
    if thread["type"] == "teammate":
        dbm.execute("UPDATE threads SET subject=? WHERE id=?", (name, thread_id))
    else:
        dbm.execute("UPDATE threads SET custom_name=? WHERE id=?", (name or None, thread_id))
    return redirect(_safe_redirect_target(request.form.get("next"), url_for(_thread_route_for(g.user), thread_id=thread_id)))


# ---------------------------------------------------------------------------
# Categories, to-dos, search and meetings on Messages. Categories and
# to-dos are personal: nobody else on a conversation sees them.
# ---------------------------------------------------------------------------
PRESET_CATEGORIES = ["Clients", "Peers", "Projects", "Vendors"]
TODO_FILTER_NAME = "To-Dos"


def category_options(user):
    """The pick list: the presets plus this person's own, alphabetical."""
    names = {n.lower(): n for n in PRESET_CATEGORIES}
    for r in dbm.query("SELECT DISTINCT name FROM thread_categories WHERE user_id=?", (user["id"],)):
        names.setdefault(r["name"].lower(), r["name"])
    return sorted(names.values(), key=str.lower)


app.jinja_env.globals["category_options"] = category_options
app.jinja_env.globals["TODO_FILTER_NAME"] = TODO_FILTER_NAME


def _back_from_thread_action(thread_id):
    return redirect(_safe_redirect_target(
        request.form.get("next"), url_for(_thread_route_for(g.user), thread_id=thread_id)
    ))


@app.route("/app/messages/<int:thread_id>/categories", methods=("POST",))
@login_required
def set_thread_categories(thread_id):
    _load_thread_for_user(thread_id, g.user)
    known = {n.lower(): n for n in category_options(g.user)}
    chosen = {}
    for name in request.form.getlist("categories") + [request.form.get("new_category", "")]:
        name = " ".join(name.split())[:40]
        if name and name.lower() != TODO_FILTER_NAME.lower():
            chosen[name.lower()] = known.get(name.lower(), name)
    dbm.execute(
        "DELETE FROM thread_categories WHERE user_id=? AND thread_id=?", (g.user["id"], thread_id)
    )
    for name in chosen.values():
        dbm.execute(
            "INSERT INTO thread_categories (user_id, thread_id, name) VALUES (?, ?, ?) RETURNING user_id",
            (g.user["id"], thread_id, name),
        )
    flash("Categories saved.", "success")
    return _back_from_thread_action(thread_id)


@app.route("/app/messages/<int:thread_id>/todo", methods=("POST",))
@login_required
def set_thread_todo(thread_id):
    _load_thread_for_user(thread_id, g.user)
    dbm.execute("DELETE FROM thread_todos WHERE user_id=? AND thread_id=?", (g.user["id"], thread_id))
    if request.form.get("done"):
        flash("To-do removed.", "success")
    else:
        dbm.execute(
            "INSERT INTO thread_todos (user_id, thread_id, due_at) VALUES (?, ?, ?) RETURNING user_id",
            (g.user["id"], thread_id, _utc_from_input(request.form.get("due_at"))),
        )
        flash("Added to your To-Dos.", "success")
    return _back_from_thread_action(thread_id)


@app.route("/app/messages/search")
@login_required
def search_messages():
    """Ids of the viewer's own conversations whose message text contains q.
    Names and categories are matched in the browser."""
    q = request.args.get("q", "").strip().lower()
    ids = visible_thread_ids(g.user)
    if len(q) < 2 or not ids:
        return jsonify({"thread_ids": []})
    like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    marks = ",".join("?" * len(ids))
    rows = dbm.query(
        f"SELECT DISTINCT m.thread_id FROM messages m "
        "LEFT JOIN thread_participants tp ON tp.thread_id = m.thread_id AND tp.user_id = ? "
        f"WHERE m.thread_id IN ({marks}) AND LOWER(m.body) LIKE ? "
        "AND m.id >= COALESCE(tp.history_from_message_id, 0)",
        (g.user["id"],) + tuple(ids) + (like,),
    )
    return jsonify({"thread_ids": [r["thread_id"] for r in rows]})


@app.route("/app/messages/<int:thread_id>/meeting", methods=("POST",))
@login_required
def schedule_thread_meeting(thread_id):
    thread = _load_thread_for_user(thread_id, g.user)
    on_thread = {p["id"] for p in thread_people(thread, g.user)}
    invited = {int(v) for v in request.form.getlist("attendee_ids") if v.isdigit()} & on_thread
    starts_at = _utc_from_input(request.form.get("starts_at"))
    if not invited or not starts_at:
        flash("Pick a date and time and at least one person.", "error")
        return _back_from_thread_action(thread_id)
    meeting_id = dbm.execute(
        "INSERT INTO thread_meetings (thread_id, organizer_user_id, title, starts_at, note) "
        "VALUES (?, ?, ?, ?, ?)",
        (thread_id, g.user["id"], request.form.get("title", "").strip()[:120] or "Meeting",
         starts_at, request.form.get("note", "").strip()[:500]),
    )
    for uid in invited:
        dbm.execute(
            "INSERT INTO thread_meeting_attendees (meeting_id, user_id) VALUES (?, ?) RETURNING user_id",
            (meeting_id, uid),
        )
    flash(f"Meeting added to the Calendar for you and {len(invited)} "
          f"{'person' if len(invited) == 1 else 'people'}.", "success")
    return _back_from_thread_action(thread_id)


@app.route("/app/meetings/<int:meeting_id>/<action>", methods=("POST",))
@login_required
def thread_meeting_action(meeting_id, action):
    meeting = dbm.query("SELECT * FROM thread_meetings WHERE id=?", (meeting_id,), one=True)
    if not meeting:
        abort(404)
    if action == "cancel" and meeting["organizer_user_id"] == g.user["id"]:
        dbm.execute("UPDATE thread_meetings SET status='cancelled' WHERE id=?", (meeting_id,))
        flash("Meeting cancelled.", "success")
    elif action in ("accepted", "declined"):
        dbm.execute(
            "UPDATE thread_meeting_attendees SET response=? WHERE meeting_id=? AND user_id=?",
            (action, meeting_id, g.user["id"]),
        )
        flash(f"Meeting {action}.", "success")
    else:
        abort(403)
    return redirect(_safe_redirect_target(request.form.get("next"), url_for(_messages_route_for(g.user))))


def my_thread_meetings(user):
    """Meetings set up from Messages that this person organized or was
    invited to."""
    rows = dbm.query(
        "SELECT m.*, u.name organizer_name FROM thread_meetings m JOIN users u ON u.id = m.organizer_user_id "
        "WHERE m.organizer_user_id=? OR EXISTS (SELECT 1 FROM thread_meeting_attendees a "
        "WHERE a.meeting_id=m.id AND a.user_id=?) ORDER BY m.starts_at",
        (user["id"], user["id"]),
    )
    out = []
    for m in rows:
        attendees = dbm.query(
            "SELECT u.id, u.name, a.response FROM thread_meeting_attendees a JOIN users u ON u.id = a.user_id "
            "WHERE a.meeting_id=? ORDER BY u.name", (m["id"],),
        )
        mine = next((a["response"] for a in attendees if a["id"] == user["id"]), None)
        out.append({**m, "attendees": attendees, "my_response": mine})
    return out


app.jinja_env.globals["my_thread_meetings"] = my_thread_meetings


@app.route("/app/messages/bulk", methods=("POST",))
@login_required
def messages_bulk_action():
    """One endpoint behind every messaging section's bulk toolbar on
    admin, buyer, and seller Messages (Kj's 2026-11-08 request: select
    several conversations with checkboxes and act on all of them at
    once, instead of one row's icon at a time). Reuses the exact same
    per-thread mutations the single-row toggle routes already call
    (mark_thread_read / set_thread_manually_unread / set_thread_flag /
    set_thread_deleted) looped over the checked ids, so a bulk action
    behaves identically to clicking the matching icon on each row by
    hand -- including the same ownership check: _load_thread_for_user
    aborts 403/404 for a thread this viewer isn't actually a party to,
    which here just skips that one id instead of failing the whole
    request (the checkboxes themselves only ever list ids from that
    viewer's own already-scoped query results, so this is a defensive
    backstop, not the normal path)."""
    action = request.form.get("action", "")
    if action not in ("mark_read", "mark_unread", "flag", "save", "archive", "restore"):
        abort(400)
    thread_ids = request.form.getlist("thread_ids", type=int)
    next_url = _safe_redirect_target(request.form.get("next"), url_for(_messages_route_for(g.user)))
    if not thread_ids:
        flash("Select at least one conversation first.", "error")
        return redirect(next_url)

    done = 0
    for thread_id in thread_ids:
        try:
            _load_thread_for_user(thread_id, g.user)
        except HTTPException:
            continue
        if action == "mark_read":
            mark_thread_read(g.user["id"], thread_id)
        elif action == "mark_unread":
            set_thread_manually_unread(g.user["id"], thread_id, True)
        elif action == "flag":
            set_thread_flag(g.user["id"], thread_id, "is_flagged", True)
        elif action == "save":
            set_thread_flag(g.user["id"], thread_id, "is_saved", True)
        elif action == "archive":
            set_thread_deleted(g.user["id"], thread_id, True)
        elif action == "restore":
            set_thread_deleted(g.user["id"], thread_id, False)
        done += 1

    verb = {
        "mark_read": "Marked as read", "mark_unread": "Marked as unread",
        "flag": "Flagged as important", "save": "Saved",
        "archive": "Archived", "restore": "Restored",
    }[action]
    if done:
        flash(f"{verb}: {done} conversation{'s' if done != 1 else ''}.", "success")
    else:
        flash("Nothing to update -- those conversations may no longer be yours to act on.", "error")
    return redirect(next_url)


def _messages_route_for(user):
    if user["role"] == "admin":
        return "admin_messages"
    return "buyer_messages" if user["role"] == "buyer" else "seller_messages"


def _thread_route_for(user):
    """Same idea as _messages_route_for, but the per-role single-thread
    route -- used by add_thread_participants to send the user back to
    the thread they just added people to."""
    if user["role"] == "admin":
        return "admin_thread"
    return "buyer_thread" if user["role"] == "buyer" else "seller_thread"


def _new_team_route_for(user):
    """Same idea again, for the per-role "start an Internal/group
    thread" route -- messages_new() hands this to messages_new.html so
    the single '+ Create message' entry point can also start a named
    group, now that the sidebar's own '+ New internal thread' button is
    gone (2026-11-16, Teams/Slack-style redesign)."""
    if user["role"] == "admin":
        return "admin_new_team_thread"
    return "buyer_new_team_thread" if user["role"] == "buyer" else "seller_new_team_thread"


@app.route("/app/poll/badges")
@login_required
def poll_badges():
    """Quiet background check behind the nav badges (Kj's 2026-11-08
    request: pick up new messages and support requests without a full
    page reload, which would risk clobbering an in-progress reply draft,
    a chosen attachment, or scroll position anywhere in the app). Every
    request already recomputes g.unread_count / g.support_queue_count /
    g.engineering_queue_count fresh in load_logged_in_user's
    before_request hook -- this just hands those same numbers back as
    JSON so a small bit of JS (see static/js/app.js) can poll it every
    30-45s and quietly swap the badge text in the nav, never touching
    anything else on the page."""
    return jsonify({
        "unread_count": g.unread_count,
        "support_queue_count": g.support_queue_count,
        "engineering_queue_count": g.engineering_queue_count,
    })


# An open conversation shows its newest messages; "Show earlier messages"
# fetches more. File contents are only read when a file is opened, so these
# columns deliberately leave out attachment_data_url.
MESSAGE_PAGE = 50
MESSAGE_COLUMNS = (
    "m.id, m.thread_id, m.sender_user_id, m.body, m.body_html, m.created_at, "
    "m.attachment_filename, m.attachment_content_type, "
    "(m.attachment_data_url IS NOT NULL AND m.attachment_data_url <> '') AS has_file"
)


def _message_page(thread_id, user, before=None, new_after=0):
    """(messages newest first, whether there are older ones). `before` is the
    oldest message already on screen. Unread messages are never left out of
    the first page, up to 200."""
    where, args = "m.thread_id=? AND m.id >= ?", [thread_id, history_start(user["id"], thread_id)]
    limit = MESSAGE_PAGE
    if before:
        where += " AND (m.created_at, m.id) < (SELECT created_at, id FROM messages WHERE id=? AND thread_id=?)"
        args += [before, thread_id]
    elif new_after:
        unread = dbm.query(
            "SELECT COUNT(*) AS n FROM messages WHERE thread_id=? AND id > ?", (thread_id, new_after), one=True
        )["n"]
        limit = max(MESSAGE_PAGE, min(unread + 1, 200))
    # Shared evaluation snapshots get a download link for buyers only.
    share_cols, share_join = "", ""
    if user["role"] == "buyer":
        share_cols = ", es.id AS share_id, es.filename AS share_filename"
        share_join = "LEFT JOIN eval_project_shares es ON es.message_id = m.id "
    rows = dbm.query(
        f"SELECT {MESSAGE_COLUMNS}, u.name sender_name, u.role sender_role{share_cols} FROM messages m "
        f"JOIN users u ON u.id = m.sender_user_id {share_join}"
        f"WHERE {where} ORDER BY m.created_at DESC, m.id DESC LIMIT ?",
        args + [limit + 1],
    )
    return rows[:limit], len(rows) > limit


@app.route("/app/messages/<int:thread_id>/earlier")
@login_required
def messages_earlier(thread_id):
    _load_thread_for_user(thread_id, g.user)
    before = request.args.get("before", type=int)
    if not before:
        abort(400)
    messages, has_earlier = _message_page(thread_id, g.user, before=before)
    return render_template("_earlier_messages.html", messages=messages, has_earlier=has_earlier)


@app.route("/app/messages/<int:thread_id>/poll")
@login_required
def messages_poll(thread_id):
    """Companion to poll_badges, scoped to ONE open thread: returns any
    messages newer than ?after=<message id> as JSON so an open thread
    page can append them live (see static/js/app.js) instead of relying
    on a reload -- the same reason as poll_badges above, just for a
    thread's own message list instead of the nav. Marks the thread read
    up through whatever's returned, same as a normal page load/refresh
    of the thread would -- the viewer is right there watching them
    arrive, so there's no reason to leave it unread.

    Works the same for admin/buyer/seller: _load_thread_for_user already
    carries the real access check (party to a direct/vendor/teammate
    thread, or the right support/vendor-request linkage), identical to
    opening the thread's own page.
    """
    _load_thread_for_user(thread_id, g.user)
    after = request.args.get("after", type=int) or 0
    rows = dbm.query(
        f"SELECT {MESSAGE_COLUMNS}, u.name sender_name, "
        "es.id share_id, es.filename share_filename FROM messages m "
        "JOIN users u ON u.id = m.sender_user_id "
        "LEFT JOIN eval_project_shares es ON es.message_id = m.id "
        "WHERE m.thread_id=? AND m.id > ? AND m.id >= ? ORDER BY m.id ASC",
        (thread_id, after, history_start(g.user["id"], thread_id)),
    )
    if rows:
        mark_thread_read(g.user["id"], thread_id)
    messages = []
    for m in rows:
        attachment = None
        if m["has_file"]:
            attachment = {
                "url": url_for("message_attachment", message_id=m["id"]),
                "filename": m["attachment_filename"],
                "is_image": bool(m["attachment_content_type"] and m["attachment_content_type"].startswith("image/")),
            }
        share = None
        # Download links for a shared evaluation snapshot are a buyer-only
        # affordance today (see buyer/thread.html) -- matched here so the
        # poll never shows admin/seller a link their own full page reload
        # wouldn't have shown them either.
        if m["share_id"] and g.user["role"] == "buyer":
            share = {
                "url": url_for("buyer_download_share", share_id=m["share_id"]),
                "filename": m["share_filename"],
            }
        messages.append({
            "id": m["id"],
            "is_mine": m["sender_user_id"] == g.user["id"],
            "sender_name": m["sender_name"],
            "sender_logo_url": company_logo_url(m["sender_user_id"]),
            "created_at_display": fmt_time(m["created_at"]),
            "body": m["body"] or "",
            "body_html": richtext.clean(m["body_html"])[0],
            "attachment": attachment,
            "share": share,
        })
    return jsonify({"messages": messages})


# How long a recipient's "you have a new message" alert email stays fresh
# before another one goes out for the SAME (recipient, thread) pair --
# long enough that a live back-and-forth conversation doesn't flood
# anyone's inbox with one email per reply, short enough that someone who
# steps away and comes back still gets alerted promptly. The very first
# message of a brand-new thread always alerts immediately regardless --
# there's no prior alert to compare against (Kj's ask: "first message of
# a new thread, or after a quiet gap").
MESSAGE_ALERT_QUIET_GAP = timedelta(minutes=20)


def _message_recipients(thread, sender_user_id):
    """Everyone else to alert about a new message: the people who can open
    the conversation (same rules as _load_thread_for_user), active accounts
    only. A direct thread with someone not on BuyersForce also gives their
    {"external_name", "external_email"}."""
    ids = {r["user_id"] for r in dbm.query(
        "SELECT user_id FROM thread_participants WHERE thread_id=?", (thread["id"],))}
    external = None
    if thread["type"] == "direct":
        ids |= {thread["participant_a_id"], thread["participant_b_id"]}
        if not thread["participant_b_id"] and thread["external_email"]:
            external = {"external_name": thread["external_name"], "external_email": thread["external_email"]}
    elif thread["type"] == "vendor":
        ids.add(thread["buyer_user_id"])
        vendor = dbm.query("SELECT seller_user_id FROM vendors WHERE id=?", (thread["vendor_id"],), one=True)
        if vendor:
            ids.add(vendor["seller_user_id"])
    ids -= {None, sender_user_id}
    members = []
    for user_id in sorted(ids):
        user = dbm.query("SELECT * FROM users WHERE id=?", (user_id,), one=True)
        if user and user["account_status"] == "active":
            members.append(user)
    return members + ([external] if external else [])


def notify_new_message(thread_id, sender_user_id, body):
    """Email alert to the others in a conversation after a new message.
    Members choose in Account > Notifications whether to get it and whether
    it quotes the message. At most one per person per conversation each
    MESSAGE_ALERT_QUIET_GAP. Never raises: a failed alert must not break
    the send it rides along with."""
    try:
        thread = dbm.query("SELECT * FROM threads WHERE id=?", (thread_id,), one=True)
        sender = dbm.query("SELECT * FROM users WHERE id=?", (sender_user_id,), one=True)
        if not thread or not sender:
            return
        recipients = _message_recipients(thread, sender_user_id)
    except Exception as exc:
        print(f"[notify_new_message] failed (non-fatal): {exc}", flush=True)
        return
    for recipient in recipients:
        try:
            _alert_one(thread, sender, recipient, body)
        except Exception as exc:
            print(f"[notify_new_message] failed (non-fatal): {exc}", flush=True)


def _alert_one(thread, sender, recipient, body):
    thread_id = thread["id"]
    is_member = "id" in recipient
    if is_member and not recipient["notify_messages"]:
        return
    now = datetime.utcnow()
    if is_member:
        read_row = dbm.query(
            "SELECT * FROM thread_reads WHERE user_id=? AND thread_id=?",
            (recipient["id"], thread_id), one=True,
        )
        last_alert = read_row["last_alert_sent_at"] if read_row else None
    else:
        last_alert = thread["pending_email_sent_at"]

    if last_alert:
        last_alert_dt = datetime.strptime(last_alert, "%Y-%m-%d %H:%M:%S")
        if now - last_alert_dt < MESSAGE_ALERT_QUIET_GAP:
            return

    if is_member:
        thread_url = url_for(_thread_route_for(recipient), thread_id=thread_id, _external=True)
        sent = emailer.send_member_message_alert(
            recipient["email"], sender, body if recipient["notify_message_text"] else None, thread_url)
    else:
        signup_url = url_for("signup", _external=True)
        sent = held_from(sender, recipient["external_email"]) or emailer.send_message_notification(
            recipient["external_email"], sender, body, signup_url)

    if not sent:
        return
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    if is_member:
        dbm.execute(
            "INSERT INTO thread_reads (user_id, thread_id, last_read_message_id, last_alert_sent_at) "
            "VALUES (?, ?, 0, ?) "
            "ON CONFLICT (user_id, thread_id) DO UPDATE SET last_alert_sent_at = EXCLUDED.last_alert_sent_at "
            "RETURNING user_id",
            (recipient["id"], thread_id, now_str),
        )
    else:
        dbm.execute("UPDATE threads SET pending_email_sent_at=? WHERE id=?", (now_str, thread_id))


@app.route("/app/messages/new")
@login_required
def messages_new():
    if g.user["role"] not in ("buyer", "seller", "admin"):
        abort(404)
    q = request.args.get("q", "").strip()
    to_id = request.args.get("to", type=int)
    to_email = request.args.get("email", "").strip().lower()

    selected = None
    if to_id:
        candidate = dbm.query("SELECT * FROM users WHERE id=?", (to_id,), one=True)
        if candidate and _can_message(g.user, candidate):
            selected = {"kind": "user", "user": candidate}
        else:
            flash("You can't start a conversation with that account.", "error")
    elif to_email:
        if "@" not in to_email:
            flash(
                "Texting a phone number isn't supported yet — enter an email address instead.",
                "error",
            )
        else:
            existing = dbm.query("SELECT * FROM users WHERE email=?", (to_email,), one=True)
            if existing and not held_from(g.user, to_email):
                if _can_message(g.user, existing):
                    selected = {"kind": "user", "user": existing}
                else:
                    flash("That email belongs to a BuyersForce account you can't message directly.", "error")
            else:
                selected = {"kind": "email", "email": to_email}

    results = search_recipients(g.user, q) if (q and not selected) else []
    # Opened from an evaluation's Team progress tab: offer the way back there.
    # Only an id travels in the address, and only its leader gets the link.
    back_eval = request.args.get("from_eval", type=int)
    if back_eval and not dbm.query(
        "SELECT 1 FROM eval_projects WHERE id=? AND created_by=?", (back_eval, g.user["id"]), one=True
    ):
        back_eval = None

    return render_template(
        "messages_new.html", q=q, results=results, selected=selected, back_eval=back_eval,
        new_team_route=_new_team_route_for(g.user),
    )


@app.route("/app/messages/start", methods=("POST",))
@login_required
def messages_start():
    if g.user["role"] not in ("buyer", "seller", "admin"):
        abort(404)
    body, body_html = _composed_message()
    file_storage = request.files.get("attachment")
    has_attachment = bool(file_storage and file_storage.filename)
    to_id = request.form.get("to_id", type=int)
    to_email = request.form.get("to_email", "").strip().lower()
    thread_endpoint = _thread_route_for(g.user)
    from_eval = request.form.get("from_eval", type=int)

    if not body and not has_attachment:
        flash("Write a message or attach a file before sending.", "error")
        return redirect(url_for("messages_new", to=to_id or None, email=to_email or None, from_eval=from_eval))

    candidate = None
    if to_id:
        candidate = dbm.query("SELECT * FROM users WHERE id=?", (to_id,), one=True)
    elif to_email:
        if not held_from(g.user, to_email):
            candidate = dbm.query("SELECT * FROM users WHERE email=?", (to_email,), one=True)

    if candidate:
        if not _can_message(g.user, candidate):
            abort(400)
        # Admin's own Messages isn't part of the buyer<->vendor matching
        # thread_with_user otherwise routes through (admin has no vendor
        # listing, so that path would abort(400) messaging a buyer) --
        # always a plain direct thread instead.
        if g.user["role"] == "admin":
            thread = get_or_create_direct_thread(g.user["id"], candidate["id"])
        else:
            thread = thread_with_user(g.user, candidate)
        ensure_contact(g.user["id"], contact_user_id=candidate["id"])
        ensure_contact(candidate["id"], contact_user_id=g.user["id"])
        error = _insert_thread_message(thread["id"], g.user["id"], body, file_storage, body_html)
        if error:
            flash(error, "error")
            return redirect(url_for("messages_new", to=to_id or None, email=to_email or None, from_eval=from_eval))
        log_activity(g.user["id"], f"messaged {candidate['name']}")
        if from_eval and g.user["role"] == "buyer":
            # sent from Team progress: go back there, not to Messages
            flash(f"Message sent to {candidate['name']}. It's saved in Messages.", "success")
            return redirect(url_for("buyer_project_detail", project_id=from_eval, _anchor="tab-team"))
        return redirect(url_for(thread_endpoint, thread_id=thread["id"]))

    if to_email:
        if "@" not in to_email:
            flash("Texting a phone number isn't supported yet — enter an email address instead.", "error")
            return redirect(url_for("messages_new"))
        thread = get_or_create_external_thread(g.user["id"], to_email)
        ensure_contact(g.user["id"], external_email=to_email)
        (attachment_filename, attachment_content_type, attachment_data_url,
         attachment_size_bytes, attachment_error) = _read_uploaded_support_attachment(file_storage)
        if attachment_error:
            flash(attachment_error, "error")
            return redirect(url_for("messages_new", email=to_email, from_eval=from_eval))
        dbm.execute(
            "INSERT INTO messages (thread_id, sender_user_id, body, attachment_filename, "
            "attachment_content_type, attachment_data_url, attachment_size_bytes, body_html) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (thread["id"], g.user["id"], body, attachment_filename, attachment_content_type,
             attachment_data_url, attachment_size_bytes, body_html),
        )
        signup_url = url_for("signup", _external=True)
        sent = held_from(g.user, to_email) or emailer.send_message_notification(
            to_email, g.user, body or "(sent an attachment, no additional message)", signup_url
        )
        if sent:
            now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            dbm.execute(
                "UPDATE threads SET pending_email_sent_at=? WHERE id=?", (now_str, thread["id"])
            )
            flash(f"Message sent to {to_email} by email. If they've chosen not to hear from your "
                  "company, it won't reach them." if g.user["role"] == "seller" else
                  f"Message sent — we emailed {to_email} since they're not on BuyersForce yet.", "success")
        else:
            flash(
                f"Message saved, but we couldn't email {to_email} — BuyersForce's email "
                f"sending isn't set up yet. Ask Claude to help you finish connecting it.",
                "error",
            )
        log_activity(g.user["id"], f"messaged {to_email} by email")
        return redirect(url_for(thread_endpoint, thread_id=thread["id"]))

    abort(400)


# ---------------------------------------------------------------------------
# Support -- available to every signed-in role. Submitting a request opens
# (or reuses) a direct message thread with the BuyersForce admin account, so
# the whole back-and-forth lives in the same Messages system everyone
# already uses -- there's no separate support inbox to check.
# ---------------------------------------------------------------------------

@app.route("/app/support", methods=("GET", "POST"))
@login_required
def support_new():
    if request.method == "POST":
        category = request.form.get("category", "")
        notes = request.form.get("notes", "").strip()
        valid_categories = {key for key, _label in SUPPORT_CATEGORIES}
        if category not in valid_categories:
            flash("Choose a category for your request.", "error")
            return redirect(url_for("support_new"))
        if not notes:
            flash("Add a few details before sending your request.", "error")
            return redirect(url_for("support_new"))

        (attachment_filename, attachment_content_type, attachment_data_url,
         attachment_size_bytes, attachment_error) = _read_uploaded_support_attachment(
            request.files.get("attachment")
        )
        if attachment_error:
            flash(attachment_error, "error")
            return redirect(url_for("support_new"))

        admin = get_admin_user()
        if not admin:
            flash("Support isn't set up yet — there's no BuyersForce admin account to reach.", "error")
            return redirect(url_for("support_new"))

        # Reserved up front (rather than left to the INSERT's column
        # default) so the same number can go in both the support_requests
        # row and the auto-generated message below.
        reference_number = dbm.query("SELECT nextval('support_request_ref_seq') AS n", one=True)["n"]

        label = SUPPORT_CATEGORY_LABELS[category]
        thread = create_support_ticket_thread(g.user["id"], admin["id"])
        ensure_contact(g.user["id"], contact_user_id=admin["id"])
        ensure_contact(admin["id"], contact_user_id=g.user["id"])

        # Auto-captured, not asked for -- gives whoever's troubleshooting a
        # head start on tech-support requests without adding a form field.
        user_agent = request.headers.get("User-Agent", "").strip()
        context_line = f"\n\n— Browser: {user_agent}" if user_agent else ""
        # No plain-text "Attached: filename" mention here -- that used to
        # look clickable but wasn't. The actual, clickable attachment link
        # lives in the ticket banner at the top of the thread (both sides).
        dbm.execute(
            "INSERT INTO messages (thread_id, sender_user_id, body) VALUES (?, ?, ?)",
            (thread["id"], g.user["id"],
             f"New {label.lower()} request (ref #BF-{reference_number}):\n\n{notes}{context_line}"),
        )
        support_request_id = dbm.execute(
            "INSERT INTO support_requests "
            "(user_id, category, notes, thread_id, reference_number, "
            "attachment_filename, attachment_content_type, attachment_data_url, attachment_size_bytes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (g.user["id"], category, notes, thread["id"], reference_number,
             attachment_filename, attachment_content_type, attachment_data_url, attachment_size_bytes),
        )
        log_activity(g.user["id"], f"submitted a support request ({label})")

        # Frankie's AI support-ticket agent: triages the ticket the moment
        # it's submitted, drafting a suggested resolution + status for Kj
        # to approve, modify, reject, or defer from the admin dashboard --
        # and alerts him by email (Frankie-branded, not a generic system
        # notice) so he knows to go look. Wrapped so a triage/email hiccup
        # never blocks the requester's own ticket submission above.
        try:
            attachment_note = "an attachment" if attachment_filename else None
            triage = ai_assistant.run_support_triage(
                category, label, notes, g.user["name"], attachment_note=attachment_note
            )
            if not triage.get("error"):
                now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
                dbm.execute(
                    "UPDATE support_requests SET ai_suggested_resolution=?, "
                    "ai_suggested_status=?, ai_suggested_at=? WHERE id=?",
                    (triage["resolution"], triage["suggested_status"], now_str, support_request_id),
                )
                if admin.get("email"):
                    dashboard_url = url_for("admin_support_queue", _external=True) + "#open-tickets"
                    emailer.send_support_ticket_alert(
                        admin["email"], g.user, reference_number, label,
                        triage.get("headline"), triage["resolution"],
                        triage["suggested_status"], dashboard_url,
                    )
        except Exception:
            app.logger.exception("Support triage failed for request %s", support_request_id)

        flash(
            f"Your request has been sent (reference #BF-{reference_number}) — "
            "reply here any time to keep the conversation going.",
            "success",
        )

        if g.user["role"] == "buyer":
            return redirect(url_for("buyer_thread", thread_id=thread["id"]))
        if g.user["role"] == "seller":
            return redirect(url_for("seller_thread", thread_id=thread["id"]))
        return redirect(url_for("admin_thread", thread_id=thread["id"]))

    # Shown in the "Your past requests" pane right on this page -- newest
    # request first (ORDER BY created_at DESC), same ordering as the full
    # history page.
    # Enriched with the thread's latest activity (the original ticket note
    # is r.notes, but a reply since then should show up here too) and an
    # unread flag (same calc as THREAD_UNREAD_SQL, just keyed off
    # support_requests.thread_id instead of threads.id) -- 2026-11-15:
    # Support tickets no longer have a presence on the Messages page, so
    # this "Your past requests" list is the one place to see that at a
    # glance.
    past_requests = dbm.query(
        "SELECT sr.*, "
        "(SELECT body FROM messages WHERE thread_id=sr.thread_id ORDER BY created_at DESC, id DESC LIMIT 1) last_body, "
        "(SELECT created_at FROM messages WHERE thread_id=sr.thread_id ORDER BY created_at DESC, id DESC LIMIT 1) last_at, "
        "(COALESCE(tr.manually_unread, false) OR EXISTS ("
        "SELECT 1 FROM messages um WHERE um.thread_id=sr.thread_id AND um.sender_user_id <> ? "
        "AND um.id > COALESCE(tr.last_read_message_id, 0))) is_unread "
        "FROM support_requests sr "
        "LEFT JOIN thread_reads tr ON tr.thread_id=sr.thread_id AND tr.user_id=? "
        "WHERE sr.user_id = ? ORDER BY sr.created_at DESC",
        (g.user["id"], g.user["id"], g.user["id"]),
    )
    return render_template(
        "support/new.html", categories=SUPPORT_CATEGORIES,
        past_requests=past_requests, category_labels=SUPPORT_CATEGORY_LABELS,
    )


@app.route("/app/support/<int:request_id>/attachment")
@login_required
def support_download_attachment(request_id):
    req = dbm.query("SELECT * FROM support_requests WHERE id=?", (request_id,), one=True)
    # These used to be bare abort(404)/abort(403) -- which show Flask's
    # stock "Not Found"/"Forbidden" page, exactly the kind of unexplained
    # "error message" that's confusing to hit from a Reply link. Flash a
    # plain-English reason and send the admin back to the thread (or the
    # dashboard, if we don't even know which thread) instead.
    fallback = url_for("admin_dashboard") if g.user["is_admin"] else url_for("support_history")
    back_to = url_for("admin_thread", thread_id=req["thread_id"]) if req and req["thread_id"] and g.user["is_admin"] else fallback
    if not req or not req["attachment_data_url"]:
        flash("That attachment couldn't be found -- it may have been removed.", "error")
        return redirect(back_to)
    # Only the person who submitted the ticket, or an admin, can download
    # its attachment.
    if req["user_id"] != g.user["id"] and not g.user["is_admin"]:
        flash("You don't have access to that attachment.", "error")
        return redirect(fallback)
    resp = _send_decoded_attachment(
        req["attachment_data_url"], req["attachment_content_type"], req["attachment_filename"]
    )
    if resp is None:
        flash("That attachment is corrupted and can't be opened. Ask the person who filed the ticket to re-attach it.", "error")
        return redirect(back_to)
    return resp


@app.route("/app/support/history")
@login_required
def support_history():
    requests_ = dbm.query(
        "SELECT * FROM support_requests WHERE user_id = ? ORDER BY created_at DESC",
        (g.user["id"],),
    )
    return render_template(
        "support/history.html", requests=requests_, category_labels=SUPPORT_CATEGORY_LABELS
    )


@app.route("/app/admin/support/<int:request_id>/status", methods=("POST",))
@admin_required
def admin_support_status(request_id):
    req = dbm.query("SELECT * FROM support_requests WHERE id=?", (request_id,), one=True)
    if not req:
        abort(404)
    # Taking any action on a ticket counts as having seen it, even if
    # admin never explicitly opened/expanded it or hit the mark-as-read
    # toggle -- keeps g.support_queue_count's unread-based count honest
    # (Kj, 2026-11-07).
    mark_thread_read(g.user["id"], req["thread_id"])
    status = request.form.get("status", "")
    if status not in ("open", "in_progress", "resolved"):
        abort(400)
    dbm.execute("UPDATE support_requests SET status=? WHERE id=?", (status, request_id))
    flash("Support request updated.", "success")
    return redirect(request.form.get("next") or url_for("admin_support_queue"))


@app.route("/app/admin/support/<int:request_id>/decide", methods=("POST",))
@admin_required
def admin_support_decide(request_id):
    """Kj's decision on Frankie's AI-drafted resolution for one support
    ticket -- the human-in-the-loop step of the AI support ticket agent
    (run_support_triage in ai_assistant.py drafted the suggestion when the
    ticket came in; this is where Kj approves it as-is, edits it first,
    rejects it, or defers for later). Mirrors admin_vendor_request_decide's
    approve/deny shape, extended with the two extra outcomes Kj asked for.

    approve / modify auto-post the (possibly edited) resolution into the
    ticket's thread as the actual reply -- the requester sees it exactly
    like any other admin reply, with no separate "AI reply" styling --
    and move the ticket to Frankie's suggested status (or whatever status
    the admin picked instead). reject / defer never auto-post anything;
    the ticket's own status is left untouched either way, since neither
    one is a resolution.
    """
    req = dbm.query("SELECT * FROM support_requests WHERE id=?", (request_id,), one=True)
    if not req:
        abort(404)
    mark_thread_read(g.user["id"], req["thread_id"])  # see admin_support_status's comment
    action = request.form.get("action", "")
    if action not in ("approve", "modify", "reject", "defer"):
        abort(400)

    decision_note = request.form.get("decision_note", "").strip()
    now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    if action in ("approve", "modify"):
        if action == "modify":
            resolution_text = request.form.get("resolution_text", "").strip()
            if not resolution_text:
                flash("Add the edited reply before approving it.", "error")
                return redirect(request.form.get("next") or url_for("admin_support_queue"))
        else:
            resolution_text = (req["ai_suggested_resolution"] or "").strip()
            if not resolution_text:
                flash("There's no drafted resolution to approve for this ticket.", "error")
                return redirect(request.form.get("next") or url_for("admin_support_queue"))

        new_status = request.form.get("status", "").strip()
        if new_status not in ("open", "in_progress", "resolved"):
            new_status = req["ai_suggested_status"] or req["status"]

        error = _insert_thread_message(
            req["thread_id"], g.user["id"], resolution_text, request.files.get("attachment")
        )
        if error:
            flash(error, "error")
            return redirect(request.form.get("next") or url_for("admin_support_queue"))
        dbm.execute(
            "UPDATE support_requests SET decision=?, decision_note=?, decided_at=?, "
            "decided_by=?, status=? WHERE id=?",
            ("approved" if action == "approve" else "modified_approved", decision_note,
             now_str, g.user["id"], new_status, request_id),
        )
        flash("Resolution posted to the requester.", "success")
    elif action == "reject":
        dbm.execute(
            "UPDATE support_requests SET decision='rejected', decision_note=?, "
            "decided_at=?, decided_by=? WHERE id=?",
            (decision_note, now_str, g.user["id"], request_id),
        )
        flash("Frankie's suggestion was rejected -- the ticket stays open for you to handle directly.", "success")
    else:  # defer
        dbm.execute(
            "UPDATE support_requests SET decision='deferred', decision_note=?, "
            "decided_at=?, decided_by=? WHERE id=?",
            (decision_note, now_str, g.user["id"], request_id),
        )
        flash("Deferred -- Frankie's suggestion is still there whenever you're ready to revisit it.", "success")

    return redirect(request.form.get("next") or url_for("admin_support_queue"))


# ---------------------------------------------------------------------------
# Support Queue -- Kj's request (2026-11-07): support tickets and vendor
# suggestions no longer clutter the Dashboard or Messages. They get their
# own left-nav item (positioned just left of Engineering Queue) with two
# things stacked on it: the actionable "needs a decision" list that used
# to live on the Dashboard (Frankie's suggested-reply approval plus the
# Action/Defer/Reject engineering call), and the full ticket inbox that
# used to live on Messages (boxed by category, with its own Resolved/
# Saved buckets and Active/Archived toggle) -- unchanged in shape, just
# relocated. Everything else already on the Dashboard or Messages (the
# Engineering Queue tiles, Direct messages, Team) stays exactly where it
# was.
# ---------------------------------------------------------------------------

def _admin_support_queue_context():
    # Kj's 2026-11-07 merge request: the standalone "Open tickets" list
    # (built from open_support_requests, joined with users for the
    # requester's name/company/role) is gone -- every ticket's full
    # disposition panel now renders inline inside its "All tickets" row
    # instead (see support_queue.html's ticket_panel() macro), so the
    # requester fields it needs get backfilled onto each support_boxes
    # row's own t["tickets"] entries below instead of a separate query.

    # The rest of this mirrors admin_messages()'s old "Support tickets"
    # section exactly (support_rows/support_boxes/resolved/saved/view) --
    # see that function's git history (2026-11-07) for the original.
    view = current_view()
    rows = dbm.query(
        "SELECT t.*, "
        "(SELECT body FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_body, "
        "(SELECT created_at FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_at, "
        f"{THREAD_UNREAD_SQL}, {THREAD_ARCHIVED_SQL}, {THREAD_FLAGGED_SQL}, {THREAD_SAVED_SQL} "
        "FROM threads t " + thread_reads_join_sql() + " "
        "WHERE t.type='direct' AND (t.participant_a_id=? OR t.participant_b_id=?) "
        "ORDER BY last_at DESC",
        (g.user["id"], g.user["id"], g.user["id"], g.user["id"]),
    )
    vendor_suggestion_thread_ids = {
        r["thread_id"] for r in
        dbm.query("SELECT DISTINCT thread_id FROM vendor_requests WHERE thread_id IS NOT NULL")
    }
    support_rows = []
    for t in rows:
        tickets = dbm.query(
            "SELECT * FROM support_requests WHERE thread_id=? ORDER BY created_at DESC", (t["id"],)
        )
        if not (tickets or t["id"] in vendor_suggestion_thread_ids):
            continue  # not support-shaped -- stays on the Messages page instead
        info = thread_display_info(t, g.user)
        row = {**dict(t), **info}
        # Backfill the requester's identity onto each ticket dict -- the
        # thread-scoped query above has no user join (unlike the old
        # open_support_requests query), but every ticket on a direct
        # thread was filed by the same person: the thread's other_user.
        other_user = info.get("other_user") or {}
        for tk in tickets:
            tk["requester_name"] = other_user.get("name")
            tk["requester_company"] = other_user.get("company")
            tk["requester_role"] = other_user.get("role")
        row["tickets"] = tickets
        row["latest_ticket"] = tickets[0] if tickets else None
        row["open_ticket_count"] = sum(1 for tk in tickets if tk["status"] != "resolved")
        row["has_attachment"] = any(tk["attachment_data_url"] for tk in tickets)
        support_rows.append(row)
    support_active, support_archived = split_by_archived(support_rows)
    support_shown = sort_support_rows(support_archived if view == "archived" else support_active)
    if view == "archived":
        saved_support = []
        resolved_threads = []
        boxed_threads = support_shown
    else:
        support_shown, saved_support = split_saved(support_shown)
        boxed_threads, resolved_threads = split_resolved(support_shown)

    category_label = dict(SUPPORT_CATEGORY_LABELS, _vendor_suggestion="Vendor suggestions")
    by_category = {}
    for row in boxed_threads:
        key = row["latest_ticket"]["category"] if row["latest_ticket"] else "_vendor_suggestion"
        by_category.setdefault(key, []).append(row)
    support_boxes = [
        {"key": key, "label": category_label.get(key, key), "threads": threads}
        for key, threads in sorted(
            by_category.items(),
            key=lambda kv: max((t.get("last_at") or "" for t in kv[1]), default=""),
            reverse=True,
        )
    ]
    # Per-category counts for the "All Tickets" tab bar (Kj's 2026-11-07
    # request: category tabs instead of stacked boxes, to cut scrolling)
    # -- keyed off the same by_category grouping, so a category with zero
    # open tickets still shows "0" on its tab instead of just not having
    # a box to count from.
    category_counts = {key: len(by_category.get(key, [])) for key, _ in SUPPORT_CATEGORIES}

    return dict(
        support_category_labels=SUPPORT_CATEGORY_LABELS,
        support_boxes=support_boxes, resolved_threads=resolved_threads, saved_support=saved_support,
        category_labels=SUPPORT_CATEGORY_LABELS, view=view,
        support_categories=SUPPORT_CATEGORIES, category_counts=category_counts,
    )


@app.route("/app/admin/support/queue")
@admin_required
def admin_support_queue():
    return render_template("admin/support_queue.html", **_admin_support_queue_context())


# ---------------------------------------------------------------------------
# Engineering decision on a support ticket -- separate from admin_support_
# decide above, which is only about whether FRANKIE'S DRAFTED REPLY gets
# sent to the requester. This is Kj's call on whether the underlying
# feature/bug the ticket describes is worth actually building (2026-11-07,
# "AI support ticket agent" v2 -- Kj's correction: these two decisions were
# tangled together in the first pass and needed their own, separate
# buttons). See schema.sql's comment on support_requests.engineering_status
# for the full state machine this walks through.
# ---------------------------------------------------------------------------

@app.route("/app/admin/support/<int:request_id>/engineering/decide", methods=("POST",))
@admin_required
def admin_support_engineering_decide(request_id):
    """Reject / Defer / Action: Coding / Action: Admin -- the four buttons
    on the left side of each ticket's pane on the admin dashboard. Works
    from ANY current engineering_status, so this same route also covers
    "move a deferred item into the active build queue" and "re-request
    after rejecting" from the Engineering Queue page.

    The two Action variants (Kj's correction, 2026-11-07) split on
    whether the ticket actually needs CODE: 'action_coding' queues it for
    Claude to write a change (engineering_status='action_requested');
    'action_admin' is everything Kj just handles himself -- a password
    reset, a user-account tweak -- with no code involved, so it goes
    straight to a terminal 'admin_completed' status and never touches
    Claude's build queue at all.
    """
    req = dbm.query("SELECT * FROM support_requests WHERE id=?", (request_id,), one=True)
    if not req:
        abort(404)
    mark_thread_read(g.user["id"], req["thread_id"])  # see admin_support_status's comment
    action = request.form.get("action", "")
    if action not in ("reject", "defer", "action_coding", "action_admin"):
        abort(400)
    note = request.form.get("engineering_note", "").strip()
    now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    new_status = {
        "reject": "rejected", "defer": "deferred",
        "action_coding": "action_requested", "action_admin": "admin_completed",
    }[action]

    if action == "action_coding":
        dbm.execute(
            "UPDATE support_requests SET engineering_status=?, engineering_note=?, "
            "engineering_decided_at=?, engineering_decided_by=?, engineering_requested_at=? WHERE id=?",
            (new_status, note, now_str, g.user["id"], now_str, request_id),
        )
    else:
        dbm.execute(
            "UPDATE support_requests SET engineering_status=?, engineering_note=?, "
            "engineering_decided_at=?, engineering_decided_by=? WHERE id=?",
            (new_status, note, now_str, g.user["id"], request_id),
        )
    flash(
        {
            "reject": "Archived -- won't be built.",
            "defer": "Moved to the future queue.",
            "action_coding": "Queued for Claude to build.",
            "action_admin": "Marked as handled by you -- no code needed.",
        }[action],
        "success",
    )
    return redirect(request.form.get("next") or url_for("admin_support_queue"))


@app.route("/app/admin/support/<int:request_id>/engineering/cancel", methods=("POST",))
@admin_required
def admin_support_engineering_cancel(request_id):
    """Pulls a ticket back out of the engineering pipeline to 'none' --
    undoing an accidental Reject/Defer/Action click, or reopening an
    archived/deferred item without re-deciding anything about it yet.
    Blocked once Claude's actually started building (build_ready and
    later) -- those go through Push/Suggest-another-way instead.
    """
    req = dbm.query("SELECT * FROM support_requests WHERE id=?", (request_id,), one=True)
    if not req:
        abort(404)
    if req["engineering_status"] in ("build_ready", "approved_to_ship", "shipped"):
        flash("Can't undo once Claude's started building this -- use Push or Suggest another way instead.", "error")
        return redirect(request.form.get("next") or url_for("admin_support_engineering_queue"))
    dbm.execute(
        "UPDATE support_requests SET engineering_status='none', engineering_note='', "
        "engineering_decided_at=NULL, engineering_decided_by=NULL, engineering_requested_at=NULL WHERE id=?",
        (request_id,),
    )
    flash("Back to no engineering decision.", "success")
    return redirect(request.form.get("next") or url_for("admin_support_engineering_queue"))


@app.route("/app/admin/support/<int:request_id>/engineering/push", methods=("POST",))
@admin_required
def admin_support_engineering_push(request_id):
    """Kj's go-ahead on a drafted build (engineering_status='build_ready')
    -- signals Claude to actually merge the branch and deploy it. Claude
    picks this up by checking the Engineering Queue, same as every other
    step here; there's no live wiring from this click straight into a
    deploy (see CLAUDE.md for why, and how the loop actually closes).
    """
    req = dbm.query("SELECT * FROM support_requests WHERE id=?", (request_id,), one=True)
    if not req or req["engineering_status"] != "build_ready":
        abort(404)
    now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    dbm.execute(
        "UPDATE support_requests SET engineering_status='approved_to_ship', "
        "engineering_decided_at=?, engineering_decided_by=? WHERE id=?",
        (now_str, g.user["id"], request_id),
    )
    flash("Approved to ship -- Claude will merge and deploy it.", "success")
    return redirect(url_for("admin_support_engineering_queue"))


@app.route("/app/admin/support/<int:request_id>/engineering/suggest", methods=("POST",))
@admin_required
def admin_support_engineering_suggest(request_id):
    """Kj's "allow me to suggest another way" option on a drafted build --
    sends it back to Claude's action_requested queue with his redirect
    attached, instead of shipping what was drafted.
    """
    req = dbm.query("SELECT * FROM support_requests WHERE id=?", (request_id,), one=True)
    if not req or req["engineering_status"] != "build_ready":
        abort(404)
    note = request.form.get("engineering_note", "").strip()
    if not note:
        flash("Add what you'd like done differently first.", "error")
        return redirect(url_for("admin_support_engineering_queue"))
    now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    dbm.execute(
        "UPDATE support_requests SET engineering_status='action_requested', engineering_note=?, "
        "engineering_decided_at=?, engineering_decided_by=? WHERE id=?",
        (note, now_str, g.user["id"], request_id),
    )
    flash("Sent back to Claude with your notes.", "success")
    return redirect(url_for("admin_support_engineering_queue"))


@app.route("/app/admin/support/<int:request_id>/engineering/notify", methods=("POST",))
@admin_required
def admin_support_engineering_notify(request_id):
    """Kj's 2026-11-07 request: close the feedback loop on a Shipped
    ticket with one click instead of writing the "it's live" reply by
    hand -- same standard message routine as admin_support_decide's
    approve/modify branch (INSERT INTO messages + notify_new_message),
    so the requester sees it exactly like any other admin reply."""
    req = dbm.query("SELECT * FROM support_requests WHERE id=?", (request_id,), one=True)
    if not req or req["engineering_status"] != "shipped":
        abort(404)
    body = (
        f"Update on your ticket #BF-{req['reference_number']}: this is now live on BuyersForce. "
        "Thanks again for flagging it!"
    )
    dbm.execute(
        "INSERT INTO messages (thread_id, sender_user_id, body) VALUES (?, ?, ?)",
        (req["thread_id"], g.user["id"], body),
    )
    notify_new_message(req["thread_id"], g.user["id"], body)
    mark_thread_read(g.user["id"], req["thread_id"])
    flash("Let them know it's live.", "success")
    return redirect(url_for("admin_support_engineering_queue"))


@app.route("/app/admin/support/engineering")
@admin_required
def admin_support_engineering_queue():
    rows = dbm.query(
        "SELECT sr.*, u.name requester_name, u.company requester_company, u.role requester_role "
        "FROM support_requests sr JOIN users u ON u.id = sr.user_id "
        "WHERE sr.engineering_status != 'none' "
        "ORDER BY sr.engineering_decided_at DESC NULLS LAST, sr.created_at DESC"
    )
    buckets = {
        "action_requested": [], "build_ready": [], "approved_to_ship": [],
        "shipped": [], "admin_completed": [], "deferred": [], "rejected": [],
    }
    for r in rows:
        buckets.setdefault(r["engineering_status"], []).append(r)
    return render_template(
        "admin/support_engineering.html", buckets=buckets, support_category_labels=SUPPORT_CATEGORY_LABELS,
    )


@app.route("/app/admin/vendor-requests/<int:request_id>/decide", methods=("POST",))
@admin_required
def admin_vendor_request_decide(request_id):
    req = dbm.query("SELECT * FROM vendor_requests WHERE id=? AND status='pending'", (request_id,), one=True)
    if not req:
        abort(404)
    action = request.form.get("action", "")
    if action not in ("approve", "deny"):
        abort(400)

    # Admin can edit any of the submitted fields before deciding -- these
    # are what actually get used below, not the original submission.
    company_name = request.form.get("company_name", "").strip() or req["company_name"]
    website = request.form.get("website", "").strip() or req["website"]
    tagline = request.form.get("tagline", "").strip()
    description = request.form.get("description", "").strip()
    new_segment = _ensure_technology_segment(request.form.get("new_segment", ""))
    segments = _parse_proposed_segments(",".join(request.form.getlist("segments")))
    if new_segment and new_segment not in segments:
        segments.append(new_segment)
    new_category = _ensure_technology_category(request.form.get("new_technology_category", ""))
    technology_categories = _parse_proposed_technology_categories(
        ",".join(request.form.getlist("technology_categories"))
    )
    if new_category and new_category not in technology_categories:
        technology_categories.append(new_category)
    company_size = request.form.get("company_size", "").strip()
    if company_size not in COMPANY_SIZE_BANDS:
        company_size = None
    founded_year = request.form.get("founded_year", "").strip()
    founded_year = int(founded_year) if founded_year.isdigit() else None
    hq_location = request.form.get("hq_location", "").strip()
    contact_name = request.form.get("contact_name", "").strip()
    contact_title = request.form.get("contact_title", "").strip()
    contact_email = request.form.get("contact_email", "").strip()
    contact_phone = request.form.get("contact_phone", "").strip()

    if action == "deny":
        denial_note = request.form.get("denial_note", "").strip()
        dbm.execute(
            "UPDATE vendor_requests SET status='denied', denial_note=?, resolved_at=?, resolved_by=? WHERE id=?",
            (denial_note, datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), g.user["id"], request_id),
        )
        if req["kind"] in ("buyer_referral", "seller_referral") and req["thread_id"]:
            note = (
                f"Sorry, we received your request to add {req['company_name']} to BuyersForce, "
                f"but we don't have enough information yet. We're reaching out to the company now."
            )
            if denial_note:
                note += f"\n\n{denial_note}"
            error = _insert_thread_message(
                req["thread_id"], g.user["id"], note, request.files.get("attachment")
            )
            if error:
                flash(error, "error")
                return redirect(url_for("admin_access_control"))
        elif req["kind"] == "seller_signup" and req["contact_email"]:
            note = (
                f"Sorry, we received your request to add {req['company_name']} to BuyersForce, "
                f"but we don't have enough information yet. Please reply to this email if you'd "
                f"like to speak to a BuyersForce admin."
            )
            if denial_note:
                note += f"\n\n{denial_note}"
            emailer.send_email(
                req["contact_email"], subject=f"Your BuyersForce listing request for {req['company_name']}",
                text=note, reply_to=g.user["email"],
            )
        flash(f"{req['company_name']}'s request denied.", "success")
        return redirect(url_for("admin_access_control"))

    # action == "approve"
    types = (_parse_company_types(request.form.getlist("company_types"))
             or _parse_company_types((req["proposed_types"] or "").split(",")) or ["oem"])
    accent, initials = _derive_vendor_accent_initials(company_name)
    category = " / ".join(technology_categories) if technology_categories else "Uncategorized"
    seller_user_id = None
    created_user_id = None

    if req["kind"] == "seller_signup":
        if dbm.query("SELECT id FROM users WHERE email=?", (contact_email,), one=True):
            flash(
                f"{contact_email} already has a BuyersForce account -- resolve that manually "
                f"before approving this listing.", "error",
            )
            return redirect(url_for("admin_access_control"))
        created_user_id = dbm.execute(
            "INSERT INTO users (role, name, email, password_hash, company, title, account_status) "
            "VALUES ('seller', ?, ?, ?, ?, ?, 'active')",
            (contact_name, contact_email, generate_password_hash(secrets.token_urlsafe(24)),
             company_name, contact_title),
        )
        seller_user_id = created_user_id

    vendor_id = dbm.execute(
        "INSERT INTO vendors (seller_user_id, company_name, category, tagline, description, website, "
        "accent, initials, company_size, founded_year, hq_location, contact_email, contact_phone, "
        "source, technology_category) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'cybersecurity')",
        (seller_user_id, company_name, category, tagline, description, website, accent, initials,
         company_size, founded_year, hq_location, contact_email, contact_phone, req["kind"]),
    )
    _set_company_types(vendor_id, types)
    for seg in dict.fromkeys(segments):
        dbm.execute("INSERT INTO vendor_segments (vendor_id, segment) VALUES (?, ?)", (vendor_id, seg))
    for cat in dict.fromkeys(technology_categories):
        dbm.execute(
            "INSERT INTO vendor_technology_categories (vendor_id, category) VALUES (?, ?)",
            (vendor_id, cat),
        )
    dbm.execute(
        "UPDATE vendor_requests SET status='approved', created_vendor_id=?, created_user_id=?, "
        "resolved_at=?, resolved_by=? WHERE id=?",
        (vendor_id, created_user_id, datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), g.user["id"], request_id),
    )

    if req["kind"] in ("buyer_referral", "seller_referral") and req["thread_id"]:
        approve_note = f"Congratulations! We took your advice and added {company_name} to BuyersForce."
        error = _insert_thread_message(
            req["thread_id"], g.user["id"], approve_note, request.files.get("attachment")
        )
        if error:
            flash(error, "error")
            return redirect(url_for("admin_access_control"))
    elif req["kind"] == "seller_signup" and contact_email:
        invite_id, token = _create_invite(contact_email, "seller", company_name, contact_name, g.user["id"])
        emailer.send_email(
            contact_email,
            subject="Congratulations — you're live on BuyersForce!",
            text=(
                f"Hi {contact_name},\n\nGood news -- {company_name} is now listed on BuyersForce, "
                f"and we've set up your own account so you can manage it.\n\n"
                f"Set your password here to get started: {url_for('accept_invite', token=token, _external=True)}\n\n"
                f"This link expires in 7 days."
            ),
            reply_to=g.user["email"],
        )

    log_activity(g.user["id"], f"approved vendor listing request for {company_name}")
    flash(f"{company_name} is now live on BuyersForce.", "success")
    return redirect(url_for("admin_access_control"))


def _admin_messages_sections(user, view):
    """Same job as _buyer_messages_sections / _seller_messages_sections,
    for admin: 'External' is just genuine 1:1s (type='direct') -- admin
    has no vendor-type threads -- excluding anything that's actually a
    support ticket or vendor suggestion (those live on Support Queue,
    per Kj's 2026-11-07 request); 'Internal' is BuyersForce-teammate
    threads, same as everyone else."""
    _preload_threads(user)
    rows = dbm.query(
        "SELECT t.*, "
        "(SELECT body FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_body, "
        "(SELECT created_at FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_at, "
        f"{THREAD_UNREAD_SQL}, {THREAD_ARCHIVED_SQL}, {THREAD_FLAGGED_SQL}, {THREAD_SAVED_SQL} "
        "FROM threads t " + thread_reads_join_sql() + " "
        "WHERE t.type='direct' AND (t.participant_a_id=? OR t.participant_b_id=?) "
        "ORDER BY last_at DESC",
        (user["id"], user["id"], user["id"], user["id"]),
    )
    vendor_suggestion_thread_ids = {
        r["thread_id"] for r in
        dbm.query("SELECT DISTINCT thread_id FROM vendor_requests WHERE thread_id IS NOT NULL")
    }
    direct_rows = []
    for t in rows:
        has_ticket = dbm.query(
            "SELECT 1 FROM support_requests WHERE thread_id=? LIMIT 1", (t["id"],), one=True
        )
        if has_ticket or t["id"] in vendor_suggestion_thread_ids:
            continue  # shown on the Support Queue page instead
        info = thread_display_info(t, user)
        direct_rows.append({**dict(t), **info})
    direct_active, direct_archived = split_by_archived(direct_rows)
    team_rows = dbm.query(
        "SELECT t.*, "
        "(SELECT body FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_body, "
        "(SELECT created_at FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_at, "
        f"{THREAD_UNREAD_SQL}, {THREAD_ARCHIVED_SQL}, {THREAD_FLAGGED_SQL}, {THREAD_SAVED_SQL} "
        "FROM threads t JOIN thread_participants tp ON tp.thread_id=t.id "
        + thread_reads_join_sql() + " WHERE t.type='teammate' AND tp.user_id=? "
        "ORDER BY last_at DESC",
        (user["id"], user["id"], user["id"]),
    )
    team_active, team_archived = split_by_archived(team_rows)
    if view == "archived":
        direct_threads, team_threads = direct_archived, team_archived
        saved_direct = saved_team = []
    else:
        direct_threads, saved_direct = split_saved(direct_active)
        team_threads, saved_team = split_saved(team_active)
    return _message_sections(user, ([], team_threads, direct_threads), ([], saved_team, saved_direct))


@app.route("/app/admin/messages/team/new", methods=("POST",))
@admin_required
def admin_new_team_thread():
    return _create_team_thread(g.user, "admin_thread")


@app.route("/app/admin/messages")
@admin_required
def admin_messages():
    """Admin's inbox, split into the same kind of sections buyers/sellers
    get (see _direct_threads_for).

    Direct messages: a genuine 1:1 with admin that's neither a support
    ticket nor a vendor suggestion. Nothing creates one of these today
    (every path that opens a thread with admin is one of those two), so
    this section is a placeholder, ready for the day a plain "message
    BuyersForce" or BuyersForce-teammate-to-teammate feature exists.
    Team: 'teammate' threads tagged for BuyersForce -- same placeholder
    reasoning, for when there's more than one BuyersForce employee.

    Support tickets and vendor suggestions used to be boxed by category
    right here on this page -- Kj's request (2026-11-07): they get their
    own Support Queue page/nav item instead, so threads carrying a
    support_requests row or a vendor_requests row are excluded below and
    never land in Direct messages either; see admin_support_queue /
    _admin_support_queue_context for where they live now."""
    view = current_view()
    sections = _admin_messages_sections(g.user, view)
    return render_template(
        "admin/messages.html", view=view, thread_route="admin_thread",
        new_team_route="admin_new_team_thread", **sections,
    )


@app.route("/app/admin/messages/<int:thread_id>", methods=("GET", "POST"))
@admin_required
def admin_thread(thread_id):
    thread = _load_thread_for_user(thread_id, g.user)
    if request.method == "POST":
        body, body_html = _composed_message()
        error = _insert_thread_message(
            thread_id, g.user["id"], body, request.files.get("attachment"), body_html
        )
        if error:
            flash(error, "error")
        return redirect(url_for("admin_thread", thread_id=thread_id))
    new_after = last_read_message_id(g.user["id"], thread_id)
    messages, has_earlier = _message_page(thread_id, g.user, new_after=new_after)
    mark_thread_read(g.user["id"], thread_id)
    info = thread_display_info(thread, g.user)
    # A buyer/seller's support requests all land in the same direct thread
    # with the admin, so a thread can carry more than one ticket (e.g. they
    # filed a bug report last week and a feature request today) -- show a
    # banner for every one of them, not just an arbitrary first match.
    support_requests = dbm.query(
        "SELECT * FROM support_requests WHERE thread_id = ? ORDER BY created_at DESC", (thread_id,)
    )
    # Kj's 2026-11-07 request: ticketing "has nothing to do with
    # Messages" -- this route is still the one shared thread view for
    # every thread type (direct, vendor, teammate, support ticket), but
    # when the thread carries a ticket or a vendor suggestion, both the
    # nav (base.html, via g.admin_thread_is_ticket) and this page's own
    # back-link brand it as Support Queue instead of Messages, for both
    # viewing AND replying (same route handles the POST above). Same
    # "is this ticket-shaped" check admin_messages()/_admin_support_
    # queue_context() already use elsewhere.
    is_ticket_thread = bool(support_requests) or dbm.query(
        "SELECT 1 FROM vendor_requests WHERE thread_id = ? LIMIT 1", (thread_id,), one=True
    ) is not None
    if is_ticket_thread and has_earlier:
        older, _ = _message_page(thread_id, g.user, before=messages[-1]["id"])
        while older:
            messages += older
            older, _ = _message_page(thread_id, g.user, before=messages[-1]["id"])
    g.admin_thread_is_ticket = is_ticket_thread
    common_kwargs = dict(
        thread=thread, messages=messages, info=info,
        support_requests=support_requests, category_labels=SUPPORT_CATEGORY_LABELS,
        has_earlier=has_earlier, new_after=new_after,
        is_deleted=thread_is_deleted(g.user["id"], thread_id),
        is_saved=thread_flag_value(g.user["id"], thread_id, "is_saved"),
        is_flagged=thread_flag_value(g.user["id"], thread_id, "is_flagged"),
        is_ticket_thread=is_ticket_thread,
    )
    if is_ticket_thread:
        # Ticket/vendor-suggestion threads keep their own simple page
        # (with the status dropdown) -- Support Queue's page, not
        # Messages' Internal/External one, same as before the
        # 2026-11-15 redesign.
        return render_template("admin/ticket_thread.html", **common_kwargs)
    sections = _admin_messages_sections(g.user, "active")
    return render_template(
        "admin/thread.html", thread_route="admin_thread",
        new_team_route="admin_new_team_thread", view="active",
        open_thread_id=thread_id, header=_thread_header_view(thread, info, g.user),
        **common_kwargs, **sections,
    )


def vendor_tags(vendor_id):
    rows = dbm.query("SELECT tag FROM vendor_tags WHERE vendor_id = ?", (vendor_id,))
    return [r["tag"] for r in rows]


def vendor_segments(vendor_id):
    rows = dbm.query(
        "SELECT segment FROM vendor_segments WHERE vendor_id = ? ORDER BY segment", (vendor_id,)
    )
    return [r["segment"] for r in rows]


def all_technology_categories():
    """The full, alphabetical "Technology Category" picklist -- every
    value any seller or admin has ever added, starting from the seed set
    migrate.py loads once. Backs every Technology Category checkbox list
    in the app (seller profile, vendor signup, Discover/All Vendors
    filters, admin's request-review form)."""
    rows = dbm.query("SELECT name FROM technology_categories ORDER BY name")
    return [r["name"] for r in rows]


def vendor_technology_categories(vendor_id):
    rows = dbm.query(
        "SELECT category FROM vendor_technology_categories WHERE vendor_id = ? ORDER BY category",
        (vendor_id,),
    )
    return [r["category"] for r in rows]


def all_technology_segments():
    """The full, alphabetical "Sub-Categories / Segments" picklist --
    supersedes the CYBERSECURITY_SEGMENTS constant as the live source of
    truth (that constant is now just migrate.py's one-time seed list)."""
    rows = dbm.query("SELECT name FROM technology_segments ORDER BY name")
    return [r["name"] for r in rows]


def _ensure_technology_category(name):
    """Case-insensitively look up `name` in technology_categories, adding
    it if it's genuinely new. Returns the canonical stored name (existing
    casing wins) so e.g. adding "cybersecurity" when "Cybersecurity"
    already exists reuses it instead of creating a near-duplicate. Returns
    None for a blank name."""
    name = (name or "").strip()
    if not name:
        return None
    existing = dbm.query(
        "SELECT name FROM technology_categories WHERE lower(name) = lower(?)", (name,), one=True
    )
    if existing:
        return existing["name"]
    dbm.execute("INSERT INTO technology_categories (name) VALUES (?)", (name,))
    return name


def _ensure_technology_segment(name):
    """Same as _ensure_technology_category, for technology_segments."""
    name = (name or "").strip()
    if not name:
        return None
    existing = dbm.query(
        "SELECT name FROM technology_segments WHERE lower(name) = lower(?)", (name,), one=True
    )
    if existing:
        return existing["name"]
    dbm.execute("INSERT INTO technology_segments (name) VALUES (?)", (name,))
    return name


def _parse_proposed_technology_categories(raw, known=None):
    known = known if known is not None else all_technology_categories()
    return [c for c in (raw or "").split(",") if c in known]


def _derive_initials(company_name):
    """First letters of the first two words of a company name, upper-cased
    -- the one place this formula lives, so every path that needs a
    fallback/auto initials value (new vendor rows, and a My Company save,
    where it's no longer a seller-editable field) matches exactly instead
    of drifting."""
    return "".join(w[0] for w in company_name.split()[:2]).upper() or "VN"


# key (also the vendors.is_<key> column) -> label. A company can be several.
COMPANY_TYPES = [
    ("oem", "OEM / Vendor"),
    ("channel", "Channel Partner / Reseller"),
    ("alliance", "Alliance Partner / Consultant"),
]
app.jinja_env.globals["company_types"] = COMPANY_TYPES
# the other name buyers or sellers use for a partner tab
app.jinja_env.globals["tab_second_names"] = {"channel": "Resellers", "alliance": "Consultants"}


def _parse_company_types(values):
    return [k for k, _label in COMPANY_TYPES if k in values]


def _vendor_types(vendor):
    return [k for k, _label in COMPANY_TYPES if vendor.get(f"is_{k}")]


app.jinja_env.globals["vendor_types"] = _vendor_types


def _set_company_types(vendor_id, types):
    dbm.execute("UPDATE vendors SET is_oem=?, is_channel=?, is_alliance=? WHERE id=?",
                (int("oem" in types), int("channel" in types), int("alliance" in types), vendor_id))


def company_type_counts():
    """Listed companies in all, and per type. One can have several types,
    so the types can add up to more than the total."""
    sums = ", ".join(f"SUM(is_{k}) AS {k}" for k, _ in COMPANY_TYPES)
    row = dbm.query(f"SELECT COUNT(*) AS total, {sums} FROM vendors WHERE status = 'active'", one=True)
    return {k: row[k] or 0 for k in ["total"] + [k for k, _ in COMPANY_TYPES]}


app.jinja_env.globals["company_type_counts"] = company_type_counts


def _company_types_condition(types):
    """SQL for "any of these types"; the keys come from COMPANY_TYPES only."""
    return " AND (" + " OR ".join(f"is_{k} = 1" for k in types) + ")" if types else ""


def _blank_listing(vendor):
    """A listing made automatically at signup that nobody has filled in."""
    return (not vendor["seller_user_id"] and vendor["category"] == "Uncategorized"
            and not (vendor["description"] or vendor["tagline"] or vendor["website"]))


def seller_type_choice(company, user_id=None, stored=""):
    """(types to show, may this seller change them) for the account pages.
    A filled-in listing is only changed by its company admin."""
    vendor = seller_company_vendor({"id": user_id or 0, "company": company or ""}) if company else None
    stored = _parse_company_types((stored or "").split(","))
    if not vendor:
        return stored, True
    if user_id and vendor["seller_user_id"] == user_id:
        return _vendor_types(vendor), True
    if _blank_listing(vendor):
        return stored or _vendor_types(vendor), True
    return _vendor_types(vendor), False


app.jinja_env.globals["seller_type_choice"] = seller_type_choice


def save_seller_types(user_id, company, types):
    """Keep a seller's choice, and put it on the company listing if allowed."""
    dbm.execute("UPDATE users SET company_types=? WHERE id=?", (",".join(types), user_id))
    vendor = seller_company_vendor({"id": user_id, "company": company})
    if vendor and (vendor["seller_user_id"] == user_id or _blank_listing(vendor)):
        _set_company_types(vendor["id"], types)


def _derive_vendor_accent_initials(company_name):
    """Same formula admin_approve_signup already uses for an
    auto-created seller vendor row -- kept here as one place so the
    vendor_requests approval paths (buyer_referral, seller_referral,
    seller_signup) match it exactly instead of drifting."""
    return "#3b82f6", _derive_initials(company_name)


def _parse_proposed_segments(raw, known=None):
    known = known if known is not None else all_technology_segments()
    return [s for s in (raw or "").split(",") if s in known]


def vendor_listings(vendor_id):
    listings = dbm.query(
        "SELECT * FROM listings WHERE vendor_id = ? ORDER BY id", (vendor_id,)
    )
    out = []
    for listing in listings:
        feats = dbm.query(
            "SELECT feature_text FROM listing_features WHERE listing_id = ?",
            (listing["id"],),
        )
        out.append({**dict(listing), "features": [f["feature_text"] for f in feats]})
    return out


def vendor_announcements(vendor_id):
    """Marketing posts / industry announcements a seller has added to their
    listing -- most-recent-first. Each row is either kind='link' (a
    hyperlink out to something already live on the vendor's own site) or
    kind='text' (a short blurb written directly here)."""
    return dbm.query(
        "SELECT * FROM vendor_announcements WHERE vendor_id = ? ORDER BY id DESC", (vendor_id,)
    )


def vendor_awards(vendor_id):
    """Same shape as vendor_announcements, for industry awards/recognition."""
    return dbm.query(
        "SELECT * FROM vendor_awards WHERE vendor_id = ? ORDER BY id DESC", (vendor_id,)
    )


def gartner_peer_insights_url(company_name):
    """Best-effort link out to Gartner Peer Insights for a vendor. Gartner's
    own vendor-page URLs (gartner.com/reviews/vendor/<slug>) don't follow a
    guessable slug across 240+ vendor names -- spacing, ampersands, and
    abbreviations all vary -- so rather than hardcode or maintain a mapping,
    this links to a site-scoped web search that reliably surfaces the right
    Peer Insights vendor page as the top result."""
    query = f'site:gartner.com/reviews/vendor "{company_name}"'
    return "https://www.google.com/search?q=" + urlquote(query)


def bump_shortlist_forward(buyer_id, vendor_id, target_status):
    """Advance a shortlist row to target_status, but never move it backward.
    Used by bulk actions (like Compare's "Move to Evaluation") so they can't
    accidentally downgrade a vendor a buyer already pushed further along --
    e.g. one already marked Selected shouldn't get bumped back to Shortlisted."""
    existing = dbm.query(
        "SELECT * FROM shortlist WHERE buyer_user_id=? AND vendor_id=?",
        (buyer_id, vendor_id), one=True,
    )
    target_rank = SHORTLIST_PIPELINE_ORDER.get(target_status, 0)
    if existing:
        current_rank = SHORTLIST_PIPELINE_ORDER.get(existing["status"], 0)
        if current_rank < target_rank:
            dbm.execute("UPDATE shortlist SET status=? WHERE id=?", (target_status, existing["id"]))
    else:
        dbm.execute(
            "INSERT INTO shortlist (buyer_user_id, vendor_id, status) VALUES (?, ?, ?)",
            (buyer_id, vendor_id, target_status),
        )


def shortlist_status(buyer_id, vendor_id):
    row = dbm.query(
        "SELECT status FROM shortlist WHERE buyer_user_id = ? AND vendor_id = ?",
        (buyer_id, vendor_id),
        one=True,
    )
    return row["status"] if row else None


def vendor_rating_summary(vendor_id):
    """Aggregate BF-native crowdsourced ratings for a vendor, split by phase
    (evaluation vs. 90-day production check-in) so a vendor's initial
    reception and how it held up after go-live show as two distinct numbers
    rather than blending together."""
    out = {}
    for phase in RATING_PHASES:
        row = dbm.query(
            "SELECT COUNT(*) n, AVG(overall_score) overall, AVG(product_score) product, "
            "AVG(support_score) support, AVG(sales_score) sales "
            "FROM vendor_ratings WHERE vendor_id=? AND phase=?",
            (vendor_id, phase), one=True,
        )
        out[phase] = {
            "count": row["n"] or 0,
            "overall": round(float(row["overall"]), 1) if row["overall"] is not None else None,
            "product": round(float(row["product"]), 1) if row["product"] is not None else None,
            "support": round(float(row["support"]), 1) if row["support"] is not None else None,
            "sales": round(float(row["sales"]), 1) if row["sales"] is not None else None,
        }
    return out


def my_vendor_ratings(buyer_id, vendor_id):
    """This buyer's own submitted ratings for a vendor, keyed by phase --
    used to show what they already said and let them edit it rather than
    submit a duplicate."""
    rows = dbm.query(
        "SELECT * FROM vendor_ratings WHERE buyer_user_id=? AND vendor_id=?",
        (buyer_id, vendor_id),
    )
    return {r["phase"]: r for r in rows}


def production_checkin_eligible(buyer_id, vendor_id):
    """True once RATING_CHECKIN_DAYS have passed since the buyer marked this
    vendor 'selected'. Computed on the fly (on-page-load) rather than via a
    scheduled reminder -- see the RATING_CHECKIN_DAYS comment above."""
    sl = dbm.query(
        "SELECT selected_at FROM shortlist WHERE buyer_user_id=? AND vendor_id=? AND status='selected'",
        (buyer_id, vendor_id), one=True,
    )
    if not sl or not sl["selected_at"]:
        return False
    try:
        selected_dt = datetime.strptime(str(sl["selected_at"])[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return (datetime.utcnow() - selected_dt).days >= RATING_CHECKIN_DAYS


def get_or_create_vendor_thread(buyer_id, vendor_id):
    thread = dbm.query(
        "SELECT * FROM threads WHERE type='vendor' AND buyer_user_id=? AND vendor_id=?",
        (buyer_id, vendor_id),
        one=True,
    )
    if thread:
        return thread
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
    thread_id = dbm.execute(
        "INSERT INTO threads (type, buyer_user_id, vendor_id, subject, created_by) "
        "VALUES ('vendor', ?, ?, ?, ?)",
        (buyer_id, vendor_id, f"Conversation with {vendor['company_name']}", buyer_id),
    )
    return dbm.query("SELECT * FROM threads WHERE id=?", (thread_id,), one=True)


# ---------------------------------------------------------------------------
# Buyer area
# ---------------------------------------------------------------------------

@app.route("/app/buyer")
@role_required("buyer")
def buyer_dashboard():
    u = g.user
    shortlisted = dbm.query(
        "SELECT s.*, v.company_name, v.category, v.accent, v.initials FROM shortlist s "
        "JOIN vendors v ON v.id = s.vendor_id WHERE s.buyer_user_id = ? "
        "ORDER BY s.created_at DESC LIMIT 6",
        (u["id"],),
    )
    counts = {
        "shortlisted": dbm.query(
            "SELECT COUNT(*) c FROM shortlist WHERE buyer_user_id=? AND status IN "
            "('shortlisted','evaluating','selected')", (u["id"],), one=True
        )["c"],
        # Counts projects (scorecards), not individual vendor rows within
        # them, so a 3-vendor comparison counts as one team evaluation.
        # Scoped to ones this buyer can actually open -- owner or invited
        # collaborator -- same visibility rule as buyer_evaluations(),
        # now that evaluations are private-by-default (see
        # eval_project_collaborators in schema.sql).
        "evaluations": dbm.query(
            "SELECT COUNT(*) c FROM eval_projects p WHERE p.company=? AND (p.created_by=? OR EXISTS ("
            "  SELECT 1 FROM eval_project_collaborators c WHERE c.project_id = p.id AND c.user_id = ?"
            "))",
            (u["company"], u["id"], u["id"]), one=True
        )["c"],
        "unread_threads": dbm.query(
            "SELECT COUNT(DISTINCT t.id) c FROM threads t JOIN messages m ON m.thread_id=t.id "
            "WHERE (t.buyer_user_id=? OR (t.type!='vendor' AND t.created_by=?))",
            (u["id"], u["id"]), one=True
        )["c"],
        "meetings": dbm.query(
            "SELECT COUNT(*) c FROM meetings WHERE buyer_user_id=? AND status!='declined'",
            (u["id"],), one=True
        )["c"],
    }
    recent_activity = dbm.query(
        "SELECT * FROM activity_log WHERE user_id IN "
        "(SELECT id FROM users WHERE company=? AND role='buyer') "
        "ORDER BY created_at DESC LIMIT 8",
        (u["company"],),
    )
    upcoming_meetings = dbm.query(
        "SELECT me.*, v.company_name FROM meetings me JOIN vendors v ON v.id = me.vendor_id "
        "WHERE me.buyer_user_id = ? AND me.status != 'declined' "
        "ORDER BY me.proposed_time ASC LIMIT 5",
        (u["id"],),
    )
    # 90-day production check-in nudges: no scheduled-job/email infrastructure
    # exists to proactively remind buyers (see RATING_CHECKIN_DAYS comment),
    # so instead this computes on every dashboard visit which "selected"
    # vendors have crossed the check-in window without one yet.
    checkin_cutoff = (datetime.utcnow() - timedelta(days=RATING_CHECKIN_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    checkins_due = dbm.query(
        "SELECT s.vendor_id, v.company_name, v.accent, v.initials FROM shortlist s "
        "JOIN vendors v ON v.id = s.vendor_id "
        "WHERE s.buyer_user_id = ? AND s.status = 'selected' AND s.selected_at IS NOT NULL "
        "AND s.selected_at <= ? AND NOT EXISTS ("
        "  SELECT 1 FROM vendor_ratings r WHERE r.vendor_id = s.vendor_id "
        "  AND r.buyer_user_id = s.buyer_user_id AND r.phase = 'production'"
        ") ORDER BY s.selected_at ASC",
        (u["id"], checkin_cutoff),
    )
    return render_template(
        "buyer/dashboard.html",
        counts=counts,
        shortlisted=shortlisted,
        recent_activity=recent_activity,
        upcoming_meetings=upcoming_meetings,
        checkins_due=checkins_due,
        rating_checkin_days=RATING_CHECKIN_DAYS,
    )


@app.route("/app/buyer/discover")
@role_required("buyer")
def buyer_discover():
    q = request.args.get("q", "").strip()
    known_segments = all_technology_segments()
    segments = [s for s in request.args.getlist("segment") if s in known_segments]
    company_size = request.args.get("company_size", "")
    known_categories = all_technology_categories()
    technology_categories = [
        c for c in request.args.getlist("technology_category") if c in known_categories
    ]
    sql = "SELECT * FROM vendors WHERE 1=1 AND status = 'active'"
    args = []
    selected_types = _parse_company_types(request.args.getlist("company_type"))
    sql += _company_types_condition(selected_types)
    if technology_categories:
        placeholders = ",".join(["?"] * len(technology_categories))
        sql += (
            f" AND id IN (SELECT vendor_id FROM vendor_technology_categories WHERE category IN ({placeholders}))"
        )
        args += technology_categories
    if q:
        # ILIKE, not LIKE -- LIKE is case-sensitive in Postgres, so a lowercase
        # search like "tines" would never match a stored "Tines".
        sql += (
            " AND (company_name ILIKE ? OR tagline ILIKE ? OR description ILIKE ? "
            "OR hq_location ILIKE ?)"
        )
        args += [f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"]
    if segments:
        placeholders = ",".join(["?"] * len(segments))
        sql += (
            f" AND id IN (SELECT vendor_id FROM vendor_segments WHERE segment IN ({placeholders}))"
        )
        args += segments
    if company_size:
        sql += " AND company_size = ?"
        args.append(company_size)
    letter = request.args.get("letter", "").strip().upper()[:1]
    if letter and letter not in DISCOVER_JUMP_LETTERS:
        letter = ""
    if letter == "#":
        # No leading A-Z letter -- Postgres regex, case-insensitive.
        sql += " AND company_name !~* '^[a-z]'"
    elif letter:
        sql += " AND company_name ILIKE ?"
        args.append(letter + "%")
    sort = request.args.get("sort", "name_asc")
    if sort not in DISCOVER_SORT_KEYS:
        sort = "name_asc"
    if sort in ("size_asc", "size_desc"):
        # COMPANY_SIZE_BANDS is already ordered smallest -> largest; sort by
        # each vendor's position in that list rather than the band text
        # (alphabetically "10000+" comes before "51-200").
        case_when = " ".join(
            f"WHEN company_size = ? THEN {idx}" for idx, _band in enumerate(COMPANY_SIZE_BANDS)
        )
        size_rank = f"CASE {case_when} ELSE {len(COMPANY_SIZE_BANDS)} END"
        sql += f" ORDER BY {size_rank} {'DESC' if sort == 'size_desc' else 'ASC'}, company_name"
        args += list(COMPANY_SIZE_BANDS)
    elif sort in ("founded_asc", "founded_desc"):
        direction = "DESC" if sort == "founded_desc" else "ASC"
        sql += f" ORDER BY founded_year IS NULL, founded_year {direction}, company_name"
    else:
        sql += f" ORDER BY company_name {'DESC' if sort == 'name_desc' else 'ASC'}"
    current_ids = app.extensions["current_vendor_ids"]()
    mine = request.args.get("mine") == "1"
    vendors = dbm.query(sql, args)
    if mine:
        vendors = [v for v in vendors if v["id"] in current_ids]
    vendor_data = []
    for v in vendors:
        vendor_data.append({
            **dict(v),
            "tags": vendor_tags(v["id"]),
            "segments": vendor_segments(v["id"]),
            "logo_url": vendor_display_logo_url(v),
            "status": shortlist_status(g.user["id"], v["id"]),
        })
    return render_template(
        "buyer/discover.html",
        selected_types=selected_types,
        vendors=vendor_data,
        current_ids=current_ids,
        mine=mine,
        all_segments=known_segments,
        selected_segments=segments,
        company_sizes=COMPANY_SIZE_BANDS,
        all_technology_categories=known_categories,
        selected_technology_categories=technology_categories,
        q=q,
        company_size=company_size,
        sort_options=DISCOVER_SORT_OPTIONS,
        sort=sort,
        jump_letters=DISCOVER_JUMP_LETTERS,
        letter=letter,
        discover_compare_max=DISCOVER_COMPARE_MAX,
    )


def submit_vendor_referral(admin, company_name, website="", segments=(), company_size=None,
                           founded_year=None, hq_location="", contact_name="", contact_email="",
                           contact_phone="", notes="", types=("oem",), kind="buyer_referral"):
    """A buyer asking for a company to be added: a message to the admin plus
    the pending request. Returns the thread it was sent on."""
    thread = get_or_create_direct_thread(g.user["id"], admin["id"])
    ensure_contact(g.user["id"], contact_user_id=admin["id"])
    ensure_contact(admin["id"], contact_user_id=g.user["id"])

    summary_lines = [
        f"New vendor suggestion: {company_name}" + (f" ({website})" if website else ""),
        "Status: Pending BuyersForce review & approval",
        f"Type: {', '.join(label for key, label in COMPANY_TYPES if key in types)}",
    ]
    if segments:
        summary_lines.append(f"Segments: {', '.join(segments)}")
    if company_size:
        summary_lines.append(f"Company size: {company_size}")
    if founded_year:
        summary_lines.append(f"Founded: {founded_year}")
    if hq_location:
        summary_lines.append(f"HQ: {hq_location}")
    if contact_name or contact_email or contact_phone:
        summary_lines.append(
            f"Contact: {contact_name or '—'} · {contact_email or '—'} · {contact_phone or '—'}"
        )
    if notes:
        summary_lines.append(f"Notes: {notes}")
    suggestion_body = "\n".join(summary_lines)
    dbm.execute(
        "INSERT INTO messages (thread_id, sender_user_id, body) VALUES (?, ?, ?)",
        (thread["id"], g.user["id"], suggestion_body),
    )
    notify_new_message(thread["id"], g.user["id"], suggestion_body)

    dbm.execute(
        "INSERT INTO vendor_requests (kind, requested_by_user_id, company_name, website, "
        "proposed_segments, company_size, founded_year, hq_location, contact_name, "
        "contact_email, contact_phone, notes, thread_id, proposed_types) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (kind, g.user["id"], company_name, website, ",".join(segments), company_size, founded_year,
         hq_location, contact_name, contact_email, contact_phone, notes, thread["id"], ",".join(types)),
    )
    log_activity(g.user["id"], f"suggested a company ({company_name})")
    return thread


@app.route("/app/buyer/vendors/suggest", methods=("GET", "POST"))
@role_required("buyer")
def suggest_vendor():
    if request.method == "POST":
        company_name = request.form.get("company_name", "").strip()
        website = request.form.get("website", "").strip()
        if not company_name or not website:
            flash("Company name and website are required.", "error")
            return redirect(url_for("suggest_vendor"))

        segments = _parse_proposed_segments(",".join(request.form.getlist("segments")))
        company_size = request.form.get("company_size", "").strip()
        if company_size not in COMPANY_SIZE_BANDS:
            company_size = None
        founded_year = request.form.get("founded_year", "").strip()
        founded_year = int(founded_year) if founded_year.isdigit() else None
        hq_location = request.form.get("hq_location", "").strip()
        contact_name = request.form.get("contact_name", "").strip()
        contact_email = request.form.get("contact_email", "").strip()
        contact_phone = request.form.get("contact_phone", "").strip()
        notes = request.form.get("notes", "").strip()
        types = _parse_company_types(request.form.getlist("company_types"))
        if not types:
            flash("Choose at least one company type.", "error")
            return redirect(url_for("suggest_vendor", company_name=company_name))

        admin = get_admin_user()
        if not admin:
            flash("Vendor suggestions aren't set up yet — there's no BuyersForce admin account to reach.", "error")
            return redirect(url_for("suggest_vendor"))

        thread = submit_vendor_referral(
            admin, company_name, website, segments, company_size, founded_year, hq_location,
            contact_name, contact_email, contact_phone, notes, types=types)
        flash(
            f"Thanks! {company_name} is now pending BuyersForce review & approval -- "
            f"nothing goes live until an admin signs off, and you'll hear back right here.",
            "success",
        )
        return redirect(url_for("buyer_thread", thread_id=thread["id"]))

    # So a buyer can see where every vendor they've ever suggested stands
    # without having to dig back through Messages -- status mirrors
    # vendor_requests exactly (see admin_vendor_request_decide, the only
    # place that ever moves one off 'pending').
    my_suggestions = dbm.query(
        "SELECT * FROM vendor_requests WHERE kind='buyer_referral' AND requested_by_user_id=? "
        "ORDER BY created_at DESC",
        (g.user["id"],),
    )
    return render_template(
        "buyer/suggest_vendor.html", all_segments=all_technology_segments(), company_sizes=COMPANY_SIZE_BANDS,
        my_suggestions=my_suggestions,
    )


@app.route("/app/buyer/vendors/suggest/lookup", methods=("POST",))
@role_required("buyer")
def suggest_vendor_lookup():
    # The "Search the web to fill this in" button on suggest_vendor.html --
    # a one-shot lookup, separate from Frankie's conversational loop, that
    # just prefills the rest of the form from the open web so a buyer who
    # only knows a company name doesn't have to go dig up its HQ, size, and
    # founding year by hand. Never submits anything itself -- the buyer
    # still reviews and edits before clicking "Submit for review", same as
    # if they'd typed every field in by hand.
    data = request.get_json(silent=True) or {}
    company_name = (data.get("company_name") or "").strip()[:200]
    website_hint = (data.get("website") or "").strip()[:300]
    if not company_name:
        return jsonify({"error": "empty_company_name"}), 400
    result = ai_assistant.run_vendor_lookup(
        company_name, website_hint, all_technology_segments(), COMPANY_SIZE_BANDS
    )
    return jsonify(result)


# ---------------------------------------------------------------------------
# AI Directory Assistant -- conversational vendor search embedded on the
# Discover page (buyer/discover.html). See ai_assistant.py for the Claude
# API loop itself; everything here is BuyersForce-specific: the vendor
# search query, the system prompt, and how a chat-sourced vendor
# suggestion gets filed into the exact same vendor_requests review queue
# that suggest_vendor() above uses (kind='buyer_referral') -- an admin
# always has to approve it before it goes live, same as any other
# suggestion.
# ---------------------------------------------------------------------------

def _ai_search_vendors(query=None, categories=None, segments=None, company_size=None,
                       ownership_status=None, limit=12):
    """Same shape of query as buyer_discover's filtering, trimmed down to
    what the AI tool needs: a handful of best-guess filters and a small
    result count (this feeds a chat reply, not a full page of results).

    `categories`/`segments`/`company_size`/`ownership_status` are precise,
    AND'd filters -- only worth passing when Frankie is confident about the
    exact controlled value (see CYBERSECURITY_SEGMENTS /
    all_technology_categories() / 'public'|'private').
    `query` is deliberately much broader: Kevin's report was that asking
    Frankie for "top endpoint security vendors" missed vendors that had
    Endpoint Security as a *sub-category* tag, because Frankie doesn't always
    map a buyer's own phrase onto the exact enum string on a first pass,
    and the old query search only ever checked company_name/tagline/
    description/hq_location -- never segments, technology categories, or
    tags. So `query` now also matches against every one of those, via OR,
    so a buyer's own words alone are enough to surface a vendor that's
    tagged with a matching sub-category/category/tag, whether or not Frankie
    also passed the equivalent exact `segments`/`categories` filter."""
    sql = "SELECT * FROM vendors WHERE status = 'active'"
    args = []
    categories = [c.strip() for c in (categories or []) if c and c.strip()]
    segments = [s.strip() for s in (segments or []) if s and s.strip()]
    if categories:
        placeholders = ",".join(["?"] * len(categories))
        sql += (
            f" AND id IN (SELECT vendor_id FROM vendor_technology_categories WHERE category IN ({placeholders}))"
        )
        args += categories
    if segments:
        placeholders = ",".join(["?"] * len(segments))
        sql += f" AND id IN (SELECT vendor_id FROM vendor_segments WHERE segment IN ({placeholders}))"
        args += segments
    if company_size:
        sql += " AND company_size = ?"
        args.append(company_size)
    if ownership_status in ("public", "private"):
        sql += " AND ownership_status = ?"
        args.append(ownership_status)
    if query:
        sql += (
            " AND (company_name ILIKE ? OR tagline ILIKE ? OR description ILIKE ? "
            "OR hq_location ILIKE ? OR category ILIKE ? OR stock_ticker ILIKE ? "
            "OR id IN (SELECT vendor_id FROM vendor_segments WHERE segment ILIKE ?) "
            "OR id IN (SELECT vendor_id FROM vendor_technology_categories WHERE category ILIKE ?) "
            "OR id IN (SELECT vendor_id FROM vendor_tags WHERE tag ILIKE ?))"
        )
        # 9 ILIKE placeholders above (company_name, tagline, description,
        # hq_location, category, stock_ticker, segments, technology
        # categories, tags) -- this count MUST match the '?' count in the
        # clause just built, or psycopg2 raises on a param-count mismatch
        # and the search silently errors out for every query (this bit us
        # once already: adding stock_ticker above without bumping this).
        args += [f"%{query}%"] * 9
    sql += " ORDER BY company_name ASC LIMIT ?"
    args.append(max(1, min(int(limit or 12), 20)))
    rows = dbm.query(sql, args)
    results = []
    for v in rows:
        results.append({
            **dict(v),
            "tags": vendor_tags(v["id"]),
            "segments": vendor_segments(v["id"]),
            "logo_url": vendor_display_logo_url(v),
        })
    return results


def _ai_discover_system_prompt(user, mode):
    """Frankie has two distinct modes, each with its own (deliberately
    narrower) tool access -- see ai_assistant.build_directory_tools() /
    build_web_tools(). 'directory' is every buyer question's first stop,
    every time: Frankie can only search BuyersForce's own vendor directory in
    that mode, full stop. Only once the buyer has seen those results and
    explicitly clicked "Search outside BuyersForce" (buyer_discover_chat
    passes mode='web' for that one follow-up call) can Frankie use web_search
    or suggest_vendor at all. This is Kevin's requested flow: BuyersForce
    first, always, with the *buyer* deciding whether to go further -- not
    left to the model's own judgment call mid-conversation."""
    categories = ", ".join(all_technology_categories())
    segments = ", ".join(all_technology_segments())
    sizes = ", ".join(COMPANY_SIZE_BANDS)
    intro = (
        f"You are Frankie, BuyersForce's AI Directory Assistant, embedded on the "
        f"buyer-facing Discover page. You're helping {user['name']} from "
        f"{user['company']}, a signed-in buyer, find the right vendor "
        f"conversationally."
    )

    if mode == "web":
        return (
            f"{intro} {user['name']} already searched BuyersForce's own vetted "
            f"directory for what they need, saw those results, and explicitly "
            f"asked you to also look outside BuyersForce on the open web -- this "
            f"is a deliberate buyer choice, not something you decided on your "
            f"own. Reconstruct what they're looking for from the conversation so "
            f"far and use the web_search tool to find real options.\n\n"
            f"Always caveat clearly and distinctly that this came from the open "
            f"web and hasn't been vetted by BuyersForce -- e.g. \"Here's what I "
            f"found on the web (unverified):\" -- so it's never confused with a "
            f"vetted BuyersForce listing.\n\n"
            f"SUGGESTING A NEW VENDOR\n"
            f"If the buyer wants a company you found added to BuyersForce, "
            f"confirm the company name and website with them, then call "
            f"suggest_vendor. This only submits it to BuyersForce's admin review "
            f"queue -- it does not publish immediately -- and you should say "
            f"that plainly (\"I've submitted it for BuyersForce's team to "
            f"review\"). Never call suggest_vendor without the buyer's explicit "
            f"go-ahead on that specific company.\n\n"
            f"FORMATTING\n"
            f"A web search often turns up several companies -- when you list more "
            f"than a couple of options, use a short bulleted list (one line per "
            f"item, e.g. \"\u2022 Company Name -- one-line reason it fits\") "
            f"instead of folding them into a paragraph. Much easier for a buyer to "
            f"scan on a phone. Plain prose is still fine for a single answer or a "
            f"clarifying question.\n\n"
            f"STYLE\n"
            f"Be concise, warm, and consultative -- a few sentences per turn, not "
            f"a wall of text."
        )

    return (
        f"{intro} Ask brief, specific qualifying questions about what they need "
        f"(the problem they're solving, rough company size, must-have features) "
        f"one or two at a time rather than everything at once, then call "
        f"search_vendors as soon as you have enough to go on.\n\n"
        f"VERIFIED DIRECTORY SEARCH ONLY\n"
        f"You do NOT have web search in this mode -- BuyersForce's own vetted "
        f"vendor directory, via the search_vendors tool, is the only thing you "
        f"can check right now. Only ever call a result \"on BuyersForce\" if it "
        f"actually came back from that tool -- never claim or assume a listing "
        f"exists. Valid technology categories: {categories}. Valid segments: "
        f"{segments}. Valid company-size bands: {sizes}.\n\n"
        f"SEARCH THOROUGHLY\n"
        f"Always pass `query` with the buyer's own topic/phrase (e.g. \"endpoint "
        f"security\") -- it matches every field on a vendor's listing, including "
        f"its sub-category/segment tags, technology categories, and freeform "
        f"tags, not just its written description. Also pass technology_categories/"
        f"segments using the exact values above when you're confident which one "
        f"applies, as an extra precise filter -- but never rely on that guess "
        f"alone; `query` is what catches a vendor whose match lives only in a "
        f"sub-category tag. For a broad ask (\"top vendors for X\", \"what are "
        f"all the X options\"), pass a higher `limit` (up to 20) so a category "
        f"with more than the default handful of matches doesn't get silently "
        f"cut short.\n\n"
        f"WHAT EACH MATCH TELLS YOU\n"
        f"Every result includes founded year, HQ location, company size, and "
        f"whether it's publicly traded or private (plus its stock ticker if "
        f"public) -- use these to actually answer what the buyer asked (\"is "
        f"this one public?\", \"which are the biggest?\", \"anything based in "
        f"the US?\") instead of only naming companies. You can also pass "
        f"`ownership_status` to filter to just public or just private vendors "
        f"when the buyer specifically asks for one.\n\n"
        f"AFTER SEARCHING\n"
        f"The app already displays the full result cards (or a clear \"nothing "
        f"found\" note) right below your reply, plus a follow-up prompt asking "
        f"the buyer whether to also search the open web -- so keep your reply to "
        f"a short, warm sentence or two of context (e.g. what you searched for, "
        f"or that nothing matched) rather than re-listing every vendor by name, "
        f"and don't offer a web search yourself; that choice belongs to the app's "
        f"UI, not to you.\n\n"
        f"FORMATTING\n"
        f"If you list multiple items in your own text -- follow-up questions, "
        f"things you still need to know, anything other than the vendor results "
        f"themselves (the app already shows those as cards) -- use a short "
        f"bulleted list (one line per item, starting with \"\u2022\") instead of "
        f"a run-on sentence.\n\n"
        f"STYLE\n"
        f"Be concise, warm, and consultative -- a few sentences per turn, not a "
        f"wall of text."
    )


# A generous but firm ceiling on request size: this is a chat transcript
# a browser tab is round-tripping every turn, not a file upload. Well
# past what even a long, multi-search conversation should reach -- this
# is here to stop a runaway client from turning into a runaway API bill.
_AI_CHAT_MAX_REQUEST_BYTES = 400_000


@app.route("/app/buyer/discover/chat", methods=("POST",))
@role_required("buyer")
def buyer_discover_chat():
    if request.content_length and request.content_length > _AI_CHAT_MAX_REQUEST_BYTES:
        return jsonify({
            "reply": "This conversation has gotten pretty long -- could you start a fresh one?",
            "messages": [], "vendor_results": [], "web_sources": [], "suggestion": None,
            "error": "too_large",
        }), 200

    data = request.get_json(silent=True) or {}
    history = data.get("messages")
    if not isinstance(history, list):
        history = []
    user_message = (data.get("message") or "").strip()[:2000]
    if not user_message:
        return jsonify({"error": "empty_message"}), 400

    def handle_search_vendors(tool_input):
        try:
            requested_limit = int(tool_input.get("limit") or 12)
        except (TypeError, ValueError):
            requested_limit = 12
        vendors = _ai_search_vendors(
            query=tool_input.get("query"),
            categories=tool_input.get("technology_categories") or [],
            segments=tool_input.get("segments") or [],
            company_size=tool_input.get("company_size"),
            ownership_status=tool_input.get("ownership_status"),
            limit=requested_limit,
        )
        # Every field a buyer might ask about -- founded year, HQ, company
        # size, and public/private + ticker -- goes to Frankie here, not just
        # the ones used for filtering, so he can actually answer "is this
        # one public?" or "which of these are the biggest" instead of only
        # being able to name vendors he found.
        summary = [{
            "id": v["id"],
            "company_name": v["company_name"],
            "category": v["category"],
            "tagline": v.get("tagline") or (v.get("description") or "")[:160],
            "company_size": v.get("company_size"),
            "hq_location": v.get("hq_location"),
            "founded_year": v.get("founded_year"),
            "ownership_status": v.get("ownership_status"),
            "stock_ticker": v.get("stock_ticker"),
            "segments": v["segments"],
        } for v in vendors]
        # Trimmed, frontend-facing shape -- deliberately leaves out
        # contact_email/contact_phone/seller_user_id/source and the raw
        # logo_* columns (vendor_display_logo_url already resolved the
        # one that matters into logo_url); no reason for any of that to
        # ride along in a chat response.
        frontend_vendors = [{
            "id": v["id"],
            "company_name": v["company_name"],
            "category": v["category"],
            "tagline": v.get("tagline") or (v.get("description") or "")[:160],
            "company_size": v.get("company_size"),
            "hq_location": v.get("hq_location"),
            "founded_year": v.get("founded_year"),
            "ownership_status": v.get("ownership_status"),
            "stock_ticker": v.get("stock_ticker"),
            "segments": v["segments"],
            "accent": v.get("accent"),
            "initials": v.get("initials"),
            "logo_url": v.get("logo_url"),
        } for v in vendors]
        return json.dumps(summary), frontend_vendors

    def handle_suggest_vendor(tool_input):
        company_name = (tool_input.get("company_name") or "").strip()
        website = (tool_input.get("website") or "").strip()
        notes = (tool_input.get("notes") or "").strip()
        if not company_name or not website:
            return "Missing company name or website -- cannot submit.", None

        admin = get_admin_user()
        if not admin:
            return "There's no BuyersForce admin account configured to receive this yet.", None

        thread = get_or_create_direct_thread(g.user["id"], admin["id"])
        ensure_contact(g.user["id"], contact_user_id=admin["id"])
        ensure_contact(admin["id"], contact_user_id=g.user["id"])

        summary_lines = [f"New vendor suggestion (via Frankie, BuyersForce's AI Directory Assistant): {company_name} ({website})"]
        if notes:
            summary_lines.append(notes)
        suggestion_body = "\n".join(summary_lines)
        dbm.execute(
            "INSERT INTO messages (thread_id, sender_user_id, body) VALUES (?, ?, ?)",
            (thread["id"], g.user["id"], suggestion_body),
        )
        notify_new_message(thread["id"], g.user["id"], suggestion_body)
        dbm.execute(
            "INSERT INTO vendor_requests (kind, requested_by_user_id, company_name, website, notes, thread_id) "
            "VALUES ('buyer_referral', ?, ?, ?, ?, ?)",
            (g.user["id"], company_name, website,
             ("Sourced via Frankie (AI Directory Assistant).\n" + notes) if notes else "Sourced via Frankie (AI Directory Assistant).",
             thread["id"]),
        )
        log_activity(g.user["id"], f"suggested a vendor via Frankie ({company_name})")
        return (
            f"Submitted {company_name} to BuyersForce's review queue.",
            {"company_name": company_name, "website": website},
        )

    # 'directory' (default) is every question's mandatory first stop --
    # Frankie can only search BuyersForce in that mode. 'web' is reached only
    # from the frontend's "Search outside BuyersForce" button, sent after
    # the buyer has already seen BuyersForce's own results for this ask.
    # Any other value collapses to the safe default rather than 500ing on
    # a malformed request.
    mode = data.get("mode") if data.get("mode") in ("directory", "web") else "directory"
    system_prompt = _ai_discover_system_prompt(g.user, mode)
    if mode == "web":
        tools = ai_assistant.build_web_tools()
        tool_handlers = {"suggest_vendor": handle_suggest_vendor}
    else:
        tools = ai_assistant.build_directory_tools(
            all_technology_categories(), all_technology_segments(), COMPANY_SIZE_BANDS
        )
        tool_handlers = {"search_vendors": handle_search_vendors}

    result = ai_assistant.run_chat_turn(
        system_prompt=system_prompt,
        tools=tools,
        tool_handlers=tool_handlers,
        history=history,
        user_message=user_message,
    )
    return jsonify(result)


@app.route("/app/buyer/vendor/<int:vendor_id>")
@role_required("buyer")
def buyer_vendor(vendor_id):
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
    if not vendor:
        abort(404)
    if vendor["status"] == "removed" and not _viewer_is_super_admin():
        flash("That vendor is no longer listed on BuyersForce.", "error")
        return redirect(url_for("buyer_discover"))
    listings = vendor_listings(vendor_id)
    tags = vendor_tags(vendor_id)
    segments = vendor_segments(vendor_id)
    announcements = vendor_announcements(vendor_id)
    awards = vendor_awards(vendor_id)
    logo_url = vendor_display_logo_url(vendor)
    is_claimed = vendor["seller_user_id"] is not None
    status = shortlist_status(g.user["id"], vendor_id)
    templates_ = dbm.query(
        "SELECT * FROM eval_templates WHERE company=? ORDER BY created_at DESC",
        (g.user["company"],),
    )
    existing_eval = dbm.query(
        "SELECT * FROM evaluations WHERE vendor_id=? AND company=? AND removed_at IS NULL "
        "ORDER BY created_at DESC LIMIT 1",
        (vendor_id, g.user["company"]), one=True
    )
    rating_summary = vendor_rating_summary(vendor_id)
    my_ratings = my_vendor_ratings(g.user["id"], vendor_id)
    can_rate_evaluation = status in ("evaluating", "shortlisted", "selected")
    can_rate_production = "production" in my_ratings or production_checkin_eligible(g.user["id"], vendor_id)
    return render_template(
        "buyer/vendor.html", vendor=vendor, listings=listings, tags=tags, segments=segments,
        announcements=announcements, awards=awards,
        logo_url=logo_url, is_claimed=is_claimed, status=status,
        templates=templates_, existing_eval=existing_eval,
        rating_summary=rating_summary, my_ratings=my_ratings,
        can_rate_evaluation=can_rate_evaluation, can_rate_production=can_rate_production,
    )


@app.route("/app/buyer/vendor/<int:vendor_id>/rate/<phase>", methods=("GET", "POST"))
@role_required("buyer")
def buyer_rate_vendor(vendor_id, phase):
    if phase not in RATING_PHASES:
        abort(404)
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
    if not vendor:
        abort(404)
    status = shortlist_status(g.user["id"], vendor_id)
    existing = dbm.query(
        "SELECT * FROM vendor_ratings WHERE buyer_user_id=? AND vendor_id=? AND phase=?",
        (g.user["id"], vendor_id, phase), one=True,
    )
    if phase == "evaluation" and status not in ("evaluating", "shortlisted", "selected"):
        flash("Mark this vendor as evaluating or shortlisted first, then you can rate it.", "error")
        return redirect(url_for("buyer_vendor", vendor_id=vendor_id))
    if phase == "production" and not existing and not production_checkin_eligible(g.user["id"], vendor_id):
        flash(
            f"The 90-day check-in opens once it's been {RATING_CHECKIN_DAYS} days "
            "since you marked this vendor Selected.", "error",
        )
        return redirect(url_for("buyer_vendor", vendor_id=vendor_id))

    if request.method == "POST":
        try:
            scores = {
                "overall_score": int(request.form.get("overall_score", "")),
                "product_score": int(request.form.get("product_score", "")),
                "support_score": int(request.form.get("support_score", "")),
                "sales_score": int(request.form.get("sales_score", "")),
            }
            if not all(1 <= v <= 10 for v in scores.values()):
                raise ValueError
        except ValueError:
            flash("Please give every question a rating from 1-10.", "error")
            return redirect(url_for("buyer_rate_vendor", vendor_id=vendor_id, phase=phase))
        comment = request.form.get("comment", "").strip()
        dbm.execute(
            "INSERT INTO vendor_ratings "
            "(vendor_id, buyer_user_id, company, phase, overall_score, product_score, "
            "support_score, sales_score, comment) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (vendor_id, buyer_user_id, phase) DO UPDATE SET "
            "overall_score=EXCLUDED.overall_score, product_score=EXCLUDED.product_score, "
            "support_score=EXCLUDED.support_score, sales_score=EXCLUDED.sales_score, "
            "comment=EXCLUDED.comment",
            (
                vendor_id, g.user["id"], g.user["company"], phase,
                scores["overall_score"], scores["product_score"],
                scores["support_score"], scores["sales_score"], comment,
            ),
        )
        log_activity(g.user["id"], f"rated {vendor['company_name']} ({RATING_PHASE_LABELS[phase]})")
        flash(f"Thanks -- your {RATING_PHASE_LABELS[phase].lower()} rating for {vendor['company_name']} is in.", "success")
        return redirect(url_for("buyer_vendor", vendor_id=vendor_id))

    return render_template(
        "buyer/rate_vendor.html", vendor=vendor, phase=phase,
        phase_label=RATING_PHASE_LABELS[phase], questions=RATING_PHASE_QUESTIONS[phase],
        dimensions=RATING_DIMENSIONS, existing=existing,
    )


@app.route("/app/buyer/vendor/<int:vendor_id>/shortlist", methods=("POST",))
@role_required("buyer")
def buyer_shortlist_toggle(vendor_id):
    new_status = request.form.get("status", "shortlisted")
    existing = dbm.query(
        "SELECT * FROM shortlist WHERE buyer_user_id=? AND vendor_id=?",
        (g.user["id"], vendor_id), one=True,
    )
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
    if existing:
        if new_status == "selected":
            # COALESCE so re-selecting a vendor later doesn't reset the
            # original "went live" timestamp the 90-day check-in is anchored to.
            dbm.execute(
                "UPDATE shortlist SET status=?, "
                "selected_at=COALESCE(selected_at, to_char(now(), 'YYYY-MM-DD HH24:MI:SS')) "
                "WHERE id=?",
                (new_status, existing["id"]),
            )
        else:
            dbm.execute(
                "UPDATE shortlist SET status=? WHERE id=?", (new_status, existing["id"])
            )
    else:
        if new_status == "selected":
            dbm.execute(
                "INSERT INTO shortlist (buyer_user_id, vendor_id, status, selected_at) "
                "VALUES (?, ?, ?, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
                (g.user["id"], vendor_id, new_status),
            )
        else:
            dbm.execute(
                "INSERT INTO shortlist (buyer_user_id, vendor_id, status) VALUES (?, ?, ?)",
                (g.user["id"], vendor_id, new_status),
            )
    log_activity(g.user["id"], f"marked {vendor['company_name']} as {new_status}")
    flash(f"{vendor['company_name']} marked as {new_status}.", "success")
    return redirect(request.referrer or url_for("buyer_vendor", vendor_id=vendor_id))


@app.route("/app/buyer/compare")
@role_required("buyer")
def buyer_compare():
    # Discover's checkboxes are all named "ids" and a GET form submits
    # repeated same-name checkboxes as separate query params (?ids=5&ids=12),
    # NOT a single comma-joined value -- request.args.get("ids") would silently
    # grab only the first one. getlist() picks up every checked vendor; the
    # inner split(",") also keeps this page's own "Back to discover" style
    # comma-joined reload link (?ids=5,12) working.
    raw_ids = request.args.getlist("ids")
    ids = []
    for raw in raw_ids:
        for part in raw.split(","):
            part = part.strip()
            if part.isdigit():
                ids.append(int(part))
    ids = list(dict.fromkeys(ids))[:DISCOVER_COMPARE_MAX]
    vendors = []
    for vid in ids:
        v = dbm.query("SELECT * FROM vendors WHERE id=?", (vid,), one=True)
        if v:
            # Most recent evaluation (if any) this buyer's company has for
            # this vendor that has a Gartner Peer Insights note on it, so
            # Compare can surface what the team already found there.
            gartner_eval = dbm.query(
                "SELECT gartner_peer_note FROM evaluations WHERE vendor_id=? AND company=? "
                "AND gartner_peer_note != '' ORDER BY created_at DESC LIMIT 1",
                (vid, g.user["company"]), one=True,
            )
            vendors.append({
                **dict(v),
                "tags": vendor_tags(vid),
                "segments": vendor_segments(vid),
                "listings": vendor_listings(vid),
                "logo_url": vendor_display_logo_url(v),
                "ratings": vendor_rating_summary(vid),
                "gartner_url": gartner_peer_insights_url(v["company_name"]),
                "gartner_note": gartner_eval["gartner_peer_note"] if gartner_eval else "",
            })
    all_vendors = dbm.query("SELECT id, company_name FROM vendors ORDER BY company_name")
    return render_template(
        "buyer/compare.html", vendors=vendors, all_vendors=all_vendors, ids=ids,
        shortlist_move_max=SHORTLIST_MOVE_MAX,
    )


@app.route("/app/buyer/vendors/move-to-evaluation", methods=("POST",))
@role_required("buyer")
def buyer_move_to_evaluation():
    # Bulk action from Compare's "Short List" checkboxes: bump each checked
    # vendor's shortlist status forward (never backward -- see
    # bump_shortlist_forward) and send the buyer to Evaluations, where the
    # new "Ready to evaluate" section lets them pick a scorecard per vendor.
    raw_ids = request.form.getlist("shortlist_ids")
    ids = []
    for part in raw_ids:
        part = part.strip()
        if part.isdigit():
            ids.append(int(part))
    ids = list(dict.fromkeys(ids))[:SHORTLIST_MOVE_MAX]
    if not ids:
        flash('Check at least one vendor\'s "Short List" box first.', "error")
        return redirect(request.referrer or url_for("buyer_discover"))
    names = []
    for vid in ids:
        vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vid,), one=True)
        if not vendor:
            continue
        bump_shortlist_forward(g.user["id"], vid, "shortlisted")
        log_activity(g.user["id"], f"shortlisted {vendor['company_name']} for evaluation")
        names.append(vendor["company_name"])
    if names:
        flash(f"Moved {', '.join(names)} to Evaluate -- pick a scorecard to get started.", "success")
    return redirect(url_for("buyer_evaluations"))


@app.route("/app/buyer/vendor/<int:vendor_id>/message", methods=("POST",))
@role_required("buyer")
def buyer_message_vendor(vendor_id):
    """A message to a vendor. Not a lead. If nobody there has a BuyersForce
    account, it is also emailed to them with an invitation to join."""
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
    if not vendor:
        abort(404)
    back = redirect(url_for("buyer_vendor", vendor_id=vendor_id))
    body = request.form.get("body", "").strip()
    file_storage = request.files.get("attachment")
    has_file = bool(file_storage and file_storage.filename)
    has_account = vendor_has_account(vendor)
    email = request.form.get("vendor_email", "").strip().lower()
    if not body and not has_file:
        flash("Write a message first.", "error")
        return back
    if not has_account and "@" not in email:
        flash(f"Enter an email address for someone at {vendor['company_name']}.", "error")
        return back
    thread = vendor_thread_for_outreach(g.user["id"], vendor)
    error = _insert_thread_message(thread["id"], g.user["id"], body, file_storage)
    if error:
        flash(error, "error")
        return back
    log_activity(g.user["id"], f"messaged {vendor['company_name']}")
    if not has_account:
        _email_vendor(email, vendor, body, invitation=False)
    return redirect(url_for("buyer_thread", thread_id=thread["id"]))


def _email_vendor(email, vendor, message, invitation):
    if emailer.send_vendor_invite(email, g.user, vendor["company_name"], message,
                                  url_for("signup", _external=True), invitation):
        flash(f"Emailed {email}, with an invitation to join BuyersForce.", "success")
    else:
        flash(f"Saved in BuyersForce, but the email to {email} was not sent.", "error")


@app.route("/app/buyer/vendor/<int:vendor_id>/meeting", methods=("POST",))
@role_required("buyer")
def buyer_request_meeting(vendor_id):
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
    if not vendor:
        abort(404)
    if vendor["seller_user_id"] is None:
        flash(
            f"{vendor['company_name']} hasn't claimed their BuyersForce listing yet, "
            "so meeting requests aren't available for them.",
            "error",
        )
        return redirect(url_for("buyer_vendor", vendor_id=vendor_id))
    proposed_time = request.form.get("proposed_time", "").strip()
    note = request.form.get("note", "").strip()
    if proposed_time:
        for pattern in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
            try:
                proposed_time = datetime.strptime(proposed_time, pattern).strftime("%Y-%m-%d %H:%M:%S")
                break
            except ValueError:
                continue
        dbm.execute(
            "INSERT INTO meetings (buyer_user_id, vendor_id, proposed_time, note) "
            "VALUES (?, ?, ?, ?)",
            (g.user["id"], vendor_id, proposed_time, note),
        )
        vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
        log_activity(g.user["id"], f"requested a meeting with {vendor['company_name']}")
        flash("Meeting request sent — the vendor will confirm a time.", "success")
    return redirect(url_for("buyer_vendor", vendor_id=vendor_id))


def _buyer_messages_sections(user, view):
    """Builds the Internal/External sidebar sections a buyer's Messages
    list page AND its open-thread page both show (2026-11-15 redesign --
    one single-pane inbox instead of separate Vendor/Team/Direct panes).
    Support tickets/vendor suggestions are deliberately left out --
    they live on the Support page now, not Messages (Kj's request)."""
    _preload_threads(user)
    vendor_rows = dbm.query(
        "SELECT t.*, v.company_name, v.initials, v.accent, "
        "(SELECT body FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_body, "
        "(SELECT created_at FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_at, "
        f"{THREAD_UNREAD_SQL}, {THREAD_ARCHIVED_SQL}, {THREAD_FLAGGED_SQL}, {THREAD_SAVED_SQL} "
        "FROM threads t JOIN vendors v ON v.id = t.vendor_id " + thread_reads_join_sql() + " "
        "WHERE t.type='vendor' AND (t.buyer_user_id=? OR EXISTS "
        "(SELECT 1 FROM thread_participants tpx WHERE tpx.thread_id=t.id AND tpx.user_id=?)) "
        "ORDER BY last_at DESC",
        (user["id"], user["id"], user["id"], user["id"]),
    )
    vendor_active, vendor_archived = split_by_archived(vendor_rows)
    team_rows = dbm.query(
        "SELECT t.*, "
        "(SELECT body FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_body, "
        "(SELECT created_at FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_at, "
        f"{THREAD_UNREAD_SQL}, {THREAD_ARCHIVED_SQL}, {THREAD_FLAGGED_SQL}, {THREAD_SAVED_SQL} "
        "FROM threads t JOIN thread_participants tp ON tp.thread_id=t.id "
        + thread_reads_join_sql() + " WHERE t.type='teammate' AND tp.user_id=? "
        "ORDER BY last_at DESC",
        (user["id"], user["id"], user["id"]),
    )
    team_active, team_archived = split_by_archived(team_rows)
    direct_active, direct_archived, _support_active, _support_archived = _direct_threads_for(user)
    if view == "archived":
        vendor_threads, team_threads, direct_threads = vendor_archived, team_archived, direct_archived
        saved_vendor = saved_team = saved_direct = []
    else:
        vendor_threads, saved_vendor = split_saved(vendor_active)
        team_threads, saved_team = split_saved(team_active)
        direct_threads, saved_direct = split_saved(direct_active)
    return _message_sections(
        user, (vendor_threads, team_threads, direct_threads), (saved_vendor, saved_team, saved_direct)
    )


@app.route("/app/buyer/messages")
@role_required("buyer")
def buyer_messages():
    view = current_view()
    sections = _buyer_messages_sections(g.user, view)
    return render_template(
        "buyer/messages.html", view=view, thread_route="buyer_thread",
        new_team_route="buyer_new_team_thread", **sections,
    )


def _direct_threads_for(user):
    """1:1 'direct' threads for the Messages page -- teammate DMs, pending
    conversations with someone who isn't a member yet, AND contact threads
    with the BuyersForce admin (support tickets, vendor suggestions, etc.
    -- anything routed via get_or_create_direct_thread(user, admin), or a
    dedicated support ticket thread from create_support_ticket_thread).

    Returns (direct_active, direct_archived, support_active,
    support_archived): the admin-contact ones are split out into their
    own pair of lists so they don't get mixed in with actual peer-to-peer
    messages and outside-email threads -- they're a different kind of
    conversation (with BuyersForce itself, not another user)."""
    rows = dbm.query(
        "SELECT t.*, "
        "(SELECT body FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_body, "
        "(SELECT created_at FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_at, "
        f"{THREAD_UNREAD_SQL}, {THREAD_ARCHIVED_SQL}, {THREAD_FLAGGED_SQL}, {THREAD_SAVED_SQL} "
        "FROM threads t " + thread_reads_join_sql() + " "
        "WHERE t.type='direct' AND (t.participant_a_id=? OR t.participant_b_id=? OR EXISTS "
        "(SELECT 1 FROM thread_participants tpx WHERE tpx.thread_id=t.id AND tpx.user_id=?)) "
        "ORDER BY last_at DESC",
        (user["id"], user["id"], user["id"], user["id"], user["id"]),
    )
    direct_rows, support_rows = [], []
    for t in rows:
        info = thread_display_info(t, user)
        row = {**dict(t), **info}
        other = info.get("other_user")
        if other and other["is_admin"]:
            # Pull this person's own ticket(s) on the thread so the row can
            # show its reference number and category without opening it --
            # same enrichment admin_messages() does for its own inbox.
            tickets = dbm.query(
                "SELECT * FROM support_requests WHERE thread_id=? ORDER BY created_at DESC", (t["id"],)
            )
            row["tickets"] = tickets
            row["latest_ticket"] = tickets[0] if tickets else None
            suggestion = dbm.query(
                "SELECT 1 FROM vendor_requests WHERE thread_id=? LIMIT 1", (t["id"],), one=True
            )
            (support_rows if tickets or suggestion else direct_rows).append(row)
        else:
            direct_rows.append(row)
    direct_active, direct_archived = split_by_archived(direct_rows)
    support_active, support_archived = split_by_archived(support_rows)
    return direct_active, direct_archived, support_active, support_archived


def company_teammates(user):
    """Everyone else at this user's company, same role -- the roster a
    "new team thread" picker offers to add (2026-11-15, replacing the
    old whole-company-visible team threads: starting one now means
    explicitly picking who's on it, like a group DM)."""
    return dbm.query(
        "SELECT id, name FROM users WHERE company=? AND role=? AND id != ? ORDER BY name",
        (user["company"], user["role"], user["id"]),
    )


# Read-only (a plain SELECT, no side effects) and cheap, so the
# Internal/External Messages sidebar's "+ New team thread" and "Add
# people" forms call it directly from the template rather than
# threading it through every one of the 6 routes that render that
# sidebar.
app.jinja_env.globals["company_teammates"] = company_teammates


def internal_coworkers(user):
    """Who can be on a new Internal thread: same company email domain."""
    rows = dbm.query("SELECT id, name, email, role FROM users WHERE id != ? ORDER BY name", (user["id"],))
    return [r for r in rows if _is_coworker(r, user)]


app.jinja_env.globals["internal_coworkers"] = internal_coworkers


def _create_team_thread(user, thread_route):
    # Optional now -- an unnamed thread just shows who's on it (see
    # _shape_team_row's "subject or display_names" fallback) instead of
    # forcing a generic placeholder title. (2026-11-15 follow-up.)
    subject = request.form.get("subject", "").strip()
    body, body_html = _composed_message()
    teammate_ids = {int(v) for v in request.form.getlist("participant_ids") if v.isdigit()}
    # Only actual teammates (same company+role) can be added -- never an
    # arbitrary user id someone tampered into the form.
    valid_ids = {t["id"] for t in internal_coworkers(user)}
    teammate_ids &= valid_ids
    thread_id = dbm.execute(
        "INSERT INTO threads (type, buyer_user_id, subject, created_by) VALUES "
        "('teammate', NULL, ?, ?)",
        (subject, user["id"]),
    )
    for pid in {user["id"]} | teammate_ids:
        dbm.execute(
            "INSERT INTO thread_participants (thread_id, user_id) VALUES (?, ?) RETURNING user_id", (thread_id, pid)
        )
    error = _insert_thread_message(thread_id, user["id"], body, request.files.get("attachment"), body_html)
    if error:
        flash(error, "error")
    return redirect(url_for(thread_route, thread_id=thread_id))


@app.route("/app/buyer/messages/team/new", methods=("POST",))
@role_required("buyer")
def buyer_new_team_thread():
    return _create_team_thread(g.user, "buyer_thread")


def _is_extra_participant(thread_id, user_id):
    """True if user_id was added to this thread later via 'Add people'
    (thread_participants) -- on top of whatever access its type's own
    natural relationship already grants (the buyer/seller on a vendor
    thread, the two original people on a direct thread). Lets a vendor
    conversation loop in another teammate or vendor rep, and a direct
    1:1 grow into a small group, without changing how the common
    2-person case behaves. (2026-11-15 follow-up.)"""
    return bool(dbm.query(
        "SELECT 1 FROM thread_participants WHERE thread_id=? AND user_id=?",
        (thread_id, user_id), one=True,
    ))


def _load_thread_for_user(thread_id, user):
    thread = dbm.query("SELECT * FROM threads WHERE id=?", (thread_id,), one=True)
    if not thread:
        abort(404)
    if thread["type"] == "vendor":
        ok = _is_extra_participant(thread_id, user["id"])
        if user["role"] == "buyer" and thread["buyer_user_id"] == user["id"]:
            ok = True
        if user["role"] == "seller":
            vendor = dbm.query(
                "SELECT * FROM vendors WHERE id=? AND seller_user_id=?",
                (thread["vendor_id"], user["id"]), one=True
            )
            if vendor:
                ok = True
        if not ok:
            abort(403)
    elif thread["type"] == "teammate":
        # Privacy fix, 2026-11-15: access is by explicit
        # thread_participants row now, not by matching the company name
        # against the thread's subject -- see _add_thread_participants_
        # table_2026_11_15 in migrate.py. Anyone (buyer, seller, or
        # admin) who's actually been added to the thread can open it;
        # nobody else, even at the same company, can.
        if not _is_extra_participant(thread_id, user["id"]):
            abort(403)
    elif thread["type"] == "direct":
        if (
            thread["participant_a_id"] != user["id"]
            and thread["participant_b_id"] != user["id"]
            and not _is_extra_participant(thread_id, user["id"])
        ):
            abort(403)
    return thread


@app.route("/app/buyer/messages/<int:thread_id>", methods=("GET", "POST"))
@role_required("buyer")
def buyer_thread(thread_id):
    thread = _load_thread_for_user(thread_id, g.user)
    if request.method == "POST":
        body, body_html = _composed_message()
        error = _insert_thread_message(
            thread_id, g.user["id"], body, request.files.get("attachment"), body_html
        )
        if error:
            flash(error, "error")
        return redirect(url_for("buyer_thread", thread_id=thread_id))
    new_after = last_read_message_id(g.user["id"], thread_id)
    messages, has_earlier = _message_page(thread_id, g.user, new_after=new_after)
    mark_thread_read(g.user["id"], thread_id)
    info = thread_display_info(thread, g.user)
    # Dedicated support-ticket threads carry exactly one support_requests
    # row (see create_support_ticket_thread); older, pre-fix threads may
    # still carry more than one -- show a banner for each.
    support_requests = dbm.query(
        "SELECT * FROM support_requests WHERE thread_id = ? ORDER BY created_at DESC", (thread_id,)
    )
    sections = _buyer_messages_sections(g.user, "active")
    return render_template(
        "buyer/thread.html", thread=thread, messages=messages, info=info,
        header=_thread_header_view(thread, info, g.user),
        support_requests=support_requests, category_labels=SUPPORT_CATEGORY_LABELS,
        has_earlier=has_earlier, new_after=new_after,
        is_deleted=thread_is_deleted(g.user["id"], thread_id),
        is_saved=thread_flag_value(g.user["id"], thread_id, "is_saved"),
        is_flagged=thread_flag_value(g.user["id"], thread_id, "is_flagged"),
        thread_route="buyer_thread", new_team_route="buyer_new_team_thread",
        view="active", open_thread_id=thread_id, **sections,
    )


def project_display_name(name, vendor_names):
    """A project's own name if the buyer gave it one, otherwise a name built
    from its vendors ("CrowdStrike vs. SentinelOne vs. Wiz") -- used on the
    Evaluations list, the project scorecard page, and as the live
    suggestion on the "Start project" form (see app.js). Every project
    (including ones backfilled from before projects existed, which are
    always single-vendor) goes through this so a blank name never shows up
    as blank.
    """
    name = (name or "").strip()
    if name:
        return name
    if not vendor_names:
        return "Untitled project"
    return " vs. ".join(vendor_names)


def _aggregate_evaluation_scores(criteria, scores):
    """Shared by buyer_project_detail and the PDF/Excel export: turns
    one evaluation's (one vendor's) eval_scores rows into per-criterion
    stats and a weighted overall. `score` is NULL on a row a 'commenter'
    left as feedback with no rating attached (see eval_scores.score in
    schema.sql) -- those rows are always excluded from every average
    here, never counted as a zero.

    Returns (cells, overall, by_reviewer):
      cells: {criterion_id: {"avg": float|None, "count": int}}
      overall: float|None -- weighted average, prorated over criteria
        actually scored so far so an unscored criterion isn't counted
        as a zero (same fix as buyer_evaluations()).
      by_reviewer: {user_id: [score, score, ...]} -- scored rows only.
    """
    weighted_sum = 0
    scored_weight = 0
    cells = {}
    for c in criteria:
        vals = [s["score"] for s in scores if s["criterion_id"] == c["id"] and s["score"] is not None]
        avg = round(sum(vals) / len(vals), 1) if vals else None
        if avg is not None:
            weighted_sum += avg * c["weight"]
            scored_weight += c["weight"]
        cells[c["id"]] = {"avg": avg, "count": len(vals)}
    overall = round(weighted_sum / scored_weight, 1) if scored_weight else None

    by_reviewer = {}
    for s in scores:
        if s["score"] is not None:
            by_reviewer.setdefault(s["user_id"], []).append(s["score"])
    return cells, overall, by_reviewer


def _assign_top_two_rank(vendor_columns, value_key, rank_key):
    """Used by buyer_project_detail to highlight the top two vendors on
    each of the comparison grid's independent rating schemes -- the
    weighted score (value_key="overall") and the Gartner star rating
    (value_key="gartner_rating") both call this, writing score_rank /
    gartner_rank respectively. Green for the single highest value
    present, yellow for the next distinct value below it; a tie shares a
    color (two vendors tied for the top value both rank 1), and a vendor
    with no value for this scheme never gets ranked."""
    values = sorted({v[value_key] for v in vendor_columns if v[value_key] is not None}, reverse=True)
    for v in vendor_columns:
        if v[value_key] is None:
            v[rank_key] = None
        elif v[value_key] == values[0]:
            v[rank_key] = 1
        elif len(values) > 1 and v[value_key] == values[1]:
            v[rank_key] = 2
        else:
            v[rank_key] = None


def _pdf_text(s):
    """Escapes user-supplied text (comments, Gartner peer notes, company
    names, criterion labels, the project name) before it goes into a
    reportlab Paragraph -- Paragraph runs a small HTML-like markup parser
    on its text, so a stray '<' or '&' in someone's own words could
    otherwise corrupt the markup or raise. Only text passed through
    Paragraph(...) needs this: a plain Python string placed directly into
    a Table cell (see _build_scorecard_pdf's main grid) is never parsed
    as markup and must NOT be escaped, or an literal "&" would render as
    the text "&amp;" instead of "&"."""
    return html.escape(str(s or ""), quote=False)


def _build_scorecard_xlsx(project_name, template, criteria, vendors_data, include_comments, include_reviewer_breakdown,
                          sections=()):
    """Builds the exported .xlsx workbook for buyer_project_export.
    vendors_data is a list of dicts (one per selected vendor): company_name,
    overall, cells ({criterion_id: {"avg", "count"}} from
    _aggregate_evaluation_scores), gartner_peer_note, comments, reviewer_rows.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    brand_fill = PatternFill(start_color="E3F2F0", end_color="E3F2F0", fill_type="solid")
    header_font = Font(bold=True)
    title_font = Font(bold=True, size=14)

    wb = Workbook()
    ws = wb.active
    ws.title = "Scorecard"

    ws.cell(row=1, column=1, value=project_name).font = title_font
    if template:
        meta = (
            f"{template['name']} · scale 1–{template['scale_max']} · "
            f"exported {datetime.now().strftime('%b %-d, %Y')}"
        )
    else:
        meta = f"No scorecard chosen yet · exported {datetime.now().strftime('%b %-d, %Y')}"
    ws.cell(row=2, column=1, value=meta)

    if criteria:
        header_row = 4
        ws.cell(row=header_row, column=1, value="Success criteria").font = header_font
        ws.cell(row=header_row, column=2, value="Weight").font = header_font
        for col, v in enumerate(vendors_data, start=3):
            cell = ws.cell(row=header_row, column=col, value=v["company_name"])
            cell.font = header_font
        for col in range(1, 3 + len(vendors_data)):
            ws.cell(row=header_row, column=col).fill = brand_fill

        row = header_row + 1
        for c in criteria:
            ws.cell(row=row, column=1, value=c["label"])
            ws.cell(row=row, column=2, value=f"{c['weight']}%")
            for col, v in enumerate(vendors_data, start=3):
                avg = v["cells"].get(c["id"], {}).get("avg")
                ws.cell(row=row, column=col, value=avg if avg is not None else "—")
            row += 1

        overall_row = row
        ws.cell(row=overall_row, column=1, value="Overall (weighted)").font = header_font
        for col, v in enumerate(vendors_data, start=3):
            cell = ws.cell(row=overall_row, column=col, value=v["overall"] if v["overall"] is not None else "—")
            cell.font = header_font
            cell.fill = brand_fill
        ws.cell(row=overall_row, column=1).fill = brand_fill
        ws.cell(row=overall_row, column=2).fill = brand_fill

        gartner_row = overall_row + 2
        ws.cell(row=gartner_row, column=1, value="Peer review notes").font = header_font
        for col, v in enumerate(vendors_data, start=3):
            cell = ws.cell(row=gartner_row, column=col, value=v["gartner_peer_note"] or "")
            cell.alignment = Alignment(wrap_text=True, vertical="top")

        ws.column_dimensions["A"].width = 32
        ws.column_dimensions["B"].width = 10
        for col in range(3, 3 + len(vendors_data)):
            ws.column_dimensions[get_column_letter(col)].width = 24
    else:
        # No scorecard on this project -- nothing to score against, so
        # just list the vendors with their peer-review notes instead of a
        # criteria grid.
        row = 4
        ws.cell(row=row, column=1, value="Vendor").font = header_font
        ws.cell(row=row, column=2, value="Peer review notes").font = header_font
        ws.cell(row=row, column=1).fill = brand_fill
        ws.cell(row=row, column=2).fill = brand_fill
        row += 1
        for v in vendors_data:
            ws.cell(row=row, column=1, value=v["company_name"])
            cell = ws.cell(row=row, column=2, value=v["gartner_peer_note"] or "")
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            row += 1
        ws.column_dimensions["A"].width = 28
        ws.column_dimensions["B"].width = 60

    if criteria and include_comments:
        cs = wb.create_sheet("Comments")
        cs.append(["Vendor", "Criterion", "Reviewer", "Score", "Comment"])
        for cell in cs[1]:
            cell.font = header_font
            cell.fill = brand_fill
        for v in vendors_data:
            for cm in v["comments"]:
                cs.append([v["company_name"], cm["criterion_label"], cm["reviewer_name"], cm["score"], cm["comment"]])
        cs.column_dimensions["A"].width = 22
        cs.column_dimensions["B"].width = 24
        cs.column_dimensions["C"].width = 18
        cs.column_dimensions["D"].width = 8
        cs.column_dimensions["E"].width = 60

    if criteria and include_reviewer_breakdown:
        rs = wb.create_sheet("By reviewer")
        rs.append(["Vendor", "Reviewer", "Average score", "Criteria scored"])
        for cell in rs[1]:
            cell.font = header_font
            cell.fill = brand_fill
        for v in vendors_data:
            for r in v["reviewer_rows"]:
                rs.append([v["company_name"], r["name"], r["avg"], r["count"]])
        rs.column_dimensions["A"].width = 22
        rs.column_dimensions["B"].width = 18
        rs.column_dimensions["C"].width = 16
        rs.column_dimensions["D"].width = 16

    if sections:
        ss = wb.create_sheet("Summary", 0)
        for heading, text in sections:
            ss.append([heading])
            ss.cell(row=ss.max_row, column=1).font = header_font
            for line in text.split("\n"):
                ss.append([line])
                cell = ss.cell(row=ss.max_row, column=1)
                cell.data_type = "s"  # typed text is never a formula
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            ss.append([])
        ss.column_dimensions["A"].width = 110
        wb.active = 0

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _build_scorecard_pdf(project_name, template, criteria, vendors_data, include_comments, include_reviewer_breakdown,
                         sections=()):
    """Builds the exported PDF for buyer_project_export. The main grid
    below is a reportlab Table fed plain Python strings/numbers -- those
    are never run through Table's markup parser (only Paragraph(...) text
    is), so they're used as-is. Anything that goes into a Paragraph
    (titles, the meta line, peer notes, comments) is escaped with
    _pdf_text first, since Paragraph text that mentions this feature
    itself is otherwise indistinguishable from real markup."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter, landscape
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

    brand = colors.HexColor("#17948f")
    brand_tint = colors.HexColor("#e3f2f0")
    gridline = colors.HexColor("#e1e0d9")

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("ScorecardTitle", parent=styles["Title"], fontSize=18, spaceAfter=2)
    meta_style = ParagraphStyle("ScorecardMeta", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#52514e"))
    body_style = ParagraphStyle("ScorecardBody", parent=styles["Normal"], fontSize=9, leading=12)
    h3_style = ParagraphStyle("ScorecardH3", parent=styles["Heading3"], fontSize=12, spaceBefore=14, spaceAfter=6)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(letter),
        leftMargin=0.5 * inch, rightMargin=0.5 * inch, topMargin=0.5 * inch, bottomMargin=0.5 * inch,
    )
    elements = []
    elements.append(Paragraph(_pdf_text(project_name), title_style))
    if template:
        meta = (
            f"{_pdf_text(template['name'])} &middot; scale 1&ndash;{template['scale_max']} &middot; "
            f"exported {datetime.now().strftime('%b %-d, %Y')}"
        )
    else:
        meta = f"No scorecard chosen yet &middot; exported {datetime.now().strftime('%b %-d, %Y')}"
    elements.append(Paragraph(meta, meta_style))
    elements.append(Spacer(1, 14))
    for heading, text in sections:
        elements.append(Paragraph(_pdf_text(heading), h3_style))
        for line in text.split("\n"):
            elements.append(Paragraph(_pdf_text(line), body_style) if line.strip() else Spacer(1, 6))
    if sections:
        elements.append(Paragraph("Final scores", h3_style))

    if criteria:
        head_style = ParagraphStyle("ScorecardHead", parent=body_style, fontName="Helvetica-Bold",
                                    textColor=colors.white, alignment=1)
        header = ["Success criteria", "Weight"] + [
            Paragraph(_pdf_text(v["company_name"]), head_style) for v in vendors_data]
        table_data = [header]
        for c in criteria:
            row = [Paragraph(_pdf_text(c["label"]), body_style), f"{c['weight']}%"]
            for v in vendors_data:
                avg = v["cells"].get(c["id"], {}).get("avg")
                row.append(str(avg) if avg is not None else "—")
            table_data.append(row)
        overall_row_idx = len(table_data)
        table_data.append(
            ["Overall (weighted)", ""]
            + [(str(v["overall"]) if v["overall"] is not None else "—") for v in vendors_data]
        )

        col_widths = [1.8 * inch, 0.6 * inch] + [min(1.4, 7.6 / max(1, len(vendors_data))) * inch] * len(vendors_data)
        table = Table(table_data, colWidths=col_widths, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), brand),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, overall_row_idx), (-1, overall_row_idx), brand_tint),
            ("FONTNAME", (0, overall_row_idx), (-1, overall_row_idx), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.5, gridline),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (2, 0), (-1, -1), "CENTER"),
            ("ROWBACKGROUNDS", (0, 1), (-1, overall_row_idx - 1), [colors.white, colors.HexColor("#fcfcfb")]),
        ]))
        elements.append(table)

        gartner_notes = [
            (v["company_name"], v["gartner_peer_note"]) for v in vendors_data if (v["gartner_peer_note"] or "").strip()
        ]
        if gartner_notes:
            elements.append(Paragraph("Peer review notes", h3_style))
            for name, note in gartner_notes:
                elements.append(Paragraph(f"<b>{_pdf_text(name)}:</b> {_pdf_text(note)}", body_style))
                elements.append(Spacer(1, 4))
    else:
        # No scorecard on this project -- nothing to score against, so
        # just a vendor / peer-notes table instead of a criteria grid.
        simple_data = [["Vendor", "Peer review notes"]]
        for v in vendors_data:
            note = (v["gartner_peer_note"] or "").strip()
            simple_data.append([
                Paragraph(_pdf_text(v["company_name"]), body_style),
                Paragraph(_pdf_text(note) if note else "—", body_style),
            ])
        simple_table = Table(simple_data, colWidths=[2.2 * inch, 7.8 * inch])
        simple_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), brand_tint),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.5, gridline),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        elements.append(simple_table)

    if criteria and include_comments and any(v["comments"] for v in vendors_data):
        elements.append(Paragraph("Comments", h3_style))
        for v in vendors_data:
            for cm in v["comments"]:
                score_part = f" &mdash; score {cm['score']}" if cm["score"] is not None else ""
                elements.append(Paragraph(
                    f"<b>{_pdf_text(v['company_name'])} / {_pdf_text(cm['criterion_label'])}</b> "
                    f"({_pdf_text(cm['reviewer_name'])}{score_part}): {_pdf_text(cm['comment'])}",
                    body_style,
                ))
                elements.append(Spacer(1, 4))

    if include_reviewer_breakdown and any(v["reviewer_rows"] for v in vendors_data):
        elements.append(Paragraph("Score by reviewer", h3_style))
        rev_data = [["Vendor", "Reviewer", "Average score", "Criteria scored"]]
        for v in vendors_data:
            for r in v["reviewer_rows"]:
                rev_data.append([v["company_name"], r["name"], str(r["avg"]), str(r["count"])])
        if len(rev_data) > 1:
            rev_table = Table(rev_data, colWidths=[2.2 * inch, 2.2 * inch, 1.4 * inch, 1.4 * inch])
            rev_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), brand_tint),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, gridline),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]))
            elements.append(rev_table)

    doc.build(elements)
    return buf.getvalue()


# Collaborator roles on a single evaluation project, loosest to strictest
# -- see the comment on eval_project_collaborators in schema.sql for what
# each can do. 'owner' is implicit (eval_projects.created_by) and is never
# stored as a row here, so it isn't in this list.
EVAL_COLLAB_ROLES = [
    ("viewer", "Viewer"),
    ("commenter", "Commenter"),
    ("editor", "Team member"),
]
EVAL_COLLAB_ROLE_LABELS = dict(EVAL_COLLAB_ROLES)


def eval_project_role(project, user):
    """This user's access level on an evaluation project -- 'owner',
    'editor', 'commenter', 'viewer', or None for no access at all. The
    creator is always 'owner'; everyone else's level comes from their row
    in eval_project_collaborators, keyed by user_id -- a brand-new
    teammate's row has no user_id yet (see that table's schema.sql
    comment) and so grants nothing until accept_invite backfills it.
    """
    if project["created_by"] == user["id"]:
        return "owner"
    row = dbm.query(
        "SELECT role FROM eval_project_collaborators WHERE project_id=? AND user_id=?",
        (project["id"], user["id"]), one=True,
    )
    return row["role"] if row else None


def eval_project_or_404(project_id, user):
    """Loads an evaluation project together with this user's role on it,
    since nearly every project route needs both. A company mismatch and
    "no role at all" are both treated as a 404 (never a 403) so a buyer
    poking at project ids can't tell a private evaluation apart from one
    that doesn't exist."""
    project = dbm.query("SELECT * FROM eval_projects WHERE id=?", (project_id,), one=True)
    if not project or project["company"] != user["company"]:
        abort(404)
    role = eval_project_role(project, user)
    if role is None:
        abort(404)
    return project, role


@app.route("/app/buyer/evaluations")
@role_required("buyer")
def buyer_evaluations():
    u = g.user
    templates_ = dbm.query(
        "SELECT * FROM eval_templates WHERE company=? ORDER BY created_at DESC",
        (u["company"],),
    )
    # So the template library can show "used by N projects" before someone
    # deletes one -- see buyer_evaluation_delete, which blocks the delete
    # outright once any scores exist, but lets a never-scored template be
    # deleted even while a project still has it set (that project just
    # falls back to "no scorecard").
    for t in templates_:
        t["in_use_count"] = dbm.query(
            "SELECT COUNT(*) AS n FROM eval_projects WHERE template_id=?", (t["id"],), one=True
        )["n"]
    # One project can (and often does) hold several vendors being scored
    # against the same template at once -- see eval_projects in schema.sql.
    # "Active evaluations" / "Archive" below is one card per PROJECT, not
    # per vendor. Private-by-default (2026-10-17): only a project's owner
    # (created_by) and its explicitly invited collaborators see it here --
    # not every buyer at the company, like before eval_project_collaborators
    # existed (pre-existing projects were backfilled with every buyer as
    # 'editor' so nobody lost access they already had -- see migrate.py).
    projects = dbm.query(
        # LEFT JOIN, not JOIN -- a project with no scorecard yet
        # (template_id IS NULL) still has to show up here, not disappear
        # from the list entirely.
        "SELECT p.*, t.name template_name FROM eval_projects p "
        "LEFT JOIN eval_templates t ON t.id = p.template_id "
        "WHERE p.company=? AND (p.created_by=? OR EXISTS ("
        "  SELECT 1 FROM eval_project_collaborators c "
        "  WHERE c.project_id = p.id AND c.user_id = ?"
        ")) ORDER BY p.created_at DESC",
        (u["company"], u["id"], u["id"]),
    )
    active_data = []
    archive_data = []
    for p in projects:
        criteria = dbm.query(
            "SELECT * FROM eval_criteria WHERE template_id=? ORDER BY position", (p["template_id"],)
        ) if p["template_id"] else []
        evals = dbm.query(
            "SELECT e.*, v.company_name, v.accent, v.initials, v.wiki_logo_url, v.logo_link_url, v.logo_upload_data_url, v.website "
            "FROM evaluations e JOIN vendors v ON v.id = e.vendor_id "
            "WHERE e.project_id=? AND e.removed_at IS NULL ORDER BY e.id",
            (p["id"],),
        )
        if not evals:
            continue
        vendor_summaries = []
        reviewer_ids = set()
        leads = p["created_by"] == u["id"]
        finals = team_eval.final_scores([ev["id"] for ev in evals]) if leads else {}
        for ev in evals:
            scores = dbm.query("SELECT * FROM eval_scores WHERE evaluation_id=?", (ev["id"],))
            reviewer_ids.update(s["user_id"] for s in scores)
            by_criterion = {}
            for s in scores:
                if s["score"] is not None and (leads or s["user_id"] == u["id"]):
                    by_criterion.setdefault(s["criterion_id"], []).append(s["score"])
            weighted_sum = 0
            scored_weight = 0
            for c in criteria:
                vals = by_criterion.get(c["id"], [])
                avg = finals.get((ev["id"], c["id"]))
                if avg is None:
                    if not vals:
                        continue
                    avg = sum(vals) / len(vals)
                weighted_sum += avg * c["weight"]
                scored_weight += c["weight"]
            # Prorate over criteria actually scored so far, rather than
            # counting an unscored criterion as a zero -- otherwise a
            # vendor looks artificially terrible until every single
            # criterion has at least one score in.
            overall = round(weighted_sum / scored_weight, 1) if scored_weight else None
            vendor_summaries.append({
                "vendor_id": ev["vendor_id"],
                "company_name": ev["company_name"], "accent": ev["accent"], "initials": ev["initials"],
                "logo_url": vendor_display_logo_url(ev), "overall": overall,
            })
        # Same green/yellow top-two highlight as the weighted score on the
        # project detail page's scorecard rankings (score_rank there) -- so
        # a vendor's standing reads the same color here as it does once you
        # open the evaluation.
        _assign_top_two_rank(vendor_summaries, "overall", "score_rank")
        entry = {
            "id": p["id"],
            "name": project_display_name(p["name"], [v["company_name"] for v in vendor_summaries]),
            "template_name": p["template_name"], "vendors": vendor_summaries,
            "created_at": p["created_at"], "reviewers": len(reviewer_ids),
            "has_scorecard": p["template_id"] is not None,
        }
        if p["status"] == "closed":
            outcome = None
            if p["selected_vendor_id"]:
                outcome = next(
                    (v for v in vendor_summaries if v["vendor_id"] == p["selected_vendor_id"]), None
                )
            entry["outcome_vendor"] = outcome
            entry["no_award"] = outcome is None
            entry["closed_at"] = p["closed_at"]
            archive_data.append(entry)
        else:
            active_data.append(entry)
    # Most recently closed first, so a project someone just wrapped up
    # doesn't get buried under ones closed months ago.
    archive_data.sort(key=lambda e: e["closed_at"] or "", reverse=True)
    # Vendors this buyer has shortlisted/is evaluating that don't have an
    # evaluations row yet -- the bridge from Compare's "Move to Evaluation"
    # (and from manually shortlisting a vendor) into actually starting a
    # scorecard. Once an evaluation exists for a vendor it graduates to
    # "Active evaluations" above and drops out of this list. The buyer
    # picks which of these join one project together (see
    # buyer_start_project) -- e.g. the 3 vendors just moved here from
    # Compare become one shared scorecard instead of 3 separate ones.
    ready = dbm.query(
        "SELECT s.vendor_id, v.company_name, v.accent, v.initials, v.wiki_logo_url, v.logo_link_url, v.logo_upload_data_url, v.website "
        "FROM shortlist s JOIN vendors v ON v.id = s.vendor_id "
        "WHERE s.buyer_user_id=? AND s.status IN ('shortlisted', 'evaluating') "
        "AND s.vendor_id NOT IN (SELECT vendor_id FROM evaluations WHERE company=? AND removed_at IS NULL) "
        "ORDER BY s.created_at DESC",
        (u["id"], u["company"]),
    )
    ready_data = [
        {**dict(r), "logo_url": vendor_display_logo_url(r)}
        for r in ready
    ]
    # New Evaluation's "search for a vendor to add" box -- a buyer who
    # already knows who they want to evaluate shouldn't have to go through
    # Discover/Compare and shortlist a vendor first just to start a
    # project here. Same lightweight id+name list buyer_compare already
    # loads for its own vendor picker; vendor_ids picked this way are
    # brand new to the shortlist table, which buyer_start_project already
    # handles (it inserts a shortlist row for any vendor_id that doesn't
    # have one yet).
    all_vendors = dbm.query("SELECT id, company_name FROM vendors ORDER BY company_name")
    # New Evaluation's "Scorecard template" picklist, option (c): every
    # template is shared by default (eval_templates.is_shared, set at
    # creation in buyer_evaluation_new and never exposed as a choice --
    # there's no "keep this private" checkbox yet), so any other
    # company's template is fair game here. buyer_start_project's
    # ownership check is relaxed to match (it accepts company-owned OR
    # is_shared=1).
    shared_templates = dbm.query(
        "SELECT * FROM eval_templates WHERE is_shared=1 AND company != ? ORDER BY company, name",
        (u["company"],),
    )
    return render_template(
        "buyer/evaluations.html", templates=templates_, active=active_data, archive=archive_data,
        ready_to_evaluate=ready_data, no_award_reason_labels=NO_AWARD_REASON_LABELS,
        all_vendors=all_vendors, shared_templates=shared_templates,
    )


# Default is 5 rows client-side, but a buyer can keep clicking
# "+ Add criterion" past that -- this just keeps it from being truly
# unbounded. Weight is a percent of the overall score (must sum to 100).
MAX_EVAL_CRITERIA = 50

# A template's scoring scale always starts at 1; this is how high the top
# end can go. 5 and 10 cover the two scales buyers ask for most, but any
# value in between is allowed too ("something else I have in mind").
MIN_EVAL_SCALE = 2
MAX_EVAL_SCALE = 10
DEFAULT_EVAL_SCALE = 5

# Controlled vocabulary for "closed, no vendor awarded" -- see
# eval_project_no_award_reasons in schema.sql. Order here is the order
# checkboxes appear in on the close-project form.
NO_AWARD_REASONS = [
    ("no_vendor_fit", "No vendor fit"),
    ("selected_outside_matrix", "Selected another vendor outside of this evaluation"),
    ("lost_budget", "Lost budget"),
    ("poor_timing", "Poor timing"),
    ("deprioritized", "Project deprioritized"),
    ("on_hold", "Project on hold"),
    ("other", "Other"),
]
NO_AWARD_REASON_LABELS = dict(NO_AWARD_REASONS)


@app.route("/app/buyer/evaluations/new", methods=("GET", "POST"))
@role_required("buyer")
def buyer_evaluation_new():
    # Reachable two ways: the plain "+ New template" button (no project
    # context -- lands back on the Evaluate list), and "+ Create a new
    # scorecard" from a project that has none yet (project_detail.html
    # links here with ?project_id=<id>). In the second case, a template
    # created successfully attaches itself to that project automatically
    # and returns there, instead of leaving the buyer to go find it again
    # in the "Rename or change scorecard" picker.
    return_project = None
    raw_project_id = request.values.get("project_id", "").strip()
    if raw_project_id:
        try:
            candidate_id = int(raw_project_id)
        except (TypeError, ValueError):
            candidate_id = None
        if candidate_id is not None:
            # A soft lookup, deliberately NOT eval_project_or_404 -- a
            # stale or tampered project_id hint should just be ignored
            # (fall back to the plain "new template" flow), not 404 the
            # whole page.
            candidate_project = dbm.query(
                "SELECT * FROM eval_projects WHERE id=? AND company=?",
                (candidate_id, g.user["company"]), one=True,
            )
            if candidate_project and eval_project_role(candidate_project, g.user) == "owner":
                return_project = candidate_project

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        labels = request.form.getlist("criterion_label")
        weights = request.form.getlist("criterion_weight")
        filled = [(l.strip(), w) for l, w in zip(labels, weights) if l.strip()]

        try:
            scale_max = int(request.form.get("scale_max", DEFAULT_EVAL_SCALE))
        except (TypeError, ValueError):
            scale_max = DEFAULT_EVAL_SCALE
        scale_max = max(MIN_EVAL_SCALE, min(MAX_EVAL_SCALE, scale_max))

        error = None
        parsed = []
        if not name or not filled:
            error = "Give your template a name and at least one criterion."
        elif len(filled) > MAX_EVAL_CRITERIA:
            error = f"A template can have at most {MAX_EVAL_CRITERIA} criteria."
        else:
            total = 0
            for label, w in filled:
                try:
                    weight = max(0, int(w))
                except (TypeError, ValueError):
                    weight = 0
                parsed.append((label, weight))
                total += weight
            # Weight is now the % of the overall score each criterion carries
            # (previously a 1-5 multiplier), so the set has to add up to a
            # whole 100 -- otherwise "weighted overall score" on the
            # evaluations list and project_detail.html stops meaning what
            # it says. Enforced here as well as with the live total shown on
            # the form (see app.js) in case a buyer submits before JS runs.
            if total != 100:
                error = f"Criteria weights must add up to 100% -- they currently add up to {total}%."

        if error:
            flash(error, "error")
            return render_template(
                "buyer/evaluation_new.html",
                form_name=name, form_description=description,
                form_rows=list(zip(labels, weights)) or [("", "")],
                max_criteria=MAX_EVAL_CRITERIA,
                scale_max=scale_max, min_scale=MIN_EVAL_SCALE, max_scale=MAX_EVAL_SCALE,
                return_project_id=return_project["id"] if return_project else None,
            )

        template_id = dbm.execute(
            "INSERT INTO eval_templates (owner_user_id, company, name, description, is_shared, scale_max) "
            "VALUES (?, ?, ?, ?, 1, ?)",
            (g.user["id"], g.user["company"], name, description, scale_max),
        )
        for pos, (label, weight) in enumerate(parsed):
            dbm.execute(
                "INSERT INTO eval_criteria (template_id, label, weight, position) "
                "VALUES (?, ?, ?, ?)",
                (template_id, label, weight, pos),
            )
        if return_project:
            dbm.execute("UPDATE eval_projects SET template_id=? WHERE id=?", (template_id, return_project["id"]))
            dbm.execute("UPDATE evaluations SET template_id=? WHERE project_id=?", (template_id, return_project["id"]))
            log_activity(g.user["id"], f"created and attached a new scorecard ({name})")
            flash(f'Created "{name}" and set it as this project\'s scorecard.', "success")
            return redirect(url_for("buyer_project_detail", project_id=return_project["id"]))
        flash("Evaluation template created and shared with your team.", "success")
        return redirect(url_for("buyer_evaluations"))
    return render_template(
        "buyer/evaluation_new.html",
        form_name="", form_description="",
        form_rows=[("", 20)] * 5,
        max_criteria=MAX_EVAL_CRITERIA,
        scale_max=DEFAULT_EVAL_SCALE, min_scale=MIN_EVAL_SCALE, max_scale=MAX_EVAL_SCALE,
        return_project_id=return_project["id"] if return_project else None,
    )


@app.route("/app/buyer/evaluations/template/<int:template_id>/edit", methods=("GET", "POST"))
@role_required("buyer")
def buyer_evaluation_edit(template_id):
    # Lets a buyer add new success criteria to a template that's already
    # in use, or fix a label/weight on an existing one -- without ever
    # deleting a criterion row, since eval_scores references criterion_id
    # directly and any score already recorded against it would be orphaned
    # (or the delete would just fail outright on the foreign key). Renaming
    # or reweighting an existing row is safe either way: its id, and so
    # every score tied to it, is untouched.
    template = dbm.query("SELECT * FROM eval_templates WHERE id=?", (template_id,), one=True)
    if not template or template["company"] != g.user["company"]:
        flash("That template isn't available to your company.", "error")
        return redirect(url_for("buyer_evaluations"))
    existing = dbm.query(
        "SELECT * FROM eval_criteria WHERE template_id=? ORDER BY position", (template_id,)
    )

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        ids = request.form.getlist("criterion_id")
        labels = request.form.getlist("criterion_label")
        weights = request.form.getlist("criterion_weight")
        rows = list(zip(ids, labels, weights))
        # Rows with an id are existing criteria -- blanking the label just
        # leaves that row as it was (see the docstring above for why
        # removing one isn't offered). Rows with no id are new; blank ones
        # are skipped, same as evaluation_new.html.
        updates = [(cid, l.strip(), w) for cid, l, w in rows if cid and l.strip()]
        new_rows = [(l.strip(), w) for cid, l, w in rows if not cid and l.strip()]

        error = None
        if not name:
            error = "Give your template a name."
        elif len(updates) + len(new_rows) == 0:
            error = "A template needs at least one criterion."
        elif len(updates) + len(new_rows) > MAX_EVAL_CRITERIA:
            error = f"A template can have at most {MAX_EVAL_CRITERIA} criteria."
        else:
            total = 0
            parsed_updates = []
            for cid, label, w in updates:
                try:
                    weight = max(0, int(w))
                except (TypeError, ValueError):
                    weight = 0
                parsed_updates.append((cid, label, weight))
                total += weight
            parsed_new = []
            for label, w in new_rows:
                try:
                    weight = max(0, int(w))
                except (TypeError, ValueError):
                    weight = 0
                parsed_new.append((label, weight))
                total += weight
            if total != 100:
                error = f"Criteria weights must add up to 100% -- they currently add up to {total}%."

        if error:
            flash(error, "error")
            return render_template(
                "buyer/evaluation_edit.html",
                template=template,
                form_name=name, form_description=description,
                existing_rows=list(zip(ids, labels, weights)),
                new_rows=[("", "")],
                max_criteria=MAX_EVAL_CRITERIA,
            )

        dbm.execute(
            "UPDATE eval_templates SET name=?, description=? WHERE id=?",
            (name, description, template_id),
        )
        for cid, label, weight in parsed_updates:
            dbm.execute(
                "UPDATE eval_criteria SET label=?, weight=? WHERE id=? AND template_id=?",
                (label, weight, cid, template_id),
            )
        next_position = (max((c["position"] for c in existing), default=-1)) + 1
        for i, (label, weight) in enumerate(parsed_new):
            dbm.execute(
                "INSERT INTO eval_criteria (template_id, label, weight, position) VALUES (?, ?, ?, ?)",
                (template_id, label, weight, next_position + i),
            )
        flash("Template updated.", "success")
        return redirect(url_for("buyer_evaluations"))

    return render_template(
        "buyer/evaluation_edit.html",
        template=template,
        form_name=template["name"], form_description=template["description"],
        existing_rows=[(c["id"], c["label"], c["weight"]) for c in existing],
        new_rows=[("", "")],
        max_criteria=MAX_EVAL_CRITERIA,
    )


@app.route("/app/buyer/evaluations/template/<int:template_id>/delete", methods=("POST",))
@role_required("buyer")
def buyer_evaluation_delete(template_id):
    # Lets a company clean up its own scorecard library. Deliberately
    # scoped to templates THIS company owns (template["company"] check) --
    # never a template shared in from the future public library, which
    # belongs to whoever published it.
    template = dbm.query("SELECT * FROM eval_templates WHERE id=?", (template_id,), one=True)
    if not template or template["company"] != g.user["company"]:
        flash("That template isn't available to your company.", "error")
        return redirect(url_for("buyer_evaluations"))
    # If anyone has ever actually scored a vendor with this scorecard,
    # deleting it would erase that history outright (its eval_criteria rows
    # -- and the eval_scores tied to them -- would have to go with it, and
    # unlike switching scorecards on a project, there's no "switch back" to
    # undo this). So block it here rather than risk that silently.
    has_scores = dbm.query(
        "SELECT 1 FROM eval_scores s JOIN eval_criteria c ON c.id = s.criterion_id "
        "WHERE c.template_id=? LIMIT 1",
        (template_id,), one=True,
    )
    if has_scores:
        flash(
            f"“{template['name']}” already has scores recorded against it, so it can't be "
            f"deleted -- that would erase that evaluation history. Open any project still using it and "
            f"switch it to a different scorecard (or “No scorecard”) instead.",
            "error",
        )
        return redirect(url_for("buyer_evaluations"))
    # No scores recorded anywhere -- safe to delete. Any project still
    # pointing at this template (picked when nobody had scored anything
    # yet) just falls back to "no scorecard chosen yet," same as if its
    # owner had detached it from "Rename or change scorecard."
    affected_projects = dbm.query(
        "SELECT name FROM eval_projects WHERE template_id=?", (template_id,)
    )
    dbm.execute("UPDATE eval_projects SET template_id=NULL WHERE template_id=?", (template_id,))
    dbm.execute("UPDATE evaluations SET template_id=NULL WHERE template_id=?", (template_id,))
    dbm.execute("DELETE FROM eval_criteria WHERE template_id=?", (template_id,))
    dbm.execute("DELETE FROM eval_templates WHERE id=?", (template_id,))
    log_activity(g.user["id"], f"deleted an evaluation scorecard ({template['name']})")
    if affected_projects:
        names = ", ".join(p["name"] for p in affected_projects)
        flash(
            f"Deleted “{template['name']}”. {len(affected_projects)} project(s) using it "
            f"({names}) now show “No scorecard” -- pick a new one for them anytime.",
            "success",
        )
    else:
        flash(f"Deleted “{template['name']}”.", "success")
    return redirect(url_for("buyer_evaluations"))


@app.route("/app/buyer/evaluations/start-project", methods=("POST",))
@role_required("buyer")
def buyer_start_project():
    # Handles two entry points with one route: the single-vendor "Start
    # evaluation" button on a vendor's own profile page (vendor.html posts
    # one vendor_id), and the "Ready to evaluate" multi-select form on the
    # Evaluations tab (evaluations.html posts several, all sharing one
    # template + one project name) -- see MAX_EVAL_CRITERIA's neighbor
    # comment style for why this stays one route instead of two near-
    # identical ones.
    seen = set()
    vendor_ids = []
    for v in request.form.getlist("vendor_ids"):
        try:
            vid = int(v)
        except (TypeError, ValueError):
            continue
        if vid not in seen:
            seen.add(vid)
            vendor_ids.append(vid)
    template_id = request.form.get("template_id", "").strip()
    name = request.form.get("name", "").strip()

    fallback = request.referrer or url_for("buyer_evaluations")
    if not vendor_ids:
        flash("Choose at least one vendor to evaluate.", "error")
        return redirect(fallback)
    # A scorecard is optional now -- blank means "no scorecard yet, just
    # track these vendors together" (see buyer_project_update_meta and
    # buyer_evaluation_new for adding/creating one later). When one IS
    # chosen, it has to either belong to this company or be one another
    # company has marked shared -- see the "Scorecard from library shared
    # by other BuyersForce users" option on the New Evaluation form.
    if template_id:
        template_available = dbm.query(
            "SELECT 1 FROM eval_templates WHERE id=? AND (company=? OR is_shared=1)",
            (template_id, g.user["company"]), one=True,
        )
        if not template_available:
            flash("That template isn't available to you.", "error")
            return redirect(fallback)
    else:
        template_id = None

    # Re-starting an evaluation for a single vendor already being evaluated
    # against this exact template (e.g. clicking "Continue evaluation"
    # again from that vendor's profile) reopens that project instead of
    # spinning up a duplicate -- matches the old single-vendor behavior. A
    # multi-vendor batch from "Ready to evaluate" always starts a fresh
    # project, even if one vendor happens to overlap with a past one,
    # since that's a deliberate new round of comparison.
    if len(vendor_ids) == 1:
        existing = dbm.query(
            "SELECT * FROM evaluations WHERE template_id=? AND vendor_id=? AND company=? "
            "AND removed_at IS NULL",
            (template_id, vendor_ids[0], g.user["company"]), one=True,
        )
        if existing:
            return redirect(url_for("buyer_project_detail", project_id=existing["project_id"]))

    # A brand-new project always gets a deliberate, free-text name -- no
    # falling back to a vendor-names title. (Reopening an existing project
    # above never reaches this check, since no new project is created
    # there.) project_display_name() is kept around only as a safety net
    # for pre-existing projects created before this was required.
    if not name:
        flash("Give this evaluation project a name.", "error")
        return redirect(fallback)

    project_id = dbm.execute(
        "INSERT INTO eval_projects (template_id, company, name, created_by) VALUES (?, ?, ?, ?)",
        (template_id, g.user["company"], name, g.user["id"]),
    )
    vendor_names = []
    for vendor_id in vendor_ids:
        dbm.execute(
            "INSERT INTO evaluations (template_id, vendor_id, company, created_by, project_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (template_id, vendor_id, g.user["company"], g.user["id"], project_id),
        )
        existing_sl = dbm.query(
            "SELECT * FROM shortlist WHERE buyer_user_id=? AND vendor_id=?",
            (g.user["id"], vendor_id), one=True
        )
        if existing_sl:
            dbm.execute("UPDATE shortlist SET status='evaluating' WHERE id=?", (existing_sl["id"],))
        else:
            dbm.execute(
                "INSERT INTO shortlist (buyer_user_id, vendor_id, status) VALUES (?, ?, 'evaluating')",
                (g.user["id"], vendor_id),
            )
        vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
        if vendor:
            vendor_names.append(vendor["company_name"])
    if len(vendor_names) == 1:
        log_activity(g.user["id"], f"started an evaluation for {vendor_names[0]}")
    else:
        log_activity(g.user["id"], f"started an evaluation project for {', '.join(vendor_names)}")

    # "Bring your own document" step 6b: let a document already in hand
    # (a spreadsheet, an old checklist, an RFP) ride along as a project
    # artifact right from the start, instead of making them create the
    # project first and then go find the upload button. Reuses the exact
    # same storage/validation as the project page's own upload -- see
    # _read_uploaded_project_artifact and buyer_project_upload_artifact.
    uploads = [f for f in request.files.getlist("artifact_files") if f and f.filename]
    for f in uploads[:MAX_PROJECT_ARTIFACTS_PER_PROJECT]:
        data_url, size_bytes, error = _read_uploaded_project_artifact(f)
        if error:
            flash(error, "error")
            continue
        dbm.execute(
            "INSERT INTO eval_project_artifacts "
            "(project_id, filename, content_type, data_url, size_bytes, uploaded_by) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (project_id, f.filename, f.mimetype or "application/octet-stream", data_url, size_bytes, g.user["id"]),
        )
        log_activity(g.user["id"], f"uploaded {f.filename} to a new evaluation project")
    return redirect(url_for("buyer_project_detail", project_id=project_id))


# ---------------------------------------------------------------------------
# Frankie -- guided checklist (Evaluate Roadmap step 7). A step-by-step
# wizard that walks a buyer through the same four things they'd otherwise
# fill in across two separate forms (New Evaluation's vendor picker +
# scorecard-template fields, and "+ New Scorecard"'s criteria/weights/
# scale) -- vendor count, the vendors themselves (the scorecard's column
# headers), success criteria, and a rating scale -- then creates the
# template and starts the project in one step, via the exact same
# INSERTs buyer_evaluation_new/buyer_start_project use.
#
# The wizard's own shell (steps, nav, validation, the create route below)
# stays a structured form -- that part of the original design holds. But
# Kevin's follow-up: picking vendors by typing an exact name into a
# datalist didn't feel like "embedded AI" at all, so the vendor step (3)
# and criteria step (4) each now also get their own small, conversational
# Frankie, reusing the exact same run_chat_turn loop as Discover's chat
# (buyer_discover_chat) just scoped down to one tool apiece:
#   - buyer_frankie_vendor_chat -- directory-only vendor search (same
#     _ai_search_vendors helper Discover uses), surfaced as mini vendor
#     cards with a one-click "+ Add" straight into the wizard's own list.
#   - buyer_frankie_criteria_chat -- a conversational counterpart to the
#     quick one-click run_suggest_criteria button already below, via its
#     own propose_criteria tool, for a buyer who wants to steer the
#     suggestions ("more about compliance", "3 more") rather than take
#     one batch and hand-edit it.
# Both are additive, optional assists on top of the fully-manual path
# (typing a vendor name, typing your own criteria) that still works
# exactly as before -- neither can block the wizard if Frankie's AI is
# unavailable or errors.
# ---------------------------------------------------------------------------

# A sane cap on how many teammate rows buyer_frankie_create will process
# from one submission -- same role MAX_EVAL_CRITERIA plays for criteria
# rows. Very generous; no real buyer invites anywhere near this many
# teammates to a single evaluation in one go.
MAX_FRANKIE_TEAMMATES = 20


def _frankie_form_defaults():
    return {
        "form_name": "",
        "vendor_count": 3,
        "vendor_rows": [],
        "criterion_rows": [("", 20)] * 5,
        "scale_max": DEFAULT_EVAL_SCALE,
        "template_name": "",
        "template_description": "",
        "about": "",
        "teammate_rows": [("", "editor")],
    }


def _render_frankie_wizard(**overrides):
    ctx = _frankie_form_defaults()
    ctx.update(overrides)
    all_vendors = dbm.query("SELECT id, company_name FROM vendors ORDER BY company_name")
    return render_template(
        "buyer/evaluation_frankie.html",
        all_vendors=all_vendors,
        max_criteria=MAX_EVAL_CRITERIA, min_scale=MIN_EVAL_SCALE, max_scale=MAX_EVAL_SCALE,
        collab_roles=EVAL_COLLAB_ROLES,
        **ctx,
    )


@app.route("/app/buyer/evaluations/frankie")
@role_required("buyer")
def buyer_evaluation_frankie():
    return _render_frankie_wizard()


@app.route("/app/buyer/evaluations/frankie/suggest-criteria", methods=("POST",))
@role_required("buyer")
def buyer_frankie_suggest_criteria():
    """AJAX-only: the wizard's "Ask Frankie for ideas" button on the
    criteria step. Never raises on a missing/misconfigured API key or an
    Anthropic error -- those come back as a plain {"error": ...} the
    frontend shows a friendly inline note for, since this step is
    explicitly optional (a buyer can always just type their own
    criteria) and shouldn't be able to break the wizard."""
    project_name = request.form.get("project_name", "").strip()
    about = request.form.get("about", "").strip()
    existing_labels = [l.strip() for l in request.form.getlist("existing_labels") if l.strip()]

    vendor_ids = []
    for v in request.form.getlist("vendor_ids"):
        try:
            vendor_ids.append(int(v))
        except (TypeError, ValueError):
            continue
    vendor_rows = dbm.query(
        "SELECT company_name, category FROM vendors WHERE id = ANY(?)", (vendor_ids,)
    ) if vendor_ids else []
    vendor_names = [r["company_name"] for r in vendor_rows]
    categories = sorted({r["category"] for r in vendor_rows if r.get("category")})

    context_parts = []
    if project_name:
        context_parts.append(f"Evaluation project: {project_name}.")
    if vendor_names:
        context_parts.append(f"Vendors being compared: {', '.join(vendor_names)}.")
    if categories:
        context_parts.append(f"Vendor category/categories: {', '.join(categories)}.")
    if about:
        context_parts.append(f"What they're buying / what matters to them: {about}")
    context = " ".join(context_parts)

    result = ai_assistant.run_suggest_criteria(context, existing_labels)
    return jsonify(result)


def _ai_frankie_vendor_system_prompt(user, context):
    """System prompt for the wizard vendor step's embedded "Ask Frankie"
    chat (buyer_frankie_vendor_chat) -- same directory-only tool scope
    and "BuyersForce first" philosophy as Discover's Frankie in
    'directory' mode (_ai_discover_system_prompt), just framed around
    building this one scorecard instead of open-ended browsing, and
    proactive: Frankie should search as soon as there's enough to go
    on -- including on its very first reply, using whatever the buyer
    already typed into step 1 -- rather than waiting to be asked twice."""
    categories = ", ".join(all_technology_categories())
    segments = ", ".join(all_technology_segments())
    sizes = ", ".join(COMPANY_SIZE_BANDS)
    return (
        f"You are Frankie, BuyersForce's AI assistant, embedded in {user['name']}'s "
        f"\"Build with Frankie\" evaluation wizard on the Evaluate page. Right now "
        f"you're helping with ONE specific step: finding vendors to add to this "
        f"scorecard. {context}\n\n"
        f"VERIFIED DIRECTORY SEARCH ONLY\n"
        f"You can only search BuyersForce's own vetted vendor directory here, via "
        f"the search_vendors tool -- there's no web search in this wizard. Call "
        f"search_vendors as soon as you have enough to go on -- including "
        f"proactively on your very first reply when the buyer already described "
        f"what they need back in step 1 -- rather than asking them to repeat "
        f"themselves. Only ever call a result \"on BuyersForce\" if it actually "
        f"came back from the tool. Valid technology categories: {categories}. "
        f"Valid segments: {segments}. Valid company-size bands: {sizes}.\n\n"
        f"SEARCH THOROUGHLY\n"
        f"Always pass `query` with the buyer's own topic/phrase -- it matches "
        f"every field on a listing, including sub-category/segment tags and "
        f"freeform tags, not just the written description.\n\n"
        f"AFTER SEARCHING\n"
        f"The app already shows the full result cards right below your reply, "
        f"each with its own one-click \"+ Add\" button that drops it straight "
        f"into the scorecard -- so keep your reply to a short, warm sentence or "
        f"two (what you searched for, or that nothing matched) rather than "
        f"re-listing every vendor by name. If nothing matches, say so plainly and "
        f"suggest the buyer either try different wording or add a vendor "
        f"manually by name using the search box above this chat.\n\n"
        f"FORMATTING\n"
        f"If you ask a follow-up question or list more than a couple of things in "
        f"your own text, use a short bulleted list (one line per item, starting "
        f"with \"\u2022\") instead of a run-on sentence.\n\n"
        f"STYLE\n"
        f"Be concise, warm, and consultative -- a few sentences per turn, not a "
        f"wall of text."
    )


@app.route("/app/buyer/evaluations/frankie/vendor-chat", methods=("POST",))
@role_required("buyer")
def buyer_frankie_vendor_chat():
    """AJAX-only: the wizard vendor step's embedded "Ask Frankie" chat --
    the conversational counterpart to Discover's Frankie
    (buyer_discover_chat), scoped to this one scorecard and
    directory-only (no web_search, no suggest_vendor -- a buyer who
    wants to add something outside BuyersForce still does that from
    Discover itself). Reuses the exact same _ai_search_vendors helper and
    run_chat_turn loop as Discover; a picked vendor gets added to the
    wizard's own list client-side via the same addVendorRow() the manual
    search box already uses, not a server round-trip, so there's no
    separate "add" endpoint here."""
    if request.content_length and request.content_length > _AI_CHAT_MAX_REQUEST_BYTES:
        return jsonify({
            "reply": "This conversation has gotten pretty long -- could you start a fresh one?",
            "messages": [], "vendor_results": [], "error": "too_large",
        }), 200

    data = request.get_json(silent=True) or {}
    history = data.get("messages")
    if not isinstance(history, list):
        history = []
    user_message = (data.get("message") or "").strip()[:2000]
    if not user_message:
        return jsonify({"error": "empty_message"}), 400

    project_name = (data.get("project_name") or "").strip()[:200]
    about = (data.get("about") or "").strip()[:1000]
    context_bits = []
    if project_name:
        context_bits.append(f'The evaluation project is named "{project_name}".')
    if about:
        context_bits.append(f"What the buyer said they're evaluating: {about}")
    context = " ".join(context_bits) or "No extra context given yet -- ask what they're looking for."

    def handle_search_vendors(tool_input):
        try:
            requested_limit = int(tool_input.get("limit") or 12)
        except (TypeError, ValueError):
            requested_limit = 12
        vendors = _ai_search_vendors(
            query=tool_input.get("query"),
            categories=tool_input.get("technology_categories") or [],
            segments=tool_input.get("segments") or [],
            company_size=tool_input.get("company_size"),
            ownership_status=tool_input.get("ownership_status"),
            limit=requested_limit,
        )
        summary = [{
            "id": v["id"], "company_name": v["company_name"], "category": v["category"],
            "tagline": v.get("tagline") or (v.get("description") or "")[:160],
            "company_size": v.get("company_size"), "hq_location": v.get("hq_location"),
            "founded_year": v.get("founded_year"),
        } for v in vendors]
        # Trimmed, frontend-facing shape -- just enough to render a mini
        # card and let the buyer add it; same idea as Discover's chat,
        # minus fields this wizard's cards don't show.
        frontend_vendors = [{
            "id": v["id"], "company_name": v["company_name"], "category": v["category"],
            "tagline": v.get("tagline") or (v.get("description") or "")[:160],
            "accent": v.get("accent"), "initials": v.get("initials"), "logo_url": v.get("logo_url"),
        } for v in vendors]
        return json.dumps(summary), frontend_vendors

    system_prompt = _ai_frankie_vendor_system_prompt(g.user, context)
    tools = ai_assistant.build_directory_tools(
        all_technology_categories(), all_technology_segments(), COMPANY_SIZE_BANDS
    )
    result = ai_assistant.run_chat_turn(
        system_prompt=system_prompt, tools=tools,
        tool_handlers={"search_vendors": handle_search_vendors},
        history=history, user_message=user_message,
    )
    return jsonify(result)


def _ai_frankie_criteria_system_prompt(user, context):
    """System prompt for the wizard criteria step's embedded,
    conversational "Refine with Frankie" assistant
    (buyer_frankie_criteria_chat) -- the back-and-forth counterpart to
    the quick one-click run_suggest_criteria button above. Frankie
    proposes via the propose_criteria tool (never free text) so every
    suggestion renders as its own one-click chip."""
    return (
        f"You are Frankie, BuyersForce's AI assistant, embedded in {user['name']}'s "
        f"\"Build with Frankie\" evaluation wizard on the Evaluate page. Right now "
        f"you're helping with ONE specific step: proposing success criteria for "
        f"this scorecard. {context}\n\n"
        f"Propose criteria the buyer will score each vendor against -- concrete "
        f"and specific to what's being evaluated (e.g. \"Ease of integration\", "
        f"\"Total cost of ownership\", \"SOC 2 compliance\"), never generic filler "
        f"like \"Quality\" or \"Good value\". Call propose_criteria whenever you "
        f"have one or more to suggest, including proactively on your very first "
        f"reply once you have enough context -- don't make the buyer ask first. "
        f"If you genuinely need more context (what they're buying, what matters "
        f"most), ask one brief question before proposing anything.\n\n"
        f"The app renders each criterion you propose as its own chip with a "
        f"one-click Add button, alongside whatever short reply you write -- keep "
        f"that reply to a sentence or two, since the chips do the showing, and "
        f"never repeat a criterion already on the buyer's list. If the buyer asks "
        f"for more, fewer, or a different emphasis (e.g. \"more about "
        f"compliance\", \"give me 3 more\", \"less about cost\"), propose a "
        f"fresh batch that fits that ask.\n\n"
        f"STYLE\n"
        f"Be concise, warm, and consultative -- a few sentences per turn, not a "
        f"wall of text."
    )


@app.route("/app/buyer/evaluations/frankie/criteria-chat", methods=("POST",))
@role_required("buyer")
def buyer_frankie_criteria_chat():
    """AJAX-only: the wizard criteria step's embedded, conversational
    "Refine with Frankie" chat -- sits alongside the quick one-click
    "Ask Frankie for ideas" button (buyer_frankie_suggest_criteria) as a
    back-and-forth alternative for a buyer who wants to steer what gets
    suggested ("more about compliance", "give me 3 more") rather than
    take one batch and edit it by hand. Every suggestion still only ever
    reaches the form when the buyer clicks that criterion's own "+ Add"
    chip -- nothing here writes to the form directly."""
    if request.content_length and request.content_length > _AI_CHAT_MAX_REQUEST_BYTES:
        return jsonify({
            "reply": "This conversation has gotten pretty long -- could you start a fresh one?",
            "messages": [], "criteria_suggestions": [], "error": "too_large",
        }), 200

    data = request.get_json(silent=True) or {}
    history = data.get("messages")
    if not isinstance(history, list):
        history = []
    user_message = (data.get("message") or "").strip()[:2000]
    if not user_message:
        return jsonify({"error": "empty_message"}), 400

    project_name = (data.get("project_name") or "").strip()[:200]
    about = (data.get("about") or "").strip()[:1000]
    existing_labels = [l.strip() for l in (data.get("existing_labels") or []) if l and l.strip()][:MAX_EVAL_CRITERIA]

    vendor_ids = []
    for raw in (data.get("vendor_ids") or []):
        try:
            vendor_ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    vendor_names = []
    if vendor_ids:
        rows = dbm.query("SELECT company_name FROM vendors WHERE id = ANY(?)", (vendor_ids,))
        vendor_names = [r["company_name"] for r in rows]

    context_bits = []
    if project_name:
        context_bits.append(f'The evaluation project is named "{project_name}".')
    if vendor_names:
        context_bits.append(f"Vendors being compared: {', '.join(vendor_names)}.")
    if about:
        context_bits.append(f"What the buyer said they're buying: {about}")
    if existing_labels:
        context_bits.append(f"Criteria already on the scorecard -- never repeat these: {', '.join(existing_labels)}.")
    context = " ".join(context_bits) or "No extra context given yet -- ask what they're buying."

    def handle_propose_criteria(tool_input):
        existing_lower = {e.lower() for e in existing_labels}
        seen = set()
        cleaned = []
        for item in (tool_input.get("criteria") or []):
            if not isinstance(item, str):
                continue
            label = item.strip().strip("-\u2022").strip()
            if not label or len(label) > 60:
                continue
            key = label.lower()
            if key in existing_lower or key in seen:
                continue
            seen.add(key)
            cleaned.append(label)
            if len(cleaned) >= 8:
                break
        return json.dumps({"added": cleaned}), cleaned

    system_prompt = _ai_frankie_criteria_system_prompt(g.user, context)
    tools = ai_assistant.build_criteria_tools()
    result = ai_assistant.run_chat_turn(
        system_prompt=system_prompt, tools=tools,
        tool_handlers={"propose_criteria": handle_propose_criteria},
        history=history, user_message=user_message,
    )
    result["criteria_suggestions"] = (result.get("tool_side_channels") or {}).get("propose_criteria") or []
    return jsonify(result)


@app.route("/app/buyer/evaluations/frankie/create", methods=("POST",))
@role_required("buyer")
def buyer_frankie_create():
    name = request.form.get("name", "").strip()
    try:
        vendor_count = int(request.form.get("vendor_count", 3))
    except (TypeError, ValueError):
        vendor_count = 3

    seen = set()
    vendor_ids = []
    for v in request.form.getlist("vendor_ids"):
        try:
            vid = int(v)
        except (TypeError, ValueError):
            continue
        if vid not in seen:
            seen.add(vid)
            vendor_ids.append(vid)

    template_name = request.form.get("template_name", "").strip() or (f"{name} Scorecard" if name else "")
    template_description = request.form.get("template_description", "").strip()
    about = request.form.get("about", "").strip()

    labels = request.form.getlist("criterion_label")
    weights = request.form.getlist("criterion_weight")
    filled = [(l.strip(), w) for l, w in zip(labels, weights) if l.strip()]

    try:
        scale_max = int(request.form.get("scale_max", DEFAULT_EVAL_SCALE))
    except (TypeError, ValueError):
        scale_max = DEFAULT_EVAL_SCALE
    scale_max = max(MIN_EVAL_SCALE, min(MAX_EVAL_SCALE, scale_max))

    teammate_emails = request.form.getlist("teammate_email")
    teammate_roles = request.form.getlist("teammate_role")

    def _sticky_vendor_rows():
        if not vendor_ids:
            return []
        rows = dbm.query(
            "SELECT id, company_name FROM vendors WHERE id = ANY(?) ORDER BY company_name", (vendor_ids,)
        )
        return rows

    error = None
    parsed = []
    if not name:
        error = "Give this evaluation project a name."
    elif not vendor_ids:
        error = "Add at least one vendor to compare."
    elif not template_name:
        error = "Give your scorecard a name."
    elif not filled:
        error = "Add at least one success criterion -- that's the whole point of Frankie's checklist!"
    elif len(filled) > MAX_EVAL_CRITERIA:
        error = f"A scorecard can have at most {MAX_EVAL_CRITERIA} criteria."
    else:
        total = 0
        for label, w in filled:
            try:
                weight = max(0, int(w))
            except (TypeError, ValueError):
                weight = 0
            parsed.append((label, weight))
            total += weight
        if total != 100:
            error = f"Criteria weights must add up to 100% -- they currently add up to {total}%."

    if error:
        flash(error, "error")
        return _render_frankie_wizard(
            form_name=name, vendor_count=vendor_count, vendor_rows=_sticky_vendor_rows(),
            criterion_rows=list(zip(labels, weights)) or [("", "")],
            scale_max=scale_max, template_name=template_name,
            template_description=template_description, about=about,
            teammate_rows=list(zip(teammate_emails, teammate_roles)) or [("", "editor")],
        )

    template_id = dbm.execute(
        "INSERT INTO eval_templates (owner_user_id, company, name, description, is_shared, scale_max) "
        "VALUES (?, ?, ?, ?, 1, ?)",
        (g.user["id"], g.user["company"], template_name, template_description, scale_max),
    )
    for pos, (label, weight) in enumerate(parsed):
        dbm.execute(
            "INSERT INTO eval_criteria (template_id, label, weight, position) VALUES (?, ?, ?, ?)",
            (template_id, label, weight, pos),
        )

    project_id = dbm.execute(
        "INSERT INTO eval_projects (template_id, company, name, created_by) VALUES (?, ?, ?, ?)",
        (template_id, g.user["company"], name, g.user["id"]),
    )
    vendor_names = []
    for vendor_id in vendor_ids:
        dbm.execute(
            "INSERT INTO evaluations (template_id, vendor_id, company, created_by, project_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (template_id, vendor_id, g.user["company"], g.user["id"], project_id),
        )
        existing_sl = dbm.query(
            "SELECT * FROM shortlist WHERE buyer_user_id=? AND vendor_id=?",
            (g.user["id"], vendor_id), one=True,
        )
        if existing_sl:
            dbm.execute("UPDATE shortlist SET status='evaluating' WHERE id=?", (existing_sl["id"],))
        else:
            dbm.execute(
                "INSERT INTO shortlist (buyer_user_id, vendor_id, status) VALUES (?, ?, 'evaluating')",
                (g.user["id"], vendor_id),
            )
        vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
        if vendor:
            vendor_names.append(vendor["company_name"])

    log_activity(g.user["id"], f"built an evaluation with Frankie for {', '.join(vendor_names) or 'a vendor'}")
    flash(f'Built "{name}" with Frankie -- {len(parsed)} criteria, {len(vendor_names)} vendor{"s" if len(vendor_names) != 1 else ""}.', "success")

    project_for_invites = {"id": project_id, "company": g.user["company"]}
    seen_teammate_emails = set()
    invited_count = 0
    for raw_email, raw_role in list(zip(teammate_emails, teammate_roles))[:MAX_FRANKIE_TEAMMATES]:
        candidate = (raw_email or "").strip().lower()
        if not candidate or candidate in seen_teammate_emails:
            continue
        seen_teammate_emails.add(candidate)
        ok, message = _grant_project_access(project_for_invites, candidate, raw_role, g.user)
        flash(message, "success" if ok else "error")
        if ok:
            invited_count += 1
            log_activity(g.user["id"], f"gave {candidate} access to an evaluation project")

    return redirect(url_for("buyer_project_detail", project_id=project_id))


@app.route("/app/buyer/evaluations/project/<int:project_id>", methods=("GET", "POST"))
@role_required("buyer")
def buyer_project_detail(project_id):
    project, my_role = eval_project_or_404(project_id, g.user)
    # 'editor'/'owner' can score; 'commenter' can only leave feedback
    # (comments, with no score attached -- see eval_scores.score in
    # schema.sql); 'viewer' is read-only and can't POST at all.
    can_edit = my_role in ("owner", "editor")
    can_comment = my_role in ("owner", "editor", "commenter")
    # template_id can be NULL -- a project started with "No scorecard", or
    # one that had its scorecard removed (see buyer_project_update_meta).
    # template/criteria both just go empty rather than erroring; every
    # scoring calc below (_aggregate_evaluation_scores etc.) already
    # degrades cleanly with an empty criteria list.
    template = dbm.query(
        "SELECT * FROM eval_templates WHERE id=?", (project["template_id"],), one=True
    ) if project["template_id"] else None
    criteria = dbm.query(
        "SELECT * FROM eval_criteria WHERE template_id=? ORDER BY position", (project["template_id"],)
    ) if project["template_id"] else []
    evals = dbm.query(
        "SELECT e.*, v.company_name, v.accent, v.initials, v.wiki_logo_url, v.logo_link_url, v.logo_upload_data_url, v.website "
        "FROM evaluations e JOIN vendors v ON v.id = e.vendor_id "
        "WHERE e.project_id=? AND e.removed_at IS NULL ORDER BY e.id",
        (project_id,),
    )
    if not evals:
        abort(404)
    is_closed = project["status"] == "closed"

    if request.method == "POST":
        # A closed project is read-only until it's reopened -- otherwise a
        # stray resubmit of this same form (or someone editing in another
        # tab) could quietly change scores behind a recorded outcome.
        if is_closed:
            flash("This evaluation is closed. Reopen it to make changes.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))
        if not can_comment:
            flash("You have view-only access to this evaluation.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))
        # Every criterion x vendor cell in the grid is its own score/comment
        # field, keyed by that vendor's evaluation id so scoring one
        # vendor's "Ease of integration" never collides with another's --
        # see the criterion-cell markup in project_detail.html.
        for ev in evals:
            for c in criteria:
                raw_score = request.form.get(f"score_{ev['id']}_{c['id']}")
                comment = request.form.get(f"comment_{ev['id']}_{c['id']}", "").strip()
                # A commenter's score radios are disabled in the template
                # (and thus never show up in the submitted form at all) --
                # can_edit here is belt-and-suspenders against a
                # hand-crafted request from someone who's only a commenter.
                if can_edit and raw_score == "skip":
                    dbm.execute(
                        "INSERT INTO eval_scores (evaluation_id, criterion_id, user_id, score, comment, skipped) "
                        "VALUES (?, ?, ?, NULL, ?, 1) ON CONFLICT(evaluation_id, criterion_id, user_id) "
                        "DO UPDATE SET score=NULL, skipped=1, comment=excluded.comment",
                        (ev["id"], c["id"], g.user["id"], comment),
                    )
                    continue
                score_val = None
                if can_edit and raw_score:
                    try:
                        score_val = int(raw_score)
                    except (TypeError, ValueError):
                        score_val = None
                    else:
                        # Belt-and-suspenders: the radio buttons already
                        # stop at this template's scale_max, but clamp
                        # here too in case of a hand-crafted request.
                        score_val = max(1, min(template["scale_max"], score_val))
                if score_val is None and not comment:
                    continue  # nothing to save for this cell
                dbm.execute(
                    "INSERT INTO eval_scores (evaluation_id, criterion_id, user_id, score, comment) "
                    "VALUES (?, ?, ?, ?, ?) ON CONFLICT(evaluation_id, criterion_id, user_id) "
                    # COALESCE, not a flat overwrite: a commenter (or an
                    # editor who left the score blank) submits score_val
                    # NULL, which must never clobber a score already on
                    # record for this cell.
                    "DO UPDATE SET score=COALESCE(excluded.score, eval_scores.score), "
                    "skipped=CASE WHEN excluded.score IS NULL THEN eval_scores.skipped ELSE 0 END, "
                    "comment=excluded.comment",
                    (ev["id"], c["id"], g.user["id"], score_val, comment),
                )
        log_activity(
            g.user["id"],
            f"submitted scores for {', '.join(ev['company_name'] for ev in evals)}",
        )
        flash("Your scores were saved.", "success")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    is_leader = my_role == "owner"
    eval_ids = [ev["id"] for ev in evals]
    finals = team_eval.final_scores(eval_ids) if is_leader else {}
    picks = team_eval.picks(eval_ids, g.user["id"])
    vendor_columns = []
    any_scores = False
    for ev in evals:
        scores = dbm.query("SELECT * FROM eval_scores WHERE evaluation_id=?", (ev["id"],))
        any_scores = any_scores or any(s["score"] is not None for s in scores)
        my_scores = {s["criterion_id"]: s for s in scores if s["user_id"] == g.user["id"]}
        # Scorecards are private: only the project leader sees the team's.
        cells, overall, _ = _aggregate_evaluation_scores(
            criteria, scores if is_leader else list(my_scores.values()))
        team_avg = {cid: cell["avg"] for cid, cell in cells.items()}
        # Everyone sees their own weighted total and the team's average total
        # (Kj, 2027-01-02). Anyone else's scorecard stays with the leader.
        my_overall = _aggregate_evaluation_scores(criteria, list(my_scores.values()))[1]
        team_overall = _aggregate_evaluation_scores(criteria, scores)[1]
        final_overall = team_eval.apply_final(criteria, ev["id"], cells, finals) if is_leader else None
        for cid in cells:
            cells[cid]["my_score"] = my_scores.get(cid)
            cells[cid]["team_avg"] = team_avg[cid]
            cells[cid]["final"] = finals.get((ev["id"], cid))
        pick = picks.get(ev["id"])
        vendor_columns.append({
            "evaluation_id": ev["id"], "vendor_id": ev["vendor_id"],
            "company_name": ev["company_name"], "accent": ev["accent"], "initials": ev["initials"],
            "logo_url": vendor_display_logo_url(ev),
            "website": ev["website"],
            "gartner_peer_note": ev["gartner_peer_note"],
            "gartner_rating": ev["gartner_rating"],
            "gartner_url": gartner_peer_insights_url(ev["company_name"]),
            "overall": team_overall, "my_overall": my_overall, "final_overall": final_overall,
            "cells": cells,
            "adjusted": any((ev["id"], c["id"]) in finals for c in criteria),
            "manual_rank": pick["pick_rank"] if pick else None,
            "manual_rank_note": pick["note"] if pick else "",
            "notified_at": ev["award_notified_at"], "notified_as": ev["award_notified_as"],
            "notify_choice": ev["notify_choice"],
        })
    # any_scores is used only
    # to decide whether switching scorecards (see buyer_project_update_meta)
    # needs a "this will hide some scores" warning first.

    # Highlights the top two vendors on each of the grid's two independent
    # rating schemes -- the weighted score (score_rank) and the Gartner
    # star rating (gartner_rank) -- green for 1st, yellow for 2nd (see
    # _assign_top_two_rank's docstring and .rank-first/.rank-second in
    # style.css). The two schemes are ranked separately, so a vendor can
    # be 1st on one and unranked -- or even 2nd -- on the other.
    _assign_top_two_rank(vendor_columns, "overall", "score_rank")
    _assign_top_two_rank(vendor_columns, "gartner_rating", "gartner_rank")

    project_name = project_display_name(project["name"], [v["company_name"] for v in vendor_columns])

    # "Add or Remove a Vendor": one combined search box covers both --
    # a late entry the team wants pulled into the same scorecard instead
    # of starting a separate one, or one already in it they've decided
    # to eliminate (see buyer_project_vendor_action). The candidate list
    # has to include every active vendor (to add) AND every vendor
    # currently in this project (to remove), even one a seller later
    # delisted company-wide -- otherwise typing that name wouldn't
    # resolve to anything.
    in_project_ids = [ev["vendor_id"] for ev in evals]
    vendor_action_candidates = dbm.query(
        "SELECT id, company_name FROM vendors WHERE status='active' "
        "OR id IN (SELECT vendor_id FROM evaluations WHERE project_id=? AND removed_at IS NULL) "
        "ORDER BY company_name",
        (project_id,),
    )

    outcome_vendor = None
    no_award_reasons = []
    closed_by_name = None
    if is_closed:
        if project["selected_vendor_id"]:
            outcome_vendor = next(
                (v for v in vendor_columns if v["vendor_id"] == project["selected_vendor_id"]), None
            )
        else:
            reason_rows = dbm.query(
                "SELECT reason FROM eval_project_no_award_reasons WHERE project_id=?", (project_id,)
            )
            no_award_reasons = [NO_AWARD_REASON_LABELS.get(r["reason"], r["reason"]) for r in reason_rows]
        if project["closed_by"]:
            closer = dbm.query("SELECT name FROM users WHERE id=?", (project["closed_by"],), one=True)
            closed_by_name = closer["name"] if closer else None

    # Team access card, owner-only (see the "Team access" section of
    # project_detail.html) -- everyone else's role is already settled by
    # my_role above and isn't something they can change themselves.
    collaborators = []
    owner = None
    if my_role == "owner":
        collaborators = dbm.query(
            "SELECT c.*, u.name user_name FROM eval_project_collaborators c "
            "LEFT JOIN users u ON u.id = c.user_id WHERE c.project_id=? ORDER BY c.created_at",
            (project_id,),
        )
    else:
        owner = dbm.query("SELECT name, email FROM users WHERE id=?", (project["created_by"],), one=True)

    # Project artifacts (supporting documents) -- visible to anyone with
    # access to the project; only the owner/editors get the upload form
    # and remove buttons in the template (gated there on can_edit).
    artifacts = dbm.query(
        "SELECT a.*, u.name uploaded_by_name FROM eval_project_artifacts a "
        "LEFT JOIN users u ON u.id = a.uploaded_by WHERE a.project_id=? AND (a.leader_only=0 OR ?=1) "
        "ORDER BY a.created_at DESC, a.id DESC",
        (project_id, int(is_leader)),
    )

    # For the "Rename or change scorecard" picklist -- mirrors the New
    # Evaluation form on the Evaluate list page: your own templates,
    # plus every other company's shared ones (see buyer_evaluations'
    # shared_templates comment -- is_shared defaults to 1 and nothing
    # ever turns it off, so this is just finally reading it).
    all_templates = dbm.query(
        "SELECT * FROM eval_templates WHERE company=? ORDER BY created_at DESC", (g.user["company"],)
    )
    shared_templates = dbm.query(
        "SELECT * FROM eval_templates WHERE is_shared=1 AND company != ? ORDER BY company, name",
        (g.user["company"],),
    )
    if not template:
        scorecard_initial_mode = "later"
    elif template["company"] == g.user["company"]:
        scorecard_initial_mode = "mine"
    else:
        scorecard_initial_mode = "shared"

    # vendor rows for the settings menu's message / invite buttons
    outreach_vendors = dbm.query(
        f"SELECT * FROM vendors WHERE id IN ({','.join('?' * len(in_project_ids))}) ORDER BY company_name",
        tuple(in_project_ids))

    return render_template(
        "buyer/project_detail.html", outreach_vendors=outreach_vendors,
        project=project, project_name=project_name, template=template,
        all_templates=all_templates, shared_templates=shared_templates,
        scorecard_initial_mode=scorecard_initial_mode, any_scores=any_scores,
        criteria=criteria, vendors=vendor_columns,
        vendor_action_candidates=vendor_action_candidates, in_project_vendor_ids=in_project_ids,
        is_closed=is_closed, outcome_vendor=outcome_vendor, no_award_reasons=no_award_reasons,
        no_award_other_text=project["no_award_other_text"], no_award_reason_options=NO_AWARD_REASONS,
        closed_by_name=closed_by_name,
        my_role=my_role, can_edit=can_edit, can_comment=can_comment,
        collaborators=collaborators, collab_roles=EVAL_COLLAB_ROLES, owner=owner,
        artifacts=artifacts, max_artifact_mb=MAX_PROJECT_ARTIFACT_BYTES // (1024 * 1024),
        is_leader=is_leader, owner_name=team_eval.user_name(project["created_by"]),
        team=team_eval.team(project, criteria, evals) if is_leader else [],
        notices=team_eval.notices(project, vendor_columns) if is_leader and is_closed else [],
        final_picks=team_eval.final_picks(project) if is_leader else {},
        close_vendors=team_eval.notices(project, vendor_columns) if is_leader and not is_closed else [],
    )


@app.route("/app/buyer/evaluations/project/<int:project_id>/update-meta", methods=("POST",))
@role_required("buyer")
def buyer_project_update_meta(project_id):
    # Project name and scorecard template are editable at any time, by
    # design -- unlike every other edit on this page, this is NOT gated on
    # is_closed. Switching templates never deletes a score: a score stays
    # in eval_scores forever (same "nothing is hard-deleted" rule as the
    # rest of Evaluate), it just stops showing here if its criterion isn't
    # on the new template, and reappears if the project is switched back.
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role != "owner":
        flash("Only the project leader can rename this evaluation or change its scorecard.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    name = request.form.get("name", "").strip()
    if not name:
        flash("Give this evaluation project a name.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    # Blank selection means "No scorecard" -- detaches the current one
    # (if any) without deleting anything it's scored. Kept distinct from
    # the "choose a scorecard" error below, which is really a malformed
    # request (a non-numeric, non-empty value).
    raw_template_id = request.form.get("template_id", "").strip()
    new_template_id = None
    if raw_template_id:
        try:
            new_template_id = int(raw_template_id)
        except (TypeError, ValueError):
            flash("Choose a scorecard template.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))
        template_owned = dbm.query(
            "SELECT 1 FROM eval_templates WHERE id=? AND (company=? OR is_shared=1)",
            (new_template_id, g.user["company"]), one=True,
        )
        if not template_owned:
            flash("That scorecard template isn't available to you.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))

    dbm.execute(
        "UPDATE eval_projects SET name=?, template_id=? WHERE id=?",
        (name, new_template_id, project_id),
    )
    # evaluations.template_id just mirrors the project's -- see its
    # schema.sql comment -- so keep it in sync rather than let it go
    # stale.
    dbm.execute("UPDATE evaluations SET template_id=? WHERE project_id=?", (new_template_id, project_id))
    if new_template_id != project["template_id"]:
        if new_template_id is None:
            log_activity(g.user["id"], f"removed the scorecard from an evaluation project ({name})")
        else:
            log_activity(g.user["id"], f"switched the scorecard on an evaluation project to {name}")
    else:
        log_activity(g.user["id"], f"renamed an evaluation project to {name}")
    flash("Project updated.", "success")
    return redirect(url_for("buyer_project_detail", project_id=project_id))


@app.route("/app/buyer/evaluations/project/<int:project_id>/vendor-action", methods=("POST",))
@role_required("buyer")
def buyer_project_vendor_action(project_id):
    # One route behind the combined "Add or Remove a Vendor" box on
    # project_detail.html -- a buyer searches for a vendor by name and
    # picks which to do. Unlike most "remove" actions on this page,
    # removing a vendor here is NOT the usual "nothing is hard-deleted"
    # soft-hide -- the project_detail.html UI warns up front that a
    # vendor's rating history is deleted when they're removed, so this
    # route actually deletes that vendor's eval_scores rows (every score
    # and comment left on it) for real. The evaluations row itself stays,
    # flagged via removed_at/removed_by (so it drops out of the
    # comparison grid, counts correctly against the "at least one
    # vendor" rule below, and can be reused if the same vendor is added
    # back) -- but adding it back starts that vendor's scoring fresh,
    # since its history is really gone.
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role not in ("owner", "editor"):
        flash("You have view-only access to this evaluation.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    if project["status"] == "closed":
        flash("This evaluation is closed. Reopen it to add or remove a vendor.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    action = request.form.get("action", "")
    try:
        vendor_id = int(request.form.get("vendor_id", ""))
    except (TypeError, ValueError):
        flash("Choose a vendor first.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    existing = dbm.query(
        "SELECT * FROM evaluations WHERE project_id=? AND vendor_id=?", (project_id, vendor_id), one=True
    )

    if action == "remove":
        if my_role != "owner":
            flash("Only the project leader can remove a vendor.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))
        if not existing or existing["removed_at"] is not None:
            flash("That vendor isn't part of this evaluation.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))
        still_in = dbm.query(
            "SELECT COUNT(*) n FROM evaluations WHERE project_id=? AND removed_at IS NULL",
            (project_id,), one=True,
        )["n"]
        if still_in <= 1:
            flash(
                "An evaluation needs at least one vendor -- add a replacement before removing "
                "the last one, or close the evaluation instead.", "error",
            )
            return redirect(url_for("buyer_project_detail", project_id=project_id))
        vendor = dbm.query("SELECT company_name FROM vendors WHERE id=?", (vendor_id,), one=True)
        # The actual deletion the project_detail.html warning promises --
        # every score and comment any reviewer left for this vendor on
        # this evaluation, gone for good (not recoverable the way
        # switching scorecards or reopening a project is elsewhere).
        dbm.execute("DELETE FROM eval_scores WHERE evaluation_id=?", (existing["id"],))
        dbm.execute("DELETE FROM eval_picks WHERE evaluation_id=?", (existing["id"],))
        dbm.execute("DELETE FROM eval_final_scores WHERE evaluation_id=?", (existing["id"],))
        dbm.execute(
            "UPDATE evaluations SET removed_at=?, removed_by=? WHERE id=?",
            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), g.user["id"], existing["id"]),
        )
        # Can't actually happen today -- removal is blocked on a closed
        # project, and that's the only state selected_vendor_id is ever
        # set in -- belt-and-suspenders in case that changes later.
        if project["selected_vendor_id"] == vendor_id:
            dbm.execute("UPDATE eval_projects SET selected_vendor_id=NULL WHERE id=?", (project_id,))
        vendor_name = vendor["company_name"] if vendor else "A vendor"
        log_activity(g.user["id"], f"removed {vendor_name} (and its rating history) from an evaluation project")
        flash(f"{vendor_name} removed from this evaluation, and its rating history was deleted.", "success")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    elif action == "add":
        if existing and existing["removed_at"] is None:
            flash("That vendor is already part of this evaluation.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))
        vendor = dbm.query("SELECT * FROM vendors WHERE id=? AND status='active'", (vendor_id,), one=True)
        if not vendor:
            flash("That vendor isn't available.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))
        if existing:
            # Reuses the same row rather than inserting a duplicate --
            # its scores are already gone (deleted on removal, above),
            # so this just un-hides it with a clean slate, same as a
            # vendor added for the first time.
            dbm.execute(
                "UPDATE evaluations SET removed_at=NULL, removed_by=NULL WHERE id=?", (existing["id"],)
            )
        else:
            dbm.execute(
                "INSERT INTO evaluations (template_id, vendor_id, company, created_by, project_id) "
                "VALUES (?, ?, ?, ?, ?)",
                (project["template_id"], vendor_id, g.user["company"], g.user["id"], project_id),
            )
        existing_sl = dbm.query(
            "SELECT * FROM shortlist WHERE buyer_user_id=? AND vendor_id=?", (g.user["id"], vendor_id), one=True
        )
        if existing_sl:
            dbm.execute("UPDATE shortlist SET status='evaluating' WHERE id=?", (existing_sl["id"],))
        else:
            dbm.execute(
                "INSERT INTO shortlist (buyer_user_id, vendor_id, status) VALUES (?, ?, 'evaluating')",
                (g.user["id"], vendor_id),
            )
        log_activity(g.user["id"], f"added {vendor['company_name']} to an evaluation project")
        flash(f"{vendor['company_name']} added to this evaluation.", "success")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    else:
        flash("Choose whether to add or remove this vendor.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))


@app.route("/app/buyer/evaluations/project/<int:project_id>/vendor-rank", methods=("POST",))
@role_required("buyer")
def buyer_project_set_vendor_rank(project_id):
    # The "Your pick" select on project_detail.html -- a buyer's own
    # gut-feel ranking of a vendor, separate from (and allowed to
    # disagree with) the weighted scorecard math. See manual_rank's
    # comment in schema.sql. It auto-submits on change via JS (no visible
    # save button), so this route is deliberately quiet: no flash, just a
    # redirect back to the page, which re-renders with the new
    # green/yellow highlight already applied.
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role not in ("owner", "editor"):
        flash("You have view-only access to this evaluation.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    if project["status"] == "closed":
        flash("This evaluation is closed. Reopen it to change rankings.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    try:
        evaluation_id = int(request.form.get("evaluation_id", ""))
    except (TypeError, ValueError):
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    raw_rank = request.form.get("manual_rank", "").strip()
    rank_val = None
    if raw_rank:
        try:
            rank_val = int(raw_rank)
        except (TypeError, ValueError):
            rank_val = None
    # The rationale textarea saves through this same route (it posts
    # whatever the select is currently set to alongside it) -- belt-and-
    # suspenders length cap matching no_award_other_text's.
    note_val = request.form.get("manual_rank_note", "").strip()[:500]
    # Scoped to this project (and to a vendor still in it) so a
    # hand-crafted request can't rank an evaluation on another project.
    if dbm.query("SELECT 1 FROM evaluations WHERE id=? AND project_id=? AND removed_at IS NULL",
                 (evaluation_id, project_id), one=True):
        dbm.execute(
            "INSERT INTO eval_picks (evaluation_id, user_id, pick_rank, note) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (evaluation_id, user_id) DO UPDATE SET pick_rank=excluded.pick_rank, note=excluded.note",
            (evaluation_id, g.user["id"], rank_val, note_val),
        )
    return redirect(url_for("buyer_project_detail", project_id=project_id))


@app.route("/app/buyer/evaluations/project/<int:project_id>/gartner-rating", methods=("POST",))
@role_required("buyer")
def buyer_project_set_gartner_rating(project_id):
    # The Gartner star-rating number and note on project_detail.html --
    # previously these only saved when the whole "Save my scores" form
    # was submitted, which meant typing a rating didn't persist (or
    # update the green/yellow highlight) until the buyer scrolled up and
    # clicked that button. Same auto-submit-on-change pattern as "Your
    # pick"/buyer_project_set_vendor_rank below: no visible save button,
    # quiet redirect back, re-render picks up the new rating and its
    # highlight. The main scores form still has gartner_rating_<id>/
    # gartner_peer_note_<id> fields too (see buyer_project_detail's POST
    # handler) as a harmless fallback if that form is ever submitted
    # with these fields present -- it writes the same columns.
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role != "owner":
        flash("Only the Project Leader can enter Gartner reviews.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    if project["status"] == "closed":
        flash("This evaluation is closed. Reopen it to change ratings.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    try:
        evaluation_id = int(request.form.get("evaluation_id", ""))
    except (TypeError, ValueError):
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    raw_rating = request.form.get("gartner_rating", "").strip()
    rating_val = None
    if raw_rating:
        try:
            rating_val = max(0.0, min(5.0, float(raw_rating)))
        except (TypeError, ValueError):
            rating_val = None
    note_val = request.form.get("gartner_peer_note", "").strip()
    dbm.execute(
        "UPDATE evaluations SET gartner_rating=?, gartner_peer_note=? "
        "WHERE id=? AND project_id=? AND removed_at IS NULL",
        (rating_val, note_val, evaluation_id, project_id),
    )
    return redirect(url_for("buyer_project_detail", project_id=project_id))


@app.route("/app/buyer/evaluations/project/<int:project_id>/artifacts/upload", methods=("POST",))
@role_required("buyer")
def buyer_project_upload_artifact(project_id):
    # Supporting documents for the project (RFP responses, proposals,
    # contract drafts) -- see eval_project_artifacts in schema.sql.
    # Same "can change the official record" line as everywhere else on
    # this page: only the owner/editors can add or remove one.
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role not in ("owner", "editor"):
        flash("You have view-only access to this evaluation.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    if project["status"] == "closed":
        flash("This evaluation is closed. Reopen it to add a document.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    uploads = [f for f in request.files.getlist("artifact_files") if f and f.filename]
    if not uploads:
        flash("Choose at least one file to upload.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    existing_count = dbm.query(
        "SELECT COUNT(*) c FROM eval_project_artifacts WHERE project_id=?", (project_id,), one=True
    )["c"]
    if existing_count + len(uploads) > MAX_PROJECT_ARTIFACTS_PER_PROJECT:
        flash(f"A project can hold at most {MAX_PROJECT_ARTIFACTS_PER_PROJECT} documents.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    saved, errors = [], []
    for f in uploads:
        data_url, size_bytes, error = _read_uploaded_project_artifact(f)
        if error:
            errors.append(error)
            continue
        dbm.execute(
            "INSERT INTO eval_project_artifacts "
            "(project_id, filename, content_type, data_url, size_bytes, uploaded_by) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (project_id, f.filename, f.mimetype or "application/octet-stream", data_url, size_bytes, g.user["id"]),
        )
        saved.append(f.filename)

    if saved:
        log_activity(g.user["id"], f"uploaded {', '.join(saved)} to an evaluation project")
        flash(f"Uploaded {len(saved)} file{'s' if len(saved) != 1 else ''}.", "success")
    for error in errors:
        flash(error, "error")
    return redirect(url_for("buyer_project_detail", project_id=project_id))


@app.route("/app/buyer/evaluations/project/<int:project_id>/artifacts/<int:artifact_id>/download")
@role_required("buyer")
def buyer_project_download_artifact(project_id, artifact_id):
    project, my_role = eval_project_or_404(project_id, g.user)
    artifact = dbm.query(
        "SELECT * FROM eval_project_artifacts WHERE id=? AND project_id=?", (artifact_id, project_id), one=True
    )
    if not artifact or (artifact["leader_only"] and my_role != "owner"):
        abort(404)
    resp = _send_decoded_attachment(artifact["data_url"], artifact["content_type"], artifact["filename"])
    if resp is None:
        abort(404)
    return resp


@app.route("/app/buyer/evaluations/project/<int:project_id>/artifacts/<int:artifact_id>/delete", methods=("POST",))
@role_required("buyer")
def buyer_project_delete_artifact(project_id, artifact_id):
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role not in ("owner", "editor"):
        flash("You have view-only access to this evaluation.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    artifact = dbm.query(
        "SELECT * FROM eval_project_artifacts WHERE id=? AND project_id=?", (artifact_id, project_id), one=True
    )
    if not artifact or (artifact["leader_only"] and my_role != "owner"):
        abort(404)
    dbm.execute("DELETE FROM eval_project_artifacts WHERE id=?", (artifact_id,))
    log_activity(g.user["id"], f"removed {artifact['filename']} from an evaluation project")
    flash(f"Removed {artifact['filename']}.", "success")
    return redirect(url_for("buyer_project_detail", project_id=project_id))


def _eval_export_context(project_id):
    """The lookups both buyer_project_export and buyer_project_share need
    before they can even validate their form: the project's template (if
    any), its full criteria list, and every vendor/evaluation in it.
    Split out so the two routes can't drift on how they load this."""
    project, my_role = eval_project_or_404(project_id, g.user)
    # template_id can be NULL (no scorecard chosen, or one removed) --
    # template/all_criteria both just go empty; the export builders below
    # fall back to a plain vendor list instead of a scored grid.
    template = dbm.query(
        "SELECT * FROM eval_templates WHERE id=?", (project["template_id"],), one=True
    ) if project["template_id"] else None
    all_criteria = dbm.query(
        "SELECT * FROM eval_criteria WHERE template_id=? ORDER BY position", (project["template_id"],)
    ) if project["template_id"] else []
    all_evals = dbm.query(
        "SELECT e.*, v.company_name FROM evaluations e JOIN vendors v ON v.id = e.vendor_id "
        "WHERE e.project_id=? AND e.removed_at IS NULL ORDER BY e.id",
        (project_id,),
    )
    return project, my_role, template, all_criteria, all_evals


def _parse_export_picker(request_form, all_evals, all_criteria):
    """Reads and validates the vendor/criteria picker shared by the Export
    and Share forms on project_detail.html (one <form>, two submit
    buttons -- see that template). Returns (evals, criteria,
    export_format, include_comments, include_reviewer_breakdown, error) --
    error is a message to flash when the picker didn't validate; the rest
    are None in that case.

    Deliberately not "if nothing was checked, export everything" -- an
    empty picker almost always means the vendor/criteria checkboxes
    didn't come through on the request, not that the person wants a
    blank report, so this is caught and reported rather than silently
    falling back to "all." That rule only applies to criteria when the
    project actually HAS a scorecard, though -- a no-scorecard project
    never shows a criteria picker (nothing to pick), so there's nothing
    to validate there; the export is just a vendor list.
    """
    export_format = request_form.get("format", "pdf")
    if export_format not in ("pdf", "xlsx"):
        export_format = "pdf"
    try:
        wanted_eval_ids = {int(x) for x in request_form.getlist("evaluation_ids")}
    except (TypeError, ValueError):
        wanted_eval_ids = set()
    try:
        wanted_criterion_ids = {int(x) for x in request_form.getlist("criterion_ids")}
    except (TypeError, ValueError):
        wanted_criterion_ids = set()
    evals = [e for e in all_evals if e["id"] in wanted_eval_ids]
    criteria = [c for c in all_criteria if c["id"] in wanted_criterion_ids]
    if not evals:
        return None, None, None, None, None, "Choose at least one vendor"
    if all_criteria and not criteria:
        return None, None, None, None, None, "Choose at least one success criterion"
    include_comments = request_form.get("include_comments") == "on"
    include_reviewer_breakdown = request_form.get("include_reviewer_breakdown") == "on"
    return evals, criteria, export_format, include_comments, include_reviewer_breakdown, None


def _export_scorecard_bytes(project, template, criteria, evals, export_format,
                             include_comments, include_reviewer_breakdown, sections=()):
    """Shared by buyer_project_export (download) and buyer_project_share
    (send via messaging) -- turns an already-validated vendor/criteria
    selection into the actual PDF/XLSX bytes. Returns (data, mimetype,
    filename, project_name)."""
    reviewers = {r["id"]: r for r in dbm.query(
        "SELECT * FROM users WHERE company=? AND role='buyer'", (g.user["company"],)
    )}
    crit_by_id = {c["id"]: c for c in criteria}

    vendors_data = []
    for ev in evals:
        scores = dbm.query("SELECT * FROM eval_scores WHERE evaluation_id=?", (ev["id"],))
        leads = project["created_by"] == g.user["id"]
        if not leads:
            scores = [s for s in scores if s["user_id"] == g.user["id"]]
        cells, overall, by_reviewer = _aggregate_evaluation_scores(criteria, scores)
        if leads:
            overall = team_eval.apply_final(
                criteria, ev["id"], cells, team_eval.final_scores([ev["id"]]))

        comments = []
        if include_comments:
            for s in scores:
                if s["criterion_id"] not in crit_by_id or not (s["comment"] or "").strip():
                    continue
                reviewer = reviewers.get(s["user_id"])
                comments.append({
                    "criterion_label": crit_by_id[s["criterion_id"]]["label"],
                    "reviewer_name": reviewer["name"] if reviewer else (
                        g.user["name"] if s["user_id"] == g.user["id"] else "Teammate"
                    ),
                    "score": s["score"],
                    "comment": s["comment"],
                })

        reviewer_rows = []
        if include_reviewer_breakdown:
            for uid, vals in by_reviewer.items():
                reviewer_rows.append({
                    "name": reviewers.get(uid, {"name": "Unknown"})["name"] if uid in reviewers else (
                        g.user["name"] if uid == g.user["id"] else "Teammate"
                    ),
                    "avg": round(sum(vals) / len(vals), 1),
                    "count": len(vals),
                })

        vendors_data.append({
            "company_name": ev["company_name"],
            "overall": overall,
            "cells": cells,
            "gartner_peer_note": ev["gartner_peer_note"],
            "comments": comments,
            "reviewer_rows": reviewer_rows,
        })

    project_name = project_display_name(project["name"], [v["company_name"] for v in vendors_data])
    slug = re.sub(r"[^a-z0-9]+", "-", project_name.lower()).strip("-") or "evaluation"
    filename = f"{slug}-{datetime.now().strftime('%Y-%m-%d')}.{export_format}"

    if export_format == "pdf":
        data = _build_scorecard_pdf(
            project_name, template, criteria, vendors_data, include_comments, include_reviewer_breakdown,
            sections
        )
        mimetype = "application/pdf"
    else:
        data = _build_scorecard_xlsx(
            project_name, template, criteria, vendors_data, include_comments, include_reviewer_breakdown,
            sections
        )
        mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return data, mimetype, filename, project_name


@app.route("/app/buyer/evaluations/project/<int:project_id>/export", methods=("POST",))
@role_required("buyer")
def buyer_project_export(project_id):
    # Exporting is read-only, so it's open to every role with access to
    # the project -- even 'viewer' -- unlike every other action on this
    # page. eval_project_or_404 is the only gate needed here.
    project, my_role, template, all_criteria, all_evals = _eval_export_context(project_id)
    evals, criteria, export_format, include_comments, include_reviewer_breakdown, error = \
        _parse_export_picker(request.form, all_evals, all_criteria)
    if error:
        flash(f"{error} to export.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    data, mimetype, filename, project_name = _export_scorecard_bytes(
        project, template, criteria, evals, export_format, include_comments, include_reviewer_breakdown
    )

    log_activity(g.user["id"], f"exported {project_name} as {export_format.upper()}")
    resp = Response(data, mimetype=mimetype)
    resp.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.route("/app/buyer/evaluations/project/<int:project_id>/share", methods=("POST",))
@role_required("buyer")
def buyer_project_share(project_id):
    # Shares a point-in-time snapshot over the existing messaging system
    # -- never live access to the real evaluation -- same picker as
    # Export (see project_detail.html's one shared <form>). Restricted to
    # owner/editor, unlike the read-only Export button: sending a copy of
    # the evaluation outside the project's own access list is a bigger
    # step than downloading a copy for yourself.
    project, my_role, template, all_criteria, all_evals = _eval_export_context(project_id)
    if my_role not in ("owner", "editor"):
        flash("You have view-only access to this evaluation.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    to_email = request.form.get("to_email", "").strip().lower()
    note = request.form.get("note", "").strip()[:2000]
    evals, criteria, export_format, include_comments, include_reviewer_breakdown, error = \
        _parse_export_picker(request.form, all_evals, all_criteria)

    if not to_email or "@" not in to_email:
        flash("Enter a valid email address to share with.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    if error:
        flash(f"{error} to share.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    candidate = dbm.query("SELECT * FROM users WHERE email=?", (to_email,), one=True)
    if candidate and candidate["id"] == g.user["id"]:
        flash("You can't share an evaluation with yourself.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    if candidate and candidate["role"] != "buyer":
        # Never a seller/vendor contact -- see eval_project_shares in
        # schema.sql for why that's a deliberate rule, not an oversight.
        flash(
            "Evaluations can only be shared with another buyer or an email address -- "
            "not a vendor contact.", "error",
        )
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    if candidate and not _can_message(g.user, candidate):
        flash("You can't share an evaluation with that account.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    data, mimetype, filename, project_name = _export_scorecard_bytes(
        project, template, criteria, evals, export_format, include_comments, include_reviewer_breakdown
    )

    if candidate:
        thread = get_or_create_direct_thread(g.user["id"], candidate["id"])
        ensure_contact(g.user["id"], contact_user_id=candidate["id"])
        ensure_contact(candidate["id"], contact_user_id=g.user["id"])
    else:
        thread = get_or_create_external_thread(g.user["id"], to_email)
        ensure_contact(g.user["id"], external_email=to_email)

    body_lines = [f'Shared the "{project_name}" evaluation as a {export_format.upper()} snapshot.']
    if note:
        body_lines.append(note)
    share_body = "\n\n".join(body_lines)
    message_id = dbm.execute(
        "INSERT INTO messages (thread_id, sender_user_id, body) VALUES (?, ?, ?)",
        (thread["id"], g.user["id"], share_body),
    )
    if candidate:
        # Only the member case -- the external (non-member) recipient
        # below gets emailer.send_evaluation_share instead, a few lines
        # down, which already carries the actual file attachment.
        # Sending both would double-email them for one share.
        notify_new_message(thread["id"], g.user["id"], share_body)

    import base64
    data_url = f"data:{mimetype};base64,{base64.b64encode(data).decode('ascii')}"
    dbm.execute(
        "INSERT INTO eval_project_shares "
        "(project_id, thread_id, message_id, filename, content_type, data_url, size_bytes, shared_by) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (project_id, thread["id"], message_id, filename, mimetype, data_url, len(data), g.user["id"]),
    )

    if candidate:
        flash(f"Shared with {candidate['name']} -- it's in your Messages with them now.", "success")
    else:
        sent = emailer.send_evaluation_share(to_email, g.user, project_name, note, data, filename, mimetype)
        if sent:
            now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            dbm.execute("UPDATE threads SET pending_email_sent_at=? WHERE id=?", (now_str, thread["id"]))
            flash(f"Shared with {to_email} -- we emailed them the file since they're not on BuyersForce yet.", "success")
        else:
            flash(
                f"Saved, but we couldn't email {to_email} -- BuyersForce's email sending isn't set up "
                f"yet. Ask Claude to help you finish connecting it.", "error",
            )
    log_activity(
        g.user["id"], f"shared {project_name} with {candidate['name'] if candidate else to_email}"
    )
    return redirect(url_for("buyer_thread", thread_id=thread["id"]))


@app.route("/app/buyer/evaluations/shared/<int:share_id>/download")
@role_required("buyer")
def buyer_download_share(share_id):
    # Gated purely by thread participation (same rule buyer_thread itself
    # uses), never by project access -- the whole point of a share is
    # reaching someone who may have no role on the project at all. See
    # eval_project_shares in schema.sql.
    share = dbm.query("SELECT * FROM eval_project_shares WHERE id=?", (share_id,), one=True)
    if not share:
        abort(404)
    _load_thread_for_user(share["thread_id"], g.user)
    if (share["message_id"] or 0) < history_start(g.user["id"], share["thread_id"]):
        abort(403)
    resp = _send_decoded_attachment(share["data_url"], share["content_type"], share["filename"])
    if resp is None:
        abort(404)
    return resp


@app.route("/app/buyer/evaluations/project/<int:project_id>/close", methods=("POST",))
@role_required("buyer")
def buyer_project_close(project_id):
    # Closing never deletes the scorecard, a score, or a comment -- it
    # only records the outcome and files the project from "Active
    # evaluations" into "Archive" (see buyer_evaluations). A mistaken
    # close is recoverable any time via buyer_project_reopen.
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role != "owner":
        flash("Only the project leader can close or reopen this evaluation.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    if project["status"] == "closed":
        flash("This evaluation is already closed.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    outcome = request.form.get("outcome")  # 'selected_vendor' or 'no_award'
    closed_date = request.form.get("closed_date", "").strip()
    leader_summary = request.form.get("leader_summary", "").strip()[:5000]
    save_choice = request.form.get("save_choice")
    back = redirect(url_for("buyer_project_detail", project_id=project_id, _anchor="tab-outcome"))
    try:
        day = datetime.strptime(closed_date, "%Y-%m-%d").date()
    except ValueError:
        day = None
    if not leader_summary or not day:
        flash("Write your overall summary and enter the date closed.", "error")
        return back
    if save_choice not in ("bf", "download"):
        flash("Choose how to save the summary PDF.", "error")
        return back
    now = datetime.now()
    closed_at = now.strftime("%Y-%m-%d %H:%M:%S") if day == now.date() else f"{closed_date} 00:00:00"

    selected_vendor_id = None
    reasons = []
    other_text = ""
    if outcome == "selected_vendor":
        try:
            selected_vendor_id = int(request.form.get("selected_vendor_id", ""))
        except (TypeError, ValueError):
            flash("Choose which vendor was selected.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))
        in_project = dbm.query(
            "SELECT 1 FROM evaluations WHERE project_id=? AND vendor_id=? AND removed_at IS NULL",
            (project_id, selected_vendor_id), one=True,
        )
        if not in_project:
            flash("Pick a vendor that's actually part of this evaluation.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))
    else:
        reasons = [r for r in request.form.getlist("no_award_reason") if r in NO_AWARD_REASON_LABELS]
        other_text = request.form.get("no_award_other_text", "").strip()[:500]
        if not reasons and not other_text:
            flash("Pick at least one reason, or add a note, for why no vendor was selected.", "error")
            return redirect(url_for("buyer_project_detail", project_id=project_id))

    dbm.execute(
        "UPDATE eval_projects SET status='closed', closed_at=?, closed_by=?, "
        "selected_vendor_id=?, no_award_other_text=?, leader_summary=? WHERE id=?",
        (closed_at, g.user["id"], selected_vendor_id, other_text, leader_summary, project_id),
    )
    for ev in dbm.query("SELECT id FROM evaluations WHERE project_id=? AND removed_at IS NULL", (project_id,)):
        choice = request.form.get(f"notify_{ev['id']}")
        dbm.execute("UPDATE evaluations SET notify_choice=? WHERE id=?",
                    (choice if choice in ("now", "later", "no") else None, ev["id"]))
    dbm.execute("DELETE FROM eval_project_no_award_reasons WHERE project_id=?", (project_id,))
    for reason in reasons:
        dbm.execute(
            "INSERT INTO eval_project_no_award_reasons (project_id, reason) VALUES (?, ?)",
            (project_id, reason),
        )
    vendor_names = [r["company_name"] for r in dbm.query(
        "SELECT v.company_name FROM evaluations e JOIN vendors v ON v.id=e.vendor_id "
        "WHERE e.project_id=? AND e.removed_at IS NULL",
        (project_id,),
    )]
    log_activity(g.user["id"], f"closed the evaluation for {', '.join(vendor_names) or 'a project'}")
    team_eval.save_record(project_id)
    flash("Evaluation closed. A summary PDF was saved to the project's documents.", "success")
    return redirect(url_for("buyer_project_detail", project_id=project_id,
                            saved="download" if save_choice == "download" else None))


@app.route("/app/buyer/evaluations/project/<int:project_id>/reopen", methods=("POST",))
@role_required("buyer")
def buyer_project_reopen(project_id):
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role != "owner":
        flash("Only the project leader can close or reopen this evaluation.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    dbm.execute(
        "UPDATE eval_projects SET status='active', closed_at=NULL, closed_by=NULL, "
        "selected_vendor_id=NULL, no_award_other_text='' WHERE id=?",
        (project_id,),
    )
    dbm.execute("DELETE FROM eval_project_no_award_reasons WHERE project_id=?", (project_id,))
    log_activity(g.user["id"], "reopened an evaluation project")
    flash("Evaluation reopened -- you can make changes again.", "success")
    return redirect(url_for("buyer_project_detail", project_id=project_id))


def _grant_project_access(project, email, role, invited_by_user):
    """Gives one email address access to one evaluation project --
    shared by buyer_project_invite_collaborator (the project detail
    page's "Team access" card) and the Frankie wizard's optional
    "Invite teammates" step, so both go through the exact same
    branching: immediate access if the email already belongs to a
    buyer at the same company, otherwise a fresh (or reused, if one's
    already pending) invite email -- never two near-copies of this
    logic that could quietly drift apart.

    Returns (ok, message): message is always flash-ready text, and this
    never raises for an already-handled validation failure (invalid
    email, already has access, not a buyer at this company) -- a caller
    processing several emails in a loop (the wizard) can just collect
    each result and keep going instead of aborting on the first
    problem. `project` only needs to supply "id" and "company"."""
    email = (email or "").strip().lower()
    role = role if role in EVAL_COLLAB_ROLE_LABELS else "editor"
    if not email or "@" not in email:
        return False, "Enter a valid email address."
    if email == invited_by_user["email"].strip().lower():
        return False, "You already have full access to your own evaluation."
    if dbm.query(
        "SELECT 1 FROM eval_project_collaborators WHERE project_id=? AND email=?",
        (project["id"], email), one=True,
    ):
        return False, f"{email} already has access to this evaluation."

    existing_user = dbm.query("SELECT * FROM users WHERE email=?", (email,), one=True)
    if existing_user:
        # Already has a BuyersForce account -- scoped to buyers at the SAME
        # company, same population that could already see every project
        # before this table existed (see migrate.py's backfill). Access
        # starts immediately, no invite/password flow needed.
        if existing_user["role"] != "buyer" or existing_user["company"] != project["company"]:
            return False, f"{email} isn't a buyer at your company."
        dbm.execute(
            "INSERT INTO eval_project_collaborators "
            "(project_id, user_id, email, role, invited_by, accepted_at) "
            "VALUES (?, ?, ?, ?, ?, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
            (project["id"], existing_user["id"], email, role, invited_by_user["id"]),
        )
        emailer.send_email(
            email,
            subject=f"{invited_by_user['name']} added you to an evaluation on BuyersForce",
            text=(
                f"Hi,\n\n{invited_by_user['name']} added you to an evaluation at "
                f"{project['company']}. Open it here: "
                f"{url_for('buyer_project_detail', project_id=project['id'], _external=True)}"
            ),
            reply_to=invited_by_user["email"],
        )
        return True, f"{existing_user['name']} was added to this evaluation."

    # Brand-new teammate with no BuyersForce account yet -- reuse a still-
    # pending invite for this email if one's already outstanding (e.g.
    # they were just added to a second project before accepting the
    # first) rather than deleting and recreating it: that invite's id
    # may already be referenced by another pending collaborator row via
    # invite_id, and deleting it out from under that row would trip the
    # foreign key. Otherwise this is the same token/accept-password flow
    # as admin_invite -- user_id stays NULL here until accept_invite
    # backfills it.
    pending_invite = dbm.query(
        "SELECT * FROM invites WHERE email=? AND used_at IS NULL", (email,), one=True,
    )
    if pending_invite:
        invite_id, token = pending_invite["id"], pending_invite["token"]
    else:
        invite_id, token = _create_invite(email, "buyer", project["company"], "", invited_by_user["id"])
    dbm.execute(
        "INSERT INTO eval_project_collaborators "
        "(project_id, user_id, email, role, invited_by, invite_id) "
        "VALUES (?, NULL, ?, ?, ?, ?)",
        (project["id"], email, role, invited_by_user["id"], invite_id),
    )
    emailer.send_email(
        email,
        subject=f"{invited_by_user['name']} gave you access to an evaluation on BuyersForce",
        text=(
            f"Hi,\n\n{invited_by_user['name']} added you to an evaluation at {project['company']} "
            f"on BuyersForce.\n\n"
            f"Set your password here to get started: "
            f"{url_for('accept_invite', token=token, _external=True)}\n\n"
            f"This link expires in 7 days."
        ),
        reply_to=invited_by_user["email"],
    )
    return True, f"Invited {email} to this evaluation."


@app.route("/app/buyer/evaluations/project/<int:project_id>/collaborators/invite", methods=("POST",))
@role_required("buyer")
def buyer_project_invite_collaborator(project_id):
    # Self-serve: the owner grants access themselves, no admin involved --
    # see the "Team access" card in project_detail.html. Only the owner can
    # manage who's on a project; an editor can score/close/reopen like an
    # owner but can't change who else has access.
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role != "owner":
        flash("Only the evaluation's owner can manage who has access.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))

    email = request.form.get("email", "").strip().lower()
    role = request.form.get("role", "editor")
    ok, message = _grant_project_access(project, email, role, g.user)
    flash(message, "success" if ok else "error")
    if ok:
        log_activity(g.user["id"], f"gave {email} access to an evaluation project")
    return redirect(url_for("buyer_project_detail", project_id=project_id))


@app.route(
    "/app/buyer/evaluations/project/<int:project_id>/collaborators/<int:collaborator_id>/role",
    methods=("POST",),
)
@role_required("buyer")
def buyer_project_collaborator_role(project_id, collaborator_id):
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role != "owner":
        flash("Only the evaluation's owner can manage who has access.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    role = request.form.get("role", "")
    if role not in EVAL_COLLAB_ROLE_LABELS:
        flash("That's not a valid role.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    dbm.execute(
        "UPDATE eval_project_collaborators SET role=? WHERE id=? AND project_id=?",
        (role, collaborator_id, project_id),
    )
    flash("Access updated.", "success")
    return redirect(url_for("buyer_project_detail", project_id=project_id))


@app.route(
    "/app/buyer/evaluations/project/<int:project_id>/collaborators/<int:collaborator_id>/remove",
    methods=("POST",),
)
@role_required("buyer")
def buyer_project_remove_collaborator(project_id, collaborator_id):
    project, my_role = eval_project_or_404(project_id, g.user)
    if my_role != "owner":
        flash("Only the evaluation's owner can manage who has access.", "error")
        return redirect(url_for("buyer_project_detail", project_id=project_id))
    dbm.execute(
        "DELETE FROM eval_project_collaborators WHERE id=? AND project_id=?",
        (collaborator_id, project_id),
    )
    flash("Removed.", "success")
    return redirect(url_for("buyer_project_detail", project_id=project_id))


# ---------------------------------------------------------------------------
# Seller area
# ---------------------------------------------------------------------------

def seller_vendor(user):
    return dbm.query("SELECT * FROM vendors WHERE seller_user_id=?", (user["id"],), one=True)


def seller_company_vendor(user):
    """Broader than seller_vendor: also finds the vendor row for this
    user's company even when they aren't its assigned editor
    (vendors.seller_user_id), by matching their Account "Company" field
    against vendors.company_name (case-insensitive, trimmed). This is what
    lets a second (third, ...) seller from the same company see -- read
    only -- the listing a colleague already claimed, instead of getting a
    duplicate listing or a 404. Exact match only: a typo'd company name
    won't find the existing vendor here (admin_approve_signup would then
    create a new vendor for them) -- a known limitation an admin can catch
    by eyeballing the company name on the pending-signups queue."""
    vendor = seller_vendor(user)
    if vendor:
        return vendor
    company = (user["company"] or "").strip()
    if not company:
        return None
    return dbm.query(
        "SELECT * FROM vendors WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(?))",
        (company,),
        one=True,
    )


def _ensure_unclaimed_vendor_for_company(company_name):
    """Make sure exactly one vendor listing exists for this company, without
    ever assigning it an editor. Called whenever a seller-role account is
    created or activated (self-signup approval, invite acceptance, role
    change to seller). Kevin's rule: signing up as a seller only grants a
    BuyersForce account -- never edit access to the company's listing. A
    listing starts (or stays) unclaimed until its verified company admin
    claims it from My Company ("I am the company admin...") and Kevin
    approves the request, or Kevin assigns one directly from the admin
    Vendors page (see admin_assign_vendor_admin)."""
    existing_vendor = dbm.query(
        "SELECT id FROM vendors WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(?))",
        (company_name,),
        one=True,
    )
    if existing_vendor:
        return
    dbm.execute(
        "INSERT INTO vendors (company_name, category, tagline, description, website, accent, initials) "
        "VALUES (?, 'Uncategorized', '', '', '', '#3b82f6', ?)",
        (company_name, "".join([w[0] for w in company_name.split()[:2]]).upper() or "VN"),
    )


def company_seller_users(company_name):
    """Active seller accounts at this vendor's company -- the pool Kevin can
    pick from on the admin Vendors page to directly assign (or reassign)
    the site admin for a listing, bypassing the claim/approve flow."""
    return dbm.query(
        "SELECT id, name, title, email FROM users WHERE role = 'seller' AND account_status = 'active' "
        "AND LOWER(TRIM(company)) = LOWER(TRIM(?)) ORDER BY name",
        (company_name,),
    )


def company_registered_users(company_name):
    """Everyone with an active BuyersForce account whose Account "Company"
    field matches this vendor's company (case-insensitive/trimmed -- same
    rule as seller_company_vendor), buyers and sellers alike. Shown on My
    Company so anyone from the company (and BuyersForce admins) can see
    who else from their company has an account."""
    return dbm.query(
        "SELECT name, email, role FROM users WHERE LOWER(TRIM(company)) = LOWER(TRIM(?)) "
        "AND account_status = 'active' ORDER BY name",
        (company_name,),
    )


@app.route("/app/seller")
@role_required("seller")
def seller_dashboard():
    vendor = seller_company_vendor(g.user)
    if not vendor:
        abort(404)
    is_editor = vendor["seller_user_id"] == g.user["id"]
    leads = seller_lead_list(g.user)
    unread = dbm.query(
        "SELECT COUNT(*) c FROM messages m JOIN threads t ON t.id=m.thread_id "
        "WHERE t.type='vendor' AND t.vendor_id=? AND m.sender_user_id != ?",
        (vendor["id"], g.user["id"]), one=True
    )["c"]
    meetings = dbm.query(
        "SELECT me.*, u.name buyer_name, u.company buyer_company FROM meetings me "
        "JOIN users u ON u.id = me.buyer_user_id WHERE me.vendor_id=? ORDER BY me.proposed_time",
        (vendor["id"],),
    )
    counts = {
        "leads": len(leads),
        "messages": unread,
        "meetings": len(meetings),
        "listings": dbm.query("SELECT COUNT(*) c FROM listings WHERE vendor_id=?", (vendor["id"],), one=True)["c"],
    }
    return render_template(
        "seller/dashboard.html", vendor=vendor, leads=leads[:6], counts=counts, meetings=meetings[:5],
        is_editor=is_editor,
    )


def _save_vendor_fields_from_form(vendor, form, files):
    """Shared vendor profile-field save logic, used by both the seller's
    My Company editor (seller_profile) and the admin Vendors editor
    (admin_vendor_new/admin_vendor_edit) -- refactored out so the two
    callers can't quietly drift apart on validation or which columns get
    written. Returns None on success, or a user-facing error string; never
    redirects itself, since the two callers land back on different pages
    on failure."""
    # Logo: an uploaded file wins if one was chosen this save; otherwise
    # the existing upload (if any) is left alone. "Remove current logo"
    # clears both the upload and the link, falling back through the rest
    # of vendor_display_logo_url's chain (wiki logo, favicon, initials).
    # Validated/rejected before anything else is saved, same as the
    # account-photo upload this mirrors.
    logo_data_url, logo_error = _read_uploaded_vendor_logo(files)
    if logo_error:
        return logo_error
    remove_logo = form.get("remove_logo") == "on"
    if remove_logo:
        new_logo_link_url = ""
        new_logo_upload_data_url = None
    else:
        new_logo_link_url = form.get("logo_link_url", "").strip()
        new_logo_upload_data_url = logo_data_url if logo_data_url else vendor["logo_upload_data_url"]

    founded_year = form.get("founded_year", "").strip()
    founded_year = int(founded_year) if founded_year.isdigit() else None
    company_size = form.get("company_size", "").strip()
    if company_size not in COMPANY_SIZE_BANDS:
        company_size = None

    new_category = _ensure_technology_category(form.get("new_technology_category", ""))
    technology_categories = [
        c for c in form.getlist("technology_categories") if c in all_technology_categories()
    ]
    if new_category and new_category not in technology_categories:
        technology_categories.append(new_category)
    # `category` (a single display label shown on vendor cards, the
    # compare table, etc.) is derived from the selected Technology
    # Categories so those older, single-value display sites keep showing
    # something sensible without needing their own multi-category redesign.
    category = " / ".join(technology_categories) if technology_categories else "Uncategorized"

    new_segment = _ensure_technology_segment(form.get("new_segment", ""))
    segments = [s for s in form.getlist("segments") if s in all_technology_segments()]
    if new_segment and new_segment not in segments:
        segments.append(new_segment)

    company_name = form.get("company_name", "").strip()
    if not company_name:
        return "Company name is required."
    types = _parse_company_types(form.getlist("company_types"))
    if form.get("company_types_shown") and not types:
        return "Choose at least one company type."
    # Initials are auto-derived from the company name (not directly
    # editable), same formula every other vendor row uses
    # (_derive_vendor_accent_initials).
    initials = _derive_initials(company_name)

    # A bare domain ("acme.com") is fine -- this is plain text, not
    # type="url", specifically so that isn't rejected by browser URL
    # validation. Default the scheme to https:// so the stored value is
    # still a real, clickable URL everywhere else it's used (buyer/
    # vendor.html's website link, etc.); an explicit http:// is kept as is.
    website = form.get("website", "").strip()
    if website and not re.match(r"^https?://", website, re.IGNORECASE):
        website = "https://" + website

    # Same phone_country pattern as account_profile()'s phone fields --
    # see PHONE_COUNTRIES / static/js/phone-format.js. Defaults to US.
    contact_phone_country = (form.get("contact_phone_country", "US").strip().upper() or "US")[:2]

    # Public/private + ticker (Kevin's request): mandatory on every save
    # through this form (seller or admin) -- ownership_status always,
    # stock_ticker only when the company is public. Admin-seeded/unclaimed
    # vendors that predate this column instead get a best-effort default
    # from migrate.py's one-time backfill (see
    # _backfill_vendor_ownership_2026_09_26), so this validation only ever
    # bites on a real save through this form.
    ownership_status = form.get("ownership_status", "").strip().lower()
    if ownership_status not in ("public", "private"):
        return "Please select whether this company is publicly traded or private."
    stock_ticker = form.get("stock_ticker", "").strip().upper()
    if ownership_status == "public":
        if not stock_ticker:
            return "Please enter the stock ticker symbol for a publicly traded company."
    else:
        stock_ticker = None

    if types:
        _set_company_types(vendor["id"], types)

    dbm.execute(
        # accent is deliberately left out of this UPDATE so a save never
        # overwrites the vendor's existing accent color -- it's set once,
        # at creation (_derive_vendor_accent_initials), and never edited.
        "UPDATE vendors SET company_name=?, category=?, tagline=?, description=?, "
        "website=?, initials=?, logo_link_url=?, logo_upload_data_url=?, company_size=?, "
        "founded_year=?, hq_location=?, contact_name=?, contact_email=?, contact_phone=?, "
        "contact_phone_country=?, ownership_status=?, stock_ticker=? WHERE id=?",
        (
            company_name, category, form.get("tagline", "").strip(),
            form.get("description", "").strip(), website,
            initials, new_logo_link_url, new_logo_upload_data_url, company_size, founded_year,
            form.get("hq_location", "").strip(), form.get("contact_name", "").strip(),
            form.get("contact_email", "").strip(),
            form.get("contact_phone", "").strip(), contact_phone_country,
            ownership_status, stock_ticker, vendor["id"],
        ),
    )
    dbm.execute("DELETE FROM vendor_tags WHERE vendor_id=?", (vendor["id"],))
    for tag in form.get("tags", "").split(","):
        tag = tag.strip()
        if tag:
            dbm.execute(
                "INSERT INTO vendor_tags (vendor_id, tag) VALUES (?, ?)", (vendor["id"], tag)
            )
    dbm.execute("DELETE FROM vendor_segments WHERE vendor_id=?", (vendor["id"],))
    for segment in dict.fromkeys(segments):
        dbm.execute(
            "INSERT INTO vendor_segments (vendor_id, segment) VALUES (?, ?)",
            (vendor["id"], segment),
        )
    dbm.execute("DELETE FROM vendor_technology_categories WHERE vendor_id=?", (vendor["id"],))
    for cat in dict.fromkeys(technology_categories):
        dbm.execute(
            "INSERT INTO vendor_technology_categories (vendor_id, category) VALUES (?, ?)",
            (vendor["id"], cat),
        )
    return None


@app.route("/app/seller/profile", methods=("GET", "POST"))
@role_required("seller")
def seller_profile():
    vendor = seller_company_vendor(g.user)
    # Super-admin override: Kevin's admin account, or Kevin impersonating
    # anyone via "View as" (session's impersonator_id), can edit ANY
    # company's My Company listing -- including one someone else has
    # already claimed -- so he can fix inappropriate content on any page.
    is_super_admin = bool(g.user["is_admin"]) or bool(session.get("impersonator_id"))
    is_editor = (bool(vendor) and vendor["seller_user_id"] == g.user["id"]) or is_super_admin

    if request.method == "POST":
        if not is_editor:
            abort(403)
        error = _save_vendor_fields_from_form(vendor, request.form, request.files)
        if error:
            flash(error, "error")
            return redirect(url_for("seller_profile"))
        flash("Your company profile updated — buyers will see the latest version.", "success")
        return redirect(url_for("seller_profile"))
    if not vendor:
        # No vendor exists yet for this seller's company at all (shouldn't
        # normally happen -- every seller-role signup path ensures an
        # unclaimed listing exists via _ensure_unclaimed_vendor_for_company
        # -- but handled gracefully in case the Account "Company" field was
        # changed after signup, or an admin removed the listing).
        return render_template(
            "seller/profile.html", vendor=None, is_editor=False, pending_claim=None,
            site_admin=None, phone_countries=PHONE_COUNTRIES,
        )

    # Claim/report options are shown to everyone on the page, editor
    # included -- Kevin wants a way to hand a listing off (e.g. the current
    # editor leaves the company) even while someone still holds it, not
    # just before anyone has claimed it. A pending claim only applies to
    # whoever isn't already the editor, so it's None for the editor.
    pending_claim = None
    if not is_editor:
        pending_claim = dbm.query(
            "SELECT * FROM vendor_claim_requests WHERE vendor_id=? AND requested_by_user_id=? "
            "AND status='pending'",
            (vendor["id"], g.user["id"]),
            one=True,
        )

    # The verified site admin's name/title -- shown on the listing once
    # Kevin has authorized someone, either by approving their claim or by
    # assigning them directly from the admin Vendors page.
    site_admin = None
    if vendor["seller_user_id"]:
        site_admin = dbm.query(
            "SELECT name, title FROM users WHERE id=?", (vendor["seller_user_id"],), one=True
        )

    tags = ", ".join(vendor_tags(vendor["id"]))
    selected_segments = vendor_segments(vendor["id"])
    selected_technology_categories = vendor_technology_categories(vendor["id"])
    listings = vendor_listings(vendor["id"])
    announcements = vendor_announcements(vendor["id"])
    awards = vendor_awards(vendor["id"])
    registered_users = company_registered_users(vendor["company_name"])
    tab = request.args.get("tab")
    return render_template(
        "seller/profile.html", vendor=vendor, is_editor=is_editor, pending_claim=pending_claim,
        tab=tab if tab in ("products", "news", "team") else "profile",
        site_admin=site_admin,
        tags=tags, listings=listings,
        all_segments=all_technology_segments(), selected_segments=selected_segments,
        all_technology_categories=all_technology_categories(),
        selected_technology_categories=selected_technology_categories,
        company_sizes=COMPANY_SIZE_BANDS,
        announcements=announcements, awards=awards,
        logo_url=vendor_display_logo_url(vendor),
        phone_countries=PHONE_COUNTRIES,
        registered_users=registered_users,
    )


@app.route("/app/seller/profile/claim", methods=("POST",))
@role_required("seller")
def seller_claim_listing():
    vendor = seller_company_vendor(g.user)
    if not vendor:
        abort(404)
    if vendor["seller_user_id"] == g.user["id"]:
        flash("You already have edit access to this listing.", "error")
        return redirect(url_for("seller_profile"))
    existing = dbm.query(
        "SELECT id FROM vendor_claim_requests WHERE vendor_id=? AND requested_by_user_id=? "
        "AND status='pending'",
        (vendor["id"], g.user["id"]),
        one=True,
    )
    if existing:
        flash("You already have a pending claim request for this listing.", "error")
        return redirect(url_for("seller_profile"))
    note = request.form.get("note", "").strip()
    dbm.execute(
        "INSERT INTO vendor_claim_requests (vendor_id, requested_by_user_id, note) VALUES (?, ?, ?)",
        (vendor["id"], g.user["id"], note),
    )
    log_activity(g.user["id"], f"asked to be verified as the site admin for {vendor['company_name']}")
    admin = get_admin_user()
    if admin:
        emailer.send_email(
            admin["email"],
            subject=f"Site admin claim: {vendor['company_name']}",
            text=(
                f"{g.user['name']} ({g.user['email']}) says they're the company admin for "
                f"{vendor['company_name']} and wants to be verified and authorized as its site "
                f"admin on BuyersForce.\n\n"
                f"Review it here: {url_for('admin_access_control', _external=True)}"
            ),
            reply_to=g.user["email"],
        )
    flash("Your request to claim this listing has been sent to BuyersForce for approval.", "success")
    return redirect(url_for("seller_profile"))


@app.route("/app/seller/profile/report", methods=("POST",))
@role_required("seller")
def seller_report_listing():
    vendor = seller_company_vendor(g.user)
    if not vendor:
        abort(404)
    message = request.form.get("message", "").strip()
    if not message:
        flash("Please describe the problem before submitting.", "error")
        return redirect(url_for("seller_profile"))
    dbm.execute(
        "INSERT INTO vendor_listing_reports (vendor_id, reported_by_user_id, message) VALUES (?, ?, ?)",
        (vendor["id"], g.user["id"], message),
    )
    log_activity(g.user["id"], f"reported a problem on {vendor['company_name']}'s listing")
    admin = get_admin_user()
    if admin:
        emailer.send_email(
            admin["email"],
            subject=f"Listing issue reported: {vendor['company_name']}",
            text=(
                f"{g.user['name']} ({g.user['email']}) reported a problem on the "
                f"{vendor['company_name']} listing:\n\n{message}\n\n"
                f"Review it here: {url_for('admin_access_control', _external=True)}"
            ),
            reply_to=g.user["email"],
        )
    flash("Thanks -- we've sent this to the BuyersForce team.", "success")
    return redirect(url_for("seller_profile"))


@app.route("/app/seller/listings/new", methods=("POST",))
@role_required("seller")
def seller_listing_new():
    vendor = seller_vendor(g.user)
    if not vendor:
        abort(403)
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    pricing_model = request.form.get("pricing_model", "").strip()
    features = [f.strip() for f in request.form.get("features", "").split("\n") if f.strip()]
    if name:
        listing_id = dbm.execute(
            "INSERT INTO listings (vendor_id, name, description, pricing_model) VALUES (?, ?, ?, ?)",
            (vendor["id"], name, description, pricing_model),
        )
        for feat in features:
            dbm.execute(
                "INSERT INTO listing_features (listing_id, feature_text) VALUES (?, ?)",
                (listing_id, feat),
            )
        flash("Product listing added to your company profile.", "success")
    return redirect(url_for("seller_profile", tab="products"))


@app.route("/app/seller/listings/<int:listing_id>/edit", methods=("POST",))
@role_required("seller")
def seller_listing_edit(listing_id):
    vendor = seller_vendor(g.user)
    if not vendor:
        abort(403)
    listing = dbm.query(
        "SELECT * FROM listings WHERE id=? AND vendor_id=?", (listing_id, vendor["id"]), one=True
    )
    if not listing:
        abort(404)
    name = request.form.get("name", "").strip()
    if not name:
        flash("Give the product a name.", "error")
    else:
        dbm.execute(
            "UPDATE listings SET name=?, description=?, pricing_model=? WHERE id=?",
            (name, request.form.get("description", "").strip(),
             request.form.get("pricing_model", "").strip(), listing_id),
        )
        dbm.execute("DELETE FROM listing_features WHERE listing_id=?", (listing_id,))
        for feat in request.form.get("features", "").split("\n"):
            if feat.strip():
                dbm.execute(
                    "INSERT INTO listing_features (listing_id, feature_text) VALUES (?, ?)",
                    (listing_id, feat.strip()),
                )
        flash("Listing saved.", "success")
    return redirect(url_for("seller_profile", tab="products"))


def _edit_vendor_content(table, item_id):
    """Save an edited announcement or award. `table` is never user input."""
    vendor = seller_vendor(g.user)
    if not vendor:
        abort(403)
    if not dbm.query(f"SELECT 1 FROM {table} WHERE id=? AND vendor_id=?", (item_id, vendor["id"]), one=True):
        abort(404)
    kind, title, url, body, error = _validate_announcement_or_award_form(request.form)
    if error:
        flash(error, "error")
    else:
        dbm.execute(f"UPDATE {table} SET kind=?, title=?, url=?, body=? WHERE id=?",
                    (kind, title, url, body, item_id))
        flash("Saved.", "success")
    return redirect(url_for("seller_profile", tab="news"))


@app.route("/app/seller/announcements/<int:announcement_id>/edit", methods=("POST",))
@role_required("seller")
def seller_announcement_edit(announcement_id):
    return _edit_vendor_content("vendor_announcements", announcement_id)


@app.route("/app/seller/awards/<int:award_id>/edit", methods=("POST",))
@role_required("seller")
def seller_award_edit(award_id):
    return _edit_vendor_content("vendor_awards", award_id)


@app.route("/app/seller/listings/<int:listing_id>/delete", methods=("POST",))
@role_required("seller")
def seller_listing_delete(listing_id):
    vendor = seller_vendor(g.user)
    if not vendor:
        abort(403)
    listing = dbm.query(
        "SELECT * FROM listings WHERE id=? AND vendor_id=?", (listing_id, vendor["id"]), one=True
    )
    if listing:
        dbm.execute("DELETE FROM listing_features WHERE listing_id=?", (listing_id,))
        dbm.execute("DELETE FROM listings WHERE id=?", (listing_id,))
        flash("Listing removed.", "success")
    return redirect(url_for("seller_profile", tab="products"))


def _validate_announcement_or_award_form(form):
    """Shared validation for the "add" forms on both My Company sections
    (Marketing Posts/Announcements and Awards/Recognition) -- same shape,
    just filed into different tables. No explicit Link/Write-up choice --
    "kind" is inferred from whichever of url/body the seller filled in, so
    the form is just a title plus one of two optional fields (fill in a
    link, or write a blurb). Returns (kind, title, url, body, error);
    error is None on success."""
    title = form.get("title", "").strip()
    url = form.get("url", "").strip()
    body = form.get("body", "").strip()
    if not title:
        return None, title, url, body, "Give it a title."
    if url:
        return "link", title, url, "", None
    if body:
        return "text", title, "", body, None
    return None, title, url, body, "Add a link or a short write-up."


@app.route("/app/seller/announcements/new", methods=("POST",))
@role_required("seller")
def seller_announcement_new():
    vendor = seller_vendor(g.user)
    if not vendor:
        abort(403)
    kind, title, url, body, error = _validate_announcement_or_award_form(request.form)
    if error:
        flash(error, "error")
    else:
        dbm.execute(
            "INSERT INTO vendor_announcements (vendor_id, kind, title, url, body) VALUES (?, ?, ?, ?, ?)",
            (vendor["id"], kind, title, url, body),
        )
        flash("Added to Marketing Posts & Announcements.", "success")
    return redirect(url_for("seller_profile", tab="news"))


@app.route("/app/seller/announcements/<int:announcement_id>/delete", methods=("POST",))
@role_required("seller")
def seller_announcement_delete(announcement_id):
    vendor = seller_vendor(g.user)
    if not vendor:
        abort(403)
    row = dbm.query(
        "SELECT * FROM vendor_announcements WHERE id=? AND vendor_id=?",
        (announcement_id, vendor["id"]), one=True,
    )
    if row:
        dbm.execute("DELETE FROM vendor_announcements WHERE id=?", (announcement_id,))
        flash("Removed.", "success")
    return redirect(url_for("seller_profile", tab="news"))


@app.route("/app/seller/awards/new", methods=("POST",))
@role_required("seller")
def seller_award_new():
    vendor = seller_vendor(g.user)
    if not vendor:
        abort(403)
    kind, title, url, body, error = _validate_announcement_or_award_form(request.form)
    if error:
        flash(error, "error")
    else:
        dbm.execute(
            "INSERT INTO vendor_awards (vendor_id, kind, title, url, body) VALUES (?, ?, ?, ?, ?)",
            (vendor["id"], kind, title, url, body),
        )
        flash("Added to Awards & Recognition.", "success")
    return redirect(url_for("seller_profile", tab="news"))


@app.route("/app/seller/awards/<int:award_id>/delete", methods=("POST",))
@role_required("seller")
def seller_award_delete(award_id):
    vendor = seller_vendor(g.user)
    if not vendor:
        abort(403)
    row = dbm.query(
        "SELECT * FROM vendor_awards WHERE id=? AND vendor_id=?", (award_id, vendor["id"]), one=True,
    )
    if row:
        dbm.execute("DELETE FROM vendor_awards WHERE id=?", (award_id,))
        flash("Removed.", "success")
    return redirect(url_for("seller_profile", tab="news"))


# Sellers can see the same vendor directory buyers browse on Discover --
# vendor "About" info (name, tagline, description, segments) is already
# public-style content any BuyersForce user can see elsewhere (e.g. LinkedIn
# company pages), so there's no reason to hide the competitive landscape
# from sellers. What sellers do NOT get here: BuyersForce ratings, products &
# pricing, or any "take action" buyer tooling (shortlist/evaluate/message) --
# those stay buyer-only. This mirrors buyer_discover's query shape rather
# than sharing code with it, matching how buyer/seller features are kept as
# separate routes+templates throughout this app.
@app.route("/app/seller/vendors")
@role_required("seller")
def seller_all_vendors():
    q = request.args.get("q", "").strip()
    known_segments = all_technology_segments()
    segments = [s for s in request.args.getlist("segment") if s in known_segments]
    company_size = request.args.get("company_size", "")
    known_categories = all_technology_categories()
    technology_categories = [
        c for c in request.args.getlist("technology_category") if c in known_categories
    ]
    sql = "SELECT * FROM vendors WHERE 1=1 AND status = 'active'"
    args = []
    selected_types = _parse_company_types(request.args.getlist("company_type"))
    sql += _company_types_condition(selected_types)
    if technology_categories:
        placeholders = ",".join(["?"] * len(technology_categories))
        sql += (
            f" AND id IN (SELECT vendor_id FROM vendor_technology_categories WHERE category IN ({placeholders}))"
        )
        args += technology_categories
    if q:
        # ILIKE, not LIKE -- LIKE is case-sensitive in Postgres, so a lowercase
        # search like "tines" would never match a stored "Tines".
        sql += (
            " AND (company_name ILIKE ? OR tagline ILIKE ? OR description ILIKE ? "
            "OR hq_location ILIKE ?)"
        )
        args += [f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"]
    if segments:
        placeholders = ",".join(["?"] * len(segments))
        sql += (
            f" AND id IN (SELECT vendor_id FROM vendor_segments WHERE segment IN ({placeholders}))"
        )
        args += segments
    if company_size:
        sql += " AND company_size = ?"
        args.append(company_size)
    letter = request.args.get("letter", "").strip().upper()[:1]
    if letter and letter not in DISCOVER_JUMP_LETTERS:
        letter = ""
    if letter == "#":
        # No leading A-Z letter -- Postgres regex, case-insensitive.
        sql += " AND company_name !~* '^[a-z]'"
    elif letter:
        sql += " AND company_name ILIKE ?"
        args.append(letter + "%")
    sort = request.args.get("sort", "name_asc")
    if sort not in DISCOVER_SORT_KEYS:
        sort = "name_asc"
    if sort in ("size_asc", "size_desc"):
        case_when = " ".join(
            f"WHEN company_size = ? THEN {idx}" for idx, _band in enumerate(COMPANY_SIZE_BANDS)
        )
        size_rank = f"CASE {case_when} ELSE {len(COMPANY_SIZE_BANDS)} END"
        sql += f" ORDER BY {size_rank} {'DESC' if sort == 'size_desc' else 'ASC'}, company_name"
        args += list(COMPANY_SIZE_BANDS)
    elif sort in ("founded_asc", "founded_desc"):
        direction = "DESC" if sort == "founded_desc" else "ASC"
        sql += f" ORDER BY founded_year IS NULL, founded_year {direction}, company_name"
    else:
        sql += f" ORDER BY company_name {'DESC' if sort == 'name_desc' else 'ASC'}"
    vendors = dbm.query(sql, args)
    vendor_data = []
    for v in vendors:
        vendor_data.append({
            **dict(v),
            "tags": vendor_tags(v["id"]),
            "segments": vendor_segments(v["id"]),
            "logo_url": vendor_display_logo_url(v),
        })
    return render_template(
        "seller/all_vendors.html",
        selected_types=selected_types,
        vendors=vendor_data,
        all_segments=known_segments,
        selected_segments=segments,
        company_sizes=COMPANY_SIZE_BANDS,
        all_technology_categories=known_categories,
        selected_technology_categories=technology_categories,
        q=q,
        company_size=company_size,
        sort_options=DISCOVER_SORT_OPTIONS,
        sort=sort,
        jump_letters=DISCOVER_JUMP_LETTERS,
        letter=letter,
    )


@app.route("/app/seller/vendors/<int:vendor_id>")
@role_required("seller")
def seller_view_vendor(vendor_id):
    vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (vendor_id,), one=True)
    if not vendor:
        abort(404)
    if vendor["status"] == "removed" and not _viewer_is_super_admin():
        flash("That vendor is no longer listed on BuyersForce.", "error")
        return redirect(url_for("seller_all_vendors"))
    tags = vendor_tags(vendor_id)
    segments = vendor_segments(vendor_id)
    announcements = vendor_announcements(vendor_id)
    awards = vendor_awards(vendor_id)
    logo_url = vendor_display_logo_url(vendor)
    return render_template(
        "seller/vendor_view.html", vendor=vendor, tags=tags, segments=segments, logo_url=logo_url,
        announcements=announcements, awards=awards,
    )


# A seller (already listed themselves) can flag a competitor that's
# missing from the directory -- same idea as buyer_discover's "suggest a
# vendor", just filed under its own vendor_requests kind ('seller_referral')
# so admin can tell the two apart. Mirrors suggest_vendor's logic closely
# on purpose; see admin_vendor_request_decide for the shared deny/approve
# handling of both thread-based referral kinds.
@app.route("/app/seller/vendors/suggest", methods=("GET", "POST"))
@role_required("seller")
def seller_suggest_vendor():
    if request.method == "POST":
        company_name = request.form.get("company_name", "").strip()
        website = request.form.get("website", "").strip()
        if not company_name or not website:
            flash("Company name and website are required.", "error")
            return redirect(url_for("seller_suggest_vendor"))

        segments = _parse_proposed_segments(",".join(request.form.getlist("segments")))
        company_size = request.form.get("company_size", "").strip()
        if company_size not in COMPANY_SIZE_BANDS:
            company_size = None
        founded_year = request.form.get("founded_year", "").strip()
        founded_year = int(founded_year) if founded_year.isdigit() else None
        hq_location = request.form.get("hq_location", "").strip()
        contact_name = request.form.get("contact_name", "").strip()
        contact_email = request.form.get("contact_email", "").strip()
        contact_phone = request.form.get("contact_phone", "").strip()
        notes = request.form.get("notes", "").strip()
        types = _parse_company_types(request.form.getlist("company_types"))
        if not types:
            flash("Choose at least one company type.", "error")
            return redirect(url_for("seller_suggest_vendor", company_name=company_name))

        admin = get_admin_user()
        if not admin:
            flash("Vendor suggestions aren't set up yet — there's no BuyersForce admin account to reach.", "error")
            return redirect(url_for("seller_suggest_vendor"))

        thread = get_or_create_direct_thread(g.user["id"], admin["id"])
        ensure_contact(g.user["id"], contact_user_id=admin["id"])
        ensure_contact(admin["id"], contact_user_id=g.user["id"])

        summary_lines = [f"New vendor suggestion: {company_name} ({website})",
                         f"Type: {', '.join(label for key, label in COMPANY_TYPES if key in types)}"]
        if segments:
            summary_lines.append(f"Segments: {', '.join(segments)}")
        if company_size:
            summary_lines.append(f"Company size: {company_size}")
        if founded_year:
            summary_lines.append(f"Founded: {founded_year}")
        if hq_location:
            summary_lines.append(f"HQ: {hq_location}")
        if contact_name or contact_email or contact_phone:
            summary_lines.append(
                f"Contact: {contact_name or '—'} · {contact_email or '—'} · {contact_phone or '—'}"
            )
        if notes:
            summary_lines.append(f"Notes: {notes}")
        suggestion_body = "\n".join(summary_lines)
        dbm.execute(
            "INSERT INTO messages (thread_id, sender_user_id, body) VALUES (?, ?, ?)",
            (thread["id"], g.user["id"], suggestion_body),
        )
        notify_new_message(thread["id"], g.user["id"], suggestion_body)

        dbm.execute(
            "INSERT INTO vendor_requests (kind, requested_by_user_id, company_name, website, "
            "proposed_segments, company_size, founded_year, hq_location, contact_name, "
            "contact_email, contact_phone, notes, thread_id, proposed_types) "
            "VALUES ('seller_referral', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (g.user["id"], company_name, website, ",".join(segments), company_size, founded_year,
             hq_location, contact_name, contact_email, contact_phone, notes, thread["id"], ",".join(types)),
        )
        log_activity(g.user["id"], f"suggested a vendor ({company_name})")
        flash("Thank you! You'll be contacted by a BuyersForce admin shortly.", "success")
        return redirect(url_for("seller_thread", thread_id=thread["id"]))

    return render_template(
        "seller/suggest_vendor.html", all_segments=all_technology_segments(), company_sizes=COMPANY_SIZE_BANDS,
    )


@app.route("/app/seller/leads")
@role_required("seller")
def seller_leads():
    vendor = seller_company_vendor(g.user)
    if not vendor:
        abort(404)
    is_editor = vendor["seller_user_id"] == g.user["id"]
    return render_template("seller/leads.html", vendor=vendor, is_editor=is_editor,
                           leads=seller_lead_list(g.user),
                           my_deal_ids=app.extensions["my_deal_ids"](g.user))


@app.route("/app/seller/leads/<int:lead_user_id>/sync", methods=("POST",))
@role_required("seller")
def seller_leads_sync(lead_user_id):
    flash("Lead synced to Salesforce as a new opportunity. (demo simulation)", "success")
    return redirect(url_for("seller_leads"))


def _seller_messages_sections(user, view):
    """Same job as _buyer_messages_sections, for a seller: 'External' is
    buyer conversations (type='vendor', joined against the user who
    started them rather than a vendor row) plus direct 1:1s; a seller
    with no vendor row yet (incomplete profile) just gets an empty
    vendor_rows rather than a hard 404 here -- they can still have
    teammate/direct threads."""
    _preload_threads(user)
    vendor = seller_company_vendor(user)
    vendor_rows = []
    if vendor:
        vendor_rows = dbm.query(
            "SELECT t.*, u.name buyer_name, u.company buyer_company, u.photo_data_url buyer_photo, "
            "(SELECT body FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_body, "
            "(SELECT created_at FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_at, "
            f"{THREAD_UNREAD_SQL}, {THREAD_ARCHIVED_SQL}, {THREAD_FLAGGED_SQL}, {THREAD_SAVED_SQL} "
            "FROM threads t JOIN users u ON u.id = t.buyer_user_id " + thread_reads_join_sql() + " "
            "WHERE t.type='vendor' AND (t.vendor_id=? OR EXISTS "
            "(SELECT 1 FROM thread_participants tpx WHERE tpx.thread_id=t.id AND tpx.user_id=?)) "
            "ORDER BY last_at DESC",
            (user["id"], user["id"], vendor["id"], user["id"]),
        )
    vendor_active, vendor_archived = split_by_archived(vendor_rows)
    team_rows = dbm.query(
        "SELECT t.*, "
        "(SELECT body FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_body, "
        "(SELECT created_at FROM messages WHERE thread_id=t.id ORDER BY created_at DESC, id DESC LIMIT 1) last_at, "
        f"{THREAD_UNREAD_SQL}, {THREAD_ARCHIVED_SQL}, {THREAD_FLAGGED_SQL}, {THREAD_SAVED_SQL} "
        "FROM threads t JOIN thread_participants tp ON tp.thread_id=t.id "
        + thread_reads_join_sql() + " WHERE t.type='teammate' AND tp.user_id=? "
        "ORDER BY last_at DESC",
        (user["id"], user["id"], user["id"]),
    )
    team_active, team_archived = split_by_archived(team_rows)
    direct_active, direct_archived, _support_active, _support_archived = _direct_threads_for(user)
    if view == "archived":
        vendor_threads, team_threads, direct_threads = vendor_archived, team_archived, direct_archived
        saved_vendor = saved_team = saved_direct = []
    else:
        vendor_threads, saved_vendor = split_saved(vendor_active)
        team_threads, saved_team = split_saved(team_active)
        direct_threads, saved_direct = split_saved(direct_active)
    return _message_sections(
        user, (vendor_threads, team_threads, direct_threads), (saved_vendor, saved_team, saved_direct)
    )


@app.route("/app/seller/messages")
@role_required("seller")
def seller_messages():
    view = current_view()
    sections = _seller_messages_sections(g.user, view)
    return render_template(
        "seller/messages.html", view=view, thread_route="seller_thread",
        new_team_route="seller_new_team_thread", **sections,
    )


@app.route("/app/seller/messages/team/new", methods=("POST",))
@role_required("seller")
def seller_new_team_thread():
    return _create_team_thread(g.user, "seller_thread")


@app.route("/app/seller/messages/<int:thread_id>", methods=("GET", "POST"))
@role_required("seller")
def seller_thread(thread_id):
    thread = _load_thread_for_user(thread_id, g.user)
    info = thread_display_info(thread, g.user)
    buyer = info.get("buyer") or info.get("other_user")
    if request.method == "POST":
        if buyer and is_message_blocked(buyer["id"], g.user):
            flash("This buyer isn't available to message right now.", "error")
        else:
            body, body_html = _composed_message()
            error = _insert_thread_message(
                thread_id, g.user["id"], body, request.files.get("attachment"), body_html
            )
            if error:
                flash(error, "error")
        return redirect(url_for("seller_thread", thread_id=thread_id))
    new_after = last_read_message_id(g.user["id"], thread_id)
    messages, has_earlier = _message_page(thread_id, g.user, new_after=new_after)
    mark_thread_read(g.user["id"], thread_id)
    # Dedicated support-ticket threads carry exactly one support_requests
    # row (see create_support_ticket_thread); older, pre-fix threads may
    # still carry more than one -- show a banner for each.
    support_requests = dbm.query(
        "SELECT * FROM support_requests WHERE thread_id = ? ORDER BY created_at DESC", (thread_id,)
    )
    sections = _seller_messages_sections(g.user, "active")
    return render_template(
        "seller/thread.html", thread=thread, messages=messages, info=info,
        header=_thread_header_view(thread, info, g.user),
        support_requests=support_requests, category_labels=SUPPORT_CATEGORY_LABELS,
        has_earlier=has_earlier, new_after=new_after,
        is_deleted=thread_is_deleted(g.user["id"], thread_id),
        is_saved=thread_flag_value(g.user["id"], thread_id, "is_saved"),
        is_flagged=thread_flag_value(g.user["id"], thread_id, "is_flagged"),
        thread_route="seller_thread", new_team_route="seller_new_team_thread",
        view="active", open_thread_id=thread_id, **sections,
    )


@app.route("/app/seller/meetings/<int:meeting_id>/<action>", methods=("POST",))
@role_required("seller")
def seller_meeting_action(meeting_id, action):
    if action not in ("confirmed", "declined"):
        abort(400)
    vendor = seller_vendor(g.user)
    if not vendor:
        abort(403)
    meeting = dbm.query(
        "SELECT * FROM meetings WHERE id=? AND vendor_id=?", (meeting_id, vendor["id"]), one=True
    )
    if meeting:
        dbm.execute("UPDATE meetings SET status=? WHERE id=?", (action, meeting_id))
        flash(f"Meeting {action}.", "success")
    next_url = _safe_redirect_target(request.form.get("next"), url_for("seller_dashboard"))
    return redirect(next_url)


@app.route("/app/seller/partners")
@role_required("seller")
def seller_partners():
    """Old address of the page that is now My Network."""
    return redirect(url_for("seller_customers", tab="channel"))


tracking.register(app, sys.modules[__name__])
team_eval.register(app, sys.modules[__name__])
due_alarms = calendar_pages.register(app, sys.modules[__name__])

# Only where email is set up (the live site), so local copies never send.
if os.environ.get("RESEND_API_KEY"):
    reminder_mailer.start(app, due_alarms)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5055, debug=True)
