"""
Outbound transactional email, via Resend (https://resend.com).

BuyersForce can't send any email until RESEND_API_KEY is set as an
environment variable (Railway -> buyersforce-web -> Variables). Until
then, send_email() logs what it would have sent and returns False --
it never pretends to succeed. Once a key is set, sending just works;
no code changes needed.

Resend's free tier covers this comfortably to start, and its default
sender (onboarding@resend.dev) works with no domain setup -- useful to
get real delivery working today. Sending from your own address (e.g.
notifications@buyersforce.io) means verifying that domain with Resend
first and setting EMAIL_FROM to it.
"""
import base64
import html as html_lib
import json
import os
import urllib.error
import urllib.request

RESEND_API_URL = "https://api.resend.com/emails"
DEFAULT_FROM = "BuyersForce <onboarding@resend.dev>"

# The made-up sample people. Some of their domains may belong to real
# companies, so nothing is ever emailed to them.
SAMPLE_ADDRESSES = frozenset((
    "dana@meridianhealth.com", "priya@meridianhealth.com", "marcus@meridianhealth.com",
    "grace@northwindbank.com", "tomas@northwindbank.com", "sam@aegisshield.io",
    "jen@ironcladid.com", "omar@sentinelgrid.ai", "lee@vaultstream.com",
    "maya@sample.buyersforce.example", "jordan@sample.buyersforce.example",
    "nina@sample.buyersforce.example",
))


def send_email(to_email, subject, text, reply_to=None, html=None, attachments=None, from_override=None):
    """Best-effort send. Returns True only on a confirmed successful
    send; False (logged) for anything else, including "not configured
    yet" -- callers should treat False as "message saved, but nobody
    was actually emailed" rather than raising.

    from_override, when given, replaces the display name on the "from"
    header for just this one send (e.g. "Frankie (BuyersForce AI
    Assistant) <...>" for an alert she's the one sending) while keeping
    the SAME underlying mailbox every other BuyersForce email uses --
    Resend only accepts a verified address/domain, so this is never a
    way to send from somewhere else, just a friendlier display name.
    See _frankie_from_addr below.

    reply_to, when given, is where a reply should land. BuyersForce's
    sending address (EMAIL_FROM) is send-only -- there's no inbox behind
    it, so a reply sent there bounces with "address not found". Setting
    reply_to makes a recipient's own "Reply" button do the right thing
    instead of relying on them to notice and retype an address.

    html, when given, is sent alongside text -- most email apps show it
    instead of the plain-text version, so it's the one that can carry
    styling (e.g. distinguishing BuyersForce's own note from the
    sender's message). Recipients whose email app can't render HTML
    still get the plain text.

    attachments, when given, is a list of {"filename", "content_bytes",
    "content_type"} dicts -- raw bytes, never pre-encoded, since this is
    the one place that talks to Resend's actual wire format (base64
    strings, no content_type field at all -- Resend infers it from the
    filename extension).
    """
    address = (to_email or "").strip().lower()
    if address in SAMPLE_ADDRESSES or address.endswith(".example"):
        print(f"[emailer] sample account -- not emailing {to_email}: {subject!r}")
        return False
    api_key = os.environ.get("RESEND_API_KEY")
    if not api_key:
        print(f"[emailer] RESEND_API_KEY not set -- not emailing {to_email}: {subject!r}")
        return False

    from_addr = from_override or os.environ.get("EMAIL_FROM", DEFAULT_FROM)
    payload = {
        "from": from_addr,
        "to": [to_email],
        "subject": subject,
        "text": text,
    }
    if html:
        payload["html"] = html
    if reply_to:
        payload["reply_to"] = [reply_to]
    if attachments:
        payload["attachments"] = [
            {
                "filename": a["filename"],
                "content": base64.b64encode(a["content_bytes"]).decode("ascii"),
            }
            for a in attachments
        ]
    payload = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        RESEND_API_URL,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            # Resend's API sits behind Cloudflare, which blocks Python's
            # default "Python-urllib/x.y" user agent as a bot signature
            # (HTTP 403, Cloudflare error 1010). A normal-looking user
            # agent avoids that.
            "User-Agent": "BuyersForce/1.0 (+https://buyersforce.io)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except urllib.error.HTTPError as e:
        print(f"[emailer] Resend rejected the email to {to_email}: {e.code} {e.read()[:300]}")
        return False
    except urllib.error.URLError as e:
        print(f"[emailer] Could not reach Resend for {to_email}: {e}")
        return False


def send_message_notification(to_email, sender, body, signup_url):
    """Notifies someone who isn't a BuyersForce member yet that a member
    sent them a message. sender is a users row (dict-like). signup_url
    is where they can go to request their own BuyersForce account.

    The BuyersForce-authored note (as opposed to the sender's own
    message) is styled in teal in the HTML version, so it's visually
    obvious which part a person actually typed and which part is the
    platform talking.
    """
    subject = f"{sender['name']} sent you a message on BuyersForce"
    note = (
        f"BuyersForce is an invite-only platform connecting technology buyers and vendors. "
        f"You don't have an account yet, so just hit reply and it'll go straight to "
        f"{sender['name']}. Want an account of your own? Request access here: {signup_url}"
    )
    text = (
        f"{sender['name']} ({sender['company']}) sent you a message through BuyersForce:\n\n"
        f"\"{body}\"\n\n"
        f"{note}"
    )
    html = (
        f"<p>{html_lib.escape(sender['name'])} ({html_lib.escape(sender['company'])}) sent you "
        f"a message through BuyersForce:</p>"
        f"<blockquote style=\"margin:0 0 16px; padding:8px 12px; border-left:3px solid #ccc; "
        f"color:#111;\">{html_lib.escape(body)}</blockquote>"
        f"<p style=\"color:teal; font-style:italic;\">BuyersForce is an invite-only platform "
        f"connecting technology buyers and vendors. You don't have an account yet, so just hit "
        f"reply and it'll go straight to {html_lib.escape(sender['name'])}. Want an account of "
        f"your own? <a href=\"{html_lib.escape(signup_url)}\" style=\"color:teal;\">Request "
        f"access here</a>.</p>"
    )
    return send_email(to_email, subject, text, reply_to=sender["email"], html=html)


def send_join_invite(to_email, sender, signup_url, partner=False):
    """A seller inviting a customer or partner contact to sign up. Joining
    doesn't connect them: that stays the buyer's choice."""
    subject = f"{sender['name']} at {sender['company']} invites you to BuyersForce"
    opening = (f"{sender['name']} ({sender['company']}) invites you to join BuyersForce, an invite-only "
               "platform connecting technology buyers and vendors.")
    note = (f"Joining doesn't connect you with {sender['company']} or show them your account. "
            "You decide which vendors can see you. If you already have an account, "
            "there's nothing you need to do.")
    if partner:
        note = ("Request a seller account to list your company and reach buyers. "
                "If you already have an account, there's nothing you need to do.")
    text = f"{opening}\n\n{note}\n\nRequest access: {signup_url}"
    html = (f"<p>{html_lib.escape(opening)}</p>"
            f"<p style=\"color:teal;\">{html_lib.escape(note)}</p>"
            f"<p><a href=\"{html_lib.escape(signup_url)}\">Request access</a></p>")
    return send_email(to_email, subject, text, reply_to=sender["email"], html=html)


def send_vendor_invite(to_email, sender, vendor_name, message, signup_url, invitation):
    """A buyer reaching a vendor that has no BuyersForce account yet: an
    evaluation invitation, or just a message. Replies go to the buyer."""
    if invitation:
        subject = f"{sender['name']} at {sender['company']} invites {vendor_name} to an evaluation"
        opening = (f"{sender['name']} ({sender['company']}) would like {vendor_name} to take part in "
                   f"a technology evaluation, for consideration as a vendor.")
    else:
        subject = f"{sender['name']} at {sender['company']} sent {vendor_name} a message"
        opening = f"{sender['name']} ({sender['company']}) sent {vendor_name} a message through BuyersForce."
    note = (f"BuyersForce is an invite-only platform connecting technology buyers and vendors. "
            f"Join to respond there: request access using the company name \"{vendor_name}\". "
            f"You can also just reply to this email to reach {sender['name']}.")
    text = f"{opening}\n\n\"{message}\"\n\n{note}\n\nRequest access: {signup_url}"
    html = (f"<p>{html_lib.escape(opening)}</p>"
            f"<blockquote style=\"margin:0 0 16px; padding:8px 12px; border-left:3px solid #ccc;\">"
            f"{html_lib.escape(message)}</blockquote>"
            f"<p style=\"color:teal;\">{html_lib.escape(note)}</p>"
            f"<p><a href=\"{html_lib.escape(signup_url)}\">Request access</a></p>")
    return send_email(to_email, subject, text, reply_to=sender["email"], html=html)


def send_calendar_invite(to_email, sender, title, when, note, where="", details="",
                         links=None, ics=None):
    """A meeting invitation, change or cancellation from the Calendar. links
    holds the guest's Accept/Decline and add-to-calendar addresses."""
    verb = {"invite": "invited you to", "update": "updated", "cancel": "cancelled"}[note]
    subject = {"invite": "Invitation", "update": "Updated", "cancel": "Cancelled"}[note] + f": {title}"
    intro = f"{sender['name']} ({sender['company']}) {verb} \"{title}\"."
    facts = [f"When: {when}"] + ([f"Where: {where}"] if where else []) + ([details] if details else [])
    calendars = [("google", "Google Calendar"), ("outlook", "Outlook.com"),
                 ("office", "Outlook (work or school)"), ("ics", "Apple / iPhone / other")]
    lines = [intro] + facts
    esc = html_lib.escape
    face = ""
    if links and links.get("photo"):
        face = (f"<img src=\"{esc(links['photo'])}\" width=\"56\" height=\"56\" alt=\"\" "
                f"style=\"border-radius:28px; object-fit:cover; display:block; margin-bottom:10px;\">")
    body = [face, f"<p style=\"font-size:16px;\"><strong>{esc(intro)}</strong></p>"]
    body += [f"<p style=\"white-space:pre-wrap;\">{esc(x)}</p>" for x in facts]
    if links:
        lines += [f"Accept: {links['accept']}", f"Decline: {links['decline']}"]
        lines += [f"Add to {label}: {links[k]}" for k, label in calendars if links.get(k)]
        button = ("display:inline-block; padding:10px 22px; margin:0 8px 8px 0; border-radius:8px; "
                  "text-decoration:none; font-weight:bold; ")
        body.append(
            f"<p><a href=\"{esc(links['accept'])}\" style=\"{button}background:#17948f; color:#ffffff;\">Accept</a>"
            f"<a href=\"{esc(links['decline'])}\" style=\"{button}border:1px solid #bbbbbb; color:#333333;\">Decline</a></p>")
        body.append("<p style=\"margin-bottom:4px;\">Add to your calendar:</p><p>" + " &nbsp;|&nbsp; ".join(
            f"<a href=\"{esc(links[k])}\" style=\"color:#0d5f5c;\">{label}</a>"
            for k, label in calendars if links.get(k)) + "</p>")
    closing = f"Reply to this email to reach {sender['name']}."
    lines.append(closing)
    body.append(f"<p style=\"color:#777777; font-size:13px;\">{esc(closing)}</p>")
    attachments = [{"filename": "invite.ics", "content_bytes": ics}] if ics else None
    return send_email(to_email, subject, "\n\n".join(lines), reply_to=sender["email"],
                      html="<div style=\"font-family:Arial,sans-serif; font-size:14px;\">" + "".join(body) + "</div>",
                      attachments=attachments)


def send_evaluation_share(to_email, sender, project_name, note, file_bytes, filename, content_type):
    """Notifies someone who isn't a BuyersForce member yet that a buyer
    shared an evaluation snapshot with them -- mirrors
    send_message_notification, but the point of this one IS the
    attachment (the recipient has no account to log in and click a
    download link with, unlike an existing member, who gets the same
    file as a link in their BuyersForce Messages instead -- see
    buyer_project_share/buyer_download_share in app.py). note is the
    optional free-text message the sender added; content_type is unused
    here (Resend infers it from filename) but kept for a consistent call
    shape with the rest of this module.
    """
    subject = f"{sender['name']} shared a BuyersForce evaluation with you: {project_name}"
    note_block = f'\n\n"{note}"' if note else ""
    text = (
        f"{sender['name']} ({sender['company']}) shared a snapshot of their \"{project_name}\" "
        f"evaluation on BuyersForce -- see the attached {filename}.{note_block}\n\n"
        f"This is a point-in-time copy, not live access to their evaluation -- it won't update if "
        f"they change anything later.\n\n"
        f"BuyersForce is an invite-only platform connecting technology buyers and vendors. You "
        f"don't have an account yet, so just hit reply and it'll go straight to {sender['name']}."
    )
    note_html = (
        f"<blockquote style=\"margin:12px 0; padding:8px 12px; border-left:3px solid #ccc; "
        f"color:#111;\">{html_lib.escape(note)}</blockquote>"
    ) if note else ""
    html = (
        f"<p>{html_lib.escape(sender['name'])} ({html_lib.escape(sender['company'])}) shared a "
        f"snapshot of their <strong>{html_lib.escape(project_name)}</strong> evaluation on "
        f"BuyersForce -- see the attached {html_lib.escape(filename)}.</p>"
        f"{note_html}"
        f"<p style=\"color:#666; font-size:13px;\">This is a point-in-time copy, not live access "
        f"to their evaluation -- it won't update if they change anything later.</p>"
        f"<p style=\"color:teal; font-style:italic;\">BuyersForce is an invite-only platform "
        f"connecting technology buyers and vendors. You don't have an account yet, so just hit "
        f"reply and it'll go straight to {html_lib.escape(sender['name'])}.</p>"
    )
    return send_email(
        to_email, subject, text, reply_to=sender["email"], html=html,
        attachments=[{"filename": filename, "content_bytes": file_bytes}],
    )


def send_signup_decision(to_email, approved, login_url=None):
    """Notifies someone who requested a BuyersForce account (self-signup,
    pending admin review) of the outcome. Kept deliberately brief and
    generic on denial -- no need to spell out exactly why."""
    if approved:
        subject = "Your BuyersForce account is approved"
        text = f"Good news -- your BuyersForce account request has been approved.\n\nLog in here: {login_url}"
        html = (
            f"<p>Good news — your BuyersForce account request has been approved.</p>"
            f"<p><a href=\"{html_lib.escape(login_url or '')}\">Log in to BuyersForce</a></p>"
        )
    else:
        subject = "Your BuyersForce account request"
        text = (
            "Thanks for your interest in BuyersForce. After review, we're not able to "
            "approve your account request at this time."
        )
        html = f"<p>{html_lib.escape(text)}</p>"
    return send_email(to_email, subject, text, html=html)


def send_work_email_verification(to_email, first_name, verify_url):
    """Sent the moment someone submits a self-signup request (app.py's
    signup()) -- a quick "click this to confirm your work email is
    real" step that runs alongside Kj's manual review, not instead of
    it. Clicking verify_url hits the public GET /verify-work-email/
    <token> route, which marks work_email_verified_at and shows up as
    a badge on Access Control next to that request's LinkedIn link.
    Purely informational for Kj (his explicit call, 2026-11-08) -- an
    unverified request can still be approved; this just gives him one
    more signal."""
    first_name = (first_name or "").strip() or "there"
    subject = "Verify your email for your BuyersForce account request"
    text = (
        f"Hi {first_name},\n\n"
        "Thanks for requesting a BuyersForce account. Before we review your request, "
        "please confirm this is really your work email address:\n\n"
        f"{verify_url}\n\n"
        "If you didn't request a BuyersForce account, you can ignore this email."
    )
    html = (
        f"<p>Hi {html_lib.escape(first_name)},</p>"
        "<p>Thanks for requesting a BuyersForce account. Before we review your request, "
        "please confirm this is really your work email address:</p>"
        f"<p><a href=\"{html_lib.escape(verify_url)}\" "
        "style=\"display:inline-block; background:#0f766e; color:#fff; padding:10px 18px; "
        "border-radius:6px; text-decoration:none; font-weight:600;\">Verify my email</a></p>"
        f"<p style=\"color:#666; font-size:13px;\">Or paste this link into your browser: "
        f"{html_lib.escape(verify_url)}</p>"
        "<p style=\"color:#666; font-size:13px;\">If you didn't request a BuyersForce account, "
        "you can ignore this email.</p>"
    )
    return send_email(to_email, subject, text, html=html)


def send_role_change_decision(to_email, approved, new_role=None, login_url=None):
    """Notifies someone who asked to switch between buyer and seller (via
    the "Request a change" button on Account > Profile) of the outcome,
    mirroring send_signup_decision."""
    if approved:
        subject = "Your BuyersForce account type has been updated"
        text = f"Your BuyersForce account is now set up as a {new_role}.\n\nLog in here: {login_url}"
        html = (
            f"<p>Your BuyersForce account is now set up as a "
            f"<strong>{html_lib.escape(new_role or '')}</strong>.</p>"
            f"<p><a href=\"{html_lib.escape(login_url or '')}\">Log in to BuyersForce</a></p>"
        )
    else:
        subject = "Your BuyersForce account type request"
        text = (
            "Thanks for letting us know. After review, we're leaving your BuyersForce account "
            "type as-is for now -- reach out if you'd like to discuss."
        )
        html = f"<p>{html_lib.escape(text)}</p>"
    return send_email(to_email, subject, text, html=html)


def _frankie_from_addr():
    """The display name used on the handful of alerts Frankie (BuyersForce's
    AI assistant) sends herself -- the AI support-ticket agent's "new
    ticket, here's my suggested resolution" alert to Kj (see
    send_support_ticket_alert below). Keeps the exact SAME underlying
    mailbox every other BuyersForce email already sends from (DEFAULT_FROM,
    or EMAIL_FROM once a custom domain is verified with Resend) --
    Resend rejects a "from" address that isn't verified, so this only
    ever changes the friendly display name in front of it, never the
    actual address.
    """
    base = os.environ.get("EMAIL_FROM", DEFAULT_FROM)
    if "<" in base and ">" in base:
        addr = base[base.index("<") + 1: base.index(">")]
    else:
        addr = base.strip()
    return f"Frankie (BuyersForce AI Assistant) <{addr}>"


def send_support_ticket_alert(
    to_email, requester, reference_number, category_label, headline, resolution,
    suggested_status, dashboard_url,
):
    """Sent to Kj the moment a new support ticket is submitted and Frankie
    has drafted a suggested resolution for it (run_support_triage in
    ai_assistant.py, called from support_new in app.py) -- the external
    alert for Kj's "AI support ticket agent" ask. Branded as coming from
    Frankie herself (_frankie_from_addr), since she's the one who
    triaged it -- not a generic system notice. Always links straight to
    the admin dashboard, where the actual approve/modify/reject/defer
    decision happens; this email is a heads-up, never itself the place
    the decision gets made (no "reply to approve" affordance -- that
    would mean trusting an email reply body as an admin action, which
    this never does).

    requester is a users row (dict-like); headline and resolution are
    the two text fields of run_support_triage's result; suggested_status
    is one of 'open'/'in_progress'/'resolved'.
    """
    status_label = {"open": "Open", "in_progress": "In progress", "resolved": "Resolved"}.get(
        suggested_status, suggested_status
    )
    subject = f"New ticket #BF-{reference_number}: {headline or category_label}"
    text = (
        f"{requester['name']} ({requester['company']}) submitted a {category_label.lower()} "
        f"ticket (#BF-{reference_number}).\n\n"
        f"I've drafted a suggested reply:\n\n"
        f"\"{resolution}\"\n\n"
        f"My recommended status if you approve it as-is: {status_label}.\n\n"
        f"Review, edit, or decide on it here: {dashboard_url}\n\n"
        f"-- Frankie"
    )
    html = (
        f"<p>{html_lib.escape(requester['name'])} ({html_lib.escape(requester['company'])}) submitted a "
        f"{html_lib.escape(category_label.lower())} ticket (<strong>#BF-{reference_number}</strong>).</p>"
        f"<p>I've drafted a suggested reply:</p>"
        f"<blockquote style=\"margin:0 0 16px; padding:8px 12px; border-left:3px solid #17948f; "
        f"color:#111;\">{html_lib.escape(resolution)}</blockquote>"
        f"<p>My recommended status if you approve it as-is: <strong>{html_lib.escape(status_label)}</strong>.</p>"
        f"<p><a href=\"{html_lib.escape(dashboard_url)}\" style=\"color:#17948f; font-weight:600;\">Review it on "
        f"your BuyersForce dashboard &rarr;</a></p>"
        f"<p style=\"color:#888; font-size:13px; font-style:italic;\">-- Frankie</p>"
    )
    return send_email(to_email, subject, text, html=html, from_override=_frankie_from_addr())


def send_member_message_alert(to_email, sender, body, thread_url):
    """A fellow BuyersForce member's "you have a new message" email --
    mirrors send_message_notification above (which is for someone who
    isn't a member yet), generalized to members too (Kj's "notify me or
    any user of a message" ask -- see notify_new_message in app.py,
    which throttles how often this actually fires per thread so an
    active back-and-forth doesn't flood anyone's inbox). Unlike the
    non-member version, there's no signup pitch and no reply-to-this-
    email affordance -- the recipient already has a real account, so
    the only call to action is to go look at it in BuyersForce itself.
    Deliberately NOT Frankie-branded (plain BuyersForce, like every
    other non-AI system email) -- Frankie's own voice is reserved for
    the support-ticket alert above, which she actually triaged.
    """
    subject = f"{sender['name']} sent you a message on BuyersForce"
    # body is None when the recipient asked for no message text in email.
    quoted = f":\n\n\"{body}\"" if body is not None else "."
    text = (
        f"{sender['name']} ({sender['company']}) sent you a message on BuyersForce{quoted}\n\n"
        f"Reply here: {thread_url}"
    )
    html = (
        f"<p>{html_lib.escape(sender['name'])} ({html_lib.escape(sender['company'])}) sent you a message on "
        f"BuyersForce.</p>"
        + (f"<blockquote style=\"margin:0 0 16px; padding:8px 12px; border-left:3px solid #ccc; "
           f"color:#111; white-space:pre-wrap;\">{html_lib.escape(body)}</blockquote>"
           if body is not None else "")
        + f"<p><a href=\"{html_lib.escape(thread_url)}\" style=\"color:teal; font-weight:600;\">Reply on "
        f"BuyersForce &rarr;</a></p>"
    )
    return send_email(to_email, subject, text, html=html)


def send_reminder(to_email, title, when, kind, join_url, calendar_url):
    """A calendar reminder, for people who turned that on in Account."""
    link = join_url if (join_url or "").lower().startswith(("https://", "http://")) else ""
    subject = f"Reminder: {title} ({when})"
    text = f"Your {kind} is coming up.\n\n{title}\n{when}\n"
    if link:
        text += f"Join: {link}\n"
    text += (f"\nOpen your calendar: {calendar_url}\n\n"
             "To stop these emails, go to Account > Notifications in BuyersForce.")
    html = (
        f"<p>Your {kind} is coming up.</p>"
        f"<p><strong>{html_lib.escape(title)}</strong><br>{html_lib.escape(when)}</p>"
        + (f"<p><a href=\"{html_lib.escape(link)}\">Join the meeting</a></p>" if link else "")
        + f"<p><a href=\"{html_lib.escape(calendar_url)}\" style=\"color:teal; font-weight:600;\">"
          "Open your calendar &rarr;</a></p>"
          "<p style=\"color:#777; font-size:12px;\">To stop these emails, go to Account &gt; "
          "Notifications in BuyersForce.</p>"
    )
    return send_email(to_email, subject, text, html=html)
