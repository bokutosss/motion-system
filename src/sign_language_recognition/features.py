import numpy as np

from .constants import (
    FEATURE_COUNT,
    FRAME_FEATURE_COUNT,
    LANDMARK_COUNT,
    POSE_FEATURE_COUNT,
    RAW_FRAME_FEATURE_COUNT,
    SEQUENCE_LENGTH,
)


def extract_frame_features(hand_landmarks):
    """Return normalized hand pose plus wrist position and hand scale."""
    points = np.array(
        [[point.x, point.y, point.z] for point in hand_landmarks.landmark],
        dtype=np.float32,
    )
    if points.shape != (LANDMARK_COUNT, 3):
        raise ValueError(
            f"Expected {LANDMARK_COUNT} hand landmarks, got {len(points)}"
        )

    wrist = points[0, :2].copy()
    points -= points[0]
    scale = float(np.linalg.norm(points[:, :2], axis=1).max())
    if scale < 1e-6:
        raise ValueError("Hand landmarks have no measurable size")
    points /= scale
    return np.concatenate((points.reshape(POSE_FEATURE_COUNT), wrist, [scale]))


def encode_sequence(frame_features):
    """Encode a hand clip while preserving motion relative to its starting pose."""
    frames = np.asarray(frame_features, dtype=np.float32)
    if frames.ndim != 2 or frames.shape[1] != RAW_FRAME_FEATURE_COUNT:
        raise ValueError(
            f"Expected frames with {RAW_FRAME_FEATURE_COUNT} features each"
        )
    if len(frames) == 0:
        raise ValueError("Cannot encode an empty hand sequence")

    sample_points = np.linspace(0, len(frames) - 1, SEQUENCE_LENGTH)
    source_points = np.arange(len(frames))
    resampled = np.stack(
        [
            np.interp(sample_points, source_points, frames[:, index])
            for index in range(RAW_FRAME_FEATURE_COUNT)
        ],
        axis=1,
    )

    wrist_positions = resampled[:, POSE_FEATURE_COUNT:POSE_FEATURE_COUNT + 2]
    scale = float(np.median(resampled[:, POSE_FEATURE_COUNT + 2]))
    if scale < 1e-6:
        raise ValueError("Hand sequence has no measurable size")
    motion = (wrist_positions - wrist_positions[0]) / scale
    encoded = np.concatenate((resampled[:, :POSE_FEATURE_COUNT], motion), axis=1)
    if encoded.shape != (SEQUENCE_LENGTH, FRAME_FEATURE_COUNT):
        raise ValueError("Unexpected encoded hand-sequence shape")
    return encoded.reshape(FEATURE_COUNT)
