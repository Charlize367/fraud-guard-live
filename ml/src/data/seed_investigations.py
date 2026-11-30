"""
Seed simulated fraud investigation outcomes into invoice_fraud_investigations.

IMPORTANT: these are SIMULATED investigation outcomes for model development.
They are not verified real-world fraud findings.

How labels are produced (deterministic, no K-means, no Logistic Regression features)
-----------------------------------------------------------------------------------
1. Each invoice gets "investigation trigger signals" computed from source tables.
   None of them is in LOGISTIC_REGRESSION_FEATURES:

   STRONG (weight 3)
     - duplicate_vendor_invoice_number : same vendor re-used a vendor invoice number
     - po_vendor_mismatch              : invoice references a PO owned by another vendor
     - self_approval                   : submitter also approved the invoice
   MEDIUM (weight 2)
     - approver_limit_exceeded         : amount above the approver's approval_limit
   WEAK (weight 1)
     - invoice_before_vendor_start     : invoice_date earlier than vendor relationship start
     - invoice_before_po_creation      : invoice_date earlier than PO creation_date
     - resubmitted_after_rejection     : invoice was resubmitted
     - shared_bank_account             : bank account is used by 2+ vendors

2. Which invoices are investigated (simulated triage / audit practice):
     score >= 2          -> always investigated
     score == 1          -> investigated for ~30% of cases (limited triage capacity)
     score == 0          -> ~8% routine audit sample
   Selection uses a SHA-256 hash of (company_id, invoice_id), so it is reproducible.

3. Outcome depends on the evidence band. Where evidence is not conclusive, a
   hash-based draw stands in for facts an investigator would find outside the
   database (documents, emails, calls):
     A  2+ strong signals, or 1 strong + score>=4 -> 90% FRAUD / 10% INCONCLUSIVE
     B  exactly one strong signal (score 3)       -> 50% FRAUD / 20% INCONCLUSIVE / 30% LEGITIMATE
     C  no strong signal, score >= 2              -> 10% FRAUD / 30% INCONCLUSIVE / 60% LEGITIMATE
     D  score 1 (triaged)                         ->  0% FRAUD / 20% INCONCLUSIVE / 80% LEGITIMATE
     E  score 0 (random audit sample)             ->  0% FRAUD /  5% INCONCLUSIVE / 95% LEGITIMATE

Safety
------
- Invoices that already have ANY investigation row are skipped (never overwritten).
- Rows are inserted with WHERE NOT EXISTS, so re-running adds nothing new.
- Whole run is one transaction. Use --dry-run to preview without writing.
- Investigator is an ACTIVE employee of the same company who did not submit or
  approve the invoice.

Usage (from project root):
    python seed_investigations.py --dry-run
    python seed_investigations.py
"""

import argparse
import hashlib
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

import psycopg2
import psycopg2.extras

# ==========================================
# CONFIGURATION
# ==========================================

SEED_NAMESPACE = "fgl-investigation-seed-v1"
SEED_MARKER = "[SEED:fgl-inv-v1]"

# Fixed reference time keeps the output reproducible (no datetime.now()).
AS_OF = datetime(2026, 11, 30, tzinfo=timezone.utc)

TRIAGE_RATE_WEAK_SIGNAL = 0.30
AUDIT_SAMPLE_RATE = 0.08

INVESTIGATOR_ROLE_KEYWORDS = (
    "fraud", "investig", "audit", "compliance", "internal control", "risk"
)

# signal name -> (weight, is_strong, human-readable text)
SIGNALS = {
    "duplicate_vendor_invoice_number": (3, True, "duplicate vendor invoice number"),
    "po_vendor_mismatch": (3, True, "purchase order belongs to a different vendor"),
    "self_approval": (3, True, "submitter also approved the invoice"),
    "approver_limit_exceeded": (2, False, "amount above approver's approval limit"),
    "invoice_before_vendor_start": (1, False, "invoice dated before vendor relationship start"),
    "invoice_before_po_creation": (1, False, "invoice dated before purchase order creation"),
    "resubmitted_after_rejection": (1, False, "invoice was resubmitted after rejection"),
    "shared_bank_account": (1, False, "bank account shared by multiple vendors"),
}

# band -> (P(CONFIRMED_FRAUD), P(INCONCLUSIVE), P(LEGITIMATE))
OUTCOME_DISTRIBUTION = {
    "A": (0.90, 0.10, 0.00),
    "B": (0.50, 0.20, 0.30),
    "C": (0.10, 0.30, 0.60),
    "D": (0.00, 0.20, 0.80),
    "E": (0.00, 0.05, 0.95),
}


# ==========================================
# DATABASE CONNECTION (same settings as your generator; env vars override)
# ==========================================

def get_connection():
    return psycopg2.connect(
        dbname=os.getenv("PGDATABASE", "fraud_guard_live"),
        user=os.getenv("PGUSER", "liz"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        password=os.getenv("PGPASSWORD"),
    )


# ==========================================
# QUERIES
# ==========================================

CANDIDATE_SQL = """
WITH submitters AS (
    SELECT company_id, invoice_id,
           COALESCE(
               ARRAY_AGG(DISTINCT submitted_by_employee_id)
                   FILTER (WHERE submitted_by_employee_id IS NOT NULL),
               ARRAY[]::bigint[]
           ) AS employee_ids,
           COALESCE(BOOL_OR(submission_status = 'RESUBMITTED'), FALSE) AS was_resubmitted
    FROM invoice_submission_history
    GROUP BY company_id, invoice_id
),
approvers AS (
    SELECT company_id, invoice_id,
           COALESCE(
               ARRAY_AGG(DISTINCT approver_id) FILTER (WHERE approver_id IS NOT NULL),
               ARRAY[]::bigint[]
           ) AS employee_ids,
           MAX(approved_at) AS last_approved_at
    FROM invoice_approval_history
    GROUP BY company_id, invoice_id
),
duplicate_numbers AS (
    SELECT company_id, vendor_id, vendor_invoice_number, COUNT(*) AS invoice_count
    FROM invoices
    GROUP BY company_id, vendor_id, vendor_invoice_number
),
shared_banks AS (
    SELECT company_id, bank_account_id, COUNT(DISTINCT vendor_id) AS vendor_count
    FROM vendor_bank_accounts
    WHERE authorization_status = 'APPROVED'
    GROUP BY company_id, bank_account_id
)
SELECT
    i.company_id,
    i.invoice_id,
    i.submission_timestamp,
    ap.last_approved_at,
    COALESCE(sub.employee_ids, ARRAY[]::bigint[]) AS submitter_ids,
    COALESCE(ap.employee_ids, ARRAY[]::bigint[])  AS approver_ids,
    i.submitted_by_employee_id,

    COALESCE(d.invoice_count > 1, FALSE) AS duplicate_vendor_invoice_number,

    COALESCE(po.purchase_order_id IS NOT NULL AND po.vendor_id <> i.vendor_id, FALSE)
        AS po_vendor_mismatch,

    COALESCE(
        ap.employee_ids && (
            COALESCE(sub.employee_ids, ARRAY[]::bigint[])
            || ARRAY[i.submitted_by_employee_id]
        ),
        FALSE
    ) AS self_approval,

    EXISTS (
        SELECT 1
        FROM invoice_approval_history a
        JOIN employees e
          ON e.company_id = a.company_id AND e.employee_id = a.approver_id
        WHERE a.company_id = i.company_id
          AND a.invoice_id = i.invoice_id
          AND e.approval_limit IS NOT NULL
          AND e.approval_currency = i.currency
          AND i.invoice_amount > e.approval_limit
    ) AS approver_limit_exceeded,

    COALESCE(i.invoice_date < v.relationship_start_date, FALSE) AS invoice_before_vendor_start,
    COALESCE(i.invoice_date < po.creation_date, FALSE)          AS invoice_before_po_creation,
    COALESCE(sub.was_resubmitted, FALSE)                        AS resubmitted_after_rejection,
    COALESCE(sb.vendor_count > 1, FALSE)                        AS shared_bank_account
FROM invoices i
LEFT JOIN submitters sub ON sub.company_id = i.company_id AND sub.invoice_id = i.invoice_id
LEFT JOIN approvers ap   ON ap.company_id  = i.company_id AND ap.invoice_id  = i.invoice_id
LEFT JOIN duplicate_numbers d
       ON d.company_id = i.company_id
      AND d.vendor_id = i.vendor_id
      AND d.vendor_invoice_number = i.vendor_invoice_number
LEFT JOIN purchase_orders po
       ON po.company_id = i.company_id AND po.purchase_order_id = i.purchase_order_id
LEFT JOIN vendors v
       ON v.company_id = i.company_id AND v.vendor_id = i.vendor_id
LEFT JOIN shared_banks sb
       ON sb.company_id = i.company_id AND sb.bank_account_id = i.bank_account_id
WHERE NOT EXISTS (
    SELECT 1
    FROM invoice_fraud_investigations f
    WHERE f.company_id = i.company_id AND f.invoice_id = i.invoice_id
)
ORDER BY i.company_id, i.invoice_id
"""

EMPLOYEE_SQL = """
SELECT company_id, employee_id, role, department
FROM employees
WHERE employee_status = 'ACTIVE'
ORDER BY company_id, employee_id
"""

INSERT_SQL = """
INSERT INTO invoice_fraud_investigations (
    company_id, invoice_id, investigator_employee_id,
    investigation_status, fraud_outcome,
    investigation_reason, investigation_notes,
    started_at, investigated_at
)
SELECT %(company_id)s, %(invoice_id)s, %(investigator_employee_id)s,
       'COMPLETED', %(fraud_outcome)s,
       %(investigation_reason)s, %(investigation_notes)s,
       %(started_at)s, %(investigated_at)s
WHERE NOT EXISTS (
    SELECT 1
    FROM invoice_fraud_investigations f
    WHERE f.company_id = %(company_id)s AND f.invoice_id = %(invoice_id)s
)
"""


# ==========================================
# DETERMINISTIC HELPERS
# ==========================================

def unit_hash(*parts):
    """Deterministic pseudo-random float in [0, 1) from the given parts."""
    text = ":".join(str(p) for p in (SEED_NAMESPACE, *parts))
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def score_invoice(row):
    active = [name for name in SIGNALS if row[name]]
    score = sum(SIGNALS[name][0] for name in active)
    strong_count = sum(1 for name in active if SIGNALS[name][1])
    return active, score, strong_count


def assign_band(score, strong_count):
    if strong_count >= 2 or (strong_count == 1 and score >= 4):
        return "A"
    if strong_count == 1:
        return "B"
    if score >= 2:
        return "C"
    if score == 1:
        return "D"
    return "E"


def is_selected(band, company_id, invoice_id):
    if band in ("A", "B", "C"):
        return True
    if band == "D":
        return unit_hash("triage", company_id, invoice_id) < TRIAGE_RATE_WEAK_SIGNAL
    return unit_hash("audit", company_id, invoice_id) < AUDIT_SAMPLE_RATE


def draw_outcome(band, company_id, invoice_id):
    p_fraud, p_inconclusive, _ = OUTCOME_DISTRIBUTION[band]
    draw = unit_hash("outcome", company_id, invoice_id)

    if draw < p_fraud:
        return "CONFIRMED_FRAUD"
    if draw < p_fraud + p_inconclusive:
        return "INCONCLUSIVE"
    return "LEGITIMATE"


def build_investigator_pools(employee_rows):
    """company_id -> (preferred pool, fallback pool), both sorted by employee_id."""
    pools = {}

    for company_id, employee_id, role, department in employee_rows:
        text = f"{role or ''} {department or ''}".lower()
        preferred, fallback = pools.setdefault(company_id, ([], []))
        fallback.append(employee_id)

        if any(keyword in text for keyword in INVESTIGATOR_ROLE_KEYWORDS):
            preferred.append(employee_id)

    return pools


def choose_investigator(pools, company_id, invoice_id, conflicted_ids):
    preferred, fallback = pools.get(company_id, ([], []))

    for pool in (preferred, fallback):
        eligible = [e for e in pool if e not in conflicted_ids]

        if eligible:
            index = int(unit_hash("investigator", company_id, invoice_id) * len(eligible))
            return eligible[index], pool is preferred

    return None, False


def build_texts(outcome, band, active_signals):
    signal_text = "; ".join(SIGNALS[name][2] for name in active_signals)

    if band == "E":
        reason = "Routine audit sample (no trigger signals)"
    else:
        reason = f"Triggered by: {signal_text}"

    if outcome == "CONFIRMED_FRAUD":
        finding = "Simulated finding: corroborating evidence supported fraud."
    elif outcome == "LEGITIMATE":
        finding = "Simulated finding: documentation explained the flagged items."
    else:
        finding = "Simulated finding: documentation insufficient to decide."

    notes = (
        f"{SEED_MARKER} SIMULATED outcome, not a verified real-world finding. "
        f"Evidence band {band}. {finding}"
    )

    return reason, notes


def build_timestamps(row, company_id, invoice_id):
    base = row["submission_timestamp"]

    if row["last_approved_at"] is not None and row["last_approved_at"] > base:
        base = row["last_approved_at"]

    start_offset = timedelta(
        days=1 + int(unit_hash("start_days", company_id, invoice_id) * 14),
        hours=int(unit_hash("start_hours", company_id, invoice_id) * 8),
    )
    duration = timedelta(
        days=2 + int(unit_hash("duration", company_id, invoice_id) * 28)
    )

    started_at = base + start_offset
    return started_at, started_at + duration


# ==========================================
# MAIN
# ==========================================

def seed_investigations(dry_run):
    connection = get_connection()

    try:
        with connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute(CANDIDATE_SQL)
                candidates = cursor.fetchall()

                cursor.execute(EMPLOYEE_SQL)
                employee_rows = [
                    (r["company_id"], r["employee_id"], r["role"], r["department"])
                    for r in cursor.fetchall()
                ]

                pools = build_investigator_pools(employee_rows)

                records = []
                stats = Counter()
                band_outcomes = Counter()

                for row in candidates:
                    company_id = row["company_id"]
                    invoice_id = row["invoice_id"]

                    active, score, strong_count = score_invoice(row)
                    band = assign_band(score, strong_count)

                    if not is_selected(band, company_id, invoice_id):
                        stats["not_selected"] += 1
                        continue

                    conflicted = set(row["submitter_ids"]) | set(row["approver_ids"])
                    if row["submitted_by_employee_id"] is not None:
                        conflicted.add(row["submitted_by_employee_id"])

                    investigator_id, used_preferred = choose_investigator(
                        pools, company_id, invoice_id, conflicted
                    )

                    if investigator_id is None:
                        stats["skipped_no_eligible_investigator"] += 1
                        continue

                    started_at, investigated_at = build_timestamps(row, company_id, invoice_id)

                    if investigated_at > AS_OF:
                        stats["skipped_too_recent"] += 1
                        continue

                    outcome = draw_outcome(band, company_id, invoice_id)
                    reason, notes = build_texts(outcome, band, active)

                    stats["role_matched_investigator" if used_preferred
                          else "fallback_any_active_employee"] += 1
                    band_outcomes[(band, outcome)] += 1

                    records.append({
                        "company_id": company_id,
                        "invoice_id": invoice_id,
                        "investigator_employee_id": investigator_id,
                        "fraud_outcome": outcome,
                        "investigation_reason": reason,
                        "investigation_notes": notes,
                        "started_at": started_at,
                        "investigated_at": investigated_at,
                    })

                print(f"\nInvoices without an existing investigation: {len(candidates)}")
                print(f"Investigations planned: {len(records)}")

                outcome_counts = Counter(r["fraud_outcome"] for r in records)
                for outcome in ("CONFIRMED_FRAUD", "LEGITIMATE", "INCONCLUSIVE"):
                    print(f"  {outcome}: {outcome_counts.get(outcome, 0)}")

                print("\nBy evidence band (band, outcome): count")
                for key in sorted(band_outcomes):
                    print(f"  {key}: {band_outcomes[key]}")

                print("\nOther counters:")
                for key, value in sorted(stats.items()):
                    print(f"  {key}: {value}")

                if stats["fallback_any_active_employee"]:
                    print(
                        "\nNote: some investigators were chosen from all ACTIVE employees "
                        "because no role/department matched the investigator keywords "
                        f"{INVESTIGATOR_ROLE_KEYWORDS}."
                    )

                if dry_run:
                    print("\nDRY RUN: nothing was written.")
                    connection.rollback()
                    return

                inserted = 0
                for record in records:
                    cursor.execute(INSERT_SQL, record)
                    inserted += cursor.rowcount

                print(f"\nInserted {inserted} new investigation rows "
                      f"({len(records) - inserted} skipped by NOT EXISTS).")
                print("These are SIMULATED outcomes. Run verify_investigations.sql to check them.")

    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--dry-run", action="store_true",
                        help="Compute and print the plan without writing to the database.")
    args = parser.parse_args()

    try:
        seed_investigations(dry_run=args.dry_run)
    except psycopg2.Error as error:
        print(f"Database error: {error}", file=sys.stderr)
        sys.exit(1)
