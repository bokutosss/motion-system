from pathlib import Path

import numpy as np

from .constants import (
    DATA_VERSION,
    FEATURE_COUNT,
    FSL_ALPHABET,
    PUBLIC_FEATURES_PATH,
)
from .dataset import label_counts, load_dataset


def train_model(dataset_path, model_path, joblib, classifier_type,
                public_features_path=PUBLIC_FEATURES_PATH):
    features, labels = load_dataset(dataset_path)
    if Path(public_features_path).is_file():
        with np.load(public_features_path) as public_data:
            public_features = public_data["features"]
            public_labels = public_data["labels"].astype(str)
        if (public_features.ndim != 2 or
                public_features.shape[1] != FEATURE_COUNT):
            raise SystemExit(
                f"Invalid public feature shape in {public_features_path}"
            )
        if (public_labels.ndim != 1 or
                len(public_labels) != len(public_features)):
            raise SystemExit(
                f"Invalid public labels in {public_features_path}"
            )
        if not np.isfinite(public_features).all():
            raise SystemExit(
                f"Non-finite public feature in {public_features_path}"
            )
        invalid_labels = sorted(set(public_labels) - set(FSL_ALPHABET))
        if invalid_labels:
            raise SystemExit(
                f"Unexpected public labels in {public_features_path}: "
                + ", ".join(invalid_labels)
            )
        features = np.concatenate((features, public_features))
        labels = np.concatenate((labels, public_labels))

    counts = label_counts(labels)
    missing = sorted(set(FSL_ALPHABET) - set(counts))
    if missing:
        raise SystemExit(
            "Training requires samples for all FSL A-Z letters. Missing: "
            + ", ".join(missing)
        )
    unexpected = sorted(set(counts) - set(FSL_ALPHABET))
    if unexpected:
        raise SystemExit("Unexpected labels in training data: "
                         + ", ".join(unexpected))
    if any(count < 2 for count in counts.values()):
        raise SystemExit("Capture at least two examples for every letter.")

    classifier = classifier_type(
        n_estimators=200,
        class_weight="balanced",
        random_state=42,
    )
    classifier.fit(features, labels)
    joblib.dump(
        {
            "version": DATA_VERSION,
            "feature_count": FEATURE_COUNT,
            "classifier": classifier,
        },
        model_path,
    )
    print(f"[train] saved {len(labels)} samples across {len(counts)} labels "
          f"to {model_path}")
    for label, count in sorted(counts.items()):
        print(f"[train] {label}: {count} samples")


def load_model(path, joblib):
    model_data = joblib.load(path)
    if (model_data.get("version") != DATA_VERSION or
            model_data.get("feature_count") != FEATURE_COUNT):
        raise SystemExit(f"Incompatible model file: {path}")
    return model_data["classifier"]
