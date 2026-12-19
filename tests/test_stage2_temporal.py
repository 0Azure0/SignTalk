import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

import numpy as np

from utils.temporal_model import (
    DEFAULT_FRAME_COUNT,
    TEMPORAL_FEATURE_COUNT,
    TemporalClassificationModel,
    TemporalFeatureTransformer,
    augment_temporal_vectors,
    sequence_to_vector,
)


ROOT_DIR = Path(__file__).resolve().parents[1]


def _make_sequence(offset_x=0.0):
    sequence = np.zeros((6, 86), dtype=np.float32)
    sequence[:, :2] = (0.5 + offset_x, 0.35)
    for frame_index in range(len(sequence)):
        for point_index in range(21):
            sequence[frame_index, 2 + point_index * 2] = (
                0.3 + offset_x + point_index * 0.004 + frame_index * 0.01
            )
            sequence[frame_index, 3 + point_index * 2] = (
                0.4 + point_index * 0.003
            )
    return sequence


class Model2UpgradeTests(unittest.TestCase):
    def test_temporal_feature_transformer_is_invariant_to_frame_shift(self):
        v1 = sequence_to_vector(_make_sequence(offset_x=0.0), DEFAULT_FRAME_COUNT)
        v2 = sequence_to_vector(_make_sequence(offset_x=0.25), DEFAULT_FRAME_COUNT)

        transformer = TemporalFeatureTransformer(frame_count=DEFAULT_FRAME_COUNT)
        out = transformer.transform(np.vstack([v1, v2]))

        self.assertEqual(out.ndim, 2)
        self.assertEqual(out.shape[0], 2)
        self.assertTrue(np.isfinite(out).all())
        np.testing.assert_allclose(out[0], out[1], atol=1e-5)

    def test_augment_temporal_vectors_expands_training_samples_preserving_shape(self):
        v1 = sequence_to_vector(_make_sequence(offset_x=0.0), DEFAULT_FRAME_COUNT)
        v2 = sequence_to_vector(_make_sequence(offset_x=0.1), DEFAULT_FRAME_COUNT)
        X = np.vstack([v1, v2])
        y = np.asarray([0, 1], dtype=np.int64)

        aug_X, aug_y = augment_temporal_vectors(X, y, frame_count=DEFAULT_FRAME_COUNT)
        self.assertEqual(aug_X.shape, (6, DEFAULT_FRAME_COUNT * TEMPORAL_FEATURE_COUNT))
        self.assertEqual(aug_y.tolist(), [0, 1, 0, 1, 0, 1])
        self.assertTrue(np.isfinite(aug_X).all())

    def test_predict_with_confidence_returns_label_and_probability(self):
        class ProbaClassifier:
            classes_ = np.asarray([0, 1])

            def predict_proba(self, features):
                return np.asarray([[0.15, 0.85]], dtype=np.float32)

        model = TemporalClassificationModel(
            ProbaClassifier(),
            {0: "Am_ap", 1: "Dia_chi"},
            DEFAULT_FRAME_COUNT,
        )
        label, confidence = model.predict_with_confidence(_make_sequence())
        self.assertEqual(label, "Dia_chi")
        self.assertAlmostEqual(confidence, 0.85, places=5)

    def test_predict_sequence_api_runs_temporal_model_and_returns_confidence(self):
        with tempfile.TemporaryDirectory(prefix="signtalk-m2-") as directory:
            environment = os.environ.copy()
            environment["SIGNTALK_DATABASE_PATH"] = str(
                Path(directory) / "users.sqlite3"
            )
            script = dedent(
                """
                import numpy as np
                from werkzeug.security import generate_password_hash

                import app

                with app.get_db_connection() as connection:
                    connection.execute(
                        "INSERT INTO users (username, display_name, password_hash, role) VALUES (?, ?, ?, 'user')",
                        ("tester", "Tester", generate_password_hash("Password-123")),
                    )
                    connection.execute(
                        "INSERT INTO system_settings (key, value) VALUES ('active_model', '2') "
                        "ON CONFLICT(key) DO UPDATE SET value = '2'"
                    )

                client = app.app.test_client()
                client.get("/login")
                with client.session_transaction() as session:
                    login_csrf = session["_csrf_token"]
                client.post(
                    "/login",
                    data={"username": "tester", "password": "Password-123", "csrf_token": login_csrf},
                )
                client.get("/")
                with client.session_transaction() as session:
                    csrf_token = session["_csrf_token"]

                seq = np.zeros((6, 86), dtype=np.float32)
                seq[:, :2] = (0.5, 0.35)
                for frame_index in range(6):
                    for point_index in range(21):
                        seq[frame_index, 2 + point_index * 2] = 0.3 + point_index * 0.004
                        seq[frame_index, 3 + point_index * 2] = 0.4 + point_index * 0.003

                resp = client.post(
                    "/api/predict_sequence",
                    json={"sequence": seq.tolist(), "fallback_label": "bình_thường"},
                    headers={"X-CSRF-Token": csrf_token},
                )
                assert resp.status_code == 200, resp.get_data(as_text=True)
                data = resp.get_json()
                assert data["used_temporal_model"] is True
                assert isinstance(data["confidence"], float)
                assert 0.0 <= data["confidence"] <= 1.0
                assert data["label"] in app.temporal_model.id_to_label.values()
                """
            )
            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=ROOT_DIR,
                env=environment,
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
        self.assertEqual(
            result.returncode,
            0,
            msg=f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
