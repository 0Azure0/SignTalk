import unittest

import numpy as np

from utils.temporal_model import (
    DEFAULT_FRAME_COUNT,
    TEMPORAL_FEATURE_COUNT,
    TemporalClassificationModel,
    sequence_to_vector,
)


def sample_sequence(wrist_offset=0.0):
    sequence = np.zeros((4, 86), dtype=np.float32)
    sequence[:, :2] = (0.5, 0.35)
    for frame_index in range(len(sequence)):
        for point_index in range(21):
            x = 0.3 + wrist_offset + point_index * 0.003
            y = 0.4 + point_index * 0.002
            sequence[frame_index, 2 + point_index * 2:4 + point_index * 2] = (
                x,
                y,
            )
    return sequence


class TemporalModelTests(unittest.TestCase):
    def test_builds_fixed_length_temporal_feature_vector(self):
        vector = sequence_to_vector(sample_sequence())

        self.assertEqual(
            vector.shape,
            (DEFAULT_FRAME_COUNT * TEMPORAL_FEATURE_COUNT,),
        )
        self.assertTrue(np.isfinite(vector).all())

    def test_preserves_hand_motion_after_normalizing_hand_shape(self):
        static = sequence_to_vector(sample_sequence())
        moving = sample_sequence()
        moving[:, 2:44:2] += np.linspace(0, 0.2, len(moving))[:, None]
        moving_vector = sequence_to_vector(moving)

        self.assertFalse(np.allclose(static, moving_vector))

    def test_rejects_a_sequence_with_the_wrong_feature_schema(self):
        with self.assertRaises(ValueError):
            sequence_to_vector(np.zeros((4, 85), dtype=np.float32))

    def test_predicts_using_the_artifact_label_mapping(self):
        class FixedClassifier:
            def predict(self, features):
                if features.shape != (1, DEFAULT_FRAME_COUNT * TEMPORAL_FEATURE_COUNT):
                    raise AssertionError("Unexpected temporal feature shape")
                return np.asarray([0])

        model = TemporalClassificationModel(
            FixedClassifier(),
            {0: "Xin_loi"},
            DEFAULT_FRAME_COUNT,
        )

        self.assertEqual(model.predict(sample_sequence()), "Xin_loi")


if __name__ == "__main__":
    unittest.main()
