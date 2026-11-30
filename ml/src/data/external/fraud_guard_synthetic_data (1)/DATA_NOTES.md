# Data notes (synthetic - modelled on common AP fraud typologies)
Labels (invoice_fraud_labels.csv)
- is_fraud / fraud_type : OBSERVED label. Use for training/eval. Fraud is discovered slowly, so recent
  invoices are under-labelled; ~25% of injected fraud is never discovered; ~0.05% of legit invoices carry a
  false-positive label. Split by time and be careful with the most recent ~90 days.
- injected_fraud / injected_fraud_type : ground truth. Analysis only - NEVER a feature.
- confounder_type : legitimate look-alikes (honest bank change, recurring fixed amounts, partial billing, ...).
Do not use as features (post-hoc outcomes): invoices.status, invoice_approval_history, vendors.vendor_status.
Not modelled: credit notes, line items, tax, multi-currency.
