import argparse
import pickle
import re
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier, VotingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from training.Model_2_Temporal.temporal_cache import (
    collect_source_signatures,
    load_temporal_dataset,
    read_cache_manifest,
)
from utils.feature_extraction import FEATURE_COUNT
from utils.model import ASLClassificationModel
from utils.temporal_model import (
    DEFAULT_FRAME_COUNT,
    TEMPORAL_FEATURE_SCHEMA,
    TEMPORAL_MODEL_FORMAT,
    TemporalFeatureTransformer,
    augment_temporal_vectors,
)


def normalize_label(label):
    decomposed = unicodedata.normalize("NFD", str(label))
    without_marks = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )
    return re.sub(r"[^a-z0-9]", "", without_marks.casefold())


def canonicalize_labels(labels, reference_labels):
    normalized_reference = {}
    for label in reference_labels:
        normalized_reference.setdefault(normalize_label(label), []).append(label)

    canonical = []
    for label in labels:
        if label in reference_labels:
            canonical.append(label)
            continue
        matches = normalized_reference.get(normalize_label(label), [])
        canonical.append(matches[0] if len(matches) == 1 else label)
    return np.asarray(canonical, dtype=str)


def combine_training_data(train_features, train_labels, validation_split=None):
    if validation_split is None:
        return train_features, train_labels
    validation_features, validation_labels = validation_split
    return (
        np.vstack((train_features, validation_features)),
        np.concatenate((train_labels, validation_labels)),
    )


def evaluate_predictions(true_labels, predicted_labels, heading):
    labels = sorted(set(true_labels) | set(predicted_labels))
    return (
        f"{heading}\n"
        f"Videos: {len(true_labels)}\n"
        f"Accuracy: {accuracy_score(true_labels, predicted_labels):.6f}\n"
        f"Macro F1: {f1_score(true_labels, predicted_labels, average='macro', zero_division=0):.6f}\n\n"
        + classification_report(
            true_labels,
            predicted_labels,
            labels=labels,
            target_names=labels,
            zero_division=0,
        )
    )


def load_video_split(
    name,
    cache_dir,
    video_dir,
    reference_labels,
    allow_labels_outside_frame_model=False,
):
    if not video_dir.is_dir():
        print(f"[{name.upper()}] Directory not found; skipping.")
        return None
    if not collect_source_signatures(video_dir):
        print(f"[{name.upper()}] No supported videos; skipping.")
        return None

    features, encoded_labels, class_names, _, _ = load_temporal_dataset(
        cache_dir,
        video_dir,
    )
    labels = np.asarray(
        [class_names[int(class_id)] for class_id in encoded_labels],
        dtype=str,
    )
    labels = canonicalize_labels(labels, reference_labels)
    unsupported_labels = sorted(set(labels) - reference_labels)
    if unsupported_labels and not allow_labels_outside_frame_model:
        print(
            f"[{name.upper()}] Labels not available in Model 1 and therefore "
            f"not reachable in the application: {unsupported_labels}"
        )
        supported = np.asarray(
            [label in reference_labels for label in labels],
            dtype=bool,
        )
        features = features[supported]
        labels = labels[supported]
    elif unsupported_labels:
        print(
            f"[{name.upper()}] Independent dataset mode: keeping "
            f"{len(unsupported_labels)} labels outside Model 1."
        )
    if not len(labels):
        print(f"[{name.upper()}] No usable videos with supported labels; skipping.")
        return None

    final_counts = {
        label: int(np.sum(labels == label))
        for label in sorted(set(labels))
    }
    print(
        f"[{name.upper()}] Loaded {len(labels)} usable videos across "
        f"{len(final_counts)} supported classes."
    )
    if unsupported_labels and not allow_labels_outside_frame_model:
        print(f"[{name.upper()}] Supported class counts: {final_counts}")
    else:
        print(f"[{name.upper()}] Class counts: {final_counts}")
    return features, labels


def build_classifier(c_value=0.3, frame_count=DEFAULT_FRAME_COUNT, lightweight=False):
    if lightweight:
        return make_pipeline(
            TemporalFeatureTransformer(frame_count=frame_count),
            make_pipeline(
                StandardScaler(),
                LogisticRegression(
                    C=c_value,
                    max_iter=500,
                    class_weight="balanced",
                    solver="saga",
                ),
            ),
        )

    return make_pipeline(
        TemporalFeatureTransformer(frame_count=frame_count),
        VotingClassifier(
            estimators=[
                (
                    "et",
                    ExtraTreesClassifier(
                        n_estimators=400,
                        class_weight="balanced",
                        random_state=42,
                        n_jobs=1,
                    ),
                ),
                (
                    "lr",
                    make_pipeline(
                        StandardScaler(),
                        LogisticRegression(
                            C=c_value,
                            max_iter=1000,
                            class_weight="balanced",
                        ),
                    ),
                ),
            ],
            voting="soft",
            weights=[2, 1],
        ),
    )


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    parser = argparse.ArgumentParser(
        description=(
            "Train a video-level temporal classifier from cached video features."
        )
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=ROOT_DIR / "processed" / "temporal_video_cache",
        help="Directory containing cached temporal vectors and manifest",
    )
    parser.add_argument(
        "--video-dir",
        type=Path,
        default=ROOT_DIR / "Videos_Train",
        help="Training video directory used to validate the cache",
    )
    parser.add_argument(
        "--validation-video-dir",
        type=Path,
        default=ROOT_DIR / "Videos_Validation",
        help="Validation video directory; included in the final fit after evaluation",
    )
    parser.add_argument(
        "--validation-cache-dir",
        type=Path,
        default=ROOT_DIR / "processed" / "temporal_video_cache" / "validation",
    )
    parser.add_argument(
        "--test-video-dir",
        type=Path,
        default=ROOT_DIR / "Videos_Test",
        help="Held-out test video directory; never used for fitting",
    )
    parser.add_argument(
        "--test-cache-dir",
        type=Path,
        default=ROOT_DIR / "processed" / "temporal_video_cache" / "test",
    )
    parser.add_argument(
        "--frame-model",
        type=Path,
        default=ROOT_DIR / "models" / "vsl_model.pkl",
        help="Model 1 artifact used to align temporal class names with live outputs",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT_DIR / "models" / "vsl_temporal_model.pkl",
    )
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--c", type=float, default=0.3)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--no-augment",
        action="store_true",
        help="Disable temporal speed-warp and jitter augmentation during training",
    )
    parser.add_argument(
        "--allow-labels-outside-frame-model",
        action="store_true",
        help="Keep dataset labels that are not present in the frame Model 1",
    )
    parser.add_argument(
        "--lightweight",
        action="store_true",
        help="Use lower-memory classifier settings for large datasets",
    )
    args = parser.parse_args()

    if args.folds < 2 or args.c <= 0:
        parser.error("--folds must be at least 2 and --c must be positive")
    if args.output.exists() and not args.overwrite:
        parser.error(
            f"{args.output} already exists; choose another --output or use "
            "--overwrite after backing up the existing file"
        )

    cache_dir = args.cache_dir
    if not cache_dir.is_absolute():
        cache_dir = ROOT_DIR / cache_dir

    def resolve_path(path):
        return path if path.is_absolute() else ROOT_DIR / path

    video_dir = resolve_path(args.video_dir)
    validation_video_dir = resolve_path(args.validation_video_dir)
    validation_cache_dir = resolve_path(args.validation_cache_dir)
    test_video_dir = resolve_path(args.test_video_dir)
    test_cache_dir = resolve_path(args.test_cache_dir)
    frame_model_path = resolve_path(args.frame_model)

    started = time.perf_counter()
    print("[1/4] Loading Model 1 labels and cached video splits...")
    if not frame_model_path.is_file():
        if args.allow_labels_outside_frame_model:
            print(
                "[1/4] Frame Model 1 not found; independent dataset mode "
                "will train labels directly."
            )
            reference_labels = set()
        else:
            raise FileNotFoundError(
                f"Model 1 artifact not found at {frame_model_path}; it is required "
                "to align temporal labels with live predictions."
            )
    else:
        reference_model = ASLClassificationModel.load_model(str(frame_model_path))
        reference_labels = set(reference_model.mapping.values())

    train_split = load_video_split(
        "train",
        cache_dir,
        video_dir,
        reference_labels,
        args.allow_labels_outside_frame_model,
    )
    if train_split is None:
        raise ValueError("No usable supported videos were found in the training split.")
    train_X, train_labels = train_split
    frame_count = read_cache_manifest(cache_dir)["frame_count"]

    validation_split = load_video_split(
        "validation",
        validation_cache_dir,
        validation_video_dir,
        reference_labels,
        args.allow_labels_outside_frame_model,
    )
    test_split = load_video_split(
        "test",
        test_cache_dir,
        test_video_dir,
        reference_labels,
        args.allow_labels_outside_frame_model,
    )

    class_names = sorted(set(train_labels))
    label_to_id = {label: index for index, label in enumerate(class_names)}
    y = np.asarray([label_to_id[label] for label in train_labels], dtype=np.int64)
    class_counts = {
        label: int(np.sum(train_labels == label))
        for label in class_names
    }
    insufficient_classes = [
        label
        for label, count in class_counts.items()
        if count < 2
    ]
    if insufficient_classes:
        print(
            "[1/4] Removing classes with fewer than 2 usable videos "
            "for video-level cross-validation:"
        )
        print(insufficient_classes)
        retained = np.asarray(
            [label not in insufficient_classes for label in train_labels],
            dtype=bool,
        )
        train_X = train_X[retained]
        train_labels = train_labels[retained]

        removed_labels = set(insufficient_classes)
        if validation_split is not None:
            validation_X, validation_labels = validation_split
            retained_validation = np.asarray(
                [label not in removed_labels for label in validation_labels],
                dtype=bool,
            )
            if np.any(retained_validation):
                validation_split = (
                    validation_X[retained_validation],
                    validation_labels[retained_validation],
                )
            else:
                validation_split = None
        if test_split is not None:
            test_X, test_labels = test_split
            retained_test = np.asarray(
                [label not in removed_labels for label in test_labels],
                dtype=bool,
            )
            if np.any(retained_test):
                test_split = (test_X[retained_test], test_labels[retained_test])
            else:
                test_split = None

    class_names = sorted(set(train_labels))
    if len(class_names) < 2:
        raise ValueError(
            "After removing classes with fewer than 2 usable videos, "
            "fewer than 2 trainable classes remain."
        )
    label_to_id = {label: index for index, label in enumerate(class_names)}
    y = np.asarray([label_to_id[label] for label in train_labels], dtype=np.int64)
    minimum_class_count = min(
        int(np.sum(y == class_id)) for class_id in range(len(class_names))
    )

    folds = min(args.folds, minimum_class_count)
    print(
        f"[1/4] Ready: {len(train_X)} training videos, {len(class_names)} "
        f"training classes, {train_X.shape[1]} temporal features; using "
        f"{folds}-fold video-level CV "
        f"({time.perf_counter() - started:.1f}s)"
    )

    predictions = np.empty_like(y)
    splitter = StratifiedKFold(
        n_splits=folds,
        shuffle=True,
        random_state=42,
    )
    print(f"[2/4] Evaluating training videos in {folds} folds...")
    for fold, (train_indices, test_indices) in enumerate(
        splitter.split(train_X, y),
        start=1,
    ):
        fold_X, fold_y = train_X[train_indices], y[train_indices]
        if not args.no_augment:
            fold_X, fold_y = augment_temporal_vectors(
                fold_X,
                fold_y,
                frame_count=frame_count,
                seed=42 + fold,
            )
        classifier = build_classifier(
            args.c,
            frame_count=frame_count,
            lightweight=args.lightweight,
        )
        classifier.fit(fold_X, fold_y)
        predictions[test_indices] = classifier.predict(train_X[test_indices])
        print(
            f"[CV {fold}/{folds}] "
            f"accuracy={accuracy_score(y[test_indices], predictions[test_indices]) * 100:.2f}%, "
            f"macro F1={f1_score(y[test_indices], predictions[test_indices], average='macro', zero_division=0):.3f}"
        )

    accuracy = accuracy_score(y, predictions)
    macro_f1 = f1_score(y, predictions, average="macro", zero_division=0)
    report = classification_report(
        y,
        predictions,
        labels=np.arange(len(class_names)),
        target_names=class_names,
        zero_division=0,
    )
    print(
        f"[2/4] Out-of-fold result: accuracy={accuracy * 100:.2f}%, "
        f"macro F1={macro_f1:.3f}"
    )
    print(report)

    validation_report = ""
    if validation_split is not None:
        validation_X, validation_labels = validation_split
        val_fit_X, val_fit_y = train_X, y
        if not args.no_augment:
            val_fit_X, val_fit_y = augment_temporal_vectors(
                val_fit_X,
                val_fit_y,
                frame_count=frame_count,
                seed=142,
            )
        validation_model = build_classifier(
            args.c,
            frame_count=frame_count,
            lightweight=args.lightweight,
        )
        validation_model.fit(val_fit_X, val_fit_y)
        validation_predictions = [
            class_names[int(class_id)]
            for class_id in validation_model.predict(validation_X)
        ]
        validation_report = evaluate_predictions(
            validation_labels,
            validation_predictions,
            "Validation metrics (model fit on Videos_Train only)",
        )
        print("[3/4] Validation results:")
        print(validation_report)

    final_X, final_labels = combine_training_data(
        train_X,
        train_labels,
        validation_split,
    )
    final_class_names = sorted(set(final_labels))
    final_label_to_id = {
        label: index for index, label in enumerate(final_class_names)
    }
    final_y = np.asarray(
        [final_label_to_id[label] for label in final_labels],
        dtype=np.int64,
    )
    print(
        f"[3/4] Training final temporal model on {len(final_X)} videos "
        f"({len(train_X)} train + "
        f"{len(validation_split[1]) if validation_split is not None else 0} validation)..."
    )
    final_fit_X, final_fit_y = final_X, final_y
    if not args.no_augment:
        final_fit_X, final_fit_y = augment_temporal_vectors(
            final_fit_X,
            final_fit_y,
            frame_count=frame_count,
            seed=242,
        )
    final_model = build_classifier(
        args.c,
        frame_count=frame_count,
        lightweight=args.lightweight,
    )
    final_model.fit(final_fit_X, final_fit_y)
    id_to_label = {
        index: label for index, label in enumerate(final_class_names)
    }
    test_report = ""
    test_accuracy = None
    test_macro_f1 = None
    if test_split is not None:
        test_X, test_labels = test_split
        test_predictions = [
            final_class_names[int(class_id)]
            for class_id in final_model.predict(test_X)
        ]
        test_report = evaluate_predictions(
            test_labels,
            test_predictions,
            "Held-out test metrics (Videos_Test was not used for fitting)",
        )
        test_accuracy = accuracy_score(test_labels, test_predictions)
        test_macro_f1 = f1_score(
            test_labels,
            test_predictions,
            average="macro",
            zero_division=0,
        )
        print("[4/4] Held-out test results:")
        print(test_report)
    else:
        print("[4/4] No test videos; skipped held-out evaluation.")

    artifact = {
        "format": TEMPORAL_MODEL_FORMAT,
        "feature_schema": TEMPORAL_FEATURE_SCHEMA,
        "input_feature_count": FEATURE_COUNT,
        "frame_count": frame_count,
        "model": final_model,
        "id_to_label": id_to_label,
        "cv_video_count": len(train_X),
        "cv_class_count": len(class_names),
        "cv_accuracy": accuracy,
        "cv_macro_f1": macro_f1,
        "cv_folds": folds,
        "train_video_count": len(train_X),
        "validation_video_count": (
            len(validation_split[1]) if validation_split is not None else 0
        ),
        "test_video_count": len(test_split[1]) if test_split is not None else 0,
        "test_accuracy": test_accuracy,
        "test_macro_f1": test_macro_f1,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("wb") as model_file:
        pickle.dump(artifact, model_file, protocol=pickle.HIGHEST_PROTOCOL)
    report_path = args.output.with_name(f"{args.output.stem}_report.txt")
    report_path.write_text(
        "Video-level cross-validation metrics (Videos_Train only)\n"
        f"Training videos: {len(train_X)}\n"
        f"Training classes: {len(class_names)}\n"
        f"Final model classes: {len(final_class_names)}\n"
        f"Validation videos added to final fit: "
        f"{len(validation_split[1]) if validation_split is not None else 0}\n"
        f"Held-out test videos: {len(test_split[1]) if test_split is not None else 0}\n"
        f"Folds: {folds}\nAccuracy: {accuracy:.6f}\n"
        f"Macro F1: {macro_f1:.6f}\n\n{report}\n\n"
        f"{validation_report}\n\n{test_report}",
        encoding="utf-8",
    )
    print(f"Saved model: {args.output}")
    print(f"Saved report: {report_path}")


if __name__ == "__main__":
    main()
