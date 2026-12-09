"""Run inference with the saved Fraud Guard Live model registry."""

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from ml.src.models.registry import ModelBundle, ModelRegistry


class PredictionInputError(ValueError):
    """Raised when invoice features cannot be used for model inference."""


def prepare_features(features: pd.DataFrame, bundle: ModelBundle) -> pd.DataFrame:
    "00""Select, order, and numerically normalize features for one model."""
    if not isinstance(features, pd.DataFrame):
        raise PredictionInputError("features must be a pandas DataFrame")
    if features.empty:
        raise PredictionInputError("features contains no invoice rows")

    missing = [name for name in bundle.feature_names if name not in features.columns]
    if missing:
        raise PredictionInputError(
            f"Missing required features: {', '.join(missing)}"
        )

    selected = features.loc[:, list(bundle.feature_names)].copy()
    for column_name in selected.columns:
        selected[column_name] = pd.to_numeric(
            selected[column_name],
            errors="coerce",
        )

    return selected.replace([np.inf, -np.inf], np.nan)


def apply_preprocessing(bundle: ModelBundle, frame: pd.DataFrame):
    """Use saved imputer and optional scaler; never fit preprocessing objects."""
    transformed = bundle.imputer.transform(frame)
    if bundle.scaler is not None:
        transformed = bundle.scaler.transform(transformed)
    return transformed


def predict_classification(
    bundle: ModelBundle,
    features: pd.DataFrame,
) -> dict[str, list[Any]]:
    """Return the predicted class and fraud probability from a classifier."""
    prepared = prepare_features(features, bundle)
    transformed = apply_preprocessing(bundle, prepared)

    predicted = bundle.estimator.predict(transformed)
    probabilities = None

    if hasattr(bundle.estimator, "predict_proba"):
        classes = list(getattr(bundle.estimator, "classes_", []))
        if 1 not in classes:
            raise PredictionInputError(
                "Estimator does not contain fraud class 1 in classes_"
            )
        fraud_column = classes.index(1)
        probabilities = bundle.estimator.predict_proba(transformed)[:, fraud_column]

    return {
        "predicted_class": [int(value) for value in predicted],
        "fraud_probability": (
            [float(value) for value in probabilities]
            if probabilities is not None
            else [None] * len(prepared)
        ),
    }


def predict_kmeans(
    bundle: ModelBundle,
    features: pd.DataFrame,
) -> dict[str, list[Any]]:
    """Return K-Means cluster assignments, centroid distances, and saved flags."""
    prepared = prepare_features(features, bundle)
    transformed = apply_preprocessing(bundle, prepared)

    clusters = bundle.estimator.predict(transformed)
    cluster_distances = bundle.estimator.transform(transformed)
    distances = cluster_distances[
        np.arange(len(clusters)),
        clusters,
    ]

    thresholds = bundle.metadata.get("cluster_thresholds")
    if not isinstance(thresholds, Mapping) or not thresholds:
        raise PredictionInputError(
            "Saved K-Means cluster_thresholds metadata is missing or invalid"
        )

    threshold_values = []
    anomaly_flags = []

    for cluster, distance in zip(clusters, distances):
        cluster_number = int(cluster)
        if cluster_number not in thresholds:
            raise PredictionInputError(
                f"Missing saved anomaly threshold for K-Means cluster {cluster_number}"
            )

        threshold = float(thresholds[cluster_number])
        threshold_values.append(threshold)
        anomaly_flags.append(bool(float(distance) > threshold))

    return {
        "cluster": [int(value) for value in clusters],
        "anomaly_distance": [float(value) for value in distances],
        "anomaly_threshold": threshold_values,
        "is_anomaly": anomaly_flags,
    }


def predict_all(
    features: pd.DataFrame,
    registry: ModelRegistry,
) -> dict[str, dict[str, list[Any]]]:
    """Run all three saved models and keep their prediction outputs separate."""
    if not isinstance(features, pd.DataFrame):
        raise PredictionInputError("features must be a pandas DataFrame")

    return {
        "kmeans": predict_kmeans(registry.kmeans, features),
        "logistic_regression": predict_classification(
            registry.logistic_regression,
            features,
        ),
        "decision_tree": predict_classification(
            registry.decision_tree,
            features,
        ),
    }
