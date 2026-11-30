SELECT COUNT(*) AS total FROM invoice_fraud_investigations;

SELECT fraud_outcome, COUNT(*)
FROM invoice_fraud_investigations
GROUP BY fraud_outcome ORDER BY fraud_outcome;

SELECT company_id, invoice_id, COUNT(*)
FROM invoice_fraud_investigations
GROUP BY company_id, invoice_id HAVING COUNT(*) > 1;

SELECT f.investigation_id
FROM invoice_fraud_investigations f
LEFT JOIN invoices i ON i.company_id = f.company_id AND i.invoice_id = f.invoice_id
WHERE i.invoice_id IS NULL;

SELECT f.investigation_id
FROM invoice_fraud_investigations f
LEFT JOIN employees e ON e.company_id = f.company_id AND e.employee_id = f.investigator_employee_id
WHERE e.employee_id IS NULL;

SELECT investigation_id
FROM invoice_fraud_investigations
WHERE investigated_at < started_at;

SELECT f.investigation_id
FROM invoice_fraud_investigations f
WHERE f.investigator_employee_id IN (
        SELECT submitted_by_employee_id FROM invoices i
        WHERE i.company_id = f.company_id AND i.invoice_id = f.invoice_id)
   OR EXISTS (
        SELECT 1 FROM invoice_submission_history s
        WHERE s.company_id = f.company_id AND s.invoice_id = f.invoice_id
          AND s.submitted_by_employee_id = f.investigator_employee_id)
   OR EXISTS (
        SELECT 1 FROM invoice_approval_history a
        WHERE a.company_id = f.company_id AND a.invoice_id = f.invoice_id
          AND a.approver_id = f.investigator_employee_id);
