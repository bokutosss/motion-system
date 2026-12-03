import argparse
import tempfile
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

import cv2
import joblib
import mediapipe as mp
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupShuffleSplit

from sign_language_recognition.constants import (
    DATA_PATH,
    FSL_ALPHABET,
    GUIDE_IMAGES_PATH,
    MODEL_PATH,
    PUBLIC_FEATURES_PATH,
    SEQUENCE_LENGTH,
)
from sign_language_recognition.dataset import load_dataset
from sign_language_recognition.features import encode_sequence, extract_frame_features
from sign_language_recognition.model import train_model


ROOT = Path(__file__).resolve().parents[1]
DATASET_URL = (
    "https://www.kaggle.com/api/v1/datasets/download/"
    "japorton/fsl-dataset?datasetVersionNumber=1"
)


def _select_images(archive, max_per_letter):
    by_letter = {letter: {} for letter in FSL_ALPHABET}
    for name in archive.namelist():
        path = PurePosixPath(name)
        if (len(path.parts) != 3 or path.parts[0] != "Collated"
                or path.parts[1] not in by_letter
                or path.suffix.lower() not in {".jpg", ".jpeg", ".png"}):
            continue
        letter = path.parts[1]
        group = path.stem.split("_jpg.rf.")[0]
        current = by_letter[letter].get(group)
        if (current is None or
                ("_jpg.rf." in PurePosixPath(current).stem
                 and "_jpg.rf." not in path.stem)):
            by_letter[letter][group] = name

    selected = {}
    for letter, groups in by_letter.items():
        group_names = sorted(groups)
        if len(group_names) > max_per_letter:
            indexes = np.linspace(
                0, len(group_names) - 1, max_per_letter, dtype=int
            )
            group_names = [group_names[index] for index in indexes]
        selected[letter] = [
            (groups[group], f"{letter}/{group}") for group in group_names
        ]
    return selected


def _extract_public_features(archive_path, max_per_letter):
    features = []
    labels = []
    groups = []
    missed = Counter()
    with zipfile.ZipFile(archive_path) as archive:
        selected = _select_images(archive, max_per_letter)
        hands = mp.solutions.hands.Hands(
            static_image_mode=True,
            max_num_hands=1,
            min_detection_confidence=0.5,
        )
        try:
            for letter in FSL_ALPHABET:
                before = len(features)
                for name, group in selected[letter]:
                    image_bytes = np.frombuffer(archive.read(name), dtype=np.uint8)
                    frame = cv2.imdecode(image_bytes, cv2.IMREAD_COLOR)
                    if frame is None:
                        missed["invalid_image"] += 1
                        continue
                    result = hands.process(
                        cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    )
                    if not result.multi_hand_landmarks:
                        missed[f"no_hand_{letter}"] += 1
                        continue
                    frame_features = extract_frame_features(
                        result.multi_hand_landmarks[0]
                    )
                    static_sequence = np.repeat(
                        frame_features[np.newaxis, :],
                        SEQUENCE_LENGTH,
                        axis=0,
                    )
                    features.append(encode_sequence(static_sequence))
                    labels.append(letter)
                    groups.append(group)
                print(
                    f"[public] {letter}: {len(features) - before} "
                    "usable images"
                )
        finally:
            hands.close()

    counts = Counter(labels)
    missing = [letter for letter in FSL_ALPHABET if counts[letter] < 2]
    if missing:
        raise RuntimeError(
            "Too few usable public images for: " + ", ".join(missing)
        )
    print(f"[public] skipped images: {dict(missed)}")
    return (
        np.asarray(features, dtype=np.float32),
        np.asarray(labels),
        np.asarray(groups),
    )


def _extract_guide_images(archive_path, destination):
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        selected = _select_images(archive, max_per_letter=450)
        for letter in FSL_ALPHABET:
            candidates = selected[letter]
            if not candidates:
                raise RuntimeError(
                    f"No public guide image is available for {letter}"
                )
            name = candidates[len(candidates) // 2][0]
            image = cv2.imdecode(
                np.frombuffer(archive.read(name), dtype=np.uint8),
                cv2.IMREAD_COLOR,
            )
            if image is None:
                raise RuntimeError(f"Could not decode guide image: {name}")
            success, encoded = cv2.imencode(
                ".jpg",
                image,
                [cv2.IMWRITE_JPEG_QUALITY, 88],
            )
            if not success:
                raise RuntimeError(f"Could not encode guide image: {name}")
            (destination / f"{letter}.jpg").write_bytes(encoded.tobytes())


def _validate(features, labels, groups):
    train_indexes, test_indexes = next(
        GroupShuffleSplit(
            n_splits=1, test_size=0.2, random_state=42
        ).split(features, labels, groups)
    )
    classifier = RandomForestClassifier(
        n_estimators=100,
        class_weight="balanced",
        random_state=42,
        n_jobs=-1,
    )
    classifier.fit(features[train_indexes], labels[train_indexes])
    probabilities = classifier.predict_proba(features[test_indexes])
    predictions = classifier.classes_[np.argmax(probabilities, axis=1)]
    confidence = probabilities.max(axis=1)
    accuracy = float(np.mean(predictions == labels[test_indexes]))
    print(f"[validation] held-out accuracy: {accuracy:.1%}")
    for threshold in (0.65, 0.5, 0.4, 0.3):
        accepted = confidence >= threshold
        coverage = float(np.mean(accepted))
        accepted_accuracy = (
            float(np.mean(
                predictions[accepted] == labels[test_indexes][accepted]
            ))
            if accepted.any()
            else 0.0
        )
        print(
            f"[validation] at {threshold:.0%} confidence: "
            f"{coverage:.1%} coverage, "
            f"{accepted_accuracy:.1%} accepted accuracy"
        )


def main():
    parser = argparse.ArgumentParser(
        description="Build a local FSL alphabet model from the public CC0 dataset"
    )
    parser.add_argument("--archive", type=Path,
                        help="use a downloaded Kaggle zip instead of downloading")
    parser.add_argument("--max-per-letter", type=int, default=200,
                        help="number of distinct source images per letter")
    parser.add_argument("--data", type=Path, default=ROOT / DATA_PATH,
                        help="personal landmark samples CSV")
    parser.add_argument("--features", type=Path,
                        default=ROOT / PUBLIC_FEATURES_PATH,
                        help="output cache for public landmark features")
    parser.add_argument("--guide-images", type=Path,
                        default=ROOT / GUIDE_IMAGES_PATH,
                        help="output directory for public alphabet guide images")
    parser.add_argument("--model", type=Path, default=ROOT / MODEL_PATH,
                        help="output model path")
    args = parser.parse_args()
    if args.max_per_letter < 1:
        parser.error("--max-per-letter must be positive")

    with tempfile.TemporaryDirectory(prefix="fsl-public-") as directory:
        archive_path = args.archive
        if archive_path is None:
            archive_path = Path(directory) / "fsl-dataset.zip"
            print("[public] downloading the Kaggle FSL dataset")
            urllib.request.urlretrieve(DATASET_URL, archive_path)
        if not archive_path.is_file():
            parser.error(f"Dataset archive not found: {archive_path}")

        features, labels, groups = _extract_public_features(
            archive_path, args.max_per_letter
        )
        _extract_guide_images(archive_path, args.guide_images)
        args.features.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            args.features,
            features=features,
            labels=labels,
        )
        _validate(features, labels, groups)

    train_model(
        str(args.data),
        str(args.model),
        joblib,
        RandomForestClassifier,
        str(args.features),
    )


if __name__ == "__main__":
    main()
