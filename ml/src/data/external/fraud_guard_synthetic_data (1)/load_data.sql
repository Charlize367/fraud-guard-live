-- Run from the folder containing the CSVs:  psql -d yourdb -f load_data.sql
-- WARNING: this DELETES existing rows in these tables AND any table referencing them
-- (including invoice_risk_assessments / detection_results / review_decisions if they exist).
BEGIN;
TRUNCATE TABLE companies, employees, expense_categories, vendors, vendor_name_history, bank_accounts, vendor_bank_accounts, bank_account_history, payment_terms_history, purchase_orders, purchase_order_history, employee_authorization_history, invoices, invoice_submission_history, invoice_status_history, invoice_approval_history RESTART IDENTITY CASCADE;
DROP TABLE IF EXISTS invoice_fraud_labels;
CREATE TABLE invoice_fraud_labels (invoice_id BIGINT PRIMARY KEY REFERENCES invoices(invoice_id), is_fraud SMALLINT NOT NULL, fraud_type TEXT, injected_fraud SMALLINT NOT NULL, injected_fraud_type TEXT, confounder_type TEXT);
\copy companies (company_id, company_name, created_at) FROM 'companies.csv' WITH (FORMAT csv, HEADER true)
\copy employees (employee_id, company_id, employee_name, role, department, employee_status, approval_limit, approval_currency) FROM 'employees.csv' WITH (FORMAT csv, HEADER true)
\copy expense_categories (category_id, company_id, category_name, monthly_budget, budget_currency) FROM 'expense_categories.csv' WITH (FORMAT csv, HEADER true)
\copy vendors (vendor_id, company_id, vendor_name, registration_id, relationship_start_date, vendor_status, created_at, updated_at) FROM 'vendors.csv' WITH (FORMAT csv, HEADER true)
\copy vendor_name_history (vendor_name_history_id, vendor_id, vendor_name, effective_from, effective_to, recorded_at, changed_by_employee_id, change_reason) FROM 'vendor_name_history.csv' WITH (FORMAT csv, HEADER true)
\copy bank_accounts (bank_account_id, bank_name, account_reference_token, account_last4, account_status, created_at) FROM 'bank_accounts.csv' WITH (FORMAT csv, HEADER true)
\copy vendor_bank_accounts (vendor_bank_account_id, vendor_id, bank_account_id, effective_from, effective_to, authorization_status, changed_by_employee_id, authorized_by_employee_id, change_reason) FROM 'vendor_bank_accounts.csv' WITH (FORMAT csv, HEADER true)
\copy bank_account_history (bank_account_history_id, vendor_id, old_bank_account_id, new_bank_account_id, changed_at, changed_by_employee_id, authorized_by_employee_id, authorization_status, change_reason) FROM 'bank_account_history.csv' WITH (FORMAT csv, HEADER true)
\copy payment_terms_history (payment_terms_history_id, vendor_id, previous_payment_terms, new_payment_terms, changed_at, changed_by_employee_id, authorized_by_employee_id, authorization_status, change_reason) FROM 'payment_terms_history.csv' WITH (FORMAT csv, HEADER true)
\copy purchase_orders (purchase_order_id, vendor_id, po_number, authorized_amount, currency, creation_date, status, expiration_date) FROM 'purchase_orders.csv' WITH (FORMAT csv, HEADER true)
\copy purchase_order_history (purchase_order_history_id, purchase_order_id, previous_authorized_amount, new_authorized_amount, changed_at, changed_by_employee_id, change_reason) FROM 'purchase_order_history.csv' WITH (FORMAT csv, HEADER true)
\copy employee_authorization_history (authorization_history_id, employee_id, authorization_role, approval_limit, approval_currency, effective_from, effective_to, changed_by_employee_id, authorization_status) FROM 'employee_authorization_history.csv' WITH (FORMAT csv, HEADER true)
\copy invoices (invoice_id, vendor_id, vendor_invoice_number, vendor_name_snapshot, invoice_amount, currency, invoice_date, submission_timestamp, purchase_order_id, category_id, cost_code, payment_terms_snapshot, bank_account_id, bank_account_reference_snapshot, submitted_by_employee_id, status, created_at, updated_at) FROM 'invoices.csv' WITH (FORMAT csv, HEADER true)
\copy invoice_submission_history (submission_history_id, invoice_id, submission_number, submitted_at, submitted_by_employee_id, submission_status, rejection_reason) FROM 'invoice_submission_history.csv' WITH (FORMAT csv, HEADER true)
\copy invoice_status_history (invoice_status_history_id, invoice_id, previous_status, new_status, changed_by_employee_id, changed_at, reason) FROM 'invoice_status_history.csv' WITH (FORMAT csv, HEADER true)
\copy invoice_approval_history (approval_history_id, invoice_id, approver_id, approval_status, approved_at, comments) FROM 'invoice_approval_history.csv' WITH (FORMAT csv, HEADER true)
\copy invoice_fraud_labels (invoice_id, is_fraud, fraud_type, injected_fraud, injected_fraud_type, confounder_type) FROM 'invoice_fraud_labels.csv' WITH (FORMAT csv, HEADER true)
SELECT setval(pg_get_serial_sequence('companies','company_id'), (SELECT MAX(company_id) FROM companies));
SELECT setval(pg_get_serial_sequence('employees','employee_id'), (SELECT MAX(employee_id) FROM employees));
SELECT setval(pg_get_serial_sequence('expense_categories','category_id'), (SELECT MAX(category_id) FROM expense_categories));
SELECT setval(pg_get_serial_sequence('vendors','vendor_id'), (SELECT MAX(vendor_id) FROM vendors));
SELECT setval(pg_get_serial_sequence('vendor_name_history','vendor_name_history_id'), (SELECT MAX(vendor_name_history_id) FROM vendor_name_history));
SELECT setval(pg_get_serial_sequence('bank_accounts','bank_account_id'), (SELECT MAX(bank_account_id) FROM bank_accounts));
SELECT setval(pg_get_serial_sequence('vendor_bank_accounts','vendor_bank_account_id'), (SELECT MAX(vendor_bank_account_id) FROM vendor_bank_accounts));
SELECT setval(pg_get_serial_sequence('bank_account_history','bank_account_history_id'), (SELECT MAX(bank_account_history_id) FROM bank_account_history));
SELECT setval(pg_get_serial_sequence('payment_terms_history','payment_terms_history_id'), (SELECT MAX(payment_terms_history_id) FROM payment_terms_history));
SELECT setval(pg_get_serial_sequence('purchase_orders','purchase_order_id'), (SELECT MAX(purchase_order_id) FROM purchase_orders));
SELECT setval(pg_get_serial_sequence('purchase_order_history','purchase_order_history_id'), (SELECT MAX(purchase_order_history_id) FROM purchase_order_history));
SELECT setval(pg_get_serial_sequence('employee_authorization_history','authorization_history_id'), (SELECT MAX(authorization_history_id) FROM employee_authorization_history));
SELECT setval(pg_get_serial_sequence('invoices','invoice_id'), (SELECT MAX(invoice_id) FROM invoices));
SELECT setval(pg_get_serial_sequence('invoice_submission_history','submission_history_id'), (SELECT MAX(submission_history_id) FROM invoice_submission_history));
SELECT setval(pg_get_serial_sequence('invoice_status_history','invoice_status_history_id'), (SELECT MAX(invoice_status_history_id) FROM invoice_status_history));
SELECT setval(pg_get_serial_sequence('invoice_approval_history','approval_history_id'), (SELECT MAX(approval_history_id) FROM invoice_approval_history));
COMMIT;
