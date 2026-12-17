import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent


ROOT_DIR = Path(__file__).resolve().parents[1]


class VideoContributionTests(unittest.TestCase):
    def test_upload_validation_and_admin_approve_move(self):
        with tempfile.TemporaryDirectory(prefix="signtalk-videos-") as directory:
            environment = os.environ.copy()
            environment["SIGNTALK_DATABASE_PATH"] = str(
                Path(directory) / "users.sqlite3"
            )
            script = dedent(
                '''
                import io
                import os
                import tempfile
                from pathlib import Path
                from werkzeug.security import generate_password_hash

                import app

                root = Path(tempfile.gettempdir()) / ("signtalk-test-" + os.urandom(6).hex())
                app.VIDEO_TEMP_DIRECTORY = root / "Video_temp"
                app.VIDEO_UPDATE_DIRECTORY = root / "Video_update"
                app.VIDEO_REJECTED_DIRECTORY = root / "Video_rejected"
                for directory in (app.VIDEO_TEMP_DIRECTORY, app.VIDEO_UPDATE_DIRECTORY, app.VIDEO_REJECTED_DIRECTORY):
                    directory.mkdir(parents=True, exist_ok=True)

                with app.get_db_connection() as connection:
                    connection.execute(
                        "INSERT INTO users (username, display_name, password_hash, role) VALUES (?, ?, ?, 'user')",
                        ("contributor", "Contributor", generate_password_hash("Password-123")),
                    )
                    connection.execute(
                        "INSERT INTO users (username, display_name, password_hash, role) VALUES (?, ?, ?, 'admin')",
                        ("admin", "Admin", generate_password_hash("Password-123")),
                    )

                client = app.app.test_client()
                client.get("/login")
                with client.session_transaction() as session:
                    token = session["_csrf_token"]
                login = client.post("/login", data={"username": "contributor", "password": "Password-123", "csrf_token": token}, follow_redirects=False)
                assert login.status_code == 302
                client.get("/share-signs")
                with client.session_transaction() as session:
                    token = session["_csrf_token"]
                response = client.post(
                    "/share-signs",
                    data={
                        "csrf_token": token,
                        "meaning": "Xin chao",
                        "note": "Test",
                        "video": (io.BytesIO(b"not-a-video"), "bad.txt"),
                    },
                    content_type="multipart/form-data",
                )
                assert response.status_code == 200

                client.post("/logout", data={"csrf_token": token})
                client.get("/login")
                with client.session_transaction() as session:
                    login_token = session["_csrf_token"]
                login = client.post("/login", data={"username": "admin", "password": "Password-123", "csrf_token": login_token})
                client.get("/admin")
                with client.session_transaction() as session:
                    admin_token = session["_csrf_token"]
                    admin_id = session["user_id"]
                with app.get_db_connection() as connection:
                    contributor = connection.execute("SELECT id FROM users WHERE username='contributor'").fetchone()
                    stored_name = "approved-test.webm"
                    source = app.VIDEO_TEMP_DIRECTORY / stored_name
                    source.write_bytes(b"video")
                    connection.execute(
                        """
                        INSERT INTO video_contributions (
                            original_name, stored_name, storage_path, meaning, note,
                            contributor_id, status, content_type, size_bytes,
                            duration_seconds, width, height, frame_count
                        ) VALUES (?, ?, ?, 'Xin chao', '', ?, 'PENDING', 'video/webm', 5, 3, 640, 360, 90)
                        """,
                        ("test.webm", stored_name, str(source), contributor["id"]),
                    )
                    video_id = connection.execute("SELECT id FROM video_contributions").fetchone()["id"]
                response = client.post(
                    "/admin/videos",
                    data={"csrf_token": admin_token, "video_id": str(video_id), "action": "approve"},
                )
                assert response.status_code == 302
                with app.get_db_connection() as connection:
                    video = connection.execute("SELECT * FROM video_contributions WHERE id=?", (video_id,)).fetchone()
                assert video["status"] == "APPROVED"
                assert video["reviewed_by"] == admin_id
                assert (app.VIDEO_UPDATE_DIRECTORY / stored_name).is_file()
                assert not (app.VIDEO_TEMP_DIRECTORY / stored_name).exists()
                rejected_name = "rejected-test.webm"
                rejected_source = app.VIDEO_TEMP_DIRECTORY / rejected_name
                rejected_source.write_bytes(b"video")
                with app.get_db_connection() as connection:
                    connection.execute(
                        """
                        INSERT INTO video_contributions (
                            original_name, stored_name, storage_path, meaning, note,
                            contributor_id, status, content_type, size_bytes
                        ) VALUES ('test.webm', ?, ?, 'Xin loi', '', ?, 'PENDING', 'video/webm', 5)
                        """,
                        (rejected_name, str(rejected_source), contributor["id"]),
                    )
                    rejected_id = connection.execute(
                        "SELECT id FROM video_contributions WHERE stored_name=?",
                        (rejected_name,),
                    ).fetchone()["id"]
                response = client.post(
                    "/admin/videos",
                    data={
                        "csrf_token": admin_token,
                        "video_id": str(rejected_id),
                        "action": "reject",
                        "rejection_reason": "Ky hieu trong video chua ro rang.",
                    },
                )
                assert response.status_code == 302
                with app.get_db_connection() as connection:
                    rejected = connection.execute(
                        "SELECT * FROM video_contributions WHERE id=?",
                        (rejected_id,),
                    ).fetchone()
                assert rejected["status"] == "REJECTED"
                assert rejected["rejection_reason"]
                assert (app.VIDEO_REJECTED_DIRECTORY / rejected_name).is_file()
                assert not rejected_source.exists()
                '''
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
        self.assertEqual(result.returncode, 0, msg=f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")


if __name__ == "__main__":
    unittest.main()
