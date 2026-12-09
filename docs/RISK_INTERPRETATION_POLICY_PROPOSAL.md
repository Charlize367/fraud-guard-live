# Proposed Invoice Risk Interpretation Policy

Status: proposal; not implemented as an automatic fraud decision.

The existing project does not define approved risk thresholds.

## Interpretation

- `risk_score` in `InvoiceEvaluationResponse` represents the Logistic Regression fraud probability only.
- K-Means uses its saved cluster-specific centroid-distance threshold; it is not a probability.
- Decision Tree supplies a separate fraud probability and predicted class when available.
- The three model outputs must not be averaged or combined into an invented score.
- `requires_human_review` remains `true`.
- Human reviewers make the final approve, reject, escalate, or request-information decision.

## Proposed future policy (requires governance approval)

Before production use, the project should approve and version:

1. Whether to use a calibrated probability threshold for Logistic Regression.
2. Separate handling for K-Means anomaly flags.
3. Separate handling for Decision Tree predictions.
4. Any optional `LOW` / `MEDIUM` / `HIGH` mapping.
5. Calibration, threshold testing, and periodic reassessment procedures.

No proposed threshold is currently active.
