#!/usr/bin/env python3
"""
Fraud Guard Live - synthetic procure-to-pay data generator (v2, "realistic" edition).

Outputs CSVs matching the data dictionary (design draft v1.0) plus
invoice_fraud_labels.csv, load_data.sql and DATA_NOTES.md.

REALISM FEATURES
  Volume/timing : seasonality, month-end surges, weekday patterns, price inflation,
                  heavy-tailed vendor sizes, category-specific amounts, round-number pricing,
                  skewed submission delay with a long tail, mid-morning peak with some off-hours.
  Legit lookalikes (confounders that fool naive rules):
                  recurring fixed-amount invoices (rent/utilities), partial-billing POs
                  (one PO, several invoices), vendors that price just under approval limits,
                  duplicate vendor master records, resent invoices, honest bank changes (some followed
                  by a large legit invoice), small PO overruns, approvals above limit (delegation).
  Messy data    : vendor-name variants on invoices, missing cost codes/categories/registration ids,
                  EDI/portal submissions with no submitting employee.
  Fraud         : duplicates, bank-change + large invoice, quick shell vendors, long-running insider
                  collusion schemes (fixed clerk + approver, amounts just under limit), invoice splitting,
                  PO overruns, approvals above limit. ~25-40% are subtle; ~40% are timed to month-end.
  Labels        : fraud is discovered slowly (recent invoices are under-labelled), ~25% of fraud is
                  never discovered, and ~0.05% of legit invoices are wrongly labelled fraud.

NOT MODELLED (schema has no place for them): credit notes, line items, tax, multi-currency.

invoice_risk_assessments / invoice_detection_results / invoice_review_decisions are MODEL OUTPUTS
and are intentionally empty.
invoices.status, approval history and vendors.vendor_status are post-hoc outcomes. Do NOT use as features.

Usage:  python generate_fraud_guard_data.py --seed 42 --out data
"""
import argparse
import hashlib
import itertools
import os
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

UTC = timezone.utc
START = datetime(2025, 1, 1, tzinfo=UTC)
END = datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC)  # dataset "as-of" time
GO_LIVE = datetime(2024, 6, 1, tzinfo=UTC)
CUR = "USD"
SUP, MGR, DIR = 20_000, 100_000, 1_000_000
MAX_AMT = 900_000

FIRST = ["Alex", "Maria", "Jun", "Priya", "Daniel", "Sofia", "Kenji", "Amara", "Lucas", "Nora",
         "Omar", "Elena", "Rafael", "Mei", "Hannah", "Tomas", "Aisha", "Victor", "Lea", "Mateo"]
LAST = ["Santos", "Nguyen", "Patel", "Garcia", "Kim", "Okafor", "Silva", "Tanaka", "Rossi", "Haddad",
        "Mueller", "Cruz", "Lopez", "Chen", "Ivanov", "Reyes", "Dubois", "Khan", "Novak", "Bauer"]
ADJ = ["Apex", "Bright", "Summit", "Prime", "Atlas", "Cobalt", "Harbor", "Ironwood", "Keystone", "Nimbus",
       "Orion", "Pioneer", "Redwood", "Sterling", "Vertex", "Zenith", "Delta", "Evergreen", "Falcon", "Granite",
       "Horizon", "Indigo", "Juniper", "Kestrel", "Lumen", "Maple", "Northstar", "Onyx"]
NOUN = ["Industrial", "Logistics", "Office", "Digital", "Packaging", "Chemical", "Freight", "Systems",
        "Facility", "Print", "Energy", "Maintenance", "Consulting", "Hardware", "Materials", "Media",
        "Power", "Telecom", "Staffing", "Security", "Cleaning", "Software", "Fabrication", "Equipment"]
SUFFIX = ["Ltd", "Inc", "LLC", "Co", "Group", "Supply", "Services", "Trading"]
BANKS = ["First National", "Metro Bank", "Pacific Trust", "Union Savings", "Harbor Bank", "Capital One Co-op"]
CATS = ["IT Equipment", "Office Supplies", "Transportation", "Professional Services",
        "Facilities & Maintenance", "Marketing", "Utilities", "Raw Materials"]
CAT_MULT = {"IT Equipment": 3.0, "Office Supplies": 0.3, "Transportation": 1.0, "Professional Services": 1.5,
            "Facilities & Maintenance": 1.0, "Marketing": 1.2, "Utilities": 1.0, "Raw Materials": 4.0}
CAT_RECUR = {"Utilities": .8, "Facilities & Maintenance": .5, "Professional Services": .25, "Marketing": .10,
             "IT Equipment": .08, "Office Supplies": .05, "Transportation": .05, "Raw Materials": .03}
CAT_ROUND = {"Professional Services": .5, "Marketing": .35, "Facilities & Maintenance": .2}
COMPANIES = ["Northwind Logistics", "Pacific Coatings Corp", "Meridian Health Supplies"]
REJECT_REASONS = ["Missing PO reference", "Amount does not match goods receipt", "Duplicate invoice",
                  "Vendor details incomplete", "Not authorized for this cost center"]
MONTH_W = {1: .9, 2: .85, 3: 1.05, 4: 1.0, 5: 1.0, 6: 1.1, 7: .95, 8: .9, 9: 1.05, 10: 1.1, 11: 1.1, 12: 1.35}


def day0(d):
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


def next_weekday(d):
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def fmt(ts):
    return None if ts is None else ts.strftime("%Y-%m-%d %H:%M:%S+00")


def fdate(d):
    return d.strftime("%Y-%m-%d")


def generate(seed=42, vendors_per_company=200, fraud_rate=0.01, undiscovered=0.25, out="data"):
    rng = np.random.default_rng(seed)
    pick = lambda seq: seq[int(rng.integers(len(seq)))]

    def biz_ts(d):
        h = int(np.clip(rng.normal(11.5, 3.2), 0, 23))
        return d + timedelta(hours=h, minutes=int(rng.integers(0, 60)), seconds=int(rng.integers(0, 60)))

    def infl(d):  # ~0.3%/month price drift
        return 1.003 ** ((d.year - 2025) * 12 + d.month - 1)

    def me_bias(day):  # fraud likes month-end volume
        if rng.random() < .4:
            nxt = (day0(day).replace(day=28) + timedelta(days=4)).replace(day=1)
            day = nxt - timedelta(days=1 + int(rng.integers(0, 5)))
        return next_weekday(day)

    def name_variant(n):
        opts = [lambda s: s.upper(), lambda s: s + ".", lambda s: " ".join(s.split()[:-1]),
                lambda s: s.replace(" Inc", " Inc.").replace(" Co", " Co.").replace(" Ltd", " Ltd."),
                lambda s: s.replace(" Group", " Grp").replace(" Services", " Svcs"), lambda s: s + " "]
        r = pick(opts)(n)
        return r if r != n else n + "."

    # ------------------------------------------------------------ companies
    companies = [dict(company_id=i + 1, company_name=n, created_at=fmt(GO_LIVE)) for i, n in enumerate(COMPANIES)]
    cids = [c["company_id"] for c in companies]

    # ------------------------------------------------------------ employees
    employees, auth_hist = [], []
    clerks, procs, sups, mgrs, dirs = (defaultdict(list) for _ in range(5))
    role_of, limit_rows, emp_w = {}, {}, {}
    layout = [("Accounts Payable", "Finance", None, 8, clerks), ("Procurement", "Procurement", None, 4, procs),
              ("Finance Supervisor", "Finance", SUP, 3, sups), ("Finance Manager", "Finance", MGR, 2, mgrs),
              ("Finance Director", "Finance", DIR, 1, dirs),
              ("Fraud Reviewer", "Risk & Compliance", None, 1, defaultdict(list))]
    eid = 0
    for c in cids:
        for role, dept, lim, n, bucket in layout:
            for _ in range(n):
                eid += 1
                employees.append(dict(employee_id=eid, company_id=c, employee_name=f"{pick(FIRST)} {pick(LAST)}",
                                      role=role, department=dept, employee_status="ACTIVE",
                                      approval_limit=lim, approval_currency=CUR if lim else None))
                bucket[c].append(eid)
                role_of[eid] = role
                emp_w[eid] = float(rng.gamma(2.0, 1.0))  # workload concentration
                if lim:
                    limit_rows[eid] = [dict(frm=GO_LIVE, to=None, limit=lim)]
    emp_idx = {e["employee_id"]: e for e in employees}
    approvers = {c: sups[c] + mgrs[c] + dirs[c] for c in cids}
    raise_ts = datetime(2025, 12, 1, tzinfo=UTC)
    for c in cids:
        for m in mgrs[c]:
            if rng.random() < 0.5:
                limit_rows[m][0]["to"] = raise_ts
                limit_rows[m].append(dict(frm=raise_ts, to=None, limit=150_000, by=dirs[c][0]))
                emp_idx[m]["approval_limit"] = 150_000
    for e, rows in limit_rows.items():
        for r in rows:
            auth_hist.append(dict(employee_id=e, authorization_role=role_of[e], approval_limit=r["limit"],
                                  approval_currency=CUR, effective_from=fmt(r["frm"]), effective_to=fmt(r["to"]),
                                  changed_by_employee_id=r.get("by"), authorization_status="APPROVED"))

    def limit_at(e, ts):
        for r in limit_rows[e]:
            if r["frm"] <= ts and (r["to"] is None or ts < r["to"]):
                return r["limit"]
        return 0

    def pick_approver(c, amount, ts, ineligible=False):
        cands = []
        if ineligible:
            cands = [e for e in approvers[c] if limit_at(e, ts) < amount]
        if not cands:
            cands = [e for e in approvers[c] if limit_at(e, ts) >= amount]
        wmap = {"Finance Supervisor": .55, "Finance Manager": .30, "Finance Director": .15}
        w = np.array([wmap[role_of[e]] * emp_w[e] for e in cands])
        return int(rng.choice(cands, p=w / w.sum()))

    # ----------------------------------------------------------- categories
    categories, cats_by_c, cat_name, k_ = [], defaultdict(list), {}, 0
    for c in cids:
        for n in CATS:
            k_ += 1
            categories.append(dict(category_id=k_, company_id=c, category_name=n, monthly_budget=None,
                                   budget_currency=CUR))
            cats_by_c[c].append(k_)
            cat_name[k_] = n

    # -------------------------------------------------------------- vendors
    vendors, vend = [], {}
    used_names = set()
    bank_accounts, bank_ids = [], itertools.count(1)
    bank_hist, terms_hist = [], []

    def new_name():
        while True:
            n = f"{pick(ADJ)} {pick(NOUN)} {pick(SUFFIX)}"
            if n not in used_names:
                used_names.add(n)
                return n

    def new_bank(created):
        i = next(bank_ids)
        tok = "tok_" + hashlib.sha1(f"{seed}-{i}-{int(rng.integers(1 << 30))}".encode()).hexdigest()[:32]
        bank_accounts.append(dict(bank_account_id=i, bank_name=pick(BANKS), account_reference_token=tok,
                                  account_last4=f"{int(rng.integers(0, 10000)):04d}", account_status="ACTIVE",
                                  created_at=fmt(created)))
        return i

    vid_counter = itertools.count(1)
    by_company = defaultdict(list)

    def create_vendor(c, start, shell=False, share_with=None, median=None, name=None, cat=None, twin=False):
        vid = next(vid_counter)
        if name:
            used_names.add(name)
        else:
            name = new_name()
        cat = cat or pick(cats_by_c[c])
        cname = cat_name[cat]
        v = dict(vendor_id=vid, company_id=c, vendor_name=name,
                 registration_id=None if rng.random() < (0.35 if shell else (0.5 if twin else 0.10))
                 else f"REG-{int(rng.integers(10 ** 7, 10 ** 8))}",
                 relationship_start_date=fdate(start), vendor_status="ACTIVE",
                 created_at=fmt(max(start, GO_LIVE)), updated_at=fmt(max(start, GO_LIVE)))
        near = (not shell) and (not twin) and rng.random() < 0.03  # prices just under approval limit by contract
        v.update(_start=start, _shell=shell, _cat=cat, _near=near)
        v["_median"] = median if median else float(np.clip(
            np.exp(rng.normal(np.log(3500), 0.9)) * CAT_MULT[cname], 150, 150_000))
        v["_sigma"] = float(rng.uniform(0.2, 0.6))
        freq = float(np.clip(np.exp(rng.normal(np.log(1.8), 1.0)), 0.15, 12))
        if rng.random() < .05:
            freq = min(freq * 4, 25)
        if near:
            v["_median"], v["_sigma"], freq = float(rng.uniform(17_500, 19_800)), 0.03, float(rng.uniform(.5, 2))
        v["_freq"] = freq
        v["_recurring"] = (not shell) and (not near) and (not twin) and rng.random() < CAT_RECUR[cname]
        v["_rec_var"] = 0.15 if cname == "Utilities" else (0.0 if rng.random() < .5 else 0.02)
        v["_rec_dom"] = int(rng.integers(1, 28))
        v["_po_rate"] = 0.1 if v["_recurring"] else (0.9 if rng.random() < 0.5 else 0.15)
        v["_style"] = int(rng.integers(0, 3))
        terms = str(rng.choice(["Net 15", "Net 30", "Net 45", "Net 60"], p=[.15, .5, .2, .15]))
        bank = share_with if share_with is not None else new_bank(start)
        v["_bank_tl"] = [dict(frm=start, to=None, bank_id=bank, auth="APPROVED", by=pick(procs[c]),
                              authorized_by=pick(mgrs[c]), reason="Initial vendor onboarding")]
        v["_name_tl"] = [dict(frm=start, to=None, name=name)]
        v["_terms_tl"] = [dict(frm=start, to=None, terms=terms)]
        vendors.append(v)
        vend[vid] = v
        by_company[c].append(vid)
        return v

    for c in cids:
        for _ in range(vendors_per_company):
            if rng.random() < 0.22:
                start = START + timedelta(days=int(rng.integers(0, 600)))
            else:
                start = datetime(2015, 1, 1, tzinfo=UTC) + timedelta(days=int(rng.integers(0, 3650)))
            share = None
            if by_company[c] and rng.random() < 0.03:  # legit shared account (related entities)
                share = vend[pick(by_company[c])]["_bank_tl"][0]["bank_id"]
            create_vendor(c, start, share_with=share)
    # duplicate vendor master records (same real supplier entered twice)
    for v in list(vendors):
        if rng.random() < 0.02:
            tw = create_vendor(v["company_id"], v["_start"] + timedelta(days=int(rng.integers(0, 400))),
                               median=v["_median"], name=name_variant(v["vendor_name"]), cat=v["_cat"], twin=True,
                               share_with=v["_bank_tl"][0]["bank_id"] if rng.random() < .5 else None)
            tw["_freq"] *= 0.4

    legit_bank_changed, legit_bank_events = set(), []
    for v in list(vendors):
        c, vid, start = v["company_id"], v["vendor_id"], v["_start"]
        if rng.random() < 0.04:  # renamed
            rt = day0(max(start, START) + timedelta(days=int(rng.integers(30, 500))))
            if rt < END - timedelta(days=30):
                old, cur = new_name(), v["_name_tl"][0]["name"]
                v["_name_tl"] = [dict(frm=start, to=rt, name=old, by=None, reason=None),
                                 dict(frm=rt, to=None, name=cur, by=pick(procs[c]),
                                      reason="Legal name change - registry document on file")]
                v["updated_at"] = fmt(rt)
        lo, hi = max(start, START) + timedelta(days=60), END - timedelta(days=30)
        if rng.random() < 0.07 and lo < hi:  # honest bank change
            T = biz_ts(day0(lo + timedelta(days=int(rng.integers(0, (hi - lo).days)))))
            nb, tl = new_bank(T), v["_bank_tl"]
            by, au = pick(procs[c]), pick(mgrs[c] + dirs[c])
            tl[-1]["to"] = T
            tl.append(dict(frm=T, to=None, bank_id=nb, auth="APPROVED", by=by, authorized_by=au,
                           reason="Vendor notified new bank details - verified by callback"))
            bank_hist.append(dict(vendor_id=vid, old_bank_account_id=tl[-2]["bank_id"], new_bank_account_id=nb,
                                  changed_at=T, changed_by_employee_id=by, authorized_by_employee_id=au,
                                  authorization_status="APPROVED",
                                  change_reason="Vendor notified new bank details - verified by callback"))
            legit_bank_changed.add(vid)
            legit_bank_events.append((v, T))
            v["updated_at"] = fmt(T)
        if rng.random() < 0.06:  # payment terms change
            T = biz_ts(day0(START + timedelta(days=int(rng.integers(30, 600)))))
            if T > max(start, START) and T < END - timedelta(days=20):
                old = v["_terms_tl"][0]["terms"]
                new = pick([t for t in ["Net 15", "Net 30", "Net 45", "Net 60"] if t != old])
                v["_terms_tl"][0]["to"] = T
                v["_terms_tl"].append(dict(frm=T, to=None, terms=new))
                terms_hist.append(dict(vendor_id=vid, previous_payment_terms=old, new_payment_terms=new,
                                       changed_at=T, changed_by_employee_id=pick(procs[c]),
                                       authorized_by_employee_id=pick(mgrs[c]),
                                       authorization_status="APPROVED", change_reason="Renegotiated contract terms"))

    def tl_at(tl, ts):
        for e in reversed(tl):
            if e["frm"] <= ts:
                return e
        return tl[0]

    # ------------------------------------------------------ invoices & POs
    invoices, pos = [], []
    uids, po_ids = itertools.count(1), itertools.count(1)
    po_by_uid, po_count = {}, {}

    def make_po(v, inv_day, amount, ratio=None):
        auth = amount / (ratio if ratio else rng.uniform(0.82, 1.0))
        creation = max(day0(inv_day - timedelta(days=int(rng.integers(3, 46)))), day0(v["_start"]))
        po = dict(po_uid=next(po_ids), vendor_id=v["vendor_id"], authorized_amount=round(float(auth), 2),
                  creation_date=creation, hist=None)
        if rng.random() < 0.12:
            ch = min(biz_ts(creation + timedelta(days=1)), inv_day)
            po["hist"] = dict(prev=round(float(auth) * float(rng.uniform(0.7, 0.95)), 2), changed_at=ch,
                              by=pick(procs[v["company_id"]]))
        pos.append(po)
        po_by_uid[po["po_uid"]] = po
        return po["po_uid"]

    def make_invoice(v, day, amount, po_uid=None, injected=None, confounder=None, submit_by=None, approver=None,
                     cat=None, delay=None, ineligible=False, sub_override=None, dup_of=None, num_mode=None,
                     status_hint=None):
        c = v["company_id"]
        if sub_override is not None:
            sub = sub_override
        else:
            if delay is None:
                d = int(round(rng.exponential(3))) if rng.random() < .92 else int(rng.integers(10, 45))
            else:
                d = delay
            base_d = day0(day) + timedelta(days=min(d, 60))
            if rng.random() >= .04:
                base_d = next_weekday(base_d)
            sub = biz_ts(base_d)
        if sub > END:
            return None
        amount = round(float(amount), 2)
        appr_ts = sub + timedelta(hours=float(np.clip(np.exp(rng.normal(np.log(20), 1.0)), 1, 240)))
        if cat is None:
            cat = v["_cat"] if rng.random() < 0.85 else pick(cats_by_c[c])
        inv = dict(uid=next(uids), vendor_id=v["vendor_id"], company_id=c, invoice_date=day0(day),
                   submission_ts=sub, amount=amount, po_uid=po_uid,
                   category_id=None if rng.random() < .04 and injected is None else cat,
                   cost_code=None if rng.random() < 0.12 else f"CC-{cat}-{int(rng.integers(100, 110))}",
                   submitted_by=submit_by or (None if rng.random() < .08 else pick(clerks[c])),
                   approver_id=approver or pick_approver(c, amount, appr_ts, ineligible),
                   approval_ts=appr_ts, injected=injected, confounder=confounder, dup_of=dup_of,
                   num_mode=num_mode, status_hint=status_hint)
        invoices.append(inv)
        return inv

    def emit_event(v, day, amt, conf=None, recurring=False):
        cname = cat_name[v["_cat"]]
        if not recurring and rng.random() < 0.01:
            amt *= rng.uniform(2.5, 6)
            conf = "legit_large_invoice"
        amt = float(np.clip(amt, 50, MAX_AMT))
        if not recurring and amt > 1000 and rng.random() < CAT_ROUND.get(cname, .08):
            amt = float(round(amt, -2 if amt < 20_000 else -3))
        po, inst = None, [(day, amt)]
        if rng.random() < v["_po_rate"]:
            r = rng.random()
            if not recurring and r < .25:  # partial billing: 1 PO, 2-4 invoices
                k = int(rng.integers(2, 5))
                amts = [amt] + [amt * float(rng.uniform(.6, 1.4)) for _ in range(k - 1)]
                po = make_po(v, day, sum(amts))
                inst, d = [], day
                for a in amts:
                    inst.append((d, a))
                    d = next_weekday(d + timedelta(days=int(rng.integers(7, 36))))
                po_count[po] = k
            elif not recurring and r < .29:
                po = make_po(v, day, amt, float(rng.uniform(1.01, 1.10)))
                conf = conf or "legit_small_po_overrun"
                po_count[po] = 1
            else:
                po = make_po(v, day, amt)
                po_count[po] = 1
        for d, a in inst:
            a = min(a, MAX_AMT)
            inel = a > 20_500 and rng.random() < 0.01
            c2 = conf or ("legit_approval_above_limit" if inel else None)
            if c2 is None and v["_near"] and 18_000 <= a < 20_000:
                c2 = "legit_near_limit_vendor"
            make_invoice(v, d, a, po_uid=po, confounder=c2, ineligible=inel)

    day_index = [START + timedelta(days=i) for i in range((END - START).days + 1)]
    W = np.array([MONTH_W[d.month] * (1.5 if d.day >= 26 else 1.2 if d.day <= 3 else 1.0)
                  * (1.0 if d.weekday() < 5 else 0.05) for d in day_index])

    for v in vendors:
        active_from = max(v["_start"] + timedelta(days=7), START)
        i0 = (day0(active_from) - START).days
        if i0 >= len(day_index) - 1:
            continue
        if v["_recurring"]:
            y, m = active_from.year, active_from.month
            base_amt = v["_median"]
            while datetime(y, m, 1, tzinfo=UTC) <= END:
                d = next_weekday(datetime(y, m, v["_rec_dom"], tzinfo=UTC) + timedelta(days=int(rng.integers(-1, 3))))
                if active_from <= d <= END:
                    amt = base_amt * (1 + rng.normal(0, v["_rec_var"])) * (infl(d) if v["_rec_var"] > 0 else 1)
                    emit_event(v, d, amt, conf="legit_recurring_fixed_amount" if v["_rec_var"] == 0 else None,
                               recurring=True)
                m += 1
                if m > 12:
                    y, m = y + 1, 1
            continue
        sl = W[i0:]
        n = rng.poisson(v["_freq"] * len(sl) / 30.4)
        if n == 0:
            continue
        for ix in rng.choice(len(sl), size=n, p=sl / sl.sum()):
            day = day_index[i0 + int(ix)]
            emit_event(v, day, v["_median"] * np.exp(rng.normal(0, v["_sigma"])) * infl(day))

    # honest bank change, sometimes followed by a legit large invoice
    for v, T in legit_bank_events:
        if rng.random() < 0.25:
            make_invoice(v, next_weekday(day0(T) + timedelta(days=int(rng.integers(1, 15)))),
                         min(v["_median"] * rng.uniform(2.5, 5), MAX_AMT), confounder="legit_large_after_bank_change")

    base = list(invoices)
    for o in base:  # resent duplicates (legit)
        if rng.random() < 0.005:
            sub = o["submission_ts"] + timedelta(days=int(rng.integers(1, 4)), hours=float(rng.uniform(0, 6)))
            make_invoice(vend[o["vendor_id"]], o["invoice_date"], o["amount"], po_uid=o["po_uid"],
                         confounder="legit_duplicate_resend", cat=o["category_id"], sub_override=sub,
                         dup_of=o["uid"], num_mode="same" if rng.random() < .85 else "altered",
                         status_hint="REJECTED" if rng.random() < 0.5 else None)

    spend = defaultdict(float)
    for i in invoices:
        spend[(i["company_id"], i["category_id"])] += i["amount"]
    for cat in categories:
        s = spend.get((cat["company_id"], cat["category_id"]), 0)
        cat["monthly_budget"] = round(max(s / 22 * float(rng.uniform(1.15, 1.5)), 5000), -2)

    # ------------------------------------------------------ fraud injection
    legit_pool = [i for i in invoices if i["dup_of"] is None]
    T_total = max(30, int(round(fraud_rate * len(invoices))))
    n_dup = int(round(.22 * T_total))
    n_bank = int(round(.22 * T_total / 1.35))
    n_shell = int(round(.10 * T_total / 2))
    n_insider = max(1, int(round(.14 * T_total / 9)))
    n_split = int(round(.12 * T_total / 3))
    n_po, n_unauth = int(round(.10 * T_total)), int(round(.10 * T_total))
    used = set()

    def sample_base(pred, n):
        pool = [i for i in legit_pool if i["uid"] not in used and i["injected"] is None
                and i["confounder"] is None and pred(i)]
        idx = rng.choice(len(pool), size=min(n, len(pool)), replace=False)
        out_ = [pool[k] for k in idx]
        used.update(i["uid"] for i in out_)
        return out_

    # 1) duplicates
    for o in sample_base(lambda i: i["amount"] > 500 and i["submission_ts"] < END - timedelta(days=50), n_dup):
        amt = o["amount"] if rng.random() < .65 else o["amount"] * (
            1 + float(rng.choice([-1, 1])) * rng.uniform(.001, .02))
        d = o["invoice_date"] + timedelta(days=0 if rng.random() < .6 else int(rng.integers(1, 4)))
        sub = o["submission_ts"] + timedelta(days=int(rng.integers(5, 46)), hours=float(rng.uniform(0, 8)))
        make_invoice(vend[o["vendor_id"]], d, amt, po_uid=o["po_uid"], injected="duplicate_invoice",
                     cat=o["category_id"], sub_override=sub, dup_of=o["uid"],
                     num_mode="same" if rng.random() < .55 else "altered")

    # 2) bank change + large invoice
    cands = [v for v in vendors if not v["_shell"] and v["vendor_id"] not in legit_bank_changed
             and v["_start"] + timedelta(days=90) < END - timedelta(days=25)]
    for k in rng.choice(len(cands), size=min(n_bank, len(cands)), replace=False):
        v = cands[int(k)]
        c = v["company_id"]
        lo, hi = max(v["_start"], START) + timedelta(days=90), END - timedelta(days=25)
        if lo >= hi:
            continue
        T = biz_ts(day0(lo + timedelta(days=int(rng.integers(0, (hi - lo).days)))))
        approved = rng.random() < .75
        tl, nb = v["_bank_tl"], new_bank(T)
        by, au = pick(clerks[c]), (pick(mgrs[c]) if approved else None)
        tl[-1]["to"] = T
        tl.append(dict(frm=T, to=None, bank_id=nb, auth="APPROVED" if approved else "PENDING", by=by,
                       authorized_by=au, reason="Bank details updated per emailed request"))
        bank_hist.append(dict(vendor_id=v["vendor_id"], old_bank_account_id=tl[-2]["bank_id"], new_bank_account_id=nb,
                              changed_at=T, changed_by_employee_id=by, authorized_by_employee_id=au,
                              authorization_status="APPROVED" if approved else "PENDING",
                              change_reason="Bank details updated per emailed request"))
        v["updated_at"] = fmt(T)
        subtle = rng.random() < .40
        for _ in range(1 if rng.random() < .65 else 2):
            amt = v["_median"] * (rng.uniform(1.4, 2.8) if subtle else rng.uniform(3, 8))
            day = me_bias(day0(T) + timedelta(days=int(rng.integers(1, 15))))
            make_invoice(v, day, min(amt, MAX_AMT), injected="bank_change_large_invoice",
                         delay=int(rng.integers(0, 3)))

    # 3) quick shell vendors
    for _ in range(n_shell):
        c = pick(cids)
        first = day0(START + timedelta(days=int(rng.integers(30, (END - START).days - 15))))
        subtle = rng.random() < .40
        med = float(rng.uniform(2000, 8000) if subtle else rng.uniform(5000, 45000))
        share = None
        if rng.random() < .70:
            share = vend[pick([x for x in by_company[c] if not vend[x]["_shell"]])]["_bank_tl"][0]["bank_id"]
        v = create_vendor(c, first - timedelta(days=int(rng.integers(5, 60))), shell=True, share_with=share,
                          median=med)
        for _ in range(int(rng.integers(1, 4))):
            day = me_bias(first + timedelta(days=int(rng.integers(0, 26))))
            po = make_po(v, day, med) if rng.random() < .25 else None
            make_invoice(v, day, med * np.exp(rng.normal(0, .2)), po_uid=po, injected="shell_vendor")

    # 4) insider collusion: long-running shell, fixed clerk + approver, just-under-limit / round amounts
    for _ in range(n_insider):
        c = pick(cids)
        first = day0(START + timedelta(days=int(rng.integers(30, (END - START).days - 130))))
        clerk, sup, cat = pick(clerks[c]), pick(sups[c]), pick(cats_by_c[c])
        share = None
        if rng.random() < .4:
            share = vend[pick([x for x in by_company[c] if not vend[x]["_shell"]])]["_bank_tl"][0]["bank_id"]
        v = create_vendor(c, first - timedelta(days=int(rng.integers(10, 90))), shell=True, share_with=share,
                          median=SUP * .9, cat=cat)
        mode, d = rng.random() < .5, first
        for _ in range(int(rng.integers(6, 16))):
            amt = SUP * rng.uniform(.85, .99) if mode else float(round(rng.uniform(3000, 19000), -2))
            make_invoice(v, me_bias(d), amt, injected="insider_collusion", submit_by=clerk, approver=sup,
                         cat=cat, delay=int(rng.integers(0, 3)))
            d = next_weekday(d + timedelta(days=int(rng.integers(5, 25))))

    # 5) invoice splitting just under supervisor limit
    for _ in range(n_split):
        v = pick(vendors)
        if v["_shell"]:
            continue
        c = v["company_id"]
        subtle = rng.random() < .40
        lo, hi = max(v["_start"], START) + timedelta(days=30), END - timedelta(days=15)
        if lo >= hi:
            continue
        d0 = me_bias(day0(lo + timedelta(days=int(rng.integers(0, (hi - lo).days)))))
        clerk, sup, cat = pick(clerks[c]), pick(sups[c]), pick(cats_by_c[c])
        for j in range(int(rng.integers(2, 5))):
            amt = SUP * (rng.uniform(.78, .95) if subtle else rng.uniform(.90, .995))
            make_invoice(v, next_weekday(d0 + timedelta(days=int(rng.integers(0, 3)) + j)), amt,
                         injected="invoice_splitting", submit_by=clerk, approver=sup, cat=cat, delay=0)

    # 6) PO overrun (single-invoice POs only)
    for i in sample_base(lambda i: i["po_uid"] is not None and po_count.get(i["po_uid"]) == 1, n_po):
        subtle = rng.random() < .40
        ratio = rng.uniform(1.05, 1.15) if subtle else rng.uniform(1.15, 2.0)
        i["amount"] = round(min(po_by_uid[i["po_uid"]]["authorized_amount"] * float(ratio), MAX_AMT), 2)
        i["approver_id"] = pick_approver(i["company_id"], i["amount"], i["approval_ts"])
        i["injected"] = "po_overrun"

    # 7) approval above the approver's limit
    for i in sample_base(lambda i: i["amount"] > 20_500, n_unauth):
        i["approver_id"] = pick_approver(i["company_id"], i["amount"], i["approval_ts"], ineligible=True)
        i["injected"] = "approval_above_limit"

    # ------------------------------------------------------------- finalize
    invoices.sort(key=lambda x: (x["submission_ts"], x["uid"]))
    uid2id = {x["uid"]: k + 1 for k, x in enumerate(invoices)}
    pos.sort(key=lambda p: (p["creation_date"], p["po_uid"]))
    po2id = {p["po_uid"]: k + 1 for k, p in enumerate(pos)}

    counters, prefix, num_of = {}, {}, {}
    for x in invoices:
        if x["dup_of"] is not None:
            continue
        vid = x["vendor_id"]
        if vid not in counters:
            counters[vid] = int(rng.integers(1000, 5000))
            prefix[vid] = "".join(w[0] for w in vend[vid]["vendor_name"].split()[:3]).upper()
        counters[vid] += int(rng.integers(1, 5))
        n, st = counters[vid], vend[vid]["_style"]
        num_of[x["uid"]] = (f"{prefix[vid]}-{n:05d}" if st == 0 else f"INV{n}" if st == 1
                            else f"{x['invoice_date'].year}-{n % 10000:04d}")
    for x in invoices:
        if x["dup_of"] is not None:
            o = num_of[x["dup_of"]]
            num_of[x["uid"]] = o if x["num_mode"] == "same" else pick([o + "-A", o.replace("-", ""), o + "R"])

    tok_of = {b["bank_account_id"]: b["account_reference_token"] for b in bank_accounts}
    inv_rows, sub_rows, stat_rows, appr_rows, label_rows = [], [], [], [], []
    last_inv = {}
    for x in invoices:
        iid, v = uid2id[x["uid"]], vend[x["vendor_id"]]
        sub = x["submission_ts"]
        bank = tl_at(v["_bank_tl"], sub)
        terms = tl_at(v["_terms_tl"], sub)["terms"]
        nm = tl_at(v["_name_tl"], sub)["name"]
        if rng.random() < .07:
            nm = name_variant(nm)
        r = rng.random()
        if x["status_hint"] == "REJECTED":
            status = "REJECTED"
        elif x["approval_ts"] > END:
            status = "PENDING"
        elif r < .03:
            status = "REJECTED"
        elif r < .04:
            status = "ON_HOLD"
        else:
            status = "APPROVED"
        paid = None
        if status == "APPROVED":
            paid = x["approval_ts"] + timedelta(days=int(terms.split()[1]) + int(rng.integers(-2, 8)))
            if paid <= END:
                status = "PAID"
        last_ts = paid if status == "PAID" else (sub if status == "PENDING" else x["approval_ts"])
        inv_rows.append(dict(
            invoice_id=iid, vendor_id=x["vendor_id"], vendor_invoice_number=num_of[x["uid"]],
            vendor_name_snapshot=nm, invoice_amount=x["amount"], currency=CUR,
            invoice_date=fdate(x["invoice_date"]), submission_timestamp=fmt(sub),
            purchase_order_id=po2id.get(x["po_uid"]), category_id=x["category_id"], cost_code=x["cost_code"],
            payment_terms_snapshot=terms, bank_account_id=bank["bank_id"],
            bank_account_reference_snapshot=tok_of[bank["bank_id"]],
            submitted_by_employee_id=x["submitted_by"], status=status, created_at=fmt(sub), updated_at=fmt(last_ts)))
        reason = "Duplicate invoice" if x["status_hint"] == "REJECTED" else (
            pick(REJECT_REASONS) if status == "REJECTED" else None)
        sub_rows.append(dict(invoice_id=iid, submission_number=1, submitted_at=fmt(sub),
                             submitted_by_employee_id=x["submitted_by"],
                             submission_status="REJECTED" if status == "REJECTED" else "SUBMITTED",
                             rejection_reason=reason))
        stat_rows.append(dict(invoice_id=iid, previous_status=None, new_status="PENDING",
                              changed_by_employee_id=x["submitted_by"], changed_at=fmt(sub), reason="Invoice received"))
        if status == "REJECTED":
            stat_rows.append(dict(invoice_id=iid, previous_status="PENDING", new_status="REJECTED",
                                  changed_by_employee_id=x["approver_id"], changed_at=fmt(x["approval_ts"]),
                                  reason=reason))
        elif status == "ON_HOLD":
            stat_rows.append(dict(invoice_id=iid, previous_status="PENDING", new_status="ON_HOLD",
                                  changed_by_employee_id=x["approver_id"], changed_at=fmt(x["approval_ts"]),
                                  reason="Awaiting vendor clarification"))
        elif status in ("APPROVED", "PAID"):
            stat_rows.append(dict(invoice_id=iid, previous_status="PENDING", new_status="APPROVED",
                                  changed_by_employee_id=x["approver_id"], changed_at=fmt(x["approval_ts"]),
                                  reason="Approved"))
            if status == "PAID":
                stat_rows.append(dict(invoice_id=iid, previous_status="APPROVED", new_status="PAID",
                                      changed_by_employee_id=None, changed_at=fmt(paid),
                                      reason="Payment released per terms"))
        astat = {"REJECTED": "REJECTED", "APPROVED": "APPROVED", "PAID": "APPROVED"}.get(status, "PENDING")
        appr_rows.append(dict(invoice_id=iid, approver_id=x["approver_id"], approval_status=astat,
                              approved_at=fmt(x["approval_ts"]) if astat != "PENDING" else None,
                              comments="On hold - awaiting vendor clarification" if status == "ON_HOLD" else None))
        injected = x["injected"]
        age = (END - sub).days
        p_disc = (1 - undiscovered) * min(1.0, age / 90)  # fraud is found slowly
        observed = 1 if (injected and rng.random() < p_disc) else 0
        ftype = injected if observed else None
        if not injected and rng.random() < 0.0005:  # reviewer false positive
            observed, ftype = 1, "reviewer_false_positive"
        label_rows.append(dict(invoice_id=iid, is_fraud=observed, fraud_type=ftype,
                               injected_fraud=1 if injected else 0, injected_fraud_type=injected,
                               confounder_type=x["confounder"]))
        last_inv[x["vendor_id"]] = max(last_inv.get(x["vendor_id"], sub), sub)

    for v in vendors:
        li = last_inv.get(v["vendor_id"])
        if li is None or li < END - timedelta(days=150):
            v["vendor_status"] = "BLOCKED" if rng.random() < .15 else "INACTIVE"

    vba, name_rows = [], []
    for v in vendors:
        for e in v["_bank_tl"]:
            vba.append(dict(vendor_id=v["vendor_id"], bank_account_id=e["bank_id"], effective_from=fmt(e["frm"]),
                            effective_to=fmt(e["to"]), authorization_status=e["auth"],
                            changed_by_employee_id=e["by"], authorized_by_employee_id=e["authorized_by"],
                            change_reason=e["reason"]))
        if len(v["_name_tl"]) > 1:
            for e in v["_name_tl"]:
                name_rows.append(dict(vendor_id=v["vendor_id"], vendor_name=e["name"], effective_from=fmt(e["frm"]),
                                      effective_to=fmt(e["to"]), recorded_at=fmt(e["frm"]),
                                      changed_by_employee_id=e.get("by"), change_reason=e.get("reason")))
    po_rows, po_hist = [], []
    for p in pos:
        pid, v = po2id[p["po_uid"]], vend[p["vendor_id"]]
        exp = p["creation_date"] + timedelta(days=120)
        po_rows.append(dict(purchase_order_id=pid, vendor_id=p["vendor_id"],
                            po_number=f"PO-{v['company_id']}-{pid:06d}", authorized_amount=p["authorized_amount"],
                            currency=CUR, creation_date=fdate(p["creation_date"]),
                            status="CLOSED" if exp < END else "ACTIVE", expiration_date=fdate(exp)))
        if p["hist"]:
            po_hist.append(dict(purchase_order_id=pid, previous_authorized_amount=p["hist"]["prev"],
                                new_authorized_amount=p["authorized_amount"], changed_at=fmt(p["hist"]["changed_at"]),
                                changed_by_employee_id=p["hist"]["by"], change_reason="Scope change approved"))

    def with_id(rows, col, sort_key=None):
        rows = sorted(rows, key=sort_key) if sort_key else rows
        return [{col: k + 1, **r} for k, r in enumerate(rows)]

    for b in bank_hist:
        b["changed_at"] = fmt(b["changed_at"])
    for t in terms_hist:
        t["changed_at"] = fmt(t["changed_at"])

    tables = {
        "companies": companies, "employees": employees, "expense_categories": categories,
        "vendors": [{k: v_ for k, v_ in v.items() if not k.startswith("_")} for v in vendors],
        "vendor_name_history": with_id(name_rows, "vendor_name_history_id"),
        "bank_accounts": bank_accounts,
        "vendor_bank_accounts": with_id(vba, "vendor_bank_account_id"),
        "bank_account_history": with_id(bank_hist, "bank_account_history_id", lambda r: r["changed_at"]),
        "payment_terms_history": with_id(terms_hist, "payment_terms_history_id", lambda r: r["changed_at"]),
        "purchase_orders": po_rows,
        "purchase_order_history": with_id(po_hist, "purchase_order_history_id", lambda r: r["changed_at"]),
        "employee_authorization_history": with_id(auth_hist, "authorization_history_id"),
        "invoices": inv_rows,
        "invoice_submission_history": with_id(sub_rows, "submission_history_id"),
        "invoice_status_history": with_id(stat_rows, "invoice_status_history_id"),
        "invoice_approval_history": with_id(appr_rows, "approval_history_id"),
        "invoice_fraud_labels": label_rows,
    }
    os.makedirs(out, exist_ok=True)
    for name, rows in tables.items():
        pd.DataFrame(rows).to_csv(os.path.join(out, f"{name}.csv"), index=False, na_rep="")

    pk = {"companies": "company_id", "employees": "employee_id", "expense_categories": "category_id",
          "vendors": "vendor_id", "vendor_name_history": "vendor_name_history_id", "bank_accounts": "bank_account_id",
          "vendor_bank_accounts": "vendor_bank_account_id", "bank_account_history": "bank_account_history_id",
          "payment_terms_history": "payment_terms_history_id", "purchase_orders": "purchase_order_id",
          "purchase_order_history": "purchase_order_history_id",
          "employee_authorization_history": "authorization_history_id", "invoices": "invoice_id",
          "invoice_submission_history": "submission_history_id", "invoice_status_history": "invoice_status_history_id",
          "invoice_approval_history": "approval_history_id"}
    order = list(pk)
    sql = ["-- Run from the folder containing the CSVs:  psql -d yourdb -f load_data.sql",
           "-- WARNING: this DELETES existing rows in these tables AND any table referencing them",
           "-- (including invoice_risk_assessments / detection_results / review_decisions if they exist).",
           "BEGIN;",
           "TRUNCATE TABLE " + ", ".join(order) + " RESTART IDENTITY CASCADE;",
           "DROP TABLE IF EXISTS invoice_fraud_labels;",
           "CREATE TABLE invoice_fraud_labels (invoice_id BIGINT PRIMARY KEY REFERENCES invoices(invoice_id), "
           "is_fraud SMALLINT NOT NULL, fraud_type TEXT, injected_fraud SMALLINT NOT NULL, injected_fraud_type TEXT, "
           "confounder_type TEXT);"]
    for t in order + ["invoice_fraud_labels"]:
        sql.append(f"\\copy {t} FROM '{t}.csv' WITH (FORMAT csv, HEADER true)")
    for t in order:
        sql.append(f"SELECT setval(pg_get_serial_sequence('{t}','{pk[t]}'), (SELECT MAX({pk[t]}) FROM {t}));")
    sql.append("COMMIT;")
    with open(os.path.join(out, "load_data.sql"), "w") as f:
        f.write("\n".join(sql) + "\n")

    notes = """# Data notes (synthetic - modelled on common AP fraud typologies)
Labels (invoice_fraud_labels.csv)
- is_fraud / fraud_type : OBSERVED label. Use for training/eval. Fraud is discovered slowly, so recent
  invoices are under-labelled; ~25% of injected fraud is never discovered; ~0.05% of legit invoices carry a
  false-positive label. Split by time and be careful with the most recent ~90 days.
- injected_fraud / injected_fraud_type : ground truth. Analysis only - NEVER a feature.
- confounder_type : legitimate look-alikes (honest bank change, recurring fixed amounts, partial billing, ...).
Do not use as features (post-hoc outcomes): invoices.status, invoice_approval_history, vendors.vendor_status.
Not modelled: credit notes, line items, tax, multi-currency.
"""
    with open(os.path.join(out, "DATA_NOTES.md"), "w") as f:
        f.write(notes)

    with zipfile.ZipFile(os.path.join(out, "..", "fraud_guard_synthetic_data.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for fn in sorted(os.listdir(out)):
            z.write(os.path.join(out, fn), fn)
    return tables


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--vendors-per-company", type=int, default=200)
    ap.add_argument("--fraud-rate", type=float, default=0.01)
    ap.add_argument("--undiscovered", type=float, default=0.25)
    ap.add_argument("--out", default="data")
    a = ap.parse_args()
    t = generate(a.seed, a.vendors_per_company, a.fraud_rate, a.undiscovered, a.out)
    for k, v in t.items():
        print(f"{k:34s}{len(v):>8,d}")
