import pickle
from pathlib import Path

import numpy as np

from utils.feature_extraction import FEATURE_COUNT, normalize_hand_features


TEMPORAL_MODEL_FORMAT = "signtalk-temporal-svm-v1"
TEMPORAL_FEATURE_SCHEMA = "face-center-hand-shape-relative-wrists-and-motion-v1"
TEMPORAL_FRAME_FEATURE_COUNT = FEATURE_COUNT + 4
TEMPORAL_FEATURE_COUNT = TEMPORAL_FRAME_FEATURE_COUNT * 2
DEFAULT_FRAME_COUNT = 12


def _validate_sequence(sequence):
    features = np.asarray(sequence, dtype=np.float32)
    if features.ndim != 2 or features.shape[1] != FEATURE_COUNT:
        raise ValueError(
            f"Expected a sequence with shape (frames, {FEATURE_COUNT}); "
            f"received {features.shape}"
        )
    if len(features) == 0 or not np.isfinite(features).all():
        raise ValueError("Sequence must contain finite feature frames")
    return features


def _resample(sequence, frame_count):
    if frame_count < 1:
        raise ValueError("frame_count must be at least 1")

    positions = np.linspace(0, len(sequence) - 1, frame_count)
    left = positions.astype(np.intp)
    right = np.minimum(left + 1, len(sequence) - 1)
    weights = (positions - left).astype(np.float32)[:, None]
    return (
        sequence[left] * (1.0 - weights)
        + sequence[right] * weights
    ).astype(np.float32, copy=False)


def sequence_to_vector(sequence, frame_count=DEFAULT_FRAME_COUNT):
    features = _validate_sequence(sequence)
    normalized_shapes = normalize_hand_features(features)
    face_center = features[:, :2]
    relative_wrists = np.zeros((len(features), 4), dtype=np.float32)

    for output_start, hand_start in ((0, 2), (2, 44)):
        hand = features[:, hand_start:hand_start + 42].reshape(-1, 21, 2)
        present = np.any(np.abs(hand) > 1e-6, axis=(1, 2))
        wrist_position = hand[:, 0, :] - face_center
        relative_wrists[:, output_start:output_start + 2] = np.where(
            present[:, None],
            wrist_position,
            0.0,
        )

    per_frame = np.concatenate((normalized_shapes, relative_wrists), axis=1)
    resampled = _resample(per_frame, frame_count)
    motion = np.diff(resampled, axis=0, prepend=resampled[:1])
    return np.concatenate((resampled, motion), axis=1).reshape(-1)


class TemporalClassificationModel:
    def __init__(self, classifier, id_to_label, frame_count):
        if frame_count < 1:
            raise ValueError("frame_count must be at least 1")
        if not id_to_label:
            raise ValueError("id_to_label must not be empty")
        self.classifier = classifier
        self.id_to_label = id_to_label
        self.frame_count = frame_count

    @classmethod
    def load_model(cls, model_path):
        with Path(model_path).open("rb") as model_file:
            artifact = pickle.load(model_file)
        if not isinstance(artifact, dict):
            raise ValueError("Temporal model artifact must be a dictionary")
        if artifact.get("format") != TEMPORAL_MODEL_FORMAT:
            raise ValueError("Unsupported temporal model artifact format")
        if artifact.get("feature_schema") != TEMPORAL_FEATURE_SCHEMA:
            raise ValueError("Temporal model feature schema does not match")
        if artifact.get("input_feature_count") != FEATURE_COUNT:
            raise ValueError("Temporal model input feature count does not match")
        return cls(
            artifact["model"],
            artifact["id_to_label"],
            artifact["frame_count"],
        )

    def predict(self, sequence):
        vector = sequence_to_vector(sequence, self.frame_count)
        prediction = int(self.classifier.predict(vector.reshape(1, -1))[0])
        if prediction not in self.id_to_label:
            raise ValueError(f"Unknown temporal model class id: {prediction}")
        return self.id_to_label[prediction]
