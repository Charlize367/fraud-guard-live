CREATE TABLE invoice_fraud_investigations (
    investigation_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_id BIGINT NOT NULL,
    invoice_id BIGINT NOT NULL,
    investigator_employee_id BIGINT NOT NULL,

    investigation_status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
    fraud_outcome VARCHAR(30),
    investigation_reason TEXT NOT NULL,
    investigation_notes TEXT,

    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    investigated_at TIMESTAMPTZ,

    CONSTRAINT fk_investigation_invoice
        FOREIGN KEY (company_id, invoice_id)
        REFERENCES invoices(company_id, invoice_id),

    CONSTRAINT fk_investigation_employee
        FOREIGN KEY (company_id, investigator_employee_id)
        REFERENCES employees(company_id, employee_id),

    CONSTRAINT chk_investigation_status
        CHECK (investigation_status IN ('OPEN', 'COMPLETED')),

    CONSTRAINT chk_investigation_outcome
        CHECK (fraud_outcome IS NULL OR fraud_outcome IN (
            'CONFIRMED_FRAUD', 'LEGITIMATE', 'INCONCLUSIVE'
        )),

    CONSTRAINT chk_investigation_completion
        CHECK (
            (investigation_status = 'OPEN'
                AND fraud_outcome IS NULL
                AND investigated_at IS NULL)
            OR
            (investigation_status = 'COMPLETED'
                AND fraud_outcome IS NOT NULL
                AND investigated_at IS NOT NULL)
        )
);

CREATE INDEX idx_fraud_investigations_invoice
    ON invoice_fraud_investigations(company_id, invoice_id);

CREATE INDEX idx_fraud_investigations_outcome
    ON invoice_fraud_investigations(fraud_outcome);

CREATE UNIQUE INDEX uq_one_open_investigation_per_invoice
    ON invoice_fraud_investigations(company_id, invoice_id)
    WHERE investigation_status = 'OPEN';