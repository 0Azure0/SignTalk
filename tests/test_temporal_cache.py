import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from training.Model_2_Temporal.temporal_cache import (
    CACHE_FORMAT,
    CACHE_MANIFEST_NAME,
    collect_source_signatures,
    load_temporal_dataset,
)
from utils.feature_extraction import FEATURE_COUNT
from utils.temporal_model import TEMPORAL_FEATURE_COUNT, TEMPORAL_FEATURE_SCHEMA


class TemporalCacheTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.video_dir = self.root / "videos"
        self.cache_dir = self.root / "cache"
        video_path = self.video_dir / "Hello" / "sample.mp4"
        video_path.parent.mkdir(parents=True)
        video_path.write_bytes(b"sample video")
        self.relative_video = video_path.relative_to(self.video_dir).as_posix()

        self.cache_dir.mkdir()
        cache_file = self.cache_dir / "Hello" / "sample.npy"
        cache_file.parent.mkdir()
        np.save(cache_file, np.zeros(3 * TEMPORAL_FEATURE_COUNT, dtype=np.float32))

        self.manifest = {
            "format": CACHE_FORMAT,
            "feature_schema": TEMPORAL_FEATURE_SCHEMA,
            "input_feature_count": FEATURE_COUNT,
            "frame_count": 3,
            "videos": {
                self.relative_video: {
                    **collect_source_signatures(self.video_dir)[self.relative_video],
                    "status": "ready",
                    "cache_file": "Hello/sample.npy",
                }
            },
        }
        self.write_manifest()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write_manifest(self):
        (self.cache_dir / CACHE_MANIFEST_NAME).write_text(
            json.dumps(self.manifest),
            encoding="utf-8",
        )

    def test_loads_current_cache_as_a_labeled_dataset(self):
        features, labels, class_names, frame_count, class_counts = (
            load_temporal_dataset(self.cache_dir, self.video_dir)
        )

        self.assertEqual(features.shape, (1, 3 * TEMPORAL_FEATURE_COUNT))
        np.testing.assert_array_equal(labels, [0])
        self.assertEqual(class_names, ["Hello"])
        self.assertEqual(frame_count, 3)
        self.assertEqual(class_counts, {"Hello": 1})

    def test_rejects_a_new_video_until_cache_is_prepared(self):
        new_video = self.video_dir / "Hello" / "new.mp4"
        new_video.write_bytes(b"new video")

        with self.assertRaisesRegex(ValueError, "out of date"):
            load_temporal_dataset(self.cache_dir, self.video_dir)

    def test_rejects_a_changed_video_until_cache_is_prepared(self):
        video_path = self.video_dir / "Hello" / "sample.mp4"
        video_path.write_bytes(b"changed video content")

        with self.assertRaisesRegex(ValueError, "out of date"):
            load_temporal_dataset(self.cache_dir, self.video_dir)

    def test_rejects_malformed_source_records(self):
        self.manifest["videos"][self.relative_video] = None
        self.write_manifest()

        with self.assertRaisesRegex(ValueError, "Invalid cache record"):
            load_temporal_dataset(self.cache_dir, self.video_dir)

    def test_rejects_cache_with_wrong_input_feature_count(self):
        self.manifest["input_feature_count"] = FEATURE_COUNT + 1
        self.write_manifest()

        with self.assertRaisesRegex(ValueError, "input feature count"):
            load_temporal_dataset(self.cache_dir, self.video_dir)

    def test_rejects_cached_vector_with_wrong_shape(self):
        np.save(
            self.cache_dir / "Hello" / "sample.npy",
            np.zeros(2 * TEMPORAL_FEATURE_COUNT, dtype=np.float32),
        )

        with self.assertRaisesRegex(ValueError, "must have shape"):
            load_temporal_dataset(self.cache_dir, self.video_dir)


if __name__ == "__main__":
    unittest.main()
