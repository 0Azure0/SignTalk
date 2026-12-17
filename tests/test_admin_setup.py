import builtins
import getpass
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import check_password_hash

import scripts.admin_setup as admin_setup


class AdminSetupTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.original_database_path = admin_setup.DATABASE_PATH
        admin_setup.DATABASE_PATH = Path(self.temporary_directory.name) / "users.sqlite3"

    def tearDown(self):
        admin_setup.DATABASE_PATH = self.original_database_path
        self.temporary_directory.cleanup()

    def test_creates_admin_with_hashed_password(self):
        with patch.object(builtins, "input", return_value="first-admin"), patch.object(
            getpass,
            "getpass",
            side_effect=["Initial-Password-123", "Initial-Password-123"],
        ):
            self.assertEqual(admin_setup.main(), 0)

        with closing(sqlite3.connect(admin_setup.DATABASE_PATH)) as connection:
            username, password_hash, role = connection.execute(
                "SELECT username, password_hash, role FROM users"
            ).fetchone()

        self.assertEqual((username, role), ("first-admin", "admin"))
        self.assertTrue(check_password_hash(password_hash, "Initial-Password-123"))

    def test_existing_admin_can_skip_or_change_password(self):
        with patch.object(builtins, "input", return_value="first-admin"), patch.object(
            getpass,
            "getpass",
            side_effect=["Initial-Password-123", "Initial-Password-123"],
        ):
            admin_setup.main()

        with patch.object(getpass, "getpass", return_value=""):
            self.assertEqual(admin_setup.main(), 0)

        with patch.object(
            getpass,
            "getpass",
            side_effect=["Updated-Password-456", "Updated-Password-456"],
        ):
            self.assertEqual(admin_setup.main(), 0)

        with closing(sqlite3.connect(admin_setup.DATABASE_PATH)) as connection:
            password_hash = connection.execute(
                "SELECT password_hash FROM users WHERE role = 'admin'"
            ).fetchone()[0]

        self.assertTrue(check_password_hash(password_hash, "Updated-Password-456"))
        self.assertFalse(check_password_hash(password_hash, "Initial-Password-123"))


if __name__ == "__main__":
    unittest.main()
