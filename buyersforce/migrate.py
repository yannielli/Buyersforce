"""
Incremental schema migrations for BuyersForce (PostgreSQL).

schema.sql only ever runs against a brand-new, empty database (seed.py
skips it once real data exists), so a change that needs to reach the
LIVE database has to happen here instead, as an idempotent migration
that's safe to run on every deploy. start.sh runs this once, in a single
process, before gunicorn starts any workers -- so there's no risk of two
workers racing to add the same column.

Every statement below is written to be safe to run repeatedly: CREATE
TABLE/INDEX IF NOT EXISTS, ADD COLUMN IF NOT EXISTS, and a constraint
check that only touches the DB when the constraint actually needs
widening.
"""
import json
import os

import psycopg2

from db import _database_url


def run_migrations():
    con = psycopg2.connect(_database_url())
    con.autocommit = True
    try:
        with con.cursor() as cur:
            _add_contacts_table(cur)
            _add_direct_messaging_columns(cur)
            _widen_thread_type_check(cur)
            _add_thread_reads_table(cur)
            _add_profile_columns(cur)
            _add_blocked_vendors_table(cur)
            _add_account_status_and_photo(cur)
            _backfill_demo_profiles(cur)
            _add_phone_country_and_role_requests(cur)
            _migrate_legacy_timezones(cur)
            _add_vendor_directory_columns(cur)
            _seed_vendor_directory(cur)
            _add_vendor_wiki_logo_column(cur)
            _backfill_vendor_wiki_logos(cur)
            _add_support_requests_table(cur)
            _add_technology_category_column(cur)
            _add_vendor_requests_table(cur)
            _widen_vendor_requests_kind_check(cur)
            _add_shortlist_selected_at_column(cur)
            _add_vendor_ratings_table(cur)
            _add_evaluations_gartner_note_column(cur)
            _add_theme_preference_column(cur)
            _add_outreach_columns(cur)
            _add_eval_projects(cur)
            _add_technology_taxonomy_tables(cur)
            _seed_technology_taxonomy(cur)
            _add_vendor_requests_proposed_categories_column(cur)
            _add_vendor_logo_columns(cur)
            _add_vendor_announcements_and_awards_tables(cur)
            _add_vendor_contact_phone_country_column(cur)
            _add_vendor_claim_and_report_tables(cur)
            _add_vendor_contact_name_column(cur)
            _add_vendor_status_column(cur)
            _remove_discontinued_vendor_listings_2026_09_20(cur)
            _remove_discontinued_vendor_listings_2026_09_20_addendum(cur)
            _rename_symantec_to_broadcom_2026_09_20(cur)
            _vendor_corrections_2026_09_20_b(cur)
            _vendor_corrections_2026_09_20_c(cur)
            _fill_vendor_websites_2026_09_20(cur)
            _correct_authbase_profile_2026_09_20(cur)
            _vendor_corrections_2026_09_20_d(cur)
            _set_tines_hq_2026_09_20(cur)
            _add_vendor_ownership_columns(cur)
            _backfill_vendor_ownership_2026_09_26(cur)
            _reclassify_acquired_vendors_under_public_parents_2026_09_27(cur)
            _add_revoked_account_status_2026_09_28(cur)
            _split_siem_soar_and_rename_fraud_segments_2026_09_27(cur)
            _unclaim_vendor_listings_2026_09_28(cur)
            _add_vendor_intezer_2026_10_15(cur)
            _add_eval_template_scale_column(cur)
            _widen_eval_scores_score_check(cur)
            _add_eval_project_closing_columns(cur)
            _add_eval_project_no_award_reasons_table(cur)
            _add_eval_project_collaborators_table(cur)
            _allow_null_eval_scores_score_2026_10_17(cur)
            _backfill_eval_project_collaborators_2026_10_17(cur)
            _add_eval_project_artifacts_table(cur)
            _allow_null_eval_project_template_2026_10_17(cur)
            _add_eval_project_shares_table(cur)
            _add_evaluations_removal_columns_2026_10_19(cur)
            _add_evaluations_manual_rank_2026_10_19(cur)
            _add_evaluations_manual_rank_note_2026_10_19(cur)
            _add_evaluations_gartner_rating_2026_10_19(cur)
            _add_support_requests_attachment_columns_2026_10_24(cur)
            _add_support_requests_other_category_2026_10_24(cur)
            _add_support_requests_reference_number_2026_10_24(cur)
            _add_thread_reads_deleted_at_2026_10_24(cur)
            _add_messages_attachment_columns_2026_10_24(cur)
            _add_thread_reads_flags_2026_10_25(cur)
            _add_support_requests_ai_triage_columns_2026_11_07(cur)
            _add_thread_reads_last_alert_sent_at_2026_11_07(cur)
            _add_prelaunch_checklist_table_2026_11_07(cur)
            _add_support_requests_engineering_decision_columns_2026_11_07(cur)
            _add_support_requests_admin_completed_status_2026_11_07(cur)
            _backfill_engineering_decisions_2026_11_07(cur)
            _add_users_legal_acceptance_columns_2026_11_08(cur)
            _revert_mistaken_prelaunch_items_2026_11_08(cur)
            _empty_prelaunch_checklist_items_2026_11_08(cur)
            _add_users_work_email_verification_columns_2026_11_08(cur)
            _add_users_country_column_2026_11_08(cur)
            _add_thread_participants_table_2026_11_15(cur)
            _add_threads_custom_name_column_2026_11_15b(cur)
            _name_sample_sellers_2026_12_27(cur)
            _add_users_company_logo_column_2026_12_27(cur)
            _load_sample_messages_2026_12_27(cur)
            _load_sample_admin_messages_2026_12_27(cur)
            _add_messages_body_html_column_2026_12_31(cur)
            _add_message_organizer_tables_2026_12_28(cur)
            _add_participant_history_start_2026_12_28(cur)
            _add_flag_color_2026_12_28(cur)
            _add_vendor_and_deal_tracking_2026_12_29(cur)
            _add_vendor_connections_2026_12_29(cur)
            _add_lead_acceptance_2026_12_29(cur)
            _add_calendar_tables_2026_12_30(cur)
            _add_notification_choices_2026_12_31(cur)
            _add_messages_thread_index_2026_12_31(cur)
            _load_sample_long_messages_2026_12_31(cur)
            _add_customers_and_partners_2026_12_31(cur)
            _load_sample_network_2026_12_31(cur)
            _add_buyer_partners_2027_01_01(cur)
            _load_sample_buyer_2027_01_01(cur)
            _add_company_types_2027_01_01(cur)
            _load_reseller_listings_2027_01_01(cur)
            _load_alliance_listings_2027_01_01(cur)
            _add_team_evaluations_2027_01_02(cur)
            _load_sample_team_evaluations_2027_01_02(cur)
            _load_sample_final_decisions_2027_01_02(cur)
            cur.execute("ALTER TABLE calendar_attendees ADD COLUMN IF NOT EXISTS token TEXT")
            cur.execute(
                """CREATE TABLE IF NOT EXISTS calendar_feeds (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    token TEXT NOT NULL UNIQUE
                )"""
            )
    finally:
        con.close()


def _add_calendar_tables_2026_12_30(cur):
    """The Calendar page: meetings, tasks, repeats and saved meeting links."""
    cur.execute(
        """
CREATE TABLE IF NOT EXISTS calendar_events (
    id SERIAL PRIMARY KEY,
    owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('meeting','task')),
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    start_date TEXT NOT NULL,
    start_time TEXT,
    end_date TEXT NOT NULL,
    end_time TEXT,
    timezone TEXT NOT NULL,
    all_day INTEGER NOT NULL DEFAULT 0,
    repeat TEXT NOT NULL DEFAULT 'none',
    repeat_interval INTEGER NOT NULL DEFAULT 1,
    repeat_days TEXT NOT NULL DEFAULT '',
    repeat_until TEXT,
    repeat_count INTEGER,
    color TEXT NOT NULL DEFAULT 'teal',
    location_type TEXT NOT NULL DEFAULT 'place',
    location TEXT NOT NULL DEFAULT '',
    invite_text TEXT NOT NULL DEFAULT '',
    join_url TEXT NOT NULL DEFAULT '',
    emailed INTEGER NOT NULL DEFAULT 0,
    sequence INTEGER NOT NULL DEFAULT 0,
    reminder_minutes INTEGER,
    created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
)
        """
    )
    cur.execute(
        """
CREATE TABLE IF NOT EXISTS calendar_attendees (
    id SERIAL PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES calendar_events(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    email TEXT,
    response TEXT NOT NULL DEFAULT 'invited' CHECK (response IN ('invited','accepted','declined')),
    reminder_minutes INTEGER
)
        """
    )
    cur.execute(
        """
CREATE TABLE IF NOT EXISTS calendar_marks (
    event_id INTEGER NOT NULL REFERENCES calendar_events(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('skip','done')),
    PRIMARY KEY (event_id, day, kind)
)
        """
    )
    cur.execute(
        """
CREATE TABLE IF NOT EXISTS meeting_rooms (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    label TEXT NOT NULL,
    details TEXT NOT NULL
)
        """
    )


def _add_message_organizer_tables_2026_12_28(cur):
    # Personal categories and to-dos on conversations, and meetings set up
    # from a conversation.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS thread_categories (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    thread_id INTEGER NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    PRIMARY KEY (user_id, thread_id, name)
)
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS thread_todos (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    thread_id INTEGER NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
    due_at TEXT,
    PRIMARY KEY (user_id, thread_id)
)
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS thread_meetings (
    id SERIAL PRIMARY KEY,
    thread_id INTEGER NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
    organizer_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled','cancelled')),
    created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
)
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS thread_meeting_attendees (
    meeting_id INTEGER NOT NULL REFERENCES thread_meetings(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    response TEXT NOT NULL DEFAULT 'invited' CHECK (response IN ('invited','accepted','declined')),
    PRIMARY KEY (meeting_id, user_id)
)
        """
    )


def _add_vendor_and_deal_tracking_2026_12_29(cur):
    """Buyer "Manage" (vendor contracts) and seller "Deals"."""
    cur.execute(
        "CREATE TABLE IF NOT EXISTS vendor_records ("
        "id SERIAL PRIMARY KEY, "
        "owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
        "vendor_id INTEGER REFERENCES vendors(id) ON DELETE SET NULL, "
        "vendor_name TEXT NOT NULL, product TEXT NOT NULL DEFAULT '', "
        "reminder_days INTEGER NOT NULL DEFAULT 90, notes TEXT NOT NULL DEFAULT '', "
        "archived INTEGER NOT NULL DEFAULT 0, "
        "created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')))"
    )
    cur.execute(
        "CREATE TABLE IF NOT EXISTS vendor_terms ("
        "id SERIAL PRIMARY KEY, "
        "record_id INTEGER NOT NULL REFERENCES vendor_records(id) ON DELETE CASCADE, "
        "start_date TEXT NOT NULL, end_date TEXT NOT NULL, price NUMERIC(14,2), "
        "notes TEXT NOT NULL DEFAULT '', "
        "created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')))"
    )
    cur.execute(
        "CREATE TABLE IF NOT EXISTS deals ("
        "id SERIAL PRIMARY KEY, "
        "owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
        "name TEXT NOT NULL, customer_company TEXT NOT NULL, value NUMERIC(14,2), "
        "stage TEXT NOT NULL DEFAULT 'Lead', close_date TEXT, notes TEXT NOT NULL DEFAULT '', "
        "archived INTEGER NOT NULL DEFAULT 0, "
        "created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')))"
    )
    cur.execute(
        "CREATE TABLE IF NOT EXISTS tracked_contacts ("
        "id SERIAL PRIMARY KEY, "
        "record_id INTEGER REFERENCES vendor_records(id) ON DELETE CASCADE, "
        "deal_id INTEGER REFERENCES deals(id) ON DELETE CASCADE, "
        "side TEXT NOT NULL DEFAULT 'theirs' CHECK (side IN ('theirs','ours')), "
        "user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, "
        "name TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', "
        "phone TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '')"
    )
    for table, parent, column in (("vendor_record_shares", "vendor_records", "record_id"),
                                  ("deal_shares", "deals", "deal_id")):
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {table} ("
            f"{column} INTEGER NOT NULL REFERENCES {parent}(id) ON DELETE CASCADE, "
            "user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
            f"PRIMARY KEY ({column}, user_id))"
        )


def _add_vendor_connections_2026_12_29(cur):
    """A buyer's "Invite to connect" to a vendor."""
    cur.execute(
        """CREATE TABLE IF NOT EXISTS vendor_connections (buyer_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE, created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')), PRIMARY KEY (buyer_user_id, vendor_id))"""
    )


def _add_lead_acceptance_2026_12_29(cur):
    """A buyer's note on an invite, and which leads a seller has accepted."""
    cur.execute("ALTER TABLE vendor_connections ADD COLUMN IF NOT EXISTS note TEXT NOT NULL DEFAULT ''")
    cur.execute(
        """CREATE TABLE IF NOT EXISTS lead_acceptances (buyer_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE, accepted_by INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, deal_id INTEGER NOT NULL REFERENCES deals(id) ON DELETE CASCADE, PRIMARY KEY (buyer_user_id, vendor_id))"""
    )


def _add_flag_color_2026_12_28(cur):
    # NULL with is_flagged set means red, so existing flags keep their look.
    cur.execute("ALTER TABLE thread_reads ADD COLUMN IF NOT EXISTS flag_color TEXT")


def _add_participant_history_start_2026_12_28(cur):
    # "Add people" can share just the latest message instead of the whole
    # thread. 0 means everything, which keeps everyone already added as is.
    cur.execute(
        "ALTER TABLE thread_participants ADD COLUMN IF NOT EXISTS "
        "history_from_message_id INTEGER NOT NULL DEFAULT 0"
    )


def _add_contacts_table(cur):
    # A per-user personal address book. A row with contact_user_id set is
    # a fellow BuyersForce member; a row with external_email set instead
    # is someone reached by email who isn't a member (yet). Rows are
    # added automatically the first time two people message each other.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS contacts (
            id SERIAL PRIMARY KEY,
            owner_user_id INTEGER NOT NULL REFERENCES users(id),
            contact_user_id INTEGER REFERENCES users(id),
            external_name TEXT,
            external_email TEXT,
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
        )
        """
    )
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS contacts_owner_contact_uniq
        ON contacts (owner_user_id, contact_user_id)
        WHERE contact_user_id IS NOT NULL
        """
    )
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS contacts_owner_external_email_uniq
        ON contacts (owner_user_id, external_email)
        WHERE contact_user_id IS NULL AND external_email IS NOT NULL
        """
    )


def _add_direct_messaging_columns(cur):
    # New columns on threads supporting 1:1 "direct" conversations --
    # teammate-to-teammate, or a message to someone who isn't a member
    # yet (participant_b_id stays NULL and external_name/email carry
    # who it's for). The existing 'vendor' and 'teammate' thread shapes
    # are untouched.
    for ddl in (
        "ALTER TABLE threads ADD COLUMN IF NOT EXISTS participant_a_id INTEGER REFERENCES users(id)",
        "ALTER TABLE threads ADD COLUMN IF NOT EXISTS participant_b_id INTEGER REFERENCES users(id)",
        "ALTER TABLE threads ADD COLUMN IF NOT EXISTS external_name TEXT",
        "ALTER TABLE threads ADD COLUMN IF NOT EXISTS external_email TEXT",
        "ALTER TABLE threads ADD COLUMN IF NOT EXISTS pending_email_sent_at TEXT",
    ):
        cur.execute(ddl)


def _widen_thread_type_check(cur):
    # Find whichever CHECK constraint governs threads.type (Postgres
    # auto-names it, and we'd rather not guess) and, if it doesn't
    # already allow 'direct', replace it with one that does.
    cur.execute(
        """
        SELECT con.conname, pg_get_constraintdef(con.oid) AS def
        FROM pg_constraint con
        JOIN pg_class rel ON rel.oid = con.conrelid
        WHERE rel.relname = 'threads' AND con.contype = 'c'
        """
    )
    for conname, condef in cur.fetchall():
        if "'vendor'" in condef and "type" in condef and "'direct'" not in condef:
            cur.execute(f'ALTER TABLE threads DROP CONSTRAINT "{conname}"')
            cur.execute(
                "ALTER TABLE threads ADD CONSTRAINT threads_type_check "
                "CHECK (type IN ('vendor','teammate','partner','direct'))"
            )


def _add_thread_reads_table(cur):
    # Tracks the highest message id each user has seen in each thread, so
    # we can show an unread-messages badge. Deliberately a message-id
    # cursor rather than a timestamp: this app's timestamps only have
    # one-second resolution, so a message posted in the same second as a
    # "mark as read" could otherwise tie and be miscounted as read.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS thread_reads (
            user_id INTEGER NOT NULL REFERENCES users(id),
            thread_id INTEGER NOT NULL REFERENCES threads(id),
            last_read_message_id INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, thread_id)
        )
        """
    )


def _add_profile_columns(cur):
    # Mandatory profile fields (first/last name, a personal backup email,
    # phone, US state, job title) plus optional ones (address, secondary
    # phone, LinkedIn, timezone) and, for buyers only, the "Open to Buy"
    # signal. `title` already existed but was never surfaced in the UI.
    # Completeness is computed on the fly from these columns (see
    # profile_is_complete() in app.py) rather than tracked with a separate
    # flag, so there's nothing here that can drift out of sync.
    for ddl in (
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_name TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS personal_email TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS state TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS address_line1 TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS address_line2 TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS city TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS zip TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS secondary_phone TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS linkedin_url TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS no_linkedin INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS timezone TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS open_to_buy INTEGER NOT NULL DEFAULT 0",
    ):
        cur.execute(ddl)

    # Our seeded seller accounts are named "<Company> Team" (there's no
    # single point-of-contact yet), so the generic split below would give
    # them a nonsense name like first="Aegis" / last="Shield Team". Give
    # these specific demo accounts a real-looking person name first.
    # COALESCE means this never overwrites a name someone's since edited.
    demo_seller_names = {
        "sam@aegisshield.io": ("Sam", "Rios"),
        "jen@ironcladid.com": ("Jen", "Park"),
        "omar@sentinelgrid.ai": ("Omar", "Haddad"),
        "lee@vaultstream.com": ("Lee", "Nguyen"),
    }
    for email, (first, last) in demo_seller_names.items():
        cur.execute(
            """
            UPDATE users SET
                first_name = COALESCE(first_name, %s),
                last_name = COALESCE(last_name, %s)
            WHERE email = %s
            """,
            (first, last, email),
        )

    # Best-effort backfill so existing accounts aren't staring at a
    # completely blank name when they hit the new profile screen -- split
    # the existing single `name` field on the first space. Only touches
    # rows that don't have a first_name yet, so it's safe to re-run.
    cur.execute(
        """
        UPDATE users SET
            first_name = COALESCE(first_name, split_part(name, ' ', 1)),
            last_name = COALESCE(last_name, NULLIF(substring(name FROM position(' ' IN name) + 1), ''))
        WHERE first_name IS NULL
        """
    )


def _add_blocked_vendors_table(cur):
    # A buyer-owned blocklist: a row with blocked_user_id set targets a
    # specific known seller account; blocked_email targets someone by
    # email even if they're not (yet) associated with that row's company;
    # blocked_company blocks every seller at a vendor company, present or
    # future. At least one of the three must be set. Enforced in
    # _can_message() and wherever a seller posts into an existing thread.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS blocked_vendors (
            id SERIAL PRIMARY KEY,
            buyer_user_id INTEGER NOT NULL REFERENCES users(id),
            blocked_user_id INTEGER REFERENCES users(id),
            blocked_email TEXT,
            blocked_company TEXT,
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
            CHECK (blocked_user_id IS NOT NULL OR blocked_email IS NOT NULL OR blocked_company IS NOT NULL)
        )
        """
    )
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS blocked_vendors_buyer_user_uniq
        ON blocked_vendors (buyer_user_id, blocked_user_id)
        WHERE blocked_user_id IS NOT NULL
        """
    )


def _add_account_status_and_photo(cur):
    # account_status gates self-signup: an admin-invited account is
    # 'active' immediately (unchanged behavior), while a self-signup
    # request starts 'pending' and can't log in until an admin approves
    # it (or is permanently blocked via 'denied'). photo_data_url holds
    # an uploaded profile photo as a data: URL -- stored in the database
    # rather than on disk, since Railway's filesystem doesn't persist
    # across deploys. NULL means "use the initials avatar" everywhere the
    # app already draws one.
    for ddl in (
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS account_status TEXT NOT NULL DEFAULT 'active'",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS photo_data_url TEXT",
    ):
        cur.execute(ddl)
    cur.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'users_account_status_check'
            ) THEN
                ALTER TABLE users ADD CONSTRAINT users_account_status_check
                CHECK (account_status IN ('pending', 'active', 'denied'));
            END IF;
        END $$;
        """
    )


def _backfill_demo_profiles(cur):
    # Realistic-looking fake profile data for the seeded demo accounts, so
    # testing isn't blocked staring at a blank mandatory-profile screen.
    # Only fills columns that are still NULL, so it never overwrites a
    # real edit made after this ran. Real (non-demo) accounts are
    # untouched since their emails won't match this list.
    demo_profiles = {
        "dana@meridianhealth.com": ("dwhitfield.personal@gmail.com", "(617) 555-0142", "MA", "Eastern"),
        "priya@meridianhealth.com": ("priya.kapoor.pk@gmail.com", "(617) 555-0198", "MA", "Eastern"),
        "marcus@meridianhealth.com": ("marcus.ide.mi@gmail.com", "(617) 555-0173", "MA", "Eastern"),
        "grace@northwindbank.com": ("grace.lin.gl@gmail.com", "(312) 555-0110", "IL", "Central"),
        "tomas@northwindbank.com": ("tomas.reyes.tr@gmail.com", "(312) 555-0187", "IL", "Central"),
        "sam@aegisshield.io": ("sam.rios.sr@gmail.com", "(415) 555-0134", "CA", "Pacific"),
        "jen@ironcladid.com": ("jen.park.jp@gmail.com", "(512) 555-0121", "TX", "Central"),
        "omar@sentinelgrid.ai": ("omar.haddad.oh@gmail.com", "(212) 555-0199", "NY", "Eastern"),
        "lee@vaultstream.com": ("lee.nguyen.ln@gmail.com", "(206) 555-0156", "WA", "Pacific"),
    }
    for email, (personal_email, phone, state, timezone) in demo_profiles.items():
        cur.execute(
            """
            UPDATE users SET
                personal_email = COALESCE(personal_email, %s),
                phone = COALESCE(phone, %s),
                state = COALESCE(state, %s),
                timezone = COALESCE(timezone, %s)
            WHERE email = %s
            """,
            (personal_email, phone, state, timezone, email),
        )


def _add_phone_country_and_role_requests(cur):
    # Phone numbers now carry which country's dial code/format they use
    # (defaults to 'US' since that's been the only shape phone numbers have
    # taken so far -- existing rows are all US, correctly left alone by
    # this default). Also adds a lightweight approval queue for a buyer or
    # seller who thinks their account type is wrong and wants a BF admin to
    # fix it -- role itself stays admin-only to change directly.
    for ddl in (
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_country TEXT NOT NULL DEFAULT 'US'",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS secondary_phone_country TEXT",
    ):
        cur.execute(ddl)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS role_change_requests (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            previous_role TEXT NOT NULL,
            requested_role TEXT NOT NULL,
            note TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'denied')),
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
            resolved_at TEXT,
            resolved_by INTEGER REFERENCES users(id)
        )
        """
    )
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS role_change_requests_one_pending_uniq
        ON role_change_requests (user_id)
        WHERE status = 'pending'
        """
    )


def _migrate_legacy_timezones(cur):
    # The time zone field started out as six US-only labels
    # ("Eastern".."Hawaii") before the picker became worldwide (real IANA
    # zone names like "America/New_York"). Translate any rows still
    # holding an old label to its IANA equivalent so existing users see
    # their zone correctly selected instead of the field going blank.
    # Idempotent: once migrated, a row's value no longer matches any of
    # these old labels, so re-running this is a no-op for it.
    legacy_map = {
        "Eastern": "America/New_York",
        "Central": "America/Chicago",
        "Mountain": "America/Denver",
        "Pacific": "America/Los_Angeles",
        "Alaska": "America/Anchorage",
        "Hawaii": "Pacific/Honolulu",
    }
    for old_value, new_value in legacy_map.items():
        cur.execute(
            "UPDATE users SET timezone = %s WHERE timezone = %s", (new_value, old_value)
        )


def _add_vendor_directory_columns(cur):
    # Supports the admin-seeded cybersecurity vendor directory: a bigger
    # LinkedIn-About-page-style set of demographic fields on vendors, plus
    # a controlled multi-select segment/category system (vendor_segments)
    # separate from the freeform vendor_tags a seller can already type.
    # seller_user_id is relaxed to nullable so an admin-seeded ("unclaimed")
    # vendor can exist with no real seller account behind it yet.
    cur.execute("ALTER TABLE vendors ALTER COLUMN seller_user_id DROP NOT NULL")
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS company_size TEXT")
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS founded_year INTEGER")
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS hq_location TEXT")
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS contact_email TEXT")
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS contact_phone TEXT")
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT ''")
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS vendors_seeded_company_name_uniq
        ON vendors (company_name)
        WHERE seller_user_id IS NULL
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_segments (
            id SERIAL PRIMARY KEY,
            vendor_id INTEGER NOT NULL REFERENCES vendors(id),
            segment TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS vendor_segments_vendor_segment_uniq
        ON vendor_segments (vendor_id, segment)
        """
    )


# Chart palette from static/css/style.css's --series-1..5 tokens, reused
# here so admin-seeded vendor badges pick up the same brand colors instead
# of defaulting to a single blue for all 241+ of them.
_SEED_ACCENT_PALETTE = ["#3b82f6", "#eb6834", "#1baf7a", "#eda100", "#4a3aa7"]


def _seed_vendor_directory(cur):
    # One-time (idempotent) load of a curated, admin-editable cybersecurity
    # vendor directory compiled from free public sources -- GitHub's
    # awesome-cybersecurity list, CB Insights market-map articles, and
    # Momentum Cyber's Cybersecurity Almanac (Gartner has no usable API at
    # any price point, so it isn't a source here). See
    # seed_data/vendor_seed_list.json for the compiled data and its
    # per-entry "source" field for provenance.
    #
    # These rows are admin-curated "unclaimed" listings (seller_user_id IS
    # NULL) meant to pre-populate the directory before real vendors sign
    # up. A future "claim this listing" flow (tracked separately, not
    # built yet) will let a verified rep from that company take over
    # editing rights -- for now these are read-only to buyers and editable
    # only by an admin.
    seed_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_data", "vendor_seed_list.json")
    if not os.path.exists(seed_path):
        return
    with open(seed_path) as f:
        seed_vendors = json.load(f)

    for i, entry in enumerate(seed_vendors):
        name = (entry.get("name") or "").strip()
        if not name:
            continue
        cur.execute(
            "SELECT id FROM vendors WHERE company_name = %s AND seller_user_id IS NULL",
            (name,),
        )
        row = cur.fetchone()
        if row:
            vendor_id = row[0]
        else:
            categories = entry.get("categories") or []
            initials = "".join(w[0] for w in name.split()[:2]).upper()[:3] or "VN"
            accent = _SEED_ACCENT_PALETTE[i % len(_SEED_ACCENT_PALETTE)]
            cur.execute(
                """
                INSERT INTO vendors (
                    seller_user_id, company_name, category, tagline, description,
                    website, accent, initials, company_size, source, hq_location,
                    founded_year
                ) VALUES (NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    name,
                    categories[0] if categories else "Uncategorized",
                    entry.get("tagline") or "",
                    entry.get("description") or "",
                    entry.get("website") or "",
                    accent,
                    initials,
                    entry.get("company_size"),
                    entry.get("source") or "",
                    entry.get("hq_location"),
                    entry.get("founded_year"),
                ),
            )
            vendor_id = cur.fetchone()[0]

        for segment in entry.get("categories") or []:
            cur.execute(
                "SELECT 1 FROM vendor_segments WHERE vendor_id = %s AND segment = %s",
                (vendor_id, segment),
            )
            if not cur.fetchone():
                cur.execute(
                    "INSERT INTO vendor_segments (vendor_id, segment) VALUES (%s, %s)",
                    (vendor_id, segment),
                )


def _add_vendor_wiki_logo_column(cur):
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS wiki_logo_url TEXT")


def _backfill_vendor_wiki_logos(cur):
    # A follow-up enrichment pass on the vendor directory seed data: for
    # admin-seeded ("unclaimed") vendors where a real, verified Wikipedia/
    # Wikimedia Commons logo image was found (see the "wiki_logo_url" field
    # in seed_data/vendor_seed_list.json), prefer that over the generic
    # website-favicon guess. Only ~72 of the 241 seeded vendors have one --
    # WebSearch quota ran out partway through checking the rest, so many
    # "no wiki_logo_url" entries are genuinely unchecked rather than
    # confirmed absent; a future pass can fill in more over time. Safe to
    # re-run: only fills a row's wiki_logo_url when it's still empty, so it
    # never clobbers a value this (or a future) pass already set.
    seed_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_data", "vendor_seed_list.json")
    if not os.path.exists(seed_path):
        return
    with open(seed_path) as f:
        seed_vendors = json.load(f)
    for entry in seed_vendors:
        name = (entry.get("name") or "").strip()
        wiki_logo_url = entry.get("wiki_logo_url")
        if not name or not wiki_logo_url:
            continue
        cur.execute(
            "UPDATE vendors SET wiki_logo_url = %s "
            "WHERE company_name = %s AND seller_user_id IS NULL "
            "AND (wiki_logo_url IS NULL OR wiki_logo_url = '')",
            (wiki_logo_url, name),
        )


def _add_support_requests_table(cur):
    # A user's request for tech support, a bug report, or a feature idea.
    # The actual conversation happens over the regular messaging system
    # (thread_id points at a 'direct' thread with the admin account) -- this
    # table just gives the admin dashboard a structured category/status view
    # to triage from, without scanning every direct-message thread.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS support_requests (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            category TEXT NOT NULL CHECK (category IN ('tech_support', 'bug_report', 'feature_request')),
            notes TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved')),
            thread_id INTEGER REFERENCES threads(id),
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
        )
        """
    )


def _add_shortlist_selected_at_column(cur):
    # Anchors the 90-day production check-in rating window (vendor_ratings
    # below) -- set the first time a shortlist row's status becomes
    # 'selected'. Backfill existing 'selected' rows to their created_at as a
    # reasonable stand-in, since the exact moment they became 'selected'
    # was never recorded before this column existed.
    cur.execute("ALTER TABLE shortlist ADD COLUMN IF NOT EXISTS selected_at TEXT")
    cur.execute(
        "UPDATE shortlist SET selected_at = created_at "
        "WHERE status = 'selected' AND selected_at IS NULL"
    )


def _add_vendor_ratings_table(cur):
    # BuyersForce-native crowdsourced vendor ratings -- see schema.sql's
    # comment on this table for the full design rationale (evaluation vs.
    # 90-day production check-in phases, shared dimensions, always shown
    # anonymized/aggregated).
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_ratings (
            id SERIAL PRIMARY KEY,
            vendor_id INTEGER NOT NULL REFERENCES vendors(id),
            buyer_user_id INTEGER NOT NULL REFERENCES users(id),
            company TEXT NOT NULL,
            phase TEXT NOT NULL CHECK (phase IN ('evaluation', 'production')),
            overall_score INTEGER NOT NULL CHECK (overall_score BETWEEN 1 AND 10),
            product_score INTEGER NOT NULL CHECK (product_score BETWEEN 1 AND 10),
            support_score INTEGER NOT NULL CHECK (support_score BETWEEN 1 AND 10),
            sales_score INTEGER NOT NULL CHECK (sales_score BETWEEN 1 AND 10),
            comment TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
            UNIQUE(vendor_id, buyer_user_id, phase)
        )
        """
    )


def _add_evaluations_gartner_note_column(cur):
    # Free-text space for whatever the team found on Gartner Peer Insights --
    # see schema.sql's comment on this column for the full rationale.
    cur.execute("ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS gartner_peer_note TEXT NOT NULL DEFAULT ''")


def _add_eval_template_scale_column(cur):
    # The top of a template's scoring scale (bottom is always 1) -- see
    # schema.sql's comment on eval_templates.scale_max. Every template that
    # already existed was built assuming 1-5, so the DEFAULT 5 here is also
    # the correct backfill for every existing row -- no separate UPDATE
    # needed.
    cur.execute("ALTER TABLE eval_templates ADD COLUMN IF NOT EXISTS scale_max INTEGER NOT NULL DEFAULT 5")


def _widen_eval_scores_score_check(cur):
    # The original CHECK only allowed 1-5; templates can now pick a scale
    # up to 1-10 (see _add_eval_template_scale_column), so eval_scores'
    # own CHECK has to allow the broadest scale any template might pick --
    # the per-template ceiling is enforced in app.py's buyer_project_detail.
    # Postgres names an inline column CHECK '<table>_<column>_check' unless
    # told otherwise, so that's the name dropped and recreated here (same
    # technique as _add_revoked_account_status_2026_09_28).
    cur.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'eval_scores_score_check'"
    )
    row = cur.fetchone()
    if row and "10" in row[0]:
        return  # already migrated
    cur.execute("ALTER TABLE eval_scores DROP CONSTRAINT IF EXISTS eval_scores_score_check")
    cur.execute("ALTER TABLE eval_scores ADD CONSTRAINT eval_scores_score_check CHECK (score BETWEEN 1 AND 10)")


def _add_eval_project_closing_columns(cur):
    # Lets a buyer "close" an evaluation project -- see schema.sql's
    # comment on these columns. Closing never deletes the scorecard, any
    # score, or any comment; it only records the outcome and files the
    # project out of "Active evaluations" into "Archive" (see
    # buyer_evaluations/buyer_project_close/buyer_project_reopen in app.py).
    for ddl in (
        "ALTER TABLE eval_projects ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active'",
        "ALTER TABLE eval_projects ADD COLUMN IF NOT EXISTS closed_at TEXT",
        "ALTER TABLE eval_projects ADD COLUMN IF NOT EXISTS closed_by INTEGER REFERENCES users(id)",
        "ALTER TABLE eval_projects ADD COLUMN IF NOT EXISTS selected_vendor_id INTEGER REFERENCES vendors(id)",
        "ALTER TABLE eval_projects ADD COLUMN IF NOT EXISTS no_award_other_text TEXT NOT NULL DEFAULT ''",
    ):
        cur.execute(ddl)
    cur.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'eval_projects_status_check'
            ) THEN
                ALTER TABLE eval_projects ADD CONSTRAINT eval_projects_status_check
                CHECK (status IN ('active', 'closed'));
            END IF;
        END $$;
        """
    )


def _add_eval_project_no_award_reasons_table(cur):
    # One row per reason checked when a project closes with no vendor
    # awarded -- see schema.sql's comment on this table for why it's a
    # child table rather than a packed CSV column.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS eval_project_no_award_reasons (
            id SERIAL PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES eval_projects(id),
            reason TEXT NOT NULL CHECK (reason IN (
                'no_vendor_fit', 'selected_outside_matrix', 'lost_budget',
                'poor_timing', 'deprioritized', 'on_hold', 'other'
            ))
        )
        """
    )
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS eval_project_no_award_reasons_uniq
        ON eval_project_no_award_reasons (project_id, reason)
        """
    )


def _add_technology_category_column(cur):
    # BuyersForce is meant to span more than cybersecurity eventually (see
    # app.py's TECHNOLOGY_CATEGORIES) -- every vendor today defaults to
    # 'cybersecurity' since that's the only category built out so far.
    cur.execute(
        "ALTER TABLE vendors ADD COLUMN IF NOT EXISTS technology_category "
        "TEXT NOT NULL DEFAULT 'cybersecurity'"
    )


def _add_vendor_requests_table(cur):
    # A request to add a company to the vendor directory -- either a buyer
    # suggesting a vendor they know (kind='buyer_referral') or a vendor's
    # own contact asking to be listed before they have any BuyersForce
    # account at all (kind='seller_signup', from the public /join-as-vendor
    # page). See schema.sql's comment on this table for the full shape.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_requests (
            id SERIAL PRIMARY KEY,
            kind TEXT NOT NULL CHECK (kind IN ('buyer_referral', 'seller_signup')),
            requested_by_user_id INTEGER REFERENCES users(id),
            company_name TEXT NOT NULL,
            website TEXT NOT NULL,
            tagline TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            proposed_segments TEXT NOT NULL DEFAULT '',
            company_size TEXT,
            founded_year INTEGER,
            hq_location TEXT,
            contact_name TEXT,
            contact_title TEXT,
            contact_email TEXT,
            contact_phone TEXT,
            notes TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'denied')),
            thread_id INTEGER REFERENCES threads(id),
            created_vendor_id INTEGER REFERENCES vendors(id),
            created_user_id INTEGER REFERENCES users(id),
            denial_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
            resolved_at TEXT,
            resolved_by INTEGER REFERENCES users(id)
        )
        """
    )


def _widen_vendor_requests_kind_check(cur):
    # Find whichever CHECK constraint governs vendor_requests.kind (Postgres
    # auto-names it) and, if it doesn't already allow 'seller_referral',
    # replace it with one that does. Needed because seller_suggest_vendor
    # (app.py) inserts kind='seller_referral' but the live table may still
    # carry the original two-value CHECK from before that kind existed.
    cur.execute(
        """
        SELECT con.conname, pg_get_constraintdef(con.oid) AS def
        FROM pg_constraint con
        JOIN pg_class rel ON rel.oid = con.conrelid
        WHERE rel.relname = 'vendor_requests' AND con.contype = 'c'
        """
    )
    for conname, condef in cur.fetchall():
        if "kind" in condef and "'buyer_referral'" in condef and "'seller_referral'" not in condef:
            cur.execute(f'ALTER TABLE vendor_requests DROP CONSTRAINT "{conname}"')
            cur.execute(
                "ALTER TABLE vendor_requests ADD CONSTRAINT vendor_requests_kind_check "
                "CHECK (kind IN ('buyer_referral', 'seller_referral', 'seller_signup'))"
            )


def _add_theme_preference_column(cur):
    # Per-account light/dark toggle, set from Account > Profile >
    # Appearance. Defaults to 'light' so nobody's view changes until they
    # opt in -- matches schema.sql's definition for a brand-new database.
    cur.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS theme_preference TEXT NOT NULL DEFAULT 'light'"
    )
    cur.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'users_theme_preference_check'
            ) THEN
                ALTER TABLE users ADD CONSTRAINT users_theme_preference_check
                CHECK (theme_preference IN ('light', 'dark'));
            END IF;
        END $$;
        """
    )


def _add_outreach_columns(cur):
    # Expands the old single "Open to Buy" boolean into a fuller signal:
    # a parent "Open to Outreach" toggle plus three independent
    # sub-options (open_to_buy itself, outreach_informational,
    # outreach_marketing_events), plus outreach_none ("Not seeking
    # outreach") which is mutually exclusive with those three -- enforced
    # in _apply_profile_form(), not here. open_to_buy is reused unchanged
    # as the "Open to buy" sub-option's column, since its existing values
    # already mean exactly that -- so the backfill below just turns
    # outreach_enabled on for anyone who already had it set, preserving
    # today's signal exactly. Safe to re-run: once a user's flags are all
    # 0 (including open_to_buy, whether from never opting in or from
    # later turning everything off), this never flips outreach_enabled
    # back on for them.
    for ddl in (
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS outreach_enabled INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS outreach_informational INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS outreach_marketing_events INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS outreach_none INTEGER NOT NULL DEFAULT 0",
    ):
        cur.execute(ddl)
    cur.execute("UPDATE users SET outreach_enabled = 1 WHERE open_to_buy = 1 AND outreach_enabled = 0")


def _add_eval_projects(cur):
    # Groups several vendors being evaluated against the same template
    # into one shared scorecard ("project") instead of separate per-vendor
    # pages -- see eval_projects' comment in schema.sql. Every evaluation
    # row needs a project_id, including ones created before this migration
    # existed, so each of those becomes its own singleton project below --
    # nothing anyone already scored moves or changes meaning, it just now
    # has a (single-vendor) project wrapped around it.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS eval_projects (
            id SERIAL PRIMARY KEY,
            template_id INTEGER NOT NULL REFERENCES eval_templates(id),
            company TEXT NOT NULL,
            name TEXT NOT NULL DEFAULT '',
            created_by INTEGER NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
        )
        """
    )
    cur.execute(
        "ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS project_id INTEGER REFERENCES eval_projects(id)"
    )
    cur.execute(
        "SELECT id, template_id, company, created_by, created_at FROM evaluations WHERE project_id IS NULL"
    )
    orphans = cur.fetchall()
    for eval_id, template_id, company, created_by, created_at in orphans:
        cur.execute(
            "INSERT INTO eval_projects (template_id, company, created_by, created_at) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (template_id, company, created_by, created_at),
        )
        project_id = cur.fetchone()[0]
        cur.execute("UPDATE evaluations SET project_id = %s WHERE id = %s", (project_id, eval_id))
    # Only widen the constraint once every row actually has a project --
    # safe to re-run since it's a no-op when already NOT NULL.
    cur.execute("ALTER TABLE evaluations ALTER COLUMN project_id SET NOT NULL")


def _add_technology_taxonomy_tables(cur):
    # Two seller/admin-extensible master lists backing the "Technology
    # Category" and "Sub-Categories / Segments" pickers on the seller
    # profile, vendor signup, and admin request-review forms -- each with
    # its own "add a new one" escape hatch (see app.py's
    # _ensure_technology_category / _ensure_technology_segment). These
    # replace TECHNOLOGY_CATEGORIES/PLACEHOLDER_TECHNOLOGY_CATEGORIES and
    # CYBERSECURITY_SEGMENTS as the source of truth for what's selectable
    # -- app.py still keeps CYBERSECURITY_SEGMENTS as the one-time seed
    # list below. vendor_technology_categories is the multi-select
    # junction for a vendor's own categories, mirroring vendor_segments'
    # existing shape exactly.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS technology_categories (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL
        )
        """
    )
    cur.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS technology_categories_name_uniq "
        "ON technology_categories (lower(name))"
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS technology_segments (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL
        )
        """
    )
    cur.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS technology_segments_name_uniq "
        "ON technology_segments (lower(name))"
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_technology_categories (
            id SERIAL PRIMARY KEY,
            vendor_id INTEGER NOT NULL REFERENCES vendors(id),
            category TEXT NOT NULL
        )
        """
    )
    cur.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS vendor_technology_categories_uniq "
        "ON vendor_technology_categories (vendor_id, category)"
    )


def _seed_technology_taxonomy(cur):
    # One-time seed of the two master lists from what used to be app.py's
    # only source of truth. Safe to run every deploy: each insert is
    # skipped if a case-insensitive match already exists, so a seller or
    # admin who has since added/renamed one is never overwritten.
    starter_categories = [
        "Cloud & Infrastructure", "Cybersecurity", "Data & Analytics",
        "IT Operations", "Networking/Technology Infrastructure",
        "Sales & Marketing Tech",
    ]
    for name in starter_categories:
        cur.execute(
            "INSERT INTO technology_categories (name) SELECT %s "
            "WHERE NOT EXISTS (SELECT 1 FROM technology_categories WHERE lower(name) = lower(%s))",
            (name, name),
        )
    starter_segments = [
        "API Security", "Application Security", "Backup & Ransomware Recovery",
        "Breach Remediation", "Cloud Security", "CNAPP", "Cybercrime",
        "Data Lake/Storage", "Data Security & Privacy", "EDR/XDR", "Email Security",
        "Endpoint Security", "Fraud & Identity Management", "GRC & Compliance",
        "Identity & Access Management", "Incident Response & Forensics",
        "Information Security", "IoT/OT Security", "Malware Detection",
        "Malware Prevention", "Managed Security Services (MSSP/MDR)",
        "Managed Threat Hunting", "Mobile Security", "Network Security",
        "Next Gen Anti-Virus", "Next Gen Firewall", "Penetration Testing/Offensive Security",
        "SecOps", "Security Awareness Training", "Security Operations (SOC)",
        "SIEM", "SOAR", "Supply Chain/Third-Party Risk", "Threat Intelligence",
        "Vulnerability Management", "Zero Trust/SASE",
    ]
    for name in starter_segments:
        cur.execute(
            "INSERT INTO technology_segments (name) SELECT %s "
            "WHERE NOT EXISTS (SELECT 1 FROM technology_segments WHERE lower(name) = lower(%s))",
            (name, name),
        )
    # Every vendor today is technology_category='cybersecurity' (the only
    # value that has ever existed) -- backfill the new multi-select table
    # so no existing vendor suddenly shows zero categories.
    cur.execute(
        """
        INSERT INTO vendor_technology_categories (vendor_id, category)
        SELECT id, 'Cybersecurity' FROM vendors
        WHERE technology_category = 'cybersecurity'
        AND NOT EXISTS (
            SELECT 1 FROM vendor_technology_categories vtc WHERE vtc.vendor_id = vendors.id
        )
        """
    )


def _add_vendor_requests_proposed_categories_column(cur):
    # Mirrors proposed_segments -- a comma-joined list of technology
    # categories proposed at submission time (vendor_signup today), shown
    # pre-checked on admin's request-review form.
    cur.execute(
        "ALTER TABLE vendor_requests ADD COLUMN IF NOT EXISTS "
        "proposed_technology_categories TEXT NOT NULL DEFAULT ''"
    )
def _add_vendor_logo_columns(cur):
    # Seller-provided logo, either a direct URL or an uploaded image stored
    # inline as base64 (mirrors users.photo_data_url -- see app.py's
    # _read_uploaded_vendor_logo / vendor_display_logo_url).
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS logo_link_url TEXT")
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS logo_upload_data_url TEXT")


def _add_vendor_announcements_and_awards_tables(cur):
    # Two small seller-authored "About" content lists shown on the vendor's
    # public profile as well as managed from My Company -- each entry is
    # either a hyperlink out to something already live on the vendor's own
    # site, or a short free-text blurb. Same shape, kept as two tables
    # (rather than one with a "section" column) since they're managed and
    # displayed as two clearly separate sections everywhere they appear.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_announcements (
            id SERIAL PRIMARY KEY,
            vendor_id INTEGER NOT NULL REFERENCES vendors(id),
            kind TEXT NOT NULL CHECK (kind IN ('link', 'text')),
            title TEXT NOT NULL,
            url TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_awards (
            id SERIAL PRIMARY KEY,
            vendor_id INTEGER NOT NULL REFERENCES vendors(id),
            kind TEXT NOT NULL CHECK (kind IN ('link', 'text')),
            title TEXT NOT NULL,
            url TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
        )
        """
    )




def _add_vendor_contact_phone_country_column(cur):
    # Which PHONE_COUNTRIES entry contact_phone is formatted/dialed for --
    # mirrors users.phone_country's role. Defaults every existing vendor
    # row to 'US' so contact_phone (already free text) keeps rendering
    # exactly as before until a seller actually picks a different country.
    cur.execute(
        "ALTER TABLE vendors ADD COLUMN IF NOT EXISTS contact_phone_country "
        "TEXT NOT NULL DEFAULT 'US'"
    )


def _add_vendor_claim_and_report_tables(cur):
    # Only one seller per company can edit that company's My Company listing
    # (vendors.seller_user_id is that single editor). Anyone else at the same
    # company can file a claim request, which sits in the admin queue until
    # approved/denied (approving just reassigns seller_user_id -- it never
    # creates a new vendor row). vendor_listing_reports is a separate,
    # simpler "report a problem" queue with no approve/deny decision.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_claim_requests (
            id SERIAL PRIMARY KEY,
            vendor_id INTEGER NOT NULL REFERENCES vendors(id),
            requested_by_user_id INTEGER NOT NULL REFERENCES users(id),
            note TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'denied')),
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
            resolved_at TEXT,
            resolved_by INTEGER REFERENCES users(id)
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_listing_reports (
            id SERIAL PRIMARY KEY,
            vendor_id INTEGER NOT NULL REFERENCES vendors(id),
            reported_by_user_id INTEGER REFERENCES users(id),
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
            resolved_at TEXT,
            resolved_by INTEGER REFERENCES users(id)
        )
        """
    )


def _add_vendor_contact_name_column(cur):
    # Primary human contact's full name for a listing (mirrors
    # contact_email/contact_phone) -- defaults existing rows to '' since
    # this is new, purely-additive info nobody has filled in yet.
    cur.execute(
        "ALTER TABLE vendors ADD COLUMN IF NOT EXISTS contact_name "
        "TEXT NOT NULL DEFAULT ''"
    )


def _add_vendor_status_column(cur):
    # Soft-delete support for vendor listings (see schema.sql's comment on
    # vendors.status) -- defaults every existing vendor to 'active' so
    # nothing already listed disappears when this migration first runs.
    cur.execute(
        "ALTER TABLE vendors ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active'"
    )
    cur.execute("ALTER TABLE vendors ADD COLUMN IF NOT EXISTS removed_at TEXT")


# Kevin's removal list (2026-09-20): companies that have been acquired, gone
# defunct, or are no longer relevant to keep listed. Every name here was
# checked against seed_data/vendor_seed_list.json for an exact
# case-insensitive match before this shipped.
_DISCONTINUED_VENDOR_NAMES_2026_09_20 = [
    "AC System Consulting", "Appthority", "Avecto", "Bitglass", "CensorNet",
    "Confident Technologies", "CyberX", "Cyence", "Cylance", "Cyphort", "Cyral",
    "Demisto", "Dome9", "E8 Security", "Endgame", "Fortscale",
    "Guardian Analytics", "Heliaq", "Henninger Corporation", "Illusive Networks",
    "indeni", "Interset", "JASK", "Javelin Networks", "LogicHub", "Metapacket",
    "PatternEx", "Protect AI", "Radar (ID Experts)", "SecBI", "Seclytics",
    "SecuredTouch", "Sentegrity", "Simility", "Skeyecode", "Skycure", "Smyte",
    "Sqrrl", "Stack Identity", "Veridu", "Vulcan Cyber", "Zenedge",
    "Zilla Security",
]


def _add_team_evaluations_2027_01_02(cur):
    # Team evaluations: private scorecards, "Skip", a pick per person, the
    # project leader's final scores and summaries, and award notices.
    cur.execute("ALTER TABLE eval_scores ADD COLUMN IF NOT EXISTS skipped INTEGER NOT NULL DEFAULT 0")
    cur.execute("SELECT to_regclass('eval_picks') IS NULL")
    first_time = cur.fetchone()[0]
    cur.execute(
        """CREATE TABLE IF NOT EXISTS eval_picks (
            id SERIAL PRIMARY KEY,
            evaluation_id INTEGER NOT NULL REFERENCES evaluations(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id),
            pick_rank INTEGER,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (evaluation_id, user_id)
        )"""
    )
    if first_time:
        # the one shared "Your pick" becomes the project creator's own
        cur.execute(
            "INSERT INTO eval_picks (evaluation_id, user_id, pick_rank, note) "
            "SELECT e.id, p.created_by, e.manual_rank, e.manual_rank_note FROM evaluations e "
            "JOIN eval_projects p ON p.id = e.project_id "
            "WHERE e.manual_rank IS NOT NULL OR e.manual_rank_note <> ''"
        )
    cur.execute(
        """CREATE TABLE IF NOT EXISTS eval_final_scores (
            id SERIAL PRIMARY KEY,
            evaluation_id INTEGER NOT NULL REFERENCES evaluations(id) ON DELETE CASCADE,
            criterion_id INTEGER NOT NULL REFERENCES eval_criteria(id) ON DELETE CASCADE,
            score REAL NOT NULL,
            UNIQUE (evaluation_id, criterion_id)
        )"""
    )
    for column in ("leader_summary", "frankie_summary"):
        cur.execute(f"ALTER TABLE eval_projects ADD COLUMN IF NOT EXISTS {column} TEXT NOT NULL DEFAULT ''")
    cur.execute("ALTER TABLE eval_projects ADD COLUMN IF NOT EXISTS frankie_summary_at TEXT")
    cur.execute("ALTER TABLE eval_project_artifacts ADD COLUMN IF NOT EXISTS leader_only INTEGER NOT NULL DEFAULT 0")
    cur.execute("ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS award_notified_at TEXT")
    cur.execute("ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS award_notified_as TEXT")
    # what the leader picked on the close form: now / later / no
    cur.execute("ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS notify_choice TEXT")
    # the leader's final choice and notes; a NULL note means never saved here
    cur.execute("ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS final_pick_rank INTEGER")
    cur.execute("ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS final_pick_note TEXT")


def _remove_discontinued_vendor_listings_2026_09_20(cur):
    # One-time cleanup, not a recurring rule: soft-removes the vendor
    # listings named above using the same status='removed' flag as
    # app.py's admin_vendors_remove, so any of them stay restorable from
    # the admin dashboard's "Recently removed" list at any time.
    #
    # Guarded by _data_patches so this runs exactly once, ever. Without
    # that guard, a normal migration re-running on every deploy would
    # silently re-remove any of these the next time an admin restored
    # one -- this table lets a migrations file built for repeatable
    # schema changes also carry a one-shot data fix safely.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "remove_discontinued_vendors_2026_09_20"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    for name in _DISCONTINUED_VENDOR_NAMES_2026_09_20:
        cur.execute(
            "UPDATE vendors SET status = 'removed', "
            "removed_at = to_char(now(), 'YYYY-MM-DD HH24:MI:SS') "
            "WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s)) "
            "AND status = 'active'",
            (name,),
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _remove_discontinued_vendor_listings_2026_09_20_addendum(cur):
    # Kevin caught two more companies he'd left off the first removal list
    # (2026-09-20): Centrify, root9B. Same reversible soft-delete, same
    # one-shot guard via _data_patches (created by the migration above).
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "remove_discontinued_vendors_2026_09_20_addendum"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    for name in ["Centrify", "root9B"]:
        cur.execute(
            "UPDATE vendors SET status = 'removed', "
            "removed_at = to_char(now(), 'YYYY-MM-DD HH24:MI:SS') "
            "WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s)) "
            "AND status = 'active'",
            (name,),
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _rename_symantec_to_broadcom_2026_09_20(cur):
    # Kevin's correction (2026-09-20): Symantec was acquired by Broadcom,
    # so this seeded listing gets renamed rather than removed, with a
    # short note on the acquisition appended to its existing description.
    # The website Kevin gave had a duplicated "https://" prefix
    # (https://https://www.broadcom.com/...), which would have been a
    # broken link, so this uses the corrected single-protocol form --
    # also the URL this listing already carried before the rename.
    # Guarded by _data_patches (see _remove_discontinued_vendor_listings_
    # 2026_09_20) so this doesn't get silently reapplied over a later
    # admin edit to the same listing.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "rename_symantec_to_broadcom_2026_09_20"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    cur.execute(
        "UPDATE vendors SET company_name = 'Broadcom', "
        "description = description || ' Includes acquired Symantec portfolio.', "
        "website = 'https://www.broadcom.com/products/cybersecurity' "
        "WHERE LOWER(TRIM(company_name)) = 'symantec'"
    )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _vendor_corrections_2026_09_20_b(cur):
    # Kevin's follow-up correction batch (2026-09-20): description notes
    # for 8 existing listings (acquisitions, mergers, rebrands), and 5
    # soft-removals for listings now superseded by another listing (their
    # solutions are folded into that listing's own description instead).
    # Same reversible status='removed' flag as admin_vendors_remove /
    # _remove_discontinued_vendor_listings_2026_09_20. Guarded by
    # _data_patches so this runs exactly once.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "vendor_corrections_2026_09_20_b"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    description_appends = [
        ("Delinea (Thycotic)", " Includes acquired StrongDM solution(s)."),
        ("Augur Security", " The company rebranded from SecLytics to Augur Security in 2025."),
        ("LevelBlue", " Formerly AT&T Cybersecurity; includes acquired Cybereason, AlienVault, "
                      "Trustwave, and Alert Logic solution(s)."),
        ("Aegis Shield", " Acquired by Suncio."),
        ("Wiz", " Acquired by Google."),
        ("Exabeam", " Includes merger of LogRhythm solution(s)."),
        ("Mimecast (EdgeWave)", " Acquired by Permira private equity."),
        ("Proofpoint", " Acquired by Thoma Bravo private equity."),
    ]
    for name, suffix in description_appends:
        cur.execute(
            "UPDATE vendors SET description = description || %s "
            "WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s))",
            (suffix, name),
        )

    removed_names = [
        "StrongDM",
        "Cybereason",
        "AT&T Cybersecurity (AlienVault)",
        "FireEye",
        "LogRhythm",
    ]
    for name in removed_names:
        cur.execute(
            "UPDATE vendors SET status = 'removed', "
            "removed_at = to_char(now(), 'YYYY-MM-DD HH24:MI:SS') "
            "WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s)) "
            "AND status = 'active'",
            (name,),
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _vendor_corrections_2026_09_20_c(cur):
    # Kevin's next follow-up (2026-09-20): 2 more description appends.
    # CyberArk already exists with a description that already notes the
    # Palo Alto Networks acquisition, so it needed no new listing or edit
    # here -- the "rebranded Indira" detail Kevin mentioned couldn't be
    # verified against any public source, so it's intentionally left out
    # pending confirmation (possibly meant "CyberArk Identity", one of its
    # actual product lines).
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "vendor_corrections_2026_09_20_c"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    description_appends = [
        ("Sophos", " Includes acquired Secureworks solution(s)."),
        ("Palo Alto Networks", " Includes many acquired brands such as Demisto, CyberArk, "
                                "Dig Security, Talon Cyber Security, CloudGenix, QRadar, and "
                                "Protect AI, among others."),
    ]
    for name, suffix in description_appends:
        cur.execute(
            "UPDATE vendors SET description = description || %s "
            "WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s))",
            (suffix, name),
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _fill_vendor_websites_2026_09_20(cur):
    # Kevin supplied website URLs for several listings that had none (all
    # verified to resolve and belong to the named company). Also corrects
    # "Seklarity" to its real spelling "Seclarity" (confirmed via the
    # company's own site), and updates CyberArk's website/description now
    # that its 2026 rebrand to "Idira" under Palo Alto Networks checked
    # out as real (independently confirmed via press coverage) rather than
    # the unverifiable claim it looked like in the prior batch.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "fill_vendor_websites_2026_09_20"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    websites = [
        ("Authbase", "https://www.authbasenetworks.com"),
        ("Cryptosense", "https://cryptosense.com"),
        ("Haystax", "https://app.haystax.com"),
        ("Seklarity", "https://seclarity.net"),
        ("Simulint", "https://www.simulint.com"),
        ("Virgil Security", "https://virgilsecurity.com"),
    ]
    for name, website in websites:
        cur.execute(
            "UPDATE vendors SET website = %s "
            "WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s)) "
            "AND (website IS NULL OR website = '')",
            (website, name),
        )

    # Fix the misspelled company name now that "Seclarity" is confirmed.
    cur.execute(
        "UPDATE vendors SET company_name = 'Seclarity' "
        "WHERE LOWER(TRIM(company_name)) = 'seklarity'"
    )

    # CyberArk: point at its new Idira product page and note the rebrand.
    cur.execute(
        "UPDATE vendors SET website = 'https://www.paloaltonetworks.com/idira', "
        "description = description || ' Rebranded as Idira in 2026, built on "
        "CyberArk''s legacy and powered by Palo Alto Networks.' "
        "WHERE LOWER(TRIM(company_name)) = 'cyberark'"
    )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _correct_authbase_profile_2026_09_20(cur):
    # Kevin confirmed the authbasenetworks.com URL was correct -- our seed
    # description was simply stale/wrong (described an old blockchain-auth
    # business, not AuthBase's current AI/ML network defense product).
    # Replaces the description and fills in company_size, hq_location, and
    # founded_year with Kevin's supplied figures.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "correct_authbase_profile_2026_09_20"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    cur.execute(
        "UPDATE vendors SET "
        "description = 'AuthBase is a deeptech cybersecurity startup that uses "
        "artificial intelligence and machine learning to identify and mitigate "
        "attacks across networks.', "
        "company_size = '11-50', "
        "hq_location = 'Hyderabad, Telangana', "
        "founded_year = 2016 "
        "WHERE LOWER(TRIM(company_name)) = 'authbase'"
    )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _vendor_corrections_2026_09_20_d(cur):
    # Kevin (2026-09-20): VChain Technology isn't a relevant B2B
    # cybersecurity company -- remove it. Zivver was acquired by Kiteworks;
    # remove the Zivver listing and note the acquisition on Kiteworks'
    # own description instead. Same reversible soft-delete pattern as
    # earlier removal batches.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "vendor_corrections_2026_09_20_d"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    for name in ["VChain Technology", "Zivver"]:
        cur.execute(
            "UPDATE vendors SET status = 'removed', "
            "removed_at = to_char(now(), 'YYYY-MM-DD HH24:MI:SS') "
            "WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s)) "
            "AND status = 'active'",
            (name,),
        )

    cur.execute(
        "UPDATE vendors SET description = description || "
        "' Includes acquisition of Zivver email security solution(s).' "
        "WHERE LOWER(TRIM(company_name)) = 'kiteworks'"
    )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _set_tines_hq_2026_09_20(cur):
    # Kevin confirmed Tines' headquarters: Boston, MA.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "set_tines_hq_2026_09_20"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    cur.execute(
        "UPDATE vendors SET hq_location = 'Boston, MA' "
        "WHERE LOWER(TRIM(company_name)) = 'tines'"
    )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _add_vendor_ownership_columns(cur):
    # Public/private ownership + stock ticker (see schema.sql's comment on
    # vendors.ownership_status/stock_ticker). Both nullable at the column
    # level -- seller_profile's editor form is what makes ownership_status
    # mandatory (and stock_ticker mandatory when public) once a seller
    # actually saves the form -- so existing rows don't get rejected the
    # moment this migration runs; _backfill_vendor_ownership_2026_09_26
    # right below fills them in with a best-effort starting value.
    cur.execute(
        "ALTER TABLE vendors ADD COLUMN IF NOT EXISTS ownership_status TEXT"
    )
    cur.execute(
        "ALTER TABLE vendors ADD COLUMN IF NOT EXISTS stock_ticker TEXT"
    )
    cur.execute(
        "SELECT 1 FROM pg_constraint WHERE conname = 'vendors_ownership_status_check'"
    )
    if not cur.fetchone():
        cur.execute(
            "ALTER TABLE vendors ADD CONSTRAINT vendors_ownership_status_check "
            "CHECK (ownership_status IN ('public', 'private'))"
        )


# One-time research pass (2026-09-26), at Kevin's request: every vendor
# should show a public/private status, and public ones should show their
# stock ticker. Verified via web search against each company's current
# (2026) ownership -- several well-known names have gone private, been
# acquired, or (re-)IPO'd recently, so this is NOT simply "big name =
# public": e.g. CyberArk (acquired by Palo Alto Networks), Wiz (acquired by
# Google), Splunk/Juniper Networks (acquired by Cisco/HPE), New Relic/
# SolarWinds/Darktrace/Sophos/Barracuda/Proofpoint/Ping Identity (taken
# private by PE), and brand names now folded into a parent that isn't
# separately traded under that name (Auth0 -> Okta, Duo Security -> Cisco,
# Arbor Networks -> NETSCOUT, Mandiant -> Google, Imperva -> Thales) are
# all classified 'private' here even though the underlying business is
# large or has a well-known (former) public parent -- the ticker on file
# should only ever be one that actually prices *this* listed company.
# Tickers include their listing venue implicitly (mixed exchanges: NASDAQ,
# NYSE, Nasdaq Helsinki, Nasdaq Stockholm, Euronext Paris, NSE India).
_CONFIRMED_PUBLIC_VENDORS_2026_09_26 = [
    ("IBM Security", "IBM"),
    ("Check Point Software", "CHKP"),
    ("CrowdStrike", "CRWD"),
    ("Broadcom", "AVGO"),
    ("F-Secure", "FSECURE"),
    ("Tenable", "TENB"),
    ("Akamai", "AKAM"),
    ("OVHcloud", "OVH"),
    ("Fortinet", "FTNT"),
    ("Radware", "RDWR"),
    ("AWS Shield", "AMZN"),
    ("Fastly", "FSLY"),
    ("Hewlett Packard Enterprise", "HPE"),
    ("OpenText (NetIQ)", "OTEX"),
    ("Rejlers", "REJL B"),
    ("Netskope", "NTSK"),
    ("SentinelOne", "S"),
    ("Jamf", "JAMF"),
    ("Zscaler", "ZS"),
    ("Cloudflare", "NET"),
    ("SailPoint", "SAIL"),
    ("Palo Alto Networks", "PANW"),
    ("Rapid7", "RPD"),
    ("Okta", "OKTA"),
    ("A10 Networks", "ATEN"),
    ("Varonis", "VRNS"),
    ("Google", "GOOGL"),
    ("Cisco Security", "CSCO"),
    ("Microsoft", "MSFT"),
    ("Datadog", "DDOG"),
    ("Clavister", "CLAV"),
    ("Orient Technologies", "ORIENTTECH"),
]


def _backfill_vendor_ownership_2026_09_26(cur):
    # Guarded by _data_patches -- see _remove_discontinued_vendor_listings_
    # 2026_09_20 above for why this pattern is needed: without it, a normal
    # migration re-running on every deploy would stomp on a seller's own
    # later edit to their claimed listing's ownership_status/stock_ticker.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "backfill_vendor_ownership_2026_09_26"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    # Starting default for every active vendor: private. Kevin's own
    # framing ("default to what are known to be public or private... as a
    # starting point") plus the seed data's own provenance (mostly startups
    # sourced from CB Insights / the Momentum Cyber Almanac / an
    # awesome-cybersecurity list) makes private the right base rate --
    # confirmed-public names are then corrected below.
    cur.execute(
        "UPDATE vendors SET ownership_status = 'private' "
        "WHERE status = 'active' AND ownership_status IS NULL"
    )

    for name, ticker in _CONFIRMED_PUBLIC_VENDORS_2026_09_26:
        cur.execute(
            "UPDATE vendors SET ownership_status = 'public', stock_ticker = %s "
            "WHERE status = 'active' AND LOWER(TRIM(company_name)) = LOWER(TRIM(%s))",
            (ticker, name),
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


# Kevin's correction (2026-09-27) to the initial ownership backfill above:
# an acquired company that is now a wholly-owned subsidiary/brand of a
# PUBLICLY TRADED parent should show as public, under the PARENT's ticker
# -- not 'private' just because the specific acquired brand isn't
# separately listed anymore. (A company taken private by a private-equity
# firm -- McAfee, Sophos, Barracuda, New Relic, SolarWinds, Darktrace,
# Proofpoint, Ping Identity, Veracode, Ivanti, Forcepoint, WatchGuard,
# Tufin, Zimperium, and the rest -- is unaffected: a PE firm isn't a public
# parent, so those stay 'private'.) Verified via web search which parent
# actually owns each one today, and that parent's current ticker.
_ACQUIRED_UNDER_PUBLIC_PARENT_2026_09_27 = [
    ("CyberArk", "PANW"),            # acquired by Palo Alto Networks
    ("Wiz", "GOOGL"),                # acquired by Google (Alphabet)
    ("Juniper Networks", "HPE"),      # acquired by Hewlett Packard Enterprise
    ("Splunk", "CSCO"),               # acquired by Cisco
    ("Duo Security", "CSCO"),         # acquired by Cisco
    ("Arbor Networks", "NTCT"),       # part of NETSCOUT Systems
    ("Auth0", "OKTA"),                # acquired by Okta
    ("Mandiant (Google)", "GOOGL"),   # acquired by Google (Alphabet)
    ("Prisma Cloud (RedLock)", "PANW"),  # acquired by Palo Alto Networks
    ("Imperva", "HO"),                # acquired by Thales (Euronext Paris)
    ("Avast", "GEN"),                 # merged into Gen Digital (ex-NortonLifeLock)
    ("Webroot", "OTEX"),              # acquired by OpenText
    ("Recorded Future", "MA"),        # acquired by Mastercard
    ("ThreatMetrix", "RELX"),         # part of LexisNexis Risk Solutions (RELX)
    ("BehavioSec", "RELX"),           # acquired by LexisNexis Risk Solutions (RELX)
    ("Minsait Payments", "IDR"),      # part of Indra Sistemas (BME Madrid)
    ("NTT Security", "9432"),         # part of NTT, Inc. (Tokyo Stock Exchange)
]


def _reclassify_acquired_vendors_under_public_parents_2026_09_27(cur):
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "reclassify_acquired_vendors_under_public_parents_2026_09_27"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    for name, ticker in _ACQUIRED_UNDER_PUBLIC_PARENT_2026_09_27:
        cur.execute(
            "UPDATE vendors SET ownership_status = 'public', stock_ticker = %s "
            "WHERE status = 'active' AND LOWER(TRIM(company_name)) = LOWER(TRIM(%s))",
            (ticker, name),
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _add_revoked_account_status_2026_09_28(cur):
    # Kevin's request: let an admin remove an already-active user's access
    # from the new Buyers/Sellers/Access Control admin pages, without
    # deleting the account outright -- reversible any time (see
    # admin_users_revoke/admin_users_restore in app.py), same philosophy
    # as vendors.status = 'removed' / admin_vendor_restore. The original
    # CHECK only allowed ('pending', 'active', 'denied'); Postgres names
    # an inline column CHECK constraint '<table>_<column>_check' unless
    # told otherwise, so that's the name dropped and recreated here.
    cur.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'users_account_status_check'"
    )
    row = cur.fetchone()
    if row and "revoked" in row[0]:
        return  # already migrated
    cur.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_account_status_check")
    cur.execute(
        "ALTER TABLE users ADD CONSTRAINT users_account_status_check "
        "CHECK (account_status IN ('pending', 'active', 'denied', 'revoked'))"
    )


def _split_siem_soar_and_rename_fraud_segments_2026_09_27(cur):
    # Kj's correction (2026-09-27): the combined "SIEM/SOAR/XDR" segment
    # gets split into two standalone segments, "SIEM" and "SOAR" -- XDR
    # already has its own segment ("EDR/XDR"), so it isn't recreated
    # here. "Fraud & Identity Verification" is renamed in place to
    # "Fraud & Identity Management" (same segment, corrected wording).
    # Touches all three places a segment name lives: the master picklist
    # (technology_segments), each tagged vendor's own segments
    # (vendor_segments -- a vendor previously tagged with the combined
    # segment gets BOTH new ones, so it stays discoverable under either),
    # and the legacy single-value "category" label shown as the
    # eyebrow/badge on vendor cards (vendors.category -- not admin-
    # editable, only ever set once at seed time, so it goes stale unless
    # corrected here too; defaults to "SIEM" for the split segment since
    # there's no reliable way to tell which of the two fits a given
    # vendor best -- worth a manual look on the admin Vendors page for
    # any listing that's really SOAR-only).
    # Guarded by _data_patches so this runs exactly once; seed_data/
    # vendor_seed_list.json is updated to match so _seed_vendor_
    # directory's per-deploy "ensure these segments exist" pass doesn't
    # silently re-add the old names on a later deploy.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "split_siem_soar_and_rename_fraud_segments_2026_09_27"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    # Master picklist.
    for name in ("SIEM", "SOAR"):
        cur.execute(
            "INSERT INTO technology_segments (name) SELECT %s "
            "WHERE NOT EXISTS (SELECT 1 FROM technology_segments WHERE lower(name) = lower(%s))",
            (name, name),
        )
    cur.execute("DELETE FROM technology_segments WHERE lower(name) = lower('SIEM/SOAR/XDR')")
    cur.execute(
        "UPDATE technology_segments SET name = 'Fraud & Identity Management' "
        "WHERE lower(name) = lower('Fraud & Identity Verification') "
        "AND NOT EXISTS ("
        "  SELECT 1 FROM technology_segments WHERE lower(name) = lower('Fraud & Identity Management')"
        ")"
    )
    cur.execute("DELETE FROM technology_segments WHERE lower(name) = lower('Fraud & Identity Verification')")

    # Per-vendor tags.
    for new_seg in ("SIEM", "SOAR"):
        cur.execute(
            """
            INSERT INTO vendor_segments (vendor_id, segment)
            SELECT vendor_id, %s FROM vendor_segments WHERE lower(segment) = lower('SIEM/SOAR/XDR')
            AND NOT EXISTS (
                SELECT 1 FROM vendor_segments vs2
                WHERE vs2.vendor_id = vendor_segments.vendor_id AND lower(vs2.segment) = lower(%s)
            )
            """,
            (new_seg, new_seg),
        )
    cur.execute("DELETE FROM vendor_segments WHERE lower(segment) = lower('SIEM/SOAR/XDR')")
    cur.execute(
        """
        INSERT INTO vendor_segments (vendor_id, segment)
        SELECT vendor_id, 'Fraud & Identity Management' FROM vendor_segments
        WHERE lower(segment) = lower('Fraud & Identity Verification')
        AND NOT EXISTS (
            SELECT 1 FROM vendor_segments vs2
            WHERE vs2.vendor_id = vendor_segments.vendor_id
            AND lower(vs2.segment) = lower('Fraud & Identity Management')
        )
        """
    )
    cur.execute("DELETE FROM vendor_segments WHERE lower(segment) = lower('Fraud & Identity Verification')")

    # Legacy single "category" label.
    cur.execute("UPDATE vendors SET category = 'SIEM' WHERE category = 'SIEM/SOAR/XDR'")
    cur.execute(
        "UPDATE vendors SET category = 'Fraud & Identity Management' "
        "WHERE category = 'Fraud & Identity Verification'"
    )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _unclaim_vendor_listings_2026_09_28(cur):
    # Kevin's request (2026-09-28): of the 5 vendor listings currently
    # showing as claimed, reset 4 of them back to unclaimed (no site
    # admin) -- these were all auto-assigned under the OLD signup
    # behavior (before this session's site-admin claim/authorize
    # workflow replaced it), not genuinely claimed-and-verified.
    # CyberStar is deliberately left as-is (Jimmy Musk stays site admin)
    # so Kevin has one worked example of a real claimed listing next to
    # the unclaimed ones. Guarded by _data_patches so this runs exactly
    # once and never re-clobbers a legitimate claim made after this
    # patch runs. Each company's row count is printed so the result is
    # visible in the deploy logs (0 means no listing matched that name
    # -- worth double-checking against the real company name).
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "unclaim_vendor_listings_2026_09_28"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    companies_to_unclaim = (
        "Aegis Shield",
        "Ironclad Identity",
        "Sentinel Grid",
        "Vaultstream Data Security",
    )
    for company_name in companies_to_unclaim:
        cur.execute(
            "UPDATE vendors SET seller_user_id = NULL "
            "WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s))",
            (company_name,),
        )
        print(
            f"[unclaim_vendor_listings_2026_09_28] {company_name}: "
            f"{cur.rowcount} row(s) updated"
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _add_vendor_intezer_2026_10_15(cur):
    # Kevin asked (2026-10-15) to add Intezer (intezer.com) to the
    # directory -- a new admin-seeded, unclaimed listing (seller_user_id
    # NULL), same shape as the original bulk seed. Researched via web
    # search since Intezer wasn't in the original seed list: an AI SOC
    # platform (automated alert triage/investigation/response, built on
    # Intezer's original malware reverse-engineering/genetic-analysis
    # tech), founded 2015, HQ New York NY, privately held. company_size
    # is an estimate -- public sources disagree (roughly 30-53 employees)
    # -- worth Kevin confirming/correcting, the way he did for AuthBase.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "add_vendor_intezer_2026_10_15"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    cur.execute(
        "SELECT id FROM vendors WHERE LOWER(TRIM(company_name)) = 'intezer' "
        "AND seller_user_id IS NULL"
    )
    row = cur.fetchone()
    if row:
        vendor_id = row[0]
    else:
        cur.execute(
            """
            INSERT INTO vendors (
                seller_user_id, company_name, category, tagline, description,
                website, accent, initials, company_size, source, hq_location,
                founded_year, ownership_status
            ) VALUES (NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                "Intezer",
                "Security Operations (SOC)",
                "AI-driven SOC platform that investigates and resolves every security alert",
                "Intezer provides an AI-powered SOC platform that automatically investigates "
                "and triages security alerts -- using forensic-style analysis, built-in "
                "malware reverse engineering, and threat intelligence -- to resolve false "
                "positives and escalate only confirmed threats to human analysts.",
                "https://intezer.com/",
                "#3b82f6",
                "I",
                "51-200",
                "Added at Kevin's request, 2026-10-15",
                "New York, NY",
                2015,
                "private",
            ),
        )
        vendor_id = cur.fetchone()[0]

    for segment in (
        "Security Operations (SOC)",
        "SecOps",
        "Incident Response & Forensics",
        "SOAR",
        "Malware Detection",
        "Threat Intelligence",
    ):
        cur.execute(
            "SELECT 1 FROM vendor_segments WHERE vendor_id = %s AND segment = %s",
            (vendor_id, segment),
        )
        if not cur.fetchone():
            cur.execute(
                "INSERT INTO vendor_segments (vendor_id, segment) VALUES (%s, %s)",
                (vendor_id, segment),
            )

    cur.execute(
        "SELECT 1 FROM vendor_technology_categories WHERE vendor_id = %s AND category = %s",
        (vendor_id, "Cybersecurity"),
    )
    if not cur.fetchone():
        cur.execute(
            "INSERT INTO vendor_technology_categories (vendor_id, category) VALUES (%s, %s)",
            (vendor_id, "Cybersecurity"),
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _add_eval_project_collaborators_table(cur):
    # Per-project access list -- see schema.sql's comment on this table.
    # An evaluation is now private to its creator (eval_projects.created_by,
    # the implicit "owner") plus whoever the owner explicitly adds here.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS eval_project_collaborators (
            id SERIAL PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES eval_projects(id),
            user_id INTEGER REFERENCES users(id),
            email TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('viewer', 'commenter', 'editor')),
            invited_by INTEGER NOT NULL REFERENCES users(id),
            invite_id INTEGER REFERENCES invites(id),
            accepted_at TEXT,
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
        )
        """
    )
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS eval_project_collaborators_uniq
        ON eval_project_collaborators (project_id, email)
        """
    )


def _allow_null_eval_scores_score_2026_10_17(cur):
    # A 'commenter' collaborator (see eval_project_collaborators above) can
    # leave feedback on a scorecard cell without entering a score -- score
    # was NOT NULL until now. Same drop-and-recreate-the-CHECK technique as
    # _widen_eval_scores_score_check; app.py filters NULL scores out of
    # every average/overall calculation rather than treating them as a zero.
    cur.execute("ALTER TABLE eval_scores ALTER COLUMN score DROP NOT NULL")
    cur.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'eval_scores_score_check'"
    )
    row = cur.fetchone()
    if row and "IS NULL" in row[0]:
        return  # already migrated
    cur.execute("ALTER TABLE eval_scores DROP CONSTRAINT IF EXISTS eval_scores_score_check")
    cur.execute(
        "ALTER TABLE eval_scores ADD CONSTRAINT eval_scores_score_check "
        "CHECK (score IS NULL OR score BETWEEN 1 AND 10)"
    )


def _backfill_eval_project_collaborators_2026_10_17(cur):
    # One-time data fix, not a recurring rule (guarded by _data_patches,
    # same technique as _remove_discontinued_vendor_listings_2026_09_20):
    # every evaluation project created before today let every buyer at its
    # company view/score it. Now that access is private to the creator +
    # explicitly invited collaborators, a project with no backfill would
    # silently lock out teammates who already had access -- so every
    # EXISTING project gets every other buyer at its company added as
    # 'editor', preserving exactly what they could already do. Only
    # projects created from here on are private-by-default.
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches ("
        "name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "backfill_eval_project_collaborators_2026_10_17"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    cur.execute("SELECT id, company, created_by FROM eval_projects")
    projects = cur.fetchall()
    for project_id, company, created_by in projects:
        cur.execute(
            "SELECT id, email FROM users WHERE company = %s AND role = 'buyer' AND id != %s",
            (company, created_by),
        )
        for user_id, email in cur.fetchall():
            cur.execute(
                "INSERT INTO eval_project_collaborators "
                "(project_id, user_id, email, role, invited_by, accepted_at) "
                "VALUES (%s, %s, %s, 'editor', %s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS')) "
                "ON CONFLICT (project_id, email) DO NOTHING",
                (project_id, user_id, email, created_by),
            )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) "
        "VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _add_eval_project_artifacts_table(cur):
    # Per-project file shelf -- see schema.sql's comment on this table.
    # Stored inline (base64 data URL), same approach as vendor logos --
    # no object storage/volume to keep in sync.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS eval_project_artifacts (
            id SERIAL PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES eval_projects(id),
            filename TEXT NOT NULL,
            content_type TEXT NOT NULL,
            data_url TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            uploaded_by INTEGER NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
        )
        """
    )


def _allow_null_eval_project_template_2026_10_17(cur):
    # A project (and the evaluations under it) can now sit with no
    # scorecard chosen at all -- e.g. started against the wrong template,
    # or started before the right one exists yet. DROP NOT NULL is a
    # no-op if a column is already nullable, so this is safe to run every
    # deploy without a guard.
    cur.execute("ALTER TABLE eval_projects ALTER COLUMN template_id DROP NOT NULL")
    cur.execute("ALTER TABLE evaluations ALTER COLUMN template_id DROP NOT NULL")


def _add_eval_project_shares_table(cur):
    # A point-in-time PDF/Excel snapshot sent via "Share via message" on
    # project_detail.html -- see schema.sql's comment on this table. Same
    # inline-base64 storage approach as eval_project_artifacts; gated
    # purely by thread participation (see buyer_download_share), not by
    # project access, since the whole point is reaching someone who may
    # have no role on the project at all.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS eval_project_shares (
            id SERIAL PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES eval_projects(id),
            thread_id INTEGER NOT NULL REFERENCES threads(id),
            message_id INTEGER NOT NULL REFERENCES messages(id),
            filename TEXT NOT NULL,
            content_type TEXT NOT NULL,
            data_url TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            shared_by INTEGER NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
        )
        """
    )


def _add_evaluations_removal_columns_2026_10_19(cur):
    # Lets a buyer pull a vendor out of an evaluation entirely, even one
    # that's already been scored (see buyer_project_vendor_action and
    # schema.sql's comment on these two columns) -- the evaluation row
    # itself is kept, flagged removed rather than deleted, but its
    # eval_scores rows (the actual rating history) get a real DELETE,
    # which project_detail.html warns about up front.
    for ddl in (
        "ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS removed_at TEXT",
        "ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS removed_by INTEGER REFERENCES users(id)",
    ):
        cur.execute(ddl)


def _add_evaluations_manual_rank_2026_10_19(cur):
    # A buyer's own gut-feel ranking of a vendor -- 1st choice, 2nd, etc.
    # -- separate from the weighted score computed from eval_scores. See
    # buyer_project_set_vendor_rank in app.py and schema.sql's comment on
    # this column; project_detail.html lets it be changed any time.
    cur.execute("ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS manual_rank INTEGER")


def _add_evaluations_manual_rank_note_2026_10_19(cur):
    # Free-text rationale for manual_rank -- why the buyer ranked a vendor
    # the way they did. Same "Your pick" box and route as manual_rank.
    cur.execute(
        "ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS manual_rank_note TEXT NOT NULL DEFAULT ''"
    )


def _add_evaluations_gartner_rating_2026_10_19(cur):
    # The actual star number behind gartner_peer_note's free-text note --
    # see schema.sql's comment on this column and _assign_top_two_rank in
    # app.py, which is what the Gartner card's rank highlight uses it for.
    cur.execute("ALTER TABLE evaluations ADD COLUMN IF NOT EXISTS gartner_rating REAL")
    cur.execute(
        "ALTER TABLE evaluations DROP CONSTRAINT IF EXISTS evaluations_gartner_rating_check"
    )
    cur.execute(
        "ALTER TABLE evaluations ADD CONSTRAINT evaluations_gartner_rating_check "
        "CHECK (gartner_rating IS NULL OR gartner_rating BETWEEN 0 AND 5)"
    )


def _add_support_requests_attachment_columns_2026_10_24(cur):
    # Lets a buyer/seller attach a screenshot or file to any support
    # request (tech support, bug report, or feature request) so an admin
    # can see what they're looking at -- see
    # _read_uploaded_support_attachment in app.py. All four are NULL when
    # nothing was attached.
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS attachment_filename TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS attachment_content_type TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS attachment_data_url TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS attachment_size_bytes INTEGER")


def _add_support_requests_other_category_2026_10_24(cur):
    # Adds "other" as a 4th support-request category (see SUPPORT_CATEGORIES
    # in app.py) for anything that doesn't fit tech support / bug report /
    # feature request.
    cur.execute("ALTER TABLE support_requests DROP CONSTRAINT IF EXISTS support_requests_category_check")
    cur.execute(
        "ALTER TABLE support_requests ADD CONSTRAINT support_requests_category_check "
        "CHECK (category IN ('tech_support', 'bug_report', 'feature_request', 'other'))"
    )


def _add_support_requests_reference_number_2026_10_24(cur):
    # A short ticket number (e.g. "BF-4001") shown to the requester and the
    # admin so a specific request is easy to reference in follow-up --
    # especially once there are a lot of them around launch. Starts well
    # above 1 on purpose, so the numbering doesn't read as "request #1, #2,
    # #3..." on a brand new platform. See schema.sql's comment on this
    # column for new installs.
    cur.execute("CREATE SEQUENCE IF NOT EXISTS support_request_ref_seq START 4000")
    cur.execute(
        "ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS reference_number INTEGER "
        "DEFAULT nextval('support_request_ref_seq')"
    )
    # Postgres evaluates a volatile default (like nextval) for every existing
    # row when the column is added, but just in case that ever isn't true,
    # make sure nothing is left NULL.
    cur.execute(
        "UPDATE support_requests SET reference_number = nextval('support_request_ref_seq') "
        "WHERE reference_number IS NULL"
    )
    cur.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS support_requests_reference_number_idx "
        "ON support_requests (reference_number)"
    )


def _add_thread_reads_deleted_at_2026_10_24(cur):
    # Backs the Archived view: a per-user, per-thread "I archived this
    # out of MY view" timestamp (the other party in the conversation
    # keeps seeing it normally). See schema.sql's comment on this column
    # for new installs.
    cur.execute("ALTER TABLE thread_reads ADD COLUMN IF NOT EXISTS deleted_at TEXT")


def _add_messages_attachment_columns_2026_10_24(cur):
    # Lets any reply in a conversation carry its own screenshot/file,
    # same base64 data-URL columns support_requests already has. See
    # schema.sql's comment on these columns for new installs.
    cur.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS attachment_filename TEXT")
    cur.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS attachment_content_type TEXT")
    cur.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS attachment_data_url TEXT")
    cur.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS attachment_size_bytes INTEGER")


def _add_thread_reads_flags_2026_10_25(cur):
    # Per-viewer manual-unread / important-flag / saved toggles on every
    # Messages list row (buyer, seller, admin). See schema.sql's comment
    # on these columns for new installs.
    cur.execute("ALTER TABLE thread_reads ADD COLUMN IF NOT EXISTS manually_unread BOOLEAN NOT NULL DEFAULT false")
    cur.execute("ALTER TABLE thread_reads ADD COLUMN IF NOT EXISTS is_flagged BOOLEAN NOT NULL DEFAULT false")
    cur.execute("ALTER TABLE thread_reads ADD COLUMN IF NOT EXISTS is_saved BOOLEAN NOT NULL DEFAULT false")


def _add_support_requests_ai_triage_columns_2026_11_07(cur):
    # Frankie's AI triage + the human-in-the-loop decision on it (Kj's
    # "AI support ticket agent" ask). See schema.sql's comment on
    # support_requests for what each column means for new installs.
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS ai_suggested_resolution TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS ai_suggested_status TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS ai_suggested_at TEXT")
    cur.execute(
        "ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS decision TEXT NOT NULL DEFAULT 'pending_review'"
    )
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS decision_note TEXT NOT NULL DEFAULT ''")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS decided_at TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS decided_by INTEGER REFERENCES users(id)")
    cur.execute("ALTER TABLE support_requests DROP CONSTRAINT IF EXISTS support_requests_ai_suggested_status_check")
    cur.execute(
        "ALTER TABLE support_requests ADD CONSTRAINT support_requests_ai_suggested_status_check "
        "CHECK (ai_suggested_status IN ('open', 'in_progress', 'resolved'))"
    )
    cur.execute("ALTER TABLE support_requests DROP CONSTRAINT IF EXISTS support_requests_decision_check")
    cur.execute(
        "ALTER TABLE support_requests ADD CONSTRAINT support_requests_decision_check "
        "CHECK (decision IN ('pending_review', 'approved', 'modified_approved', 'rejected', 'deferred'))"
    )


def _add_thread_reads_last_alert_sent_at_2026_11_07(cur):
    # Throttles the new "you have a new message" external alert email
    # (notify_new_message in app.py) per (recipient, thread) so an active
    # back-and-forth doesn't flood an inbox. See schema.sql's comment on
    # this column for new installs.
    cur.execute("ALTER TABLE thread_reads ADD COLUMN IF NOT EXISTS last_alert_sent_at TEXT")


_PRELAUNCH_CHECKLIST_SEED_2026_11_07 = [
    # (sort_order, label, detail) -- the three TBD items Kj flagged
    # (2026-11-07) while scoping the AI support ticket agent's alert
    # mechanism, to make sure they don't get lost once email-via-Resend
    # covers the immediate need.
    (10, "SMS/Twilio text alerts",
     "A text-alert option alongside the new email alerts: one for Kj as "
     "admin on every new support ticket or message, plus an opt-in for "
     "any user to get a text when they get a BuyersForce message. Needs "
     "a Twilio account and a phone-verification flow -- not built yet; "
     "email (Resend) covers every alert for now."),
    (20, "iOS app",
     "A native iOS app for BuyersForce, including a message-alert badge "
     "on the app tile."),
    (30, "Android app",
     "A native Android app for BuyersForce, including a message-alert "
     "badge on the app tile."),
]


def _add_prelaunch_checklist_table_2026_11_07(cur):
    """Kj's running "Pre-Launch Checklist" -- see schema.sql's comment on
    prelaunch_checklist_items for what this is. Seeded exactly once (via
    the _data_patches guard) with the three TBD items above; after that,
    Kj adds/checks off items from the admin page itself, so this seed
    never re-runs and can't resurrect something he's since handled.
    """
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS prelaunch_checklist_items (
            id SERIAL PRIMARY KEY,
            label TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            is_done BOOLEAN NOT NULL DEFAULT false,
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
            done_at TEXT,
            done_by INTEGER REFERENCES users(id)
        )
        """
    )
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "seed_prelaunch_checklist_2026_11_07"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return
    for sort_order, label, detail in _PRELAUNCH_CHECKLIST_SEED_2026_11_07:
        cur.execute(
            "INSERT INTO prelaunch_checklist_items (label, detail, sort_order) VALUES (%s, %s, %s)",
            (label, detail, sort_order),
        )
    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _add_support_requests_engineering_decision_columns_2026_11_07(cur):
    """The ENGINEERING decision Kj asked to separate out from the AI-reply
    decision (`decision` column, added earlier the same day) -- see
    schema.sql's comment on these columns for the full state machine
    (none -> rejected|deferred|action_requested -> build_ready ->
    approved_to_ship -> shipped, with "suggest another way" looping
    build_ready back to action_requested). Kj's correction, same day: the
    AI-reply approve/modify/reject/defer flow stays exactly as built;
    THESE columns back a separate reject/defer/action control for whether
    the underlying feature/bug itself is worth building.
    """
    cur.execute(
        "ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS engineering_status "
        "TEXT NOT NULL DEFAULT 'none'"
    )
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS engineering_note TEXT NOT NULL DEFAULT ''")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS engineering_summary TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS engineering_branch TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS engineering_requested_at TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS engineering_ready_at TEXT")
    cur.execute("ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS engineering_decided_at TEXT")
    cur.execute(
        "ALTER TABLE support_requests ADD COLUMN IF NOT EXISTS engineering_decided_by "
        "INTEGER REFERENCES users(id)"
    )
    cur.execute("ALTER TABLE support_requests DROP CONSTRAINT IF EXISTS support_requests_engineering_status_check")
    cur.execute(
        "ALTER TABLE support_requests ADD CONSTRAINT support_requests_engineering_status_check "
        "CHECK (engineering_status IN ("
        "'none', 'rejected', 'deferred', 'action_requested', "
        "'build_ready', 'approved_to_ship', 'shipped'))"
    )


def _add_support_requests_admin_completed_status_2026_11_07(cur):
    """Widens the engineering_status CHECK to allow 'admin_completed' --
    Kj's correction, same day as the columns above: not every ticket
    needs code. A password reset, a user-account tweak, anything Kj just
    does himself -- those get a separate terminal status that never
    touches Claude's build queue at all, instead of being forced through
    'action_requested' as if they needed a code change. On the Dashboard
    this is the "Action: Admin" button, right next to "Action: Coding"
    (which is the original 'action_requested').
    """
    cur.execute("ALTER TABLE support_requests DROP CONSTRAINT IF EXISTS support_requests_engineering_status_check")
    cur.execute(
        "ALTER TABLE support_requests ADD CONSTRAINT support_requests_engineering_status_check "
        "CHECK (engineering_status IN ("
        "'none', 'rejected', 'deferred', 'admin_completed', 'action_requested', "
        "'build_ready', 'approved_to_ship', 'shipped'))"
    )


_ENGINEERING_BACKFILL_2026_11_07 = [
    # (reference_number, engineering_status, note) -- Kj's retroactive
    # call on the three tickets that were already open when the
    # engineering-decision queue shipped, so they never got a
    # Reject/Defer/Action click and sat at the 'none' default.
    (4002, "deferred", "Backfilled retroactively (2026-11-07) -- Kj: defer."),
    (4003, "rejected", "Backfilled retroactively (2026-11-07) -- Kj: reject."),
    (4004, "deferred", "Backfilled retroactively (2026-11-07) -- Kj: defer."),
]


def _backfill_engineering_decisions_2026_11_07(cur):
    """One-time backfill for tickets #BF-4002/4003/4004 -- see
    _ENGINEERING_BACKFILL_2026_11_07 above for Kj's actual call on each.
    Guarded by _data_patches so this never re-runs, and the UPDATE itself
    only touches a row still sitting at engineering_status='none', so it
    can never clobber a real decision Kj makes himself from the admin UI
    before this deploy lands.
    """
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "backfill_engineering_decisions_2026_11_07"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    cur.execute("SELECT id FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1")
    admin_row = cur.fetchone()
    admin_id = admin_row[0] if admin_row else None

    for reference_number, status, note in _ENGINEERING_BACKFILL_2026_11_07:
        cur.execute(
            "UPDATE support_requests SET engineering_status = %s, engineering_note = %s, "
            "engineering_decided_at = to_char(now(), 'YYYY-MM-DD HH24:MI:SS'), engineering_decided_by = %s "
            "WHERE reference_number = %s AND engineering_status = 'none'",
            (status, note, admin_id, reference_number),
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _revert_mistaken_prelaunch_items_2026_11_08(cur):
    """Reverts _add_prelaunch_items_2026_11_08 / _2026_11_08b (both
    removed from this file, same commit). Claude misread Kj's "BF
    Pre-Launch Checklist" as THIS table -- he meant a separate document
    pinned in Claude, outside the BuyersForce app entirely, and asked
    for the mistakenly-inserted rows gone. Deletes by exact label match
    (never touches the three legitimate 2026-11-07 seed rows: SMS/
    Twilio, iOS app, Android app) and clears the two now-meaningless
    _data_patches markers. Plain DELETEs, not another _data_patches-
    guarded patch -- safe to run on every boot; a no-op once applied.
    """
    cur.execute(
        "DELETE FROM prelaunch_checklist_items WHERE label IN ("
        "'Needs Coding: Free-tier messaging at signup', "
        "'Needs Coding: Design paid pricing tiers', "
        "'Needs Coding: Apply attorney-reviewed EULA/Privacy Policy verbiage', "
        "'Kevin''s own tasks: Get the EULA/Privacy Policy reviewed by a real lawyer', "
        "'Kevin''s own tasks: Create legal@ and privacy@ email aliases'"
        ")"
    )
    cur.execute(
        "DELETE FROM _data_patches WHERE name IN "
        "('add_prelaunch_items_2026_11_08', 'add_prelaunch_items_2026_11_08b')"
    )


def _empty_prelaunch_checklist_items_2026_11_08(cur):
    """Kj's follow-up correction, same day: the ENTIRE idea of tracking
    pre-launch to-dos in this table was a mistake, not just the five
    rows the function above reverts -- including the original three
    from _add_prelaunch_checklist_table_2026_11_07 (SMS/Twilio, iOS
    app, Android app). Kj: "Those items are NOT something we need in
    the BF platform at this time!... only exist as bullets in the BF
    Pre-Launch Checklist running doc in the pinned docs." Clears the
    table down to empty rather than dropping it (a DROP TABLE is a
    bigger, harder-to-walk-back move than he explicitly asked for --
    ask him before taking that step). The table stays in schema.sql/
    here, empty and unused, until he says whether to drop it outright.
    Plain DELETE, safe to run on every boot; a no-op once applied.
    """
    cur.execute("DELETE FROM prelaunch_checklist_items")


def _add_users_legal_acceptance_columns_2026_11_08(cur):
    # New-signup EULA/Privacy Policy consent checkbox (templates/
    # legal_eula.html, legal_privacy.html; signup()/accept_invite() in
    # app.py). legal_accepted_at + legal_version together record *that*
    # and *which text version* someone agreed to -- see app.py's
    # LEGAL_DOC_VERSION. New signups only (Kj's call, 2026-11-08): these
    # stay NULL for every pre-existing user, on purpose -- there's no
    # retroactive consent gate for already-active accounts.
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS legal_accepted_at TEXT")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS legal_version TEXT")


def _add_users_work_email_verification_columns_2026_11_08(cur):
    # Work-email verification for self-signup requests (Kj's ask: "a
    # little test verification on the work email address... comes back
    # to me in my approval queue and 'work email verified'"). Sent
    # automatically right after a signup request is submitted (see
    # app.py's signup(), emailer.send_work_email_verification), clicked
    # via the public GET /verify-work-email/<token> route
    # (app.py's verify_work_email), and shown as a badge next to each
    # pending request on Access Control (templates/admin/dashboard.html)
    # -- informational only, same as the LinkedIn link next to it: Kj
    # still approves/denies by his own judgment either way, this isn't a
    # hard gate on the Approve button (his explicit call, 2026-11-08).
    # New signups only, same as legal_accepted_at above -- no retroactive
    # verification request goes out to already-active accounts.
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS work_email_verify_token TEXT")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS work_email_verified_at TEXT")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS work_email_verify_sent_at TEXT")


def _add_users_country_column_2026_11_08(cur):
    # New mandatory "Country" field on signup.html / _profile_form.html
    # (Kj's ask, 2026-11-08: "an alphabetical country listing... have
    # United States always at the top", positioned ahead of State, with
    # the phone country-code select defaulting to match it). A 2-letter
    # ISO 3166-1 code, same code space as app.py's WORLD_COUNTRIES (built
    # from pytz.country_names) and PHONE_COUNTRIES -- see
    # app.py's PROFILE_REQUIRED_FIELDS, which now includes "country" too,
    # so an invited user who skipped signup.html is asked for it on
    # complete_profile the same way state/phone/timezone already work.
    # Nullable here since existing rows predate this field; new signups
    # and newly-completed profiles always set it going forward.
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS country TEXT")


def _add_thread_participants_table_2026_11_15(cur):
    """Privacy fix (Kj's ask, 2026-11-15): "Only people who are in a
    messaging thread should see their messages ... Org-wide messaging
    needs to go away so messaging is private just like Slack and
    Microsoft Teams." Until now, a 'teammate' (Internal) thread was
    visible to ANYONE at the same company, via a hack where the thread's
    subject line was prefixed "[Company Name] ..." and every listing
    query matched it with a LIKE -- not an actual participant list.
    That's being replaced with a real thread_participants table (see
    schema.sql), checked directly in app.py's _load_thread_for_user and
    every team-thread listing query.

    Two backfill steps so switching the access-control model doesn't
    silently lock anyone out of a conversation they're actually part
    of: every existing team thread's creator, AND everyone who's ever
    actually sent a message in it, become participants. Everyone else
    at the company -- who could see it before only because of the
    company-name match, never because they were actually in the
    conversation -- loses access, which is the whole point of this fix.

    Also strips the now-unnecessary "[Company Name] " prefix off every
    existing team thread's subject (see buyer_new_team_thread /
    seller_new_team_thread in app.py, which stops adding it going
    forward) -- it existed only to make the old LIKE-based visibility
    check work, and now reads as a confusing, redundant label on what
    is otherwise meant to be a clean, free-text thread name."""
    cur.execute(
        "CREATE TABLE IF NOT EXISTS thread_participants ("
        "thread_id INTEGER NOT NULL REFERENCES threads(id), "
        "user_id INTEGER NOT NULL REFERENCES users(id), "
        "added_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')), "
        "PRIMARY KEY (thread_id, user_id))"
    )
    cur.execute(
        "INSERT INTO thread_participants (thread_id, user_id) "
        "SELECT id, created_by FROM threads WHERE type='teammate' "
        "ON CONFLICT DO NOTHING"
    )
    cur.execute(
        "INSERT INTO thread_participants (thread_id, user_id) "
        "SELECT DISTINCT m.thread_id, m.sender_user_id FROM messages m "
        "JOIN threads t ON t.id = m.thread_id WHERE t.type='teammate' "
        "ON CONFLICT DO NOTHING"
    )
    cur.execute(
        "UPDATE threads SET subject = substring(subject FROM position('] ' IN subject) + 2) "
        "WHERE type='teammate' AND subject LIKE '[%] %'"
    )


def _add_threads_custom_name_column_2026_11_15b(cur):
    """Follow-up to the same day's Messages redesign (Kj's ask): an
    optional nickname for an External (vendor/direct) thread, settable
    any time, shown AFTER the vendor/person's real name -- never in
    place of it. A teammate (Internal) thread doesn't need this column
    at all; its name IS `subject`, directly (also now editable any
    time via app.py's rename_thread, not just at creation -- no schema
    change needed there, subject already existed)."""
    cur.execute("ALTER TABLE threads ADD COLUMN IF NOT EXISTS custom_name TEXT")


def _name_sample_sellers_2026_12_27(cur):
    """Kj's ask: every sample account should be a person, not a "<Company>
    Team" placeholder. Only touches a row still carrying the seeded
    placeholder name, so a name anyone has since edited is left alone.
    """
    cur.execute(
        "CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    patch_name = "name_sample_sellers_2026_12_27"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return

    for email, company, first, last in (
        ("sam@aegisshield.io", "Aegis Shield", "Sam", "Rios"),
        ("jen@ironcladid.com", "Ironclad Identity", "Jen", "Park"),
        ("omar@sentinelgrid.ai", "Sentinel Grid", "Omar", "Haddad"),
        ("lee@vaultstream.com", "Vaultstream Data Security", "Lee", "Nguyen"),
    ):
        cur.execute(
            "UPDATE users SET name = %s, first_name = %s, last_name = %s "
            "WHERE email = %s AND name = %s",
            (f"{first} {last}", first, last, email, f"{company} Team"),
        )

    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,),
    )


def _add_users_company_logo_column_2026_12_27(cur):
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS company_logo_data_url TEXT")


def _load_sample_messages_2026_12_27(cur):
    import sample_messages

    sample_messages.load(cur)


def _load_sample_admin_messages_2026_12_27(cur):
    import sample_admin_messages

    sample_admin_messages.load(cur)


def _load_sample_long_messages_2026_12_31(cur):
    import sample_long_messages

    sample_long_messages.load(cur)


def _add_messages_thread_index_2026_12_31(cur):
    cur.execute("CREATE INDEX IF NOT EXISTS messages_thread_idx ON messages (thread_id, id)")


def _add_messages_body_html_column_2026_12_31(cur):
    """Formatted copy of a message; `body` stays the plain text."""
    cur.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS body_html TEXT")


def _add_notification_choices_2026_12_31(cur):
    """Email choices on Account. Message emails stay on, as they were;
    reminder emails are opt-in."""
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS notify_messages INTEGER NOT NULL DEFAULT 1")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS notify_message_text INTEGER NOT NULL DEFAULT 1")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS notify_meetings INTEGER NOT NULL DEFAULT 0")
    cur.execute(
        "CREATE TABLE IF NOT EXISTS calendar_reminder_emails ("
        "user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
        "alarm_key TEXT NOT NULL, sent_at TEXT NOT NULL, PRIMARY KEY (user_id, alarm_key))")


def _add_customers_and_partners_2026_12_31(cur):
    """Seller "My Network". The old one-line Partners entries become
    partner records (one per company per seller) once; the old table is kept."""
    cur.execute("CREATE TABLE IF NOT EXISTS seller_accounts (id SERIAL PRIMARY KEY, owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, kind TEXT NOT NULL DEFAULT 'customer' CHECK (kind IN ('customer','channel','alliance')), company_name TEXT NOT NULL, website TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '', city TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '', postal_code TEXT NOT NULL DEFAULT '', country TEXT NOT NULL DEFAULT '', industry TEXT NOT NULL DEFAULT '', company_size TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', partner_id INTEGER REFERENCES seller_accounts(id) ON DELETE SET NULL, reminder_days INTEGER NOT NULL DEFAULT 90, archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')))")
    cur.execute("CREATE TABLE IF NOT EXISTS account_terms (id SERIAL PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES seller_accounts(id) ON DELETE CASCADE, start_date TEXT NOT NULL, end_date TEXT NOT NULL, price NUMERIC(14,2), notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')))")
    cur.execute('CREATE TABLE IF NOT EXISTS seller_account_shares (account_id INTEGER NOT NULL REFERENCES seller_accounts(id) ON DELETE CASCADE, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, PRIMARY KEY (account_id, user_id))')
    cur.execute('CREATE TABLE IF NOT EXISTS seller_invites (id SERIAL PRIMARY KEY, seller_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, email TEXT NOT NULL, sent_at TEXT NOT NULL)')
    cur.execute('ALTER TABLE tracked_contacts ADD COLUMN IF NOT EXISTS account_id INTEGER REFERENCES seller_accounts(id) ON DELETE CASCADE')
    # The last sales stage was renamed from "Close".
    cur.execute("UPDATE deals SET stage = 'Closed' WHERE stage = 'Close'")
    cur.execute("CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)")
    patch_name = "partners_to_accounts_2026_12_31"
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return
    cur.execute("SELECT seller_user_id, name, org, role, email FROM partner_contacts ORDER BY id")
    made = {}
    for seller_id, name, org, role, email in cur.fetchall():
        kind = "channel" if any(w in (role or "").lower() for w in ("resell", "channel")) else "alliance"
        key = (seller_id, (org or "").strip().lower(), kind)
        if key not in made:
            cur.execute(
                "INSERT INTO seller_accounts (owner_user_id, kind, company_name) VALUES (%s, %s, %s) "
                "RETURNING id", (seller_id, kind, (org or name).strip()))
            made[key] = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO tracked_contacts (account_id, side, name, title, email) "
            "VALUES (%s, 'theirs', %s, %s, %s)", (made[key], name, role or "", email or ""))
    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,))


def _load_sample_network_2026_12_31(cur):
    import sample_network

    sample_network.load(cur)


def _add_buyer_partners_2027_01_01(cur):
    """Buyer Manage tabs: vendor_records also holds channel and alliance partners."""
    cur.execute("ALTER TABLE vendor_records ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'vendor' "
                "CHECK (kind IN ('vendor','channel','alliance'))")
    cur.execute("ALTER TABLE vendor_records ADD COLUMN IF NOT EXISTS partner_id INTEGER "
                "REFERENCES vendor_records(id) ON DELETE SET NULL")
    for column in ("website", "phone", "address", "city", "state", "postal_code", "country"):
        cur.execute(f"ALTER TABLE vendor_records ADD COLUMN IF NOT EXISTS {column} TEXT NOT NULL DEFAULT ''")


def _add_company_types_2027_01_01(cur):
    """OEM/vendor, channel partner/reseller, alliance partner/consultant."""
    for column, default in (("is_oem", 1), ("is_channel", 0), ("is_alliance", 0)):
        cur.execute(f"ALTER TABLE vendors ADD COLUMN IF NOT EXISTS {column} INTEGER NOT NULL DEFAULT {default}")
    cur.execute("ALTER TABLE vendor_requests ADD COLUMN IF NOT EXISTS proposed_types TEXT NOT NULL DEFAULT 'oem'")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS company_types TEXT NOT NULL DEFAULT ''")


def _load_reseller_listings_2027_01_01(cur):
    """Once only, so a listing Kj later edits or removes stays that way."""
    import reseller_listings

    patch_name = "reseller_listings_2027_01_01"
    cur.execute("CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)")
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return
    reseller_listings.load(cur)
    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,))


def _load_alliance_listings_2027_01_01(cur):
    """Once only, like the reseller listings."""
    import alliance_listings

    patch_name = "alliance_listings_2027_01_01"
    cur.execute("CREATE TABLE IF NOT EXISTS _data_patches (name TEXT PRIMARY KEY, applied_at TEXT)")
    cur.execute("SELECT 1 FROM _data_patches WHERE name = %s", (patch_name,))
    if cur.fetchone():
        return
    alliance_listings.load(cur)
    cur.execute(
        "INSERT INTO _data_patches (name, applied_at) VALUES (%s, to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))",
        (patch_name,))


def _load_sample_buyer_2027_01_01(cur):
    import sample_buyer

    sample_buyer.load(cur)


def _load_sample_team_evaluations_2027_01_02(cur):
    import sample_team_eval

    sample_team_eval.load(cur)


def _load_sample_final_decisions_2027_01_02(cur):
    import sample_team_eval

    sample_team_eval.load_final(cur)


if __name__ == "__main__":
    run_migrations()
    print("Migrations applied.")
