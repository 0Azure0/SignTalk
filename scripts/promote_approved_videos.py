import argparse
import os
import sqlite3
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.video_promotion import promote_video_file, sanitize_class_name


DEFAULT_DB_PATH = Path(
    os.environ.get("SIGNTALK_DATABASE_PATH", str(ROOT_DIR / "data" / "users.sqlite3"))
).expanduser()


def list_approved_videos(connection):
    rows = connection.execute(
        """
        SELECT id, stored_name, storage_path, meaning, promoted_label, promoted_targets
        FROM video_contributions
        WHERE status = 'APPROVED'
        ORDER BY id ASC
        """
    ).fetchall()
    if not rows:
        print("Không có video APPROVED nào trong cơ sở dữ liệu.")
        return 0
    for row in rows:
        status = (
            f"Đã gán nhãn: {row['promoted_label']} ({row['promoted_targets']})"
            if row["promoted_label"]
            else "Chưa phân loại"
        )
        print(
            f"[{row['id']}] meaning='{row['meaning']}' "
            f"file='{row['stored_name']}' -> {status}"
        )
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Gán nhãn chuẩn hóa và đưa video APPROVED từ Video_update/ vào Videos_Train/ và Video_mau/."
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--list", action="store_true", help="Liệt kê các video APPROVED")
    parser.add_argument("--id", type=int, help="ID bản ghi video_contributions cần phân loại")
    parser.add_argument("--label", help="Tên lớp chuẩn hóa (ví dụ: Dia_chi hoặc 'Địa chỉ')")
    parser.add_argument("--no-train", action="store_true", help="Không copy vào Videos_Train/")
    parser.add_argument("--with-sample", action="store_true", help="Copy thêm vào Video_mau/")
    args = parser.parse_args()

    connection = sqlite3.connect(args.db)
    connection.row_factory = sqlite3.Row
    try:
        if args.list:
            return list_approved_videos(connection)

        if args.id is None:
            parser.error("Hãy truyền --list hoặc --id <video_id>.")

        row = connection.execute(
            "SELECT * FROM video_contributions WHERE id = ? AND status = 'APPROVED'",
            (args.id,),
        ).fetchone()
        if row is None:
            print(f"[LOI] Không tìm thấy video APPROVED với id={args.id}.")
            return 1

        raw_label = args.label or row["meaning"]
        class_name = sanitize_class_name(raw_label)
        train_root = None if args.no_train else ROOT_DIR / "Videos_Train"
        sample_root = ROOT_DIR / "Video_mau" if args.with_sample else None

        source = Path(row["storage_path"])
        if not source.is_file():
            source = ROOT_DIR / "Video_update" / row["stored_name"]

        class_name, created = promote_video_file(
            source,
            class_name,
            train_root=train_root,
            sample_root=sample_root,
        )
        targets = ",".join(
            f"{'Videos_Train' if key == 'train' else 'Video_mau'}/{class_name}/{path.name}"
            for key, path in created.items()
        )
        connection.execute(
            """
            UPDATE video_contributions
            SET promoted_label = ?, promoted_targets = ?, promoted_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (class_name, targets, args.id),
        )
        connection.commit()
        print(f"Đã phân loại video #{args.id} -> lớp '{class_name}': {targets}")
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
