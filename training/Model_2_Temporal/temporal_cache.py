import json
from pathlib import Path

import numpy as np

from utils.feature_extraction import FEATURE_COUNT
from utils.temporal_model import TEMPORAL_FEATURE_COUNT, TEMPORAL_FEATURE_SCHEMA
from utils.video_formats import VIDEO_EXTENSIONS

CACHE_FORMAT = "signtalk-temporal-video-cache-v1"
CACHE_MANIFEST_NAME = "manifest.json"


def collect_source_signatures(video_dir):
    if not video_dir.is_dir():
        raise FileNotFoundError(f"Video directory not found: {video_dir}")

    sources = {}
    for class_dir in sorted(path for path in video_dir.iterdir() if path.is_dir()):
        for video_path in sorted(
            path
            for path in class_dir.iterdir()
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
        ):
            stats = video_path.stat()
            relative_path = video_path.relative_to(video_dir).as_posix()
            sources[relative_path] = {
                "label": class_dir.name,
                "source_size": stats.st_size,
                "source_mtime_ns": stats.st_mtime_ns,
            }
    return sources


def read_cache_manifest(cache_dir):
    manifest_path = cache_dir / CACHE_MANIFEST_NAME
    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Temporal cache not found at {manifest_path}. "
            "Run Prepare_Temporal_Data.bat before training."
        )

    try:
        with manifest_path.open("r", encoding="utf-8") as manifest_file:
            manifest = json.load(manifest_file)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(
            f"Cannot read temporal cache manifest {manifest_path}: {error}"
        ) from error

    if not isinstance(manifest, dict):
        raise ValueError(f"Invalid temporal cache manifest: {manifest_path}")
    if manifest.get("format") != CACHE_FORMAT:
        raise ValueError(
            "Unsupported temporal cache format. Run Prepare_Temporal_Data.bat "
            "to rebuild the cache."
        )
    if manifest.get("feature_schema") != TEMPORAL_FEATURE_SCHEMA:
        raise ValueError(
            "Temporal cache feature schema does not match. "
            "Run Prepare_Temporal_Data.bat to rebuild the cache."
        )
    if manifest.get("input_feature_count") != FEATURE_COUNT:
        raise ValueError(
            "Temporal cache input feature count does not match. "
            "Run Prepare_Temporal_Data.bat to rebuild the cache."
        )

    frame_count = manifest.get("frame_count")
    if not isinstance(frame_count, int) or isinstance(frame_count, bool) or frame_count < 2:
        raise ValueError("Temporal cache has an invalid frame_count.")
    if not isinstance(manifest.get("videos"), dict):
        raise ValueError("Temporal cache manifest is missing its video records.")
    return manifest


def validate_cache_sources(manifest, video_dir):
    current_sources = collect_source_signatures(video_dir)
    cached_sources = manifest["videos"]

    new_sources = current_sources.keys() - cached_sources.keys()
    removed_sources = cached_sources.keys() - current_sources.keys()
    changed_sources = set()
    for path in current_sources.keys() & cached_sources.keys():
        record = cached_sources[path]
        if not isinstance(record, dict):
            raise ValueError(f"Invalid cache record for {path!r}")
        if any(
            record.get(key) != current_sources[path][key]
            for key in ("label", "source_size", "source_mtime_ns")
        ):
            changed_sources.add(path)
    if new_sources or removed_sources or changed_sources:
        raise ValueError(
            "Temporal cache is out of date "
            f"(new videos: {len(new_sources)}, changed: {len(changed_sources)}, "
            f"removed: {len(removed_sources)}). Run Prepare_Temporal_Data.bat "
            "before training."
        )


def load_cached_vector(cache_dir, cache_file, frame_count):
    if not isinstance(cache_file, str):
        raise ValueError(f"Invalid temporal cache path: {cache_file!r}")
    relative_path = Path(cache_file)
    if (
        not cache_file
        or relative_path.is_absolute()
        or ".." in relative_path.parts
    ):
        raise ValueError(f"Invalid temporal cache path: {cache_file!r}")

    cache_root = cache_dir.resolve()
    vector_path = (cache_root / relative_path).resolve()
    try:
        vector_path.relative_to(cache_root)
    except ValueError as error:
        raise ValueError(f"Temporal cache path escapes its folder: {cache_file!r}") from error

    vector = np.load(vector_path, allow_pickle=False)
    expected_shape = (frame_count * TEMPORAL_FEATURE_COUNT,)
    if vector.shape != expected_shape:
        raise ValueError(
            f"{vector_path} must have shape {expected_shape}; received {vector.shape}"
        )
    if not np.isfinite(vector).all():
        raise ValueError(f"{vector_path} contains non-finite features")
    return vector.astype(np.float32, copy=False)


def load_temporal_dataset(cache_dir, video_dir):
    manifest = read_cache_manifest(cache_dir)
    validate_cache_sources(manifest, video_dir)
    frame_count = manifest["frame_count"]

    vectors = []
    labels = []
    for relative_path, record in sorted(manifest["videos"].items()):
        if not isinstance(record, dict):
            raise ValueError(f"Invalid cache record for {relative_path!r}")
        status = record.get("status")
        if status == "skipped":
            continue
        if status != "ready":
            raise ValueError(
                f"Invalid cache status for {relative_path!r}: {status!r}"
            )

        label = record.get("label")
        if not isinstance(label, str) or not label:
            raise ValueError(f"Invalid class label for {relative_path!r}")
        vector = load_cached_vector(
            cache_dir,
            record.get("cache_file"),
            frame_count,
        )
        vectors.append(vector)
        labels.append(label)

    if not vectors:
        raise ValueError(
            "No usable temporal samples were found in the cache. "
            "Check the videos and run Prepare_Temporal_Data.bat again."
        )

    class_names = sorted(set(labels))
    label_to_id = {label: index for index, label in enumerate(class_names)}
    y = np.asarray([label_to_id[label] for label in labels], dtype=np.int64)
    X = np.vstack(vectors)
    class_counts = {
        label: int(np.sum(y == class_id))
        for class_id, label in enumerate(class_names)
    }
    return X, y, class_names, frame_count, class_counts
