
# 1. Imports
import os
import pandas as pd

from ml.src.models.classification.logistic_regression import (
    run_logistic_regression_pipeline
)

from ml.src.models.classification.decision_tree import (
    run_decision_tree_pipeline
)

from ml.src.models.anomaly_detection.kmeans import (
    run_kmeans_pipeline
)


# 2. Output directory
OUTPUT_DIR = "ml/reports"


# 3. Extract classification metrics
def extract_classification_metrics(model_name, results):

    evaluation = results["evaluation"]

    return {
        "model": model_name,
        "accuracy": evaluation["accuracy"],
        "precision": evaluation["precision"],
        "recall": evaluation["recall"],
        "f1_score": evaluation["f1_score"]
    }


# 4. Extract K-Means metrics
def extract_kmeans_metrics(results):

    return {
        "model": "K-Means",
        "total_invoices": results["total_invoices"],
        "total_clusters": results["total_clusters"],
        "total_anomalies": results["total_anomalies"],
        "anomaly_percentage": results["anomaly_percentage"]
    }


# 5. Run all models
def run_all_models():

    print("\n" + "=" * 50)
    print("FRAUD GUARD LIVE - MODEL COMPARISON")
    print("=" * 50)

    print("\nRunning Logistic Regression...")
    logistic_results = run_logistic_regression_pipeline()

    print("\nRunning Decision Tree...")
    decision_tree_results = run_decision_tree_pipeline()

    print("\nRunning K-Means...")
    kmeans_results = run_kmeans_pipeline()

    return {
        "logistic_regression": logistic_results,
        "decision_tree": decision_tree_results,
        "kmeans": kmeans_results
    }


# 6. Build classification comparison
def build_classification_comparison(results):

    comparison = [
        extract_classification_metrics(
            "Logistic Regression",
            results["logistic_regression"]
        ),
        extract_classification_metrics(
            "Decision Tree",
            results["decision_tree"]
        )
    ]

    return pd.DataFrame(comparison)


# 7. Build K-Means report
def build_kmeans_report(results):

    metrics = extract_kmeans_metrics(results["kmeans"])

    return pd.DataFrame([metrics])


# 8. Save reports
def save_reports(classification_df, kmeans_df):

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    classification_path = os.path.join(
        OUTPUT_DIR,
        "classification_comparison.csv"
    )

    kmeans_path = os.path.join(
        OUTPUT_DIR,
        "kmeans_anomaly_report.csv"
    )

    classification_df.to_csv(
        classification_path,
        index=False
    )

    kmeans_df.to_csv(
        kmeans_path,
        index=False
    )

    print("\nReports saved:")
    print(classification_path)
    print(kmeans_path)


# 9. Display results
def display_results(classification_df, kmeans_df):

    print("\n" + "=" * 50)
    print("CLASSIFICATION MODEL COMPARISON")
    print("=" * 50)

    print(
        classification_df.to_string(index=False)
    )

    print("\n" + "=" * 50)
    print("K-MEANS ANOMALY DETECTION RESULTS")
    print("=" * 50)

    print(
        kmeans_df.to_string(index=False)
    )


# 10. Main pipeline
def run_comparison_pipeline():

    # Run all three models
    results = run_all_models()

    # Build reports
    classification_df = build_classification_comparison(
        results
    )

    kmeans_df = build_kmeans_report(results)

    # Display results
    display_results(
        classification_df,
        kmeans_df
    )

    # Save reports
    save_reports(
        classification_df,
        kmeans_df
    )

    return {
        "classification_comparison": classification_df,
        "kmeans_report": kmeans_df,
        "model_results": results
    }


if __name__ == "__main__":
    comparison_results = run_comparison_pipeline()
