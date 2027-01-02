"""Team evaluations.

The person who started an evaluation is its Project Leader. Everyone they
invite fills out a private scorecard; only the leader sees them all, sets the
final scores, closes the evaluation and (if they want to) notifies vendors
through Messages. register() is called from app.py and borrows its helpers.
"""
import base64
from datetime import datetime

from flask import Response, abort, flash, g, redirect, request, url_for

import ai_assistant
import db as dbm

core = None  # app.py, set by register()


def _marks(ids):
    return ",".join("?" * len(ids))


def user_name(user_id):
    row = dbm.query("SELECT name FROM users WHERE id=?", (user_id,), one=True)
    return row["name"] if row else "Teammate"


def final_scores(eval_ids):
    """{(evaluation_id, criterion_id): score} for the scores the leader changed."""
    if not eval_ids:
        return {}
    rows = dbm.query(
        f"SELECT * FROM eval_final_scores WHERE evaluation_id IN ({_marks(eval_ids)})", tuple(eval_ids))
    return {(r["evaluation_id"], r["criterion_id"]): round(r["score"], 1) for r in rows}


def picks(eval_ids, user_id):
    if not eval_ids:
        return {}
    rows = dbm.query(
        f"SELECT * FROM eval_picks WHERE user_id=? AND evaluation_id IN ({_marks(eval_ids)})",
        (user_id, *eval_ids))
    return {r["evaluation_id"]: r for r in rows}


def apply_final(criteria, evaluation_id, cells, finals):
    """Puts the leader's changed scores over the team averages in `cells`
    and returns the weighted overall that results."""
    total, weight = 0, 0
    for c in criteria:
        value = finals.get((evaluation_id, c["id"]), cells[c["id"]]["avg"])
        cells[c["id"]]["avg"] = value
        if value is not None:
            total += value * c["weight"]
            weight += c["weight"]
    return round(total / weight, 1) if weight else None


def team(project, criteria, evals):
    """One entry per person on the evaluation, leader first, with how far
    along they are and what they entered. For the leader only."""
    eval_ids = [e["id"] for e in evals]
    criterion_ids = {c["id"] for c in criteria}
    rows = dbm.query(
        f"SELECT * FROM eval_scores WHERE evaluation_id IN ({_marks(eval_ids)})", tuple(eval_ids))
    people = [(project["created_by"], user_name(project["created_by"]), "owner", True)]
    for c in dbm.query(
        "SELECT c.*, u.name user_name FROM eval_project_collaborators c "
        "LEFT JOIN users u ON u.id=c.user_id WHERE c.project_id=? ORDER BY c.created_at, c.id",
        (project["id"],),
    ):
        people.append((c["user_id"], c["user_name"] or c["email"], c["role"], bool(c["user_id"])))
    # someone removed from the team still counts toward the averages
    listed = {p[0] for p in people}
    for uid in sorted({r["user_id"] for r in rows} - listed):
        people.append((uid, user_name(uid), "removed", True))

    total = len(eval_ids) * len(criterion_ids)
    out = []
    for uid, name, role, joined in people:
        mine = {(r["evaluation_id"], r["criterion_id"]): r for r in rows
                if r["user_id"] == uid and r["criterion_id"] in criterion_ids}
        my_picks = picks(eval_ids, uid) if uid else {}
        totals = {}
        for eid in eval_ids:
            got = [(mine[(eid, c["id"])]["score"], c["weight"]) for c in criteria
                   if (eid, c["id"]) in mine and mine[(eid, c["id"])]["score"] is not None]
            weight = sum(w for _, w in got)
            totals[eid] = round(sum(s * w for s, w in got) / weight, 1) if weight else None
        scored = sum(1 for r in mine.values() if r["score"] is not None)
        skipped = sum(1 for r in mine.values() if r["score"] is None and r["skipped"])
        started = mine or any(p["pick_rank"] or p["note"] for p in my_picks.values())
        if not joined:
            status, tone = "Invited, not joined", "neutral"
        elif role in ("viewer", "commenter"):
            status, tone = ("Left notes" if started else "No notes yet"), "neutral"
        elif total and scored + skipped == total:
            status, tone = "Done", "good"
        elif started:
            status, tone = "In progress", "warning"
        else:
            status, tone = "Not started", "neutral"
        out.append({
            "name": name, "role": role, "status": status, "tone": tone,
            # for the leader's "Message" link; someone who hasn't joined is
            # listed by the email they were invited at
            "user_id": uid, "email": None if joined else name,
            "scored": scored, "skipped": skipped, "total": total,
            "scores": mine, "picks": my_picks, "totals": totals,
        })
    return out


def notes_for_summary(project):
    """Every note the team typed, as plain text for Frankie and the record."""
    evals = dbm.query(
        "SELECT e.*, v.company_name FROM evaluations e JOIN vendors v ON v.id=e.vendor_id "
        "WHERE e.project_id=? AND e.removed_at IS NULL ORDER BY e.id", (project["id"],))
    lines = []
    for ev in evals:
        lines.append(f"\nVENDOR: {ev['company_name']}")
        for r in dbm.query(
            "SELECT s.*, c.label, u.name FROM eval_scores s JOIN eval_criteria c ON c.id=s.criterion_id "
            "JOIN users u ON u.id=s.user_id WHERE s.evaluation_id=? AND c.template_id=? "
            "ORDER BY c.position, u.name", (ev["id"], project["template_id"]),
        ):
            if r["score"] is None and not r["comment"]:
                continue
            score = f"score {r['score']}" if r["score"] is not None else "no score"
            lines.append(f"- {r['label']} ({r['name']}, {score}): {r['comment']}")
        for p in dbm.query(
            "SELECT p.*, u.name FROM eval_picks p JOIN users u ON u.id=p.user_id "
            "WHERE p.evaluation_id=? ORDER BY u.name", (ev["id"],),
        ):
            if p["pick_rank"] or p["note"]:
                rank = f"ranked choice #{p['pick_rank']}" if p["pick_rank"] else "no rank"
                lines.append(f"- Personal pick ({p['name']}, {rank}): {p['note']}")
        if ev["gartner_peer_note"]:
            lines.append(f"- Peer review note: {ev['gartner_peer_note']}")
    return "\n".join(lines).strip()


def _record(project, export_format):
    """The closed evaluation as a PDF or spreadsheet: outcome, the leader's
    and Frankie's summaries, final scores and every scorecard."""
    template = dbm.query("SELECT * FROM eval_templates WHERE id=?", (project["template_id"],), one=True
                         ) if project["template_id"] else None
    criteria = dbm.query("SELECT * FROM eval_criteria WHERE template_id=? ORDER BY position",
                         (project["template_id"],)) if project["template_id"] else []
    evals = dbm.query(
        "SELECT e.*, v.company_name FROM evaluations e JOIN vendors v ON v.id=e.vendor_id "
        "WHERE e.project_id=? AND e.removed_at IS NULL ORDER BY e.id", (project["id"],))
    if project["selected_vendor_id"]:
        outcome = next((e["company_name"] for e in evals if e["vendor_id"] == project["selected_vendor_id"]), "")
        outcome = f"Selected vendor: {outcome}"
    else:
        reasons = [core.NO_AWARD_REASON_LABELS.get(r["reason"], r["reason"]) for r in dbm.query(
            "SELECT reason FROM eval_project_no_award_reasons WHERE project_id=?", (project["id"],))]
        if project["no_award_other_text"]:
            reasons.append(project["no_award_other_text"])
        outcome = "No vendor selected" + (f": {', '.join(reasons)}" if reasons else "")
    sections = [("Outcome", f"{outcome}\nClosed {project['closed_at'][:10]} by {user_name(project['closed_by'])}")]
    if project["leader_summary"]:
        sections.append(("Project leader's summary", project["leader_summary"]))
    team_picks = []
    for ev in evals:
        for p in dbm.query(
            "SELECT p.*, u.name FROM eval_picks p JOIN users u ON u.id=p.user_id "
            "WHERE p.evaluation_id=? ORDER BY u.name", (ev["id"],),
        ):
            if p["pick_rank"] or p["note"]:
                rank = f"choice #{p['pick_rank']}" if p["pick_rank"] else "no rank"
                team_picks.append(f"{ev['company_name']} - {p['name']}, {rank}. {p['note']}".strip())
    if team_picks:
        sections.append(("Team members' picks", "\n".join(team_picks)))
    if project["frankie_summary"]:
        sections.append(("Frankie's summary of the team's notes", project["frankie_summary"]))
    return core._export_scorecard_bytes(
        project, template, criteria, evals, export_format, True, True, sections=sections)


def save_record(project_id):
    """Called when the leader closes: keeps a PDF only the leader can open."""
    project = dbm.query("SELECT * FROM eval_projects WHERE id=?", (project_id,), one=True)
    data, mimetype, filename, _ = _record(project, "pdf")
    filename = f"Final summary {project['closed_at'][:10]} - {filename}"
    dbm.execute(
        "INSERT INTO eval_project_artifacts "
        "(project_id, filename, content_type, data_url, size_bytes, uploaded_by, leader_only) "
        "VALUES (?, ?, ?, ?, ?, ?, 1)",
        (project_id, filename, mimetype,
         f"data:{mimetype};base64,{base64.b64encode(data).decode()}", len(data), g.user["id"]))


def notices(project, vendor_columns):
    """The optional award notices the leader can send, with suggested wording."""
    company = project["company"]
    out = []
    for v in vendor_columns:
        vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (v["vendor_id"],), one=True)
        won = project["selected_vendor_id"] == v["vendor_id"]
        if won:
            text = (f"Thank you for taking part in our evaluation. We're pleased to let you know that "
                    f"{company} has selected {v['company_name']}. We'll be in touch about next steps.")
        elif project["selected_vendor_id"]:
            text = (f"Thank you for taking part in our evaluation. After careful review, {company} has "
                    f"decided not to select {v['company_name']} this time. We appreciate your time and effort.")
        else:
            text = (f"Thank you for taking part in our evaluation. {company} has decided not to make a "
                    f"selection at this time. We appreciate your time and effort.")
        out.append({
            "evaluation_id": v["evaluation_id"], "company_name": v["company_name"], "won": won,
            "text": text, "reachable": core.vendor_has_account(vendor),
            "notified_at": v["notified_at"], "notified_as": v["notified_as"],
        })
    return out


def register(app, app_module):
    global core
    core = app_module

    def led(project_id):
        project, role = core.eval_project_or_404(project_id, g.user)
        if role != "owner":
            abort(404)
        return project

    def back(project_id, anchor=""):
        return redirect(url_for("buyer_project_detail", project_id=project_id) + anchor)

    def evals_of(project_id):
        return dbm.query(
            "SELECT e.*, v.company_name FROM evaluations e JOIN vendors v ON v.id=e.vendor_id "
            "WHERE e.project_id=? AND e.removed_at IS NULL ORDER BY e.id", (project_id,))

    def save_final_scores(project_id):
        project = led(project_id)
        if project["status"] == "closed" or not project["template_id"]:
            flash("Reopen the evaluation to change final scores.", "error")
            return back(project_id)
        template = dbm.query("SELECT * FROM eval_templates WHERE id=?", (project["template_id"],), one=True)
        criteria = dbm.query("SELECT id FROM eval_criteria WHERE template_id=?", (project["template_id"],))
        for ev in evals_of(project_id):
            for c in criteria:
                field = f"final_{ev['id']}_{c['id']}"
                if field not in request.form:
                    continue
                try:
                    value = float(request.form[field].strip())
                except ValueError:
                    value = None
                if value is not None and value == value:  # not "nan"
                    value = round(max(1.0, min(float(template["scale_max"]), value)), 1)
                    dbm.execute(
                        "INSERT INTO eval_final_scores (evaluation_id, criterion_id, score) VALUES (?, ?, ?) "
                        "ON CONFLICT (evaluation_id, criterion_id) DO UPDATE SET score=excluded.score",
                        (ev["id"], c["id"], value))
                else:
                    dbm.execute("DELETE FROM eval_final_scores WHERE evaluation_id=? AND criterion_id=?",
                                (ev["id"], c["id"]))
        flash("Final scores saved.", "success")
        return back(project_id, "#tab-final")

    def summarize(project_id):
        project = led(project_id)
        notes = notes_for_summary(project)
        if not notes:
            flash("There are no notes to summarize yet.", "error")
            return back(project_id, "#tab-final")
        result = ai_assistant.run_eval_summary(notes)
        if result.get("error"):
            flash("Frankie couldn't write the summary just now. Please try again in a minute.", "error")
        else:
            dbm.execute("UPDATE eval_projects SET frankie_summary=?, frankie_summary_at=? WHERE id=?",
                        (result["summary"], datetime.now().strftime("%Y-%m-%d %H:%M:%S"), project_id))
        return back(project_id, "#tab-final")

    def download_record(project_id, export_format):
        project = led(project_id)
        if project["status"] != "closed" or export_format not in ("pdf", "xlsx"):
            abort(404)
        data, mimetype, filename, _ = _record(project, export_format)
        return Response(data, mimetype=mimetype, headers={
            "Content-Disposition": f'attachment; filename="Final summary - {filename}"'})

    def notify_vendors(project_id):
        project = led(project_id)
        if project["status"] != "closed":
            flash("Close the evaluation before notifying vendors.", "error")
            return back(project_id)
        chosen = set(request.form.getlist("notify"))
        sent = []
        for ev in evals_of(project_id):
            key = str(ev["id"])
            body = request.form.get(f"message_{key}", "").strip()[:4000]
            if key not in chosen or not body:
                continue
            vendor = dbm.query("SELECT * FROM vendors WHERE id=?", (ev["vendor_id"],), one=True)
            if not core.vendor_has_account(vendor):
                continue
            thread = core.vendor_thread_for_outreach(g.user["id"], vendor)
            core._insert_thread_message(thread["id"], g.user["id"], body, None)
            won = project["selected_vendor_id"] == ev["vendor_id"]
            dbm.execute("UPDATE evaluations SET award_notified_at=?, award_notified_as=? WHERE id=?",
                        (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         "selected" if won else "not selected", ev["id"]))
            core.log_activity(g.user["id"], f"sent {vendor['company_name']} an evaluation result")
            sent.append(ev["company_name"])
        if sent:
            flash(f"Sent to {', '.join(sent)} in Messages.", "success")
        else:
            flash("Tick at least one vendor to notify. Nothing was sent.", "error")
        return back(project_id, "#tab-outcome")

    base = "/app/buyer/evaluations/project/<int:project_id>"
    for path, view, methods in (
            ("/final-scores", save_final_scores, ("POST",)),
            ("/frankie-summary", summarize, ("POST",)),
            ("/record.<export_format>", download_record, ("GET",)),
            ("/notify-vendors", notify_vendors, ("POST",))):
        app.add_url_rule(base + path, "eval_" + view.__name__, core.role_required("buyer")(view), methods=methods)
