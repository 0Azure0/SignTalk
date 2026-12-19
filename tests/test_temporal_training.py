import unittest

import numpy as np

from training.Model_2_Temporal.train_temporal_model import (
    canonicalize_labels,
    combine_training_data,
    evaluate_predictions,
)


class TemporalTrainingTests(unittest.TestCase):
    def test_canonicalizes_validation_label_to_live_model_label(self):
        labels = canonicalize_labels(
            np.asarray(["Xin_chao", "Xin_loi"]),
            {"xin_chào", "Xin_loi"},
        )

        self.assertEqual(labels.tolist(), ["xin_chào", "Xin_loi"])

    def test_adds_validation_samples_to_final_training_data(self):
        train_features = np.asarray([[1.0], [2.0]], dtype=np.float32)
        train_labels = np.asarray(["A", "B"])
        validation_features = np.asarray([[3.0]], dtype=np.float32)
        validation_labels = np.asarray(["C"])

        features, labels = combine_training_data(
            train_features,
            train_labels,
            (validation_features, validation_labels),
        )

        np.testing.assert_array_equal(features, [[1.0], [2.0], [3.0]])
        np.testing.assert_array_equal(labels, ["A", "B", "C"])

    def test_reports_validation_classes_missing_from_training(self):
        report = evaluate_predictions(
            np.asarray(["A", "New"]),
            ["A", "A"],
            "Validation",
        )

        self.assertIn("Accuracy: 0.500000", report)
        self.assertIn("New", report)


if __name__ == "__main__":
    unittest.main()
