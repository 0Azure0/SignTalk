import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent


ROOT_DIR = Path(__file__).resolve().parents[1]


class VisitStatsTests(unittest.TestCase):
    def test_counts_page_views_in_24_hour_7_day_and_30_day_windows(self):
        with tempfile.TemporaryDirectory(prefix="signtalk-visits-") as directory:
            environment = os.environ.copy()
            environment["SIGNTALK_DATABASE_PATH"] = str(
                Path(directory) / "users.sqlite3"
            )
            environment.pop("SIGNTALK_ADMIN_USERNAME", None)
            environment.pop("SIGNTALK_ADMIN_PASSWORD", None)
            script = dedent(
                """
                import time
                import app

                client = app.app.test_client()
                assert app.get_visit_stats() == {"day": 0, "week": 0, "month": 0}
                assert client.get("/login").status_code == 200
                assert client.get("/static/css/style.css").status_code == 200
                assert client.get("/admin").status_code == 302

                now = int(time.time())
                with app.get_db_connection() as connection:
                    connection.executemany(
                        "INSERT INTO page_visits (visited_at) VALUES (?)",
                        [
                            (now - 2 * 24 * 60 * 60,),
                            (now - 10 * 24 * 60 * 60,),
                            (now - 31 * 24 * 60 * 60,),
                        ],
                    )

                assert app.get_visit_stats() == {"day": 1, "week": 2, "month": 3}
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
