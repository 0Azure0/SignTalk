import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import HAND_DETECTION_CONFIDENCE, HAND_MODEL_COMPLEXITY
from training.Model_2_Temporal.temporal_cache import (
    CACHE_FORMAT,
    CACHE_MANIFEST_NAME,
    load_cached_vector,
)
from utils.feature_extraction import FEATURE_COUNT
from utils.temporal_model import (
    DEFAULT_FRAME_COUNT,
    TEMPORAL_FEATURE_SCHEMA,
    sequence_to_vector,
)
from utils.video_formats import VIDEO_EXTENSIONS


def load_existing_manifest(manifest_path, force):
    if force or not manifest_path.is_file():
        return None

    try:
        with manifest_path.open("r", encoding="utf-8") as manifest_file:
            manifest = json.load(manifest_file)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(
            f"Cannot read existing cache manifest {manifest_path}: {error}. "
            "Use --force to rebuild it."
        ) from error

    if not isinstance(manifest, dict) or manifest.get("format") != CACHE_FORMAT:
        raise ValueError(
            f"Unsupported cache manifest {manifest_path}. Use --force to rebuild it."
        )
    if not isinstance(manifest.get("videos"), dict):
        raise ValueError(
            f"Invalid cache records in {manifest_path}. Use --force to rebuild it."
        )
    return manifest


def cache_settings_match(manifest, frame_count, step, max_dimension):
    return all(
        (
            manifest.get("feature_schema") == TEMPORAL_FEATURE_SCHEMA,
            manifest.get("input_feature_count") == FEATURE_COUNT,
            manifest.get("frame_count") == frame_count,
            manifest.get("step") == step,
            manifest.get("max_dimension") == max_dimension,
        )
    )


def get_reusable_record(
    cache_dir,
    old_record,
    source,
    frame_count,
):
    if not isinstance(old_record, dict):
        return None
    if any(
        old_record.get(key) != source[key]
        for key in ("label", "source_size", "source_mtime_ns")
    ):
        return None

    if old_record.get("status") == "skipped":
        return old_record
    if old_record.get("status") != "ready":
        return None

    try:
        load_cached_vector(
            cache_dir,
            old_record.get("cache_file"),
            frame_count,
        )
    except (OSError, ValueError) as error:
        print(f"[REBUILD] Invalid cache for {source['label']}: {error}")
        return None
    return old_record


def save_cached_vector(cache_path, vector):
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = cache_path.with_name(
        f".{cache_path.name}.{os.getpid()}.tmp"
    )
    try:
        with temporary_path.open("wb") as cache_file:
            np.save(cache_file, vector.astype(np.float32, copy=False), allow_pickle=False)
        temporary_path.replace(cache_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def cache_file_for_video(cache_dir, relative_path, source, frame_count, step, max_dimension):
    signature = (
        f"{relative_path}\0{source['source_size']}\0{source['source_mtime_ns']}\0"
        f"{frame_count}\0{step}\0{max_dimension}\0{TEMPORAL_FEATURE_SCHEMA}"
    )
    cache_name = hashlib.sha256(signature.encode("utf-8")).hexdigest()[:24]
    return Path(source["label"]) / f"{cache_name}.npy"


def write_manifest(manifest_path, manifest):
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = manifest_path.with_name(
        f".{manifest_path.name}.{os.getpid()}.tmp"
    )
    try:
        with temporary_path.open("w", encoding="utf-8") as manifest_file:
            json.dump(manifest, manifest_file, ensure_ascii=False, indent=2)
            manifest_file.write("\n")
        temporary_path.replace(manifest_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def prepare_cache(video_dir, cache_dir, frame_count, step, max_dimension, force):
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
    if not sources:
        raise FileNotFoundError(f"No supported videos found in {video_dir}")

    manifest_path = cache_dir / CACHE_MANIFEST_NAME
    old_manifest = load_existing_manifest(manifest_path, force)
    can_reuse = old_manifest is not None and cache_settings_match(
        old_manifest,
        frame_count,
        step,
        max_dimension,
    )
    if old_manifest is not None and not can_reuse:
        print("[CACHE] Processing settings changed; rebuilding cached videos.")

    records = {}
    pending = []
    for relative_path, source in sources.items():
        reusable = None
        if can_reuse:
            reusable = get_reusable_record(
                cache_dir,
                old_manifest["videos"].get(relative_path),
                source,
                frame_count,
            )
        if reusable is not None:
            records[relative_path] = reusable
            print(f"[CACHE] Reusing {relative_path}")
        else:
            pending.append((relative_path, source))

    processed_count = 0
    if pending:
        import mediapipe as mp

        from scripts.video_to_data import process_video

        face_mesh = None
        hands = None
        try:
            face_mesh = mp.solutions.face_mesh.FaceMesh(
                max_num_faces=1,
                refine_landmarks=True,
                min_detection_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            hands = mp.solutions.hands.Hands(
                static_image_mode=True,
                max_num_hands=2,
                model_complexity=HAND_MODEL_COMPLEXITY,
                min_detection_confidence=HAND_DETECTION_CONFIDENCE,
                min_tracking_confidence=HAND_DETECTION_CONFIDENCE,
            )

            for relative_path, source in pending:
                video_path = video_dir.joinpath(*relative_path.split("/"))
                print(f"[PROCESS] {relative_path}")
                frames, frame_count_read, skipped_count = process_video(
                    video_path,
                    face_mesh,
                    hands,
                    step,
                    require_hand=False,
                    max_dimension=max_dimension,
                )
                processed_count += 1

                record = dict(source)
                if not frames:
                    record.update(status="skipped", reason="no usable frames")
                    records[relative_path] = record
                    print(f"[SKIP] {relative_path}: no usable frames.")
                    continue

                sequence = np.asarray(frames, dtype=np.float32)
                if sequence.ndim != 2 or sequence.shape[1] != FEATURE_COUNT:
                    raise ValueError(
                        f"{video_path} must produce ({FEATURE_COUNT})-feature "
                        f"frames; received {sequence.shape}"
                    )
                if not np.isfinite(sequence).all():
                    raise ValueError(f"{video_path} contains non-finite features")

                hands_present = np.any(np.abs(sequence[:, 2:]) > 1e-6, axis=1)
                hand_indices = np.flatnonzero(hands_present)
                if len(hand_indices) < 4:
                    record.update(status="skipped", reason="fewer than four hand frames")
                    records[relative_path] = record
                    print(
                        f"[SKIP] {relative_path}: found hands in only "
                        f"{len(hand_indices)} sampled frames."
                    )
                    continue

                sequence = sequence[hand_indices[0]:hand_indices[-1] + 1]
                vector = sequence_to_vector(sequence, frame_count)
                cache_relative_path = cache_file_for_video(
                    cache_dir,
                    relative_path,
                    source,
                    frame_count,
                    step,
                    max_dimension,
                )
                cache_path = cache_dir / cache_relative_path
                save_cached_vector(cache_path, vector)

                current_stats = video_path.stat()
                if (
                    current_stats.st_size != source["source_size"]
                    or current_stats.st_mtime_ns != source["source_mtime_ns"]
                ):
                    raise RuntimeError(
                        f"{video_path} changed during processing; run preparation again."
                    )

                record.update(
                    status="ready",
                    cache_file=cache_relative_path.as_posix(),
                    sequence_frames=len(sequence),
                    video_frames=frame_count_read,
                    invalid_frames=skipped_count,
                )
                records[relative_path] = record
                print(
                    f"[SAVED] {relative_path}: {len(sequence)} sequence frames "
                    f"from {frame_count_read} video frames"
                    + (f", {skipped_count} invalid frames" if skipped_count else "")
                )
        finally:
            if face_mesh is not None:
                face_mesh.close()
            if hands is not None:
                hands.close()

    manifest = {
        "format": CACHE_FORMAT,
        "feature_schema": TEMPORAL_FEATURE_SCHEMA,
        "input_feature_count": FEATURE_COUNT,
        "frame_count": frame_count,
        "step": step,
        "max_dimension": max_dimension,
        "videos": records,
    }
    write_manifest(manifest_path, manifest)

    ready_count = sum(record["status"] == "ready" for record in records.values())
    skipped_count = len(records) - ready_count
    reused_count = len(sources) - processed_count
    print(
        f"Cache ready: {ready_count} usable video(s), {skipped_count} skipped; "
        f"processed {processed_count}, reused {reused_count}."
    )
    print(f"Saved cache manifest: {manifest_path}")


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    parser = argparse.ArgumentParser(
        description="Extract temporal features once and cache one sample per video."
    )
    parser.add_argument(
        "--video-dir",
        type=Path,
        default=ROOT_DIR / "Videos_Train",
        help="Training videos grouped into class folders",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=ROOT_DIR / "processed" / "temporal_video_cache",
    )
    parser.add_argument("--frames", type=int, default=DEFAULT_FRAME_COUNT)
    parser.add_argument("--step", type=int, default=8)
    parser.add_argument("--max-dimension", type=int, default=1280)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reprocess every video even if a matching cache is available.",
    )
    args = parser.parse_args()

    if args.frames < 2 or args.step < 1:
        parser.error("--frames must be at least 2 and --step must be at least 1")
    if args.max_dimension < 0:
        parser.error("--max-dimension cannot be negative")

    video_dir = args.video_dir
    if not video_dir.is_absolute():
        video_dir = ROOT_DIR / video_dir
    cache_dir = args.cache_dir
    if not cache_dir.is_absolute():
        cache_dir = ROOT_DIR / cache_dir

    started = time.perf_counter()
    prepare_cache(
        video_dir,
        cache_dir,
        args.frames,
        args.step,
        args.max_dimension,
        args.force,
    )
    print(f"Preparation completed in {time.perf_counter() - started:.1f}s")


if __name__ == "__main__":
    main()
