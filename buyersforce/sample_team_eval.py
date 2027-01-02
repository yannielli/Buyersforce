"""Made-up team evaluations for Kj's test buyer (Kevin Jacavino), so the team
features have something to show. Loaded once by migrate.py (guarded by
_data_patches). Uses only the made-up sample vendors, and three made-up
teammates whose .example addresses are never emailed and cannot sign in.
"""
from sample_buyer import VENDORS, _insert, _sample_vendors, _stamp

PATCH_NAME = "sample_team_evaluations_2027_01_02"

# key -> (first, last, title)
TEAMMATES = {
    "maya": ("Maya", "Chen", "Security Architect"),
    "jordan": ("Jordan", "Ellis", "Compliance Lead"),
    "nina": ("Nina", "Brooks", "IT Operations Manager"),
}

# Each score is a number, (number, note), "skip", or None for not answered yet.
PROJECTS = [
    dict(
        name="SOC tooling review (team sample)", template="SOC tooling scorecard",
        criteria=[("Detection quality", 35), ("Ease of use", 20), ("Integrations", 25), ("Price", 20)],
        vendors=["sam", "omar"],
        scores={
            # the leader has a couple left to do
            "kevin": {"sam": [4, 4, None, None], "omar": [(5, "Best triage explanations we saw."), 3, 4, 3]},
            "maya": {"sam": [(5, "Caught every test attack."), 3, 4, 3],
                     "omar": [4, (3, "Menus take some learning."), 5, 2]},
            # only tested one thing
            "jordan": {"sam": ["skip", "skip", (3, "Audit export needed manual steps."), "skip"],
                       "omar": ["skip", "skip", (5, "Exports straight to our audit tool."), "skip"]},
        },
        picks={"maya": {"sam": (1, "Strongest detection."), "omar": (2, "")}},
    ),
    dict(
        name="Data discovery decision (team sample)", template="Data discovery scorecard",
        criteria=[("Finds sensitive data", 40), ("Reporting", 25), ("Price", 35)],
        vendors=["lee", "jen"],
        scores={
            "kevin": {"lee": [4, 4, (5, "Best three year pricing.")], "jen": [3, 4, 3]},
            "maya": {"lee": [(5, "Found the card data we planted."), 3, 4], "jen": [4, 4, (2, "Costly add-ons.")]},
            "jordan": {"lee": [4, (5, "Reports match what auditors ask for."), 4], "jen": [3, 3, 3]},
            "nina": {"lee": ["skip", (4, "Easy to schedule reports."), "skip"], "jen": ["skip", 3, "skip"]},
        },
        picks={"kevin": {"lee": (1, "Fits the budget."), "jen": (2, "")},
               "jordan": {"lee": (1, "Audit-ready reporting.")}},
    ),
]


def load(cur):
    cur.execute("CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)")
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (PATCH_NAME,))
    if cur.fetchone():
        return
    cur.execute(
        "SELECT id, name, company FROM users WHERE role = 'buyer' AND account_status = 'active' "
        "AND LOWER(name) LIKE %s ORDER BY id", ("%jacavino%",))
    found = cur.fetchall()
    pick = [r for r in found if r[1].lower().startswith("kev")] or found
    if len(pick) != 1:
        print("[sample_team_eval] no single active buyer named Jacavino; nothing loaded", flush=True)
        return  # try again next deploy
    buyer, name, company = pick[0]
    cur.execute("BEGIN")
    try:
        _load_for(cur, buyer, company)
        _insert(cur, "_data_patches", returning="name", name=PATCH_NAME, applied_at=_stamp(0))
        cur.execute("COMMIT")
        print(f"[sample_team_eval] loaded team sample for {name} ({company})", flush=True)
    except Exception as exc:  # sample data must never block a deploy
        cur.execute("ROLLBACK")
        print(f"[sample_team_eval] not loaded: {exc!r}", flush=True)


def _teammate(cur, company, first, last, title):
    email = f"{first}.{last}@sample-team.example".lower()
    cur.execute("SELECT id FROM users WHERE email = %s", (email,))
    row = cur.fetchone()
    if row:
        return row[0], email
    # "!" is not a password hash, so nobody can sign in as them
    return _insert(
        cur, "users", role="buyer", name=f"{first} {last}", first_name=first, last_name=last,
        email=email, password_hash="!", company=company, title=title, account_status="active"), email


def _load_for(cur, buyer, company):
    vendors = _sample_vendors(cur)
    people = {"kevin": buyer}
    emails = {}
    for key, (first, last, title) in TEAMMATES.items():
        people[key], emails[key] = _teammate(cur, company, first, last, title)

    for spec in PROJECTS:
        keys = [k for k in spec["vendors"] if k in vendors]
        if not keys:
            print(f"[sample_team_eval] sample vendors missing for {spec['name']}", flush=True)
            continue
        template = _insert(cur, "eval_templates", owner_user_id=buyer, company=company,
                           name=spec["template"], description="Sample data", scale_max=5)
        criteria = [_insert(cur, "eval_criteria", template_id=template, label=label, weight=weight,
                            position=n) for n, (label, weight) in enumerate(spec["criteria"])]
        project = _insert(cur, "eval_projects", template_id=template, company=company,
                          name=spec["name"], created_by=buyer)
        for key in TEAMMATES:
            _insert(cur, "eval_project_collaborators", project_id=project, user_id=people[key],
                    email=emails[key], role="editor", invited_by=buyer, accepted_at=_stamp(30))
        evaluations = {
            key: _insert(cur, "evaluations", template_id=template, vendor_id=vendors[key][1],
                         company=company, created_by=buyer, project_id=project)
            for key in keys}
        for who, by_vendor in spec["scores"].items():
            for key, entries in by_vendor.items():
                if key not in evaluations:
                    continue
                for criterion, entry in zip(criteria, entries):
                    if entry is None:
                        continue
                    score, comment = entry if isinstance(entry, tuple) else (entry, "")
                    skipped = score == "skip"
                    _insert(cur, "eval_scores", evaluation_id=evaluations[key], criterion_id=criterion,
                            user_id=people[who], score=None if skipped else score, comment=comment,
                            skipped=int(skipped))
        for who, by_vendor in spec["picks"].items():
            for key, (rank, note) in by_vendor.items():
                if key in evaluations:
                    _insert(cur, "eval_picks", evaluation_id=evaluations[key], user_id=people[who],
                            pick_rank=rank, note=note)
        _insert(cur, "activity_log", user_id=buyer, created_at=_stamp(30),
                verb=f"started the team evaluation {spec['name']} ({', '.join(VENDORS[k] for k in keys)})")
