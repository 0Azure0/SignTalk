import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import numpy as np

from utils.feature_extraction import extract_face_result
from utils.video_promotion import promote_video_file, sanitize_class_name


ROOT_DIR = Path(__file__).resolve().parents[1]


class Stage1UnitTests(unittest.TestCase):
    def test_extract_face_result_supports_face_detection_and_face_mesh(self):
        detection_result = SimpleNamespace(
            detections=[
                SimpleNamespace(
                    location_data=SimpleNamespace(
                        relative_bounding_box=SimpleNamespace(
                            xmin=0.2,
                            ymin=0.1,
                            width=0.4,
                            height=0.6,
                        )
                    )
                )
            ]
        )
        np.testing.assert_allclose(
            extract_face_result(detection_result),
            np.array([0.4, 0.4], dtype=np.float32),
            atol=1e-6,
        )

        mesh_result = SimpleNamespace(
            multi_face_landmarks=[
                SimpleNamespace(
                    landmark=[
                        SimpleNamespace(x=0.2, y=0.4),
                        SimpleNamespace(x=0.6, y=0.8),
                    ]
                )
            ]
        )
        np.testing.assert_allclose(
            extract_face_result(mesh_result),
            np.array([0.4, 0.6], dtype=np.float32),
            atol=1e-6,
        )
        np.testing.assert_allclose(
            extract_face_result(SimpleNamespace(detections=None)),
            np.array([0.0, 0.0], dtype=np.float32),
        )

    def test_sanitize_class_name_and_promote_video_file(self):
        self.assertEqual(sanitize_class_name("Địa chỉ"), "Dia_chi")
        self.assertEqual(sanitize_class_name("Xin lỗi"), "Xin_loi")
        self.assertEqual(sanitize_class_name("Từ mới thử nghiệm"), "Tu_moi_thu_nghiem")
        with self.assertRaises(ValueError):
            sanitize_class_name("../escape")

        with tempfile.TemporaryDirectory(prefix="signtalk-promote-") as directory:
            root = Path(directory)
            source = root / "sample.webm"
            source.write_bytes(b"fake-webm")
            train_root = root / "Videos_Train"
            sample_root = root / "Video_mau"

            class_name, created = promote_video_file(
                source,
                "Địa chỉ",
                train_root=train_root,
                sample_root=sample_root,
            )
            self.assertEqual(class_name, "Dia_chi")
            self.assertEqual(created["train"], train_root / "Dia_chi" / "01.webm")
            self.assertEqual(created["sample"], sample_root / "Dia_chi" / "01.webm")
            self.assertTrue(created["train"].is_file())
            self.assertTrue(created["sample"].is_file())

            _, created_second = promote_video_file(
                source,
                "Dia_chi",
                train_root=train_root,
                sample_root=None,
            )
            self.assertEqual(created_second["train"], train_root / "Dia_chi" / "02.webm")

    def test_persistent_secret_key_csrf_rate_limit_templates_and_promote_route(self):
        with tempfile.TemporaryDirectory(prefix="signtalk-stage1-") as directory:
            temp_root = Path(directory)
            environment = os.environ.copy()
            environment["SIGNTALK_DATABASE_PATH"] = str(temp_root / "users.sqlite3")
            environment.pop("SIGNTALK_SECRET_KEY", None)
            environment.pop("SIGNTALK_SECRET_KEY_PATH", None)
            environment.pop("SIGNTALK_DISABLE_RATE_LIMIT", None)

            script = dedent(
                """
                import tempfile
                from pathlib import Path
                from werkzeug.security import generate_password_hash

                import app

                key_file = app.DATABASE_PATH.parent / ".secret_key"
                assert key_file.is_file(), "Secret key file should be created"
                first_key = app.app.secret_key
                assert app.load_or_create_secret_key() == first_key

                root = Path(tempfile.gettempdir()) / ("signtalk-s1-" + key_file.read_text()[:8])
                app.VIDEO_UPDATE_DIRECTORY = root / "Video_update"
                app.VIDEO_TRAIN_DIRECTORY = root / "Videos_Train"
                app.VIDEO_SAMPLE_DIRECTORY = root / "Video_mau"
                app.VIDEO_UPDATE_DIRECTORY.mkdir(parents=True, exist_ok=True)

                with app.get_db_connection() as connection:
                    connection.execute(
                        "INSERT INTO users (username, display_name, password_hash, role) VALUES (?, ?, ?, 'admin')",
                        ("admin", "Quản trị", generate_password_hash("Password-123")),
                    )
                    admin_id = connection.execute("SELECT id FROM users WHERE username='admin'").fetchone()["id"]
                    stored_name = "approved-demo.webm"
                    video_file = app.VIDEO_UPDATE_DIRECTORY / stored_name
                    video_file.write_bytes(b"demo-video")
                    connection.execute(
                        \"\"\"
                        INSERT INTO video_contributions (
                            original_name, stored_name, storage_path, meaning, note,
                            contributor_id, status, reviewed_by
                        ) VALUES (?, ?, ?, 'Địa chỉ', '', ?, 'APPROVED', ?)
                        \"\"\",
                        ("demo.webm", stored_name, str(video_file), admin_id, admin_id),
                    )
                    video_id = connection.execute("SELECT id FROM video_contributions").fetchone()["id"]

                client = app.app.test_client()
                client.get("/login")
                with client.session_transaction() as session:
                    login_csrf = session["_csrf_token"]
                login_resp = client.post(
                    "/login",
                    data={"username": "admin", "password": "Password-123", "csrf_token": login_csrf},
                    follow_redirects=False,
                )
                assert login_resp.status_code == 302

                for route in ("/", "/guide", "/reviews", "/contribute", "/share-signs", "/admin", "/admin/videos"):
                    page = client.get(route)
                    assert page.status_code == 200, f"Route {route} failed with {page.status_code}"
                    html = page.get_data(as_text=True)
                    assert "fonts.googleapis.com" in html
                    assert 'action="/logout"' in html

                with client.session_transaction() as session:
                    csrf_token = session["_csrf_token"]

                # /api/predict must reject missing CSRF
                no_csrf = client.post("/api/predict", data=b"", content_type="image/jpeg")
                assert no_csrf.status_code == 400

                # /api/predict with valid CSRF passes CSRF validation (returns 400 for empty image, not CSRF error)
                with_csrf = client.post(
                    "/api/predict",
                    data=b"",
                    content_type="image/jpeg",
                    headers={"X-CSRF-Token": csrf_token},
                )
                assert with_csrf.status_code == 400
                assert "hình ảnh" in with_csrf.get_json()["error"]

                # Promote approved video into Videos_Train and Video_mau
                promote_resp = client.post(
                    "/admin/videos",
                    data={
                        "csrf_token": csrf_token,
                        "video_id": str(video_id),
                        "action": "promote",
                        "class_label": "Địa chỉ",
                        "target_train": "1",
                        "target_sample": "1",
                    },
                    follow_redirects=False,
                )
                assert promote_resp.status_code == 302
                assert (app.VIDEO_TRAIN_DIRECTORY / "Dia_chi" / "01.webm").is_file()
                assert (app.VIDEO_SAMPLE_DIRECTORY / "Dia_chi" / "01.webm").is_file()

                with app.get_db_connection() as connection:
                    promoted = connection.execute(
                        "SELECT promoted_label, promoted_targets FROM video_contributions WHERE id = ?",
                        (video_id,),
                    ).fetchone()
                assert promoted["promoted_label"] == "Dia_chi"
                assert "Videos_Train/Dia_chi/01.webm" in promoted["promoted_targets"]
                assert "Video_mau/Dia_chi/01.webm" in promoted["promoted_targets"]

                # Rate limit test on /login using a fresh unauthenticated client
                anon = app.app.test_client()
                anon.get("/login")
                with anon.session_transaction() as session:
                    anon_csrf = session["_csrf_token"]
                statuses = []
                for _ in range(11):
                    resp = anon.post(
                        "/login",
                        data={"username": "nobody", "password": "wrong", "csrf_token": anon_csrf},
                    )
                    statuses.append(resp.status_code)
                assert statuses[-1] == 429, f"Expected 429 on 11th login attempt, got {statuses}"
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
