"""Train and save the three Fraud Guard Live model artifacts."""

from pathlib import Path

import joblib

from ml.src.models.anomaly_detection import kmeans
from ml.src.models.classification import decision_tree, logistic_regression


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ARTIFACT_DIR = PROJECT_ROOT / "ml" / "artifacts"


def train_kmeans_artifact() -> dict:
    """Run the existing K-Means pipeline and build its saved artifact bundle."""
    evaluation = kmeans.run_evaluation(show_visualizations=False)
    estimator = kmeans.train_final_model(evaluation)

    assigned = kmeans.assign_invoices(evaluation, estimator)
    assigned = kmeans.calculate_centroid_distances(
        evaluation,
        estimator,
        assigned,
    )

    return {
        "estimator": estimator,
        "imputer": evaluation["imputer"],
        "scaler": evaluation["scaler"],
        "feature_names": list(kmeans.KMEANS_FEATURES),
        "cluster_thresholds": kmeans.calculate_cluster_thresholds(assigned),
        "anomaly_quantile": 0.95,
        "anomaly_method": "distance_from_assigned_centroid",
    }


def train_logistic_regression_artifact() -> dict:
    """Run the existing Logistic Regression pipeline and build its artifact bundle."""
    result = logistic_regression.run_logistic_regression_pipeline(
        show_visualizations=False
    )
    return {
        "estimator": result["model"],
        "imputer": result["imputer"],
        "scaler": result["scaler"],
        "feature_names": result["feature_names"],
    }


def train_decision_tree_artifact() -> dict:
    """Run the existing Decision Tree pipeline and build its artifact bundle."""
    result = decision_tree.run_decision_tree_pipeline(show_visualizations=False)
    return {
        "estimator": result["model"],
        "imputer": result["imputer"],
        "scaler": None,
        "feature_names": result["feature_names"],
    }


def train_all_models(base_artifact_dir: str | Path | None = None) -> dict[str, Path]:
    """Train all three models and save one joblib bundle for each model."""
    artifact_dir = (
        Path(base_artifact_dir).expanduser().resolve()
        if base_artifact_dir is not None
        else DEFAULT_ARTIFACT_DIR
    )

    bundles = {
        "kmeans": train_kmeans_artifact(),
        "logistic_regression": train_logistic_regression_artifact(),
        "decision_tree": train_decision_tree_artifact(),
    }

    saved_paths = {}
    for model_name, bundle in bundles.items():
        model_directory = artifact_dir / model_name
        model_directory.mkdir(parents=True, exist_ok=True)

        artifact_path = model_directory / "model.joblib"
        joblib.dump(bundle, artifact_path)
        saved_paths[model_name] = artifact_path

    return saved_paths


if __name__ == "__main__":
    for model_name, artifact_path in train_all_models().items():
        print(f"{model_name}: {artifact_path}")
