import pickle
from pathlib import Path

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin

from utils.feature_extraction import FEATURE_COUNT, normalize_hand_features


TEMPORAL_MODEL_FORMAT = "signtalk-temporal-svm-v1"
TEMPORAL_FEATURE_SCHEMA = "face-center-hand-shape-relative-wrists-and-motion-v1"
TEMPORAL_FRAME_FEATURE_COUNT = FEATURE_COUNT + 4
TEMPORAL_FEATURE_COUNT = TEMPORAL_FRAME_FEATURE_COUNT * 2
DEFAULT_FRAME_COUNT = 12

_TIP_LANDMARKS = (4, 8, 12, 16, 20)
_PIP_LANDMARKS = (2, 6, 10, 14, 18)
_OTHER_TIPS = (8, 12, 16, 20)
_PREV_TIPS = (4, 8, 12, 16)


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


def _hand_geometry_features(hand_flat):
    """Extract rotation-invariant finger distances for a batch of hand sequences."""
    batch, steps, _ = hand_flat.shape
    hand = hand_flat.reshape(batch, steps, 21, 2)
    present = (np.abs(hand).sum(axis=(2, 3)) > 1e-6).astype(np.float32)

    tip_to_wrist = np.linalg.norm(
        hand[:, :, _TIP_LANDMARKS, :] - hand[:, :, 0:1, :],
        axis=3,
    )
    tip_to_pip = np.linalg.norm(
        hand[:, :, _TIP_LANDMARKS, :] - hand[:, :, _PIP_LANDMARKS, :],
        axis=3,
    )
    thumb_to_others = np.linalg.norm(
        hand[:, :, _OTHER_TIPS, :] - hand[:, :, 4:5, :],
        axis=3,
    )
    adjacent_tips = np.linalg.norm(
        hand[:, :, _OTHER_TIPS, :] - hand[:, :, _PREV_TIPS, :],
        axis=3,
    )
    geometry = np.concatenate(
        (tip_to_wrist, tip_to_pip, thumb_to_others, adjacent_tips),
        axis=2,
    )
    return geometry * present[:, :, None]


def engineer_temporal_features(vectors, frame_count=DEFAULT_FRAME_COUNT):
    """Transform cached temporal vectors into invariant kinematic/statistical features."""
    batch = np.asarray(vectors, dtype=np.float32)
    if batch.ndim == 1:
        batch = batch.reshape(1, -1)
    expected_width = frame_count * TEMPORAL_FEATURE_COUNT
    if batch.ndim != 2 or batch.shape[1] != expected_width:
        raise ValueError(
            f"Expected shape (N, {expected_width}); received {batch.shape}"
        )

    # First TEMPORAL_FRAME_FEATURE_COUNT columns per frame hold the resampled sequence.
    seq = batch.reshape(len(batch), frame_count, TEMPORAL_FEATURE_COUNT)[
        :, :, :TEMPORAL_FRAME_FEATURE_COUNT
    ]
    face = seq[:, :, 0:2]
    hands = seq[:, :, 2:86]
    wrists = seq[:, :, 86:90]

    # Remove absolute signer position in the frame by centering face trajectory.
    face_rel = face - np.mean(face, axis=1, keepdims=True)
    left_present = (
        np.abs(hands[:, :, :42]).sum(axis=2, keepdims=True) > 1e-6
    ).astype(np.float32)
    right_present = (
        np.abs(hands[:, :, 42:]).sum(axis=2, keepdims=True) > 1e-6
    ).astype(np.float32)
    both_hands = left_present * right_present
    wrist_diff = (wrists[:, :, 0:2] - wrists[:, :, 2:4]) * both_hands

    left_geom = _hand_geometry_features(hands[:, :, :42])
    right_geom = _hand_geometry_features(hands[:, :, 42:])

    frame_features = np.concatenate(
        (
            hands,
            left_geom,
            right_geom,
            wrists,
            wrist_diff,
            face_rel,
            left_present,
            right_present,
        ),
        axis=2,
    )
    velocity = np.diff(frame_features, axis=1, prepend=frame_features[:, :1, :])
    f_mean = frame_features.mean(axis=1)
    f_std = frame_features.std(axis=1)
    f_delta = frame_features[:, -1, :] - frame_features[:, 0, :]
    f_max = frame_features.max(axis=1)
    f_min = frame_features.min(axis=1)
    v_abs_mean = np.abs(velocity).mean(axis=1)

    if frame_count >= 2:
        even_count = frame_count - (frame_count % 2)
        coarse = 0.5 * (
            frame_features[:, 0:even_count:2, :]
            + frame_features[:, 1:even_count:2, :]
        )
        coarse_vel = (
            np.diff(coarse, axis=1, prepend=coarse[:, :1, :])[:, 1:, :]
            if coarse.shape[1] > 1
            else np.empty((len(batch), 0, frame_features.shape[2]), dtype=np.float32)
        )
        coarse_flat = coarse.reshape(len(batch), -1)
        coarse_vel_flat = coarse_vel.reshape(len(batch), -1)
    else:
        coarse_flat = frame_features.reshape(len(batch), -1)
        coarse_vel_flat = np.empty((len(batch), 0), dtype=np.float32)

    return np.concatenate(
        (
            coarse_flat,
            coarse_vel_flat,
            f_mean,
            f_std,
            f_delta,
            f_max,
            f_min,
            v_abs_mean,
        ),
        axis=1,
    ).astype(np.float32, copy=False)


def augment_temporal_vectors(
    vectors,
    labels,
    frame_count=DEFAULT_FRAME_COUNT,
    seed=42,
):
    """Generate time-warped and jittered training copies from cached vectors."""
    base = np.asarray(vectors, dtype=np.float32)
    base_labels = np.asarray(labels)
    if frame_count < 2 or len(base) == 0:
        return base, base_labels

    rng = np.random.default_rng(seed)
    seq = base.reshape(len(base), frame_count, TEMPORAL_FEATURE_COUNT)[
        :, :, :TEMPORAL_FRAME_FEATURE_COUNT
    ].copy()

    augmented_vectors = [base]
    augmented_labels = [base_labels]
    for shift in (-0.8, 0.8):
        positions = np.sort(
            np.clip(
                np.linspace(0, frame_count - 1, frame_count)
                + rng.uniform(-0.6, 0.6, size=frame_count)
                + shift * 0.3,
                0,
                frame_count - 1,
            )
        )
        left = positions.astype(np.intp)
        right = np.minimum(left + 1, frame_count - 1)
        weights = (positions - left).astype(np.float32)[None, :, None]
        warped = seq[:, left, :] * (1.0 - weights) + seq[:, right, :] * weights

        active_hands = (np.abs(warped[:, :, 2:86]) > 1e-6).astype(np.float32)
        warped[:, :, 2:86] += (
            rng.normal(0.0, 0.015, size=(len(base), frame_count, 84)).astype(
                np.float32
            )
            * active_hands
        )
        motion = np.diff(warped, axis=1, prepend=warped[:, :1, :])
        augmented_vectors.append(
            np.concatenate((warped, motion), axis=2).reshape(len(base), -1)
        )
        augmented_labels.append(base_labels)

    return np.vstack(augmented_vectors), np.concatenate(augmented_labels)


class TemporalFeatureTransformer(BaseEstimator, TransformerMixin):
    """Scikit-learn pipeline step converting raw temporal vectors into invariant features."""

    def __init__(self, frame_count=DEFAULT_FRAME_COUNT):
        self.frame_count = frame_count

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        return engineer_temporal_features(X, frame_count=self.frame_count)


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
        label, _ = self.predict_with_confidence(sequence)
        return label

    def predict_with_confidence(self, sequence):
        vector = sequence_to_vector(sequence, self.frame_count).reshape(1, -1)
        if hasattr(self.classifier, "predict_proba"):
            probabilities = np.asarray(
                self.classifier.predict_proba(vector)[0],
                dtype=np.float32,
            )
            best_index = int(np.argmax(probabilities))
            classes = getattr(self.classifier, "classes_", None)
            prediction = (
                int(classes[best_index]) if classes is not None else best_index
            )
            confidence = float(probabilities[best_index])
        else:
            prediction = int(self.classifier.predict(vector)[0])
            confidence = 1.0

        if prediction not in self.id_to_label:
            raise ValueError(f"Unknown temporal model class id: {prediction}")
        return self.id_to_label[prediction], confidence
