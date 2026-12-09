"""Load and cache the three saved model artifacts for serving."""

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import joblib


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ARTIFACT_DIR = PROJECT_ROOT / "ml" / "artifacts"


class ModelArtifactError(RuntimeError):
    """Raised when a model artifact is missing or invalid."""


@dataclass(frozen=True)
class ModelBundle:
    """A fitted estimator and the preprocessing objects needed at inference time."""

    estimator: object
    imputer: object
    scaler: object
    feature_names: tuple[str, ...]
    metadata: dict


@dataclass(frozen=True)
class ModelRegistry:
    """The three serving models with names that match their prediction roles."""

    kmeans: ModelBundle
    logistic_regression: ModelBundle
    decision_tree: ModelBundle


_cached_registry: ModelRegistry | None = None
_cached_directory: Path | None = None


def load_bundle(artifact_dir: Path, model_name: str) -> ModelBundle:
    """Load one joblib artifact and validate fields used during prediction."""
    artifact_path = artifact_dir / model_name / "model.joblib"
    if not artifact_path.is_file():
        raise ModelArtifactError(
            f"Missing {model_name} artifact: {artifact_path}. Train models first."
        )

    try:
        payload = joblib.load(artifact_path)
    except Exception as exc:
        raise ModelArtifactError(
            f"Could not load {model_name} artifact from {artifact_path}: {exc}"
        ) from exc

    if not isinstance(payload, Mapping):
        raise ModelArtifactError(
            f"Invalid {model_name} artifact: expected a mapping"
        )

    required_keys = {"estimator", "imputer", "feature_names"}
    missing_keys = required_keys.difference(payload)
    if missing_keys:
        raise ModelArtifactError(
            f"Invalid {model_name} artifact; missing: "
            f"{', '.join(sorted(missing_keys))}"
        )

    feature_names = tuple(payload["feature_names"])
    if not feature_names:
        raise ModelArtifactError(
            f"Invalid {model_name} artifact: feature_names is empty"
        )

    metadata = {
        key: value
        for key, value in payload.items()
        if key not in {"estimator", "imputer", "scaler", "feature_names"}
    }

    return ModelBundle(
        estimator=payload["estimator"],
        imputer=payload["imputer"],
        scaler=payload.get("scaler"),
        feature_names=feature_names,
        metadata=metadata,
    )


def load_models(base_artifact_dir: str | Path | None = None) -> ModelRegistry:
    """Load and validate all three model bundles."""
    artifact_dir = (
        Path(base_artifact_dir).expanduser().resolve()
        if base_artifact_dir is not None
        else DEFAULT_ARTIFACT_DIR
    )

    kmeans = load_bundle(artifact_dir, "kmeans")
    thresholds = kmeans.metadata.get("cluster_thresholds")
    if not isinstance(thresholds, Mapping) or not thresholds:
        raise ModelArtifactError(
            "Invalid kmeans artifact: cluster_thresholds must be a non-empty mapping"
        )
    if kmeans.imputer is None or kmeans.scaler is None:
        raise ModelArtifactError(
            "Invalid kmeans artifact: imputer and scaler are required"
        )

    logistic = load_bundle(artifact_dir, "logistic_regression")
    if logistic.imputer is None or logistic.scaler is None:
        raise ModelArtifactError(
            "Invalid logistic_regression artifact: imputer and scaler are required"
        )

    decision_tree = load_bundle(artifact_dir, "decision_tree")

    return ModelRegistry(
        kmeans=kmeans,
        logistic_regression=logistic,
        decision_tree=decision_tree,
    )


def get_model_registry(
    base_artifact_dir: str | Path | None = None,
) -> ModelRegistry:
    """Load artifacts once per artifact directory and reuse the cached registry."""
    global _cached_registry, _cached_directory

    artifact_dir = (
        Path(base_artifact_dir).expanduser().resolve()
        if base_artifact_dir is not None
        else DEFAULT_ARTIFACT_DIR
    )

    if _cached_registry is None or _cached_directory != artifact_dir:
        _cached_registry = load_models(artifact_dir)
        _cached_directory = artifact_dir

    return _cached_registry
