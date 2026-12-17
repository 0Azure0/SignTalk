import argparse
import pickle
import sys
import time
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC


ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from training.Model_2_Temporal.temporal_cache import load_temporal_dataset
from utils.feature_extraction import FEATURE_COUNT
from utils.temporal_model import TEMPORAL_FEATURE_SCHEMA, TEMPORAL_MODEL_FORMAT


def build_classifier(c_value):
    return make_pipeline(
        StandardScaler(),
        SVC(
            kernel="rbf",
            C=c_value,
            class_weight="balanced",
            decision_function_shape="ovr",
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
        "--output",
        type=Path,
        default=ROOT_DIR / "models" / "vsl_temporal_model.pkl",
    )
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--c", type=float, default=30)
    parser.add_argument("--overwrite", action="store_true")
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
    video_dir = args.video_dir
    if not video_dir.is_absolute():
        video_dir = ROOT_DIR / video_dir

    started = time.perf_counter()
    print("[1/3] Loading cached temporal samples...")
    X, y, class_names, frame_count, class_counts = load_temporal_dataset(
        cache_dir,
        video_dir,
    )
    label_to_id = {label: index for index, label in enumerate(class_names)}
    minimum_class_count = min(
        (int(np.sum(y == class_id)) for class_id in range(len(class_names))),
        default=0,
    )
    if len(class_names) < 2 or minimum_class_count < 2:
        insufficient_classes = [
            label
            for label, count in class_counts.items()
            if 0 < count < 2
        ]
        raise ValueError(
            "Each class needs at least two usable videos for video-level "
            f"cross-validation. Insufficient classes: {insufficient_classes}"
        )

    folds = min(args.folds, minimum_class_count)
    print(
        f"[1/3] Ready: {len(X)} videos, {len(class_names)} classes, "
        f"{X.shape[1]} temporal features; using {folds}-fold video-level CV "
        f"({time.perf_counter() - started:.1f}s)"
    )

    predictions = np.empty_like(y)
    splitter = StratifiedKFold(
        n_splits=folds,
        shuffle=True,
        random_state=42,
    )
    print(f"[2/3] Evaluating held-out videos in {folds} folds...")
    for fold, (train_indices, test_indices) in enumerate(
        splitter.split(X, y),
        start=1,
    ):
        classifier = build_classifier(args.c)
        classifier.fit(X[train_indices], y[train_indices])
        predictions[test_indices] = classifier.predict(X[test_indices])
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
        f"[2/3] Out-of-fold result: accuracy={accuracy * 100:.2f}%, "
        f"macro F1={macro_f1:.3f}"
    )
    print(report)

    print(f"[3/3] Training final temporal model on {len(X)} videos...")
    final_model = build_classifier(args.c)
    final_model.fit(X, y)
    id_to_label = {index: label for label, index in label_to_id.items()}
    artifact = {
        "format": TEMPORAL_MODEL_FORMAT,
        "feature_schema": TEMPORAL_FEATURE_SCHEMA,
        "input_feature_count": FEATURE_COUNT,
        "frame_count": frame_count,
        "model": final_model,
        "id_to_label": id_to_label,
        "cv_video_count": len(X),
        "cv_class_count": len(class_names),
        "cv_accuracy": accuracy,
        "cv_macro_f1": macro_f1,
        "cv_folds": folds,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("wb") as model_file:
        pickle.dump(artifact, model_file, protocol=pickle.HIGHEST_PROTOCOL)
    report_path = args.output.with_name(f"{args.output.stem}_report.txt")
    report_path.write_text(
        "Video-level cross-validation metrics\n"
        f"Videos: {len(X)}\nClasses: {len(class_names)}\n"
        f"Folds: {folds}\nAccuracy: {accuracy:.6f}\n"
        f"Macro F1: {macro_f1:.6f}\n\n{report}",
        encoding="utf-8",
    )
    print(f"Saved model: {args.output}")
    print(f"Saved report: {report_path}")


if __name__ == "__main__":
    main()
