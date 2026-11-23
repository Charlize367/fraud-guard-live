
import random
from datetime import date, datetime, timedelta, timezone

import psycopg2


# ==========================================
# CONFIGURATION
# ==========================================

RANDOM_SEED = 42
NEW_VENDOR_COUNT = 40
NEW_INVOICE_COUNT = 470
SYNTHETIC_PREFIX = "SYNTH26"

rng = random.Random(RANDOM_SEED)


# ==========================================
# DATABASE CONNECTION
# ==========================================

def get_connection():
    return psycopg2.connect(
        dbname="fraud_guard_live",
        user="liz",
        host="localhost",
        port=5432
    )


# ==========================================
# EXISTING COMPANY DATA
# ==========================================

def get_existing_company_data(cursor):
    cursor.execute("""
        SELECT company_id
        FROM companies
        ORDER BY company_id
    """)
    company_ids = [row[0] for row in cursor.fetchall()]

    company_data = {}

    for company_id in company_ids:
        cursor.execute("""
            SELECT employee_id
            FROM employees
            WHERE company_id = %s
              AND employee_status = 'ACTIVE'
        """, (company_id,))
        employees = [row[0] for row in cursor.fetchall()]

        cursor.execute("""
            SELECT category_id
            FROM expense_categories
            WHERE company_id = %s
        """, (company_id,))
        categories = [row[0] for row in cursor.fetchall()]

        if not employees or not categories:
            raise ValueError(
                f"Company {company_id} needs employees and categories."
            )

        company_data[company_id] = {
            "employees": employees,
            "categories": categories,
            "vendors": [],
            "bank_accounts": [],
            "purchase_orders": []
        }

    if not company_data:
        raise ValueError("No companies found.")

    return company_data


# ==========================================
# CREATE VENDORS
# ==========================================

def create_vendors(cursor, company_data):
    vendors = []

    vendor_number = 1

    for company_id, data in company_data.items():
        for _ in range(NEW_VENDOR_COUNT // len(company_data)):
            vendor_name = (
                f"{SYNTHETIC_PREFIX}-C{company_id}-"
                f"Vendor-{vendor_number:03d}"
            )

            cursor.execute("""
                INSERT INTO vendors (
                    company_id,
                    vendor_name,
                    registration_id,
                    relationship_start_date,
                    vendor_status
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING vendor_id
            """, (
                company_id,
                vendor_name,
                f"{SYNTHETIC_PREFIX}-REG-{vendor_number:03d}",
                date(2024, 1, 1) + timedelta(
                    days=rng.randint(0, 900)
                ),
                "ACTIVE"
            ))

            vendor_id = cursor.fetchone()[0]

            vendor = {
                "company_id": company_id,
                "vendor_id": vendor_id,
                "vendor_name": vendor_name
            }

            vendors.append(vendor)
            data["vendors"].append(vendor)

            vendor_number += 1

    return vendors


# ==========================================
# CREATE BANK ACCOUNTS
# ==========================================

def create_bank_accounts(cursor, company_data):
    accounts = []

    banks = [
        "First National Bank",
        "Global Commercial Bank",
        "Metro Financial",
        "United Business Bank",
        "Pacific Trust"
    ]

    account_number = 1

    for company_id, data in company_data.items():
        account_count = 36 // len(company_data)

        for _ in range(account_count):
            token = (
                f"{SYNTHETIC_PREFIX}-BANK-{account_number:03d}"
            )

            last4 = f"{account_number:04d}"

            cursor.execute("""
                INSERT INTO bank_accounts (
                    bank_name,
                    account_reference_token,
                    account_last4,
                    account_status
                )
                VALUES (%s, %s, %s, 'ACTIVE')
                RETURNING bank_account_id
            """, (
                rng.choice(banks),
                token,
                last4
            ))

            bank_account_id = cursor.fetchone()[0]

            account = {
                "company_id": company_id,
                "bank_account_id": bank_account_id,
                "token": token
            }

            accounts.append(account)
            data["bank_accounts"].append(account)

            account_number += 1

    return accounts


# ==========================================
# CREATE VENDOR BANK RELATIONSHIPS
# ==========================================

def create_vendor_bank_relationships(
    cursor,
    vendors,
    bank_accounts,
    company_data
):
    vendor_banks = {}

    for vendor in vendors:
        company_id = vendor["company_id"]

        available_accounts = [
            account["bank_account_id"]
            for account in bank_accounts
            if account["company_id"] == company_id
        ]

        bank_account_id = rng.choice(available_accounts)

        employee_id = rng.choice(
            company_data[company_id]["employees"]
        )

        effective_from = datetime(
            2024, 1, 1, tzinfo=timezone.utc
        ) + timedelta(days=rng.randint(0, 800))

        cursor.execute("""
            INSERT INTO vendor_bank_accounts (
                company_id,
                vendor_id,
                bank_account_id,
                effective_from,
                authorization_status,
                changed_by_employee_id,
                authorized_by_employee_id,
                change_reason
            )
            VALUES (%s, %s, %s, %s, 'APPROVED', %s, %s, %s)
        """, (
            company_id,
            vendor["vendor_id"],
            bank_account_id,
            effective_from,
            employee_id,
            employee_id,
            "Synthetic initial bank relationship"
        ))

        vendor_banks[vendor["vendor_id"]] = {
            "bank_account_id": bank_account_id,
            "token": next(
                account["token"]
                for account in bank_accounts
                if account["bank_account_id"] == bank_account_id
            )
        }

    return vendor_banks


# ==========================================
# CREATE PURCHASE ORDERS
# ==========================================

def create_purchase_orders(cursor, vendors, company_data):
    purchase_orders = {}

    for vendor in vendors:
        company_id = vendor["company_id"]
        vendor_id = vendor["vendor_id"]

        purchase_orders[vendor_id] = []

        for number in range(1, 3):
            amount = round(
                rng.uniform(3000, 30000), 2
            )

            po_number = (
                f"{SYNTHETIC_PREFIX}-PO-"
                f"{vendor_id}-{number}"
            )

            creation_date = date(2025, 1, 1) + timedelta(
                days=rng.randint(0, 650)
            )

            cursor.execute("""
                INSERT INTO purchase_orders (
                    company_id,
                    vendor_id,
                    po_number,
                    authorized_amount,
                    currency,
                    creation_date,
                    status
                )
                VALUES (%s, %s, %s, %s, 'USD', %s, 'ACTIVE')
                RETURNING purchase_order_id
            """, (
                company_id,
                vendor_id,
                po_number,
                amount,
                creation_date
            ))

            po_id = cursor.fetchone()[0]

            po = {
                "purchase_order_id": po_id,
                "company_id": company_id,
                "vendor_id": vendor_id,
                "authorized_amount": amount
            }

            purchase_orders[vendor_id].append(po)
            company_data[company_id]["purchase_orders"].append(po)

    return purchase_orders


# ==========================================
# CREATE INVOICES
# ==========================================

def create_invoices(
    cursor,
    vendors,
    purchase_orders,
    vendor_banks,
    company_data
):
    invoices = []

    invoice_number = 1

    vendors_by_company = {}

    for vendor in vendors:
        vendors_by_company.setdefault(
            vendor["company_id"], []
        ).append(vendor)

    company_ids = list(company_data)

    for company_index, company_id in enumerate(company_ids):
        company_vendors = vendors_by_company[company_id]

        invoice_count = NEW_INVOICE_COUNT // len(company_ids)

        if company_index == len(company_ids) - 1:
            invoice_count = NEW_INVOICE_COUNT - len(invoices)

        for _ in range(invoice_count):
            vendor = rng.choice(company_vendors)
            vendor_id = vendor["vendor_id"]

            vendor_pos = purchase_orders[vendor_id]
            selected_po = rng.choice(vendor_pos)

            # Occasionally use another vendor's PO
            # within the same company.
            mismatch = rng.random() < 0.05

            if mismatch:
                other_vendors = [
                    item for item in company_vendors
                    if item["vendor_id"] != vendor_id
                ]
                other_vendor = rng.choice(other_vendors)

                selected_po = rng.choice(
                    purchase_orders[other_vendor["vendor_id"]]
                )

            authorized_amount = selected_po["authorized_amount"]

            # Most invoices stay below PO amount.
            # A small percentage exceed it substantially.
            if rng.random() < 0.06:
                invoice_amount = round(
                    authorized_amount * rng.uniform(1.15, 1.8), 2
                )
            else:
                invoice_amount = round(
                    authorized_amount * rng.uniform(0.55, 0.95), 2
                )

            # Some invoices intentionally reuse a vendor invoice number.
            if rng.random() < 0.025:
                vendor_invoice_number = (
                    f"{SYNTHETIC_PREFIX}-DUP-{vendor_id}"
                )
            else:
                vendor_invoice_number = (
                    f"{SYNTHETIC_PREFIX}-INV-{invoice_number:05d}"
                )

            category_id = rng.choice(
                company_data[company_id]["categories"]
            )

            employee_id = rng.choice(
                company_data[company_id]["employees"]
            )

            bank = vendor_banks[vendor_id]

            invoice_date = date(2025, 1, 1) + timedelta(
                days=rng.randint(0, 650)
            )

            submitted_at = datetime(
                invoice_date.year,
                invoice_date.month,
                invoice_date.day,
                rng.randint(8, 17),
                rng.randint(0, 59),
                tzinfo=timezone.utc
            ) + timedelta(days=rng.randint(1, 10))

            status = rng.choices(
                [
                    "PENDING",
                    "UNDER_REVIEW",
                    "APPROVED",
                    "ON_HOLD",
                    "PAID",
                    "REJECTED"
                ],
                weights=[10, 15, 25, 10, 35, 5]
            )[0]

            cursor.execute("""
                INSERT INTO invoices (
                    company_id,
                    vendor_id,
                    vendor_invoice_number,
                    vendor_name_snapshot,
                    invoice_amount,
                    currency,
                    invoice_date,
                    submission_timestamp,
                    purchase_order_id,
                    category_id,
                    cost_code,
                    payment_terms_snapshot,
                    bank_account_id,
                    bank_account_reference_snapshot,
                    submitted_by_employee_id,
                    status
                )
                VALUES (
                    %s, %s, %s, %s, %s, 'USD', %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING invoice_id
            """, (
                company_id,
                vendor_id,
                vendor_invoice_number,
                vendor["vendor_name"],
                invoice_amount,
                invoice_date,
                submitted_at,
                selected_po["purchase_order_id"],
                category_id,
                f"SYNTH-COST-{category_id}",
                rng.choice([
                    "NET 15",
                    "NET 30",
                    "NET 45",
                    "NET 60"
                ]),
                bank["bank_account_id"],
                bank["token"],
                employee_id,
                status
            ))

            invoice_id = cursor.fetchone()[0]

            invoices.append({
                "company_id": company_id,
                "invoice_id": invoice_id,
                "submitted_at": submitted_at,
                "employee_id": employee_id
            })

            invoice_number += 1

    return invoices


# ==========================================
# CREATE SUBMISSION HISTORY
# ==========================================

def create_submission_history(cursor, invoices):
    submission_count = 0

    for invoice in invoices:
        company_id = invoice["company_id"]
        invoice_id = invoice["invoice_id"]
        submitted_at = invoice["submitted_at"]
        employee_id = invoice["employee_id"]

        resubmitted = rng.random() < 0.10

        first_status = "REJECTED" if resubmitted else "SUBMITTED"

        cursor.execute("""
            INSERT INTO invoice_submission_history (
                company_id,
                invoice_id,
                submission_number,
                submitted_at,
                submitted_by_employee_id,
                submission_status,
                rejection_reason
            )
            VALUES (%s, %s, 1, %s, %s, %s, %s)
        """, (
            company_id,
            invoice_id,
            submitted_at,
            employee_id,
            first_status,
            "Synthetic resubmission scenario" if resubmitted else None
        ))

        submission_count += 1

        if resubmitted:
            second_submission = submitted_at + timedelta(
                days=rng.randint(1, 7)
            )

            cursor.execute("""
                INSERT INTO invoice_submission_history (
                    company_id,
                    invoice_id,
                    submission_number,
                    submitted_at,
                    submitted_by_employee_id,
                    submission_status
                )
                VALUES (%s, %s, 2, %s, %s, 'RESUBMITTED')
            """, (
                company_id,
                invoice_id,
                second_submission,
                employee_id
            ))

            submission_count += 1

    return submission_count


# ==========================================
# MAIN SEED FUNCTION
# ==========================================

def seed_synthetic_data():
    connection = get_connection()

    try:
        with connection:
            with connection.cursor() as cursor:

                # Prevent accidental duplicate seeding.
                cursor.execute("""
                    SELECT COUNT(*)
                    FROM vendors
                    WHERE vendor_name LIKE %s
                """, (f"{SYNTHETIC_PREFIX}-%",))

                existing_count = cursor.fetchone()[0]

                if existing_count:
                    raise ValueError(
                        f"Found {existing_count} synthetic vendors. "
                        "Seed script already appears to have run."
                    )

                company_data = get_existing_company_data(cursor)

                if NEW_VENDOR_COUNT % len(company_data) != 0:
                    raise ValueError(
                        "Vendor count must divide evenly among companies."
                    )

                if NEW_INVOICE_COUNT % len(company_data) != 0:
                    raise ValueError(
                        "Invoice count must divide evenly among companies."
                    )

                vendors = create_vendors(cursor, company_data)

                bank_accounts = create_bank_accounts(
                    cursor, company_data
                )

                vendor_banks = create_vendor_bank_relationships(
                    cursor,
                    vendors,
                    bank_accounts,
                    company_data
                )

                purchase_orders = create_purchase_orders(
                    cursor,
                    vendors,
                    company_data
                )

                invoices = create_invoices(
                    cursor,
                    vendors,
                    purchase_orders,
                    vendor_banks,
                    company_data
                )

                submissions = create_submission_history(
                    cursor, invoices
                )

                print("\nSynthetic data inserted successfully.")
                print(f"New vendors: {len(vendors)}")
                print(f"New bank accounts: {len(bank_accounts)}")
                print(f"New purchase orders: {sum(len(v) for v in purchase_orders.values())}")
                print(f"New invoices: {len(invoices)}")
                print(f"New submission records: {submissions}")

    finally:
        connection.close()


if __name__ == "__main__":
    seed_synthetic_data()
