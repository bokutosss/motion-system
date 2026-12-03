import csv
import os
from collections import Counter

import numpy as np

from .constants import FEATURE_COUNT, FSL_ALPHABET


def _dataset_header():
    return ["label"] + [f"f{index}" for index in range(FEATURE_COUNT)]


def save_example(path, label, features):
    features = np.asarray(features, dtype=np.float32)
    if label not in FSL_ALPHABET:
        raise ValueError(f"Unknown FSL alphabet letter: {label}")
    if features.shape != (FEATURE_COUNT,):
        raise ValueError(f"Expected {FEATURE_COUNT} features, got {features.size}")
    file_exists = os.path.exists(path) and os.path.getsize(path) > 0
    with open(path, "a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        if not file_exists:
            writer.writerow(_dataset_header())
        writer.writerow([label] + [f"{value:.7f}" for value in features])


def load_dataset(path):
    if not os.path.exists(path):
        raise SystemExit(
            f"Training data not found: {path}. Capture examples with "
            "'python m.py --collect LABEL' first."
        )

    features, labels = [], []
    with open(path, newline="", encoding="utf-8") as file:
        reader = csv.reader(file)
        header = next(reader, None)
        if header != _dataset_header():
            raise SystemExit(f"Invalid dataset format in {path}")
        for line_number, row in enumerate(reader, start=2):
            if len(row) != FEATURE_COUNT + 1:
                raise SystemExit(
                    f"Invalid sample at {path}:{line_number}: "
                    f"expected {FEATURE_COUNT + 1} columns"
                )
            try:
                labels.append(row[0].strip())
                features.append([float(value) for value in row[1:]])
            except ValueError as exc:
                raise SystemExit(
                    f"Invalid numeric landmark at {path}:{line_number}"
                ) from exc
            if not labels[-1]:
                raise SystemExit(f"Empty label at {path}:{line_number}")
            if labels[-1] not in FSL_ALPHABET:
                raise SystemExit(
                    f"Invalid FSL letter at {path}:{line_number}: {labels[-1]}"
                )
            if not np.isfinite(features[-1]).all():
                raise SystemExit(
                    f"Non-finite landmark at {path}:{line_number}"
                )

    if not features:
        raise SystemExit(f"No training examples found in {path}")
    return np.asarray(features, dtype=np.float32), np.asarray(labels)


def label_counts(labels):
    return Counter(labels)
