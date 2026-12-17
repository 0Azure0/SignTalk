import pickle
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.temporal_model import (
    TEMPORAL_FEATURE_COUNT,
    TemporalClassificationModel,
)


MODELS_DIR = ROOT_DIR / "models"


def _show_report(report_path):
    if report_path.is_file():
        print(report_path.read_text(encoding="utf-8").rstrip())
    else:
        print("Validation accuracy and Macro F1 were not saved for this model.")


def _get_final_estimator(classifier):
    named_steps = getattr(classifier, "named_steps", None)
    if named_steps:
        return list(named_steps.values())[-1]
    return classifier


def _support_vector_count(estimator):
    support_vectors = getattr(estimator, "support_vectors_", None)
    return support_vectors.shape[0] if support_vectors is not None else "unknown"


def show_frame_model():
    print("\n=== MODEL 1: FRAME-BY-FRAME ===")
    model_path = MODELS_DIR / "vsl_model.pkl"
    if not model_path.is_file():
        print(f"Model file not found: {model_path}")
        return

    with model_path.open("rb") as model_file:
        artifact = pickle.load(model_file)
    if not isinstance(artifact, tuple) or len(artifact) != 2:
        raise ValueError(f"Unsupported frame model artifact: {model_path}")

    classifier, mapping = artifact
    estimator = _get_final_estimator(classifier)
    parameters = estimator.get_params()
    print(f"Classes: {len(mapping)}")
    print(f"Input features per frame: {getattr(classifier, 'n_features_in_', 'unknown')}")
    print(f"Kernel: {parameters.get('kernel', 'unknown')}")
    print(f"C: {parameters.get('C', 'unknown')}")
    print(f"Support vectors: {_support_vector_count(estimator)}")
    _show_report(model_path.with_name(f"{model_path.stem}_report.txt"))


def show_temporal_model():
    print("\n=== MODEL 2: TEMPORAL SEQUENCE ===")
    model_path = MODELS_DIR / "vsl_temporal_model.pkl"
    if not model_path.is_file():
        print(f"Model file not found: {model_path}")
        return

    model = TemporalClassificationModel.load_model(model_path)
    estimator = _get_final_estimator(model.classifier)
    parameters = estimator.get_params()
    print(f"Classes: {len(model.id_to_label)}")
    print(f"Input features per frame: 86")
    print(f"Frames per sequence: {model.frame_count}")
    print(f"Temporal features per sequence: {model.frame_count * TEMPORAL_FEATURE_COUNT}")
    print(f"Kernel: {parameters.get('kernel', 'unknown')}")
    print(f"C: {parameters.get('C', 'unknown')}")
    print(f"Support vectors: {_support_vector_count(estimator)}")
    _show_report(model_path.with_name(f"{model_path.stem}_report.txt"))


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    show_frame_model()
    show_temporal_model()
    print(
        "\nNote: accuracy and Macro F1 are validation results, not a guarantee "
        "of live recognition accuracy."
    )


if __name__ == "__main__":
    main()
