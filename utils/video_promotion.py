import re
import shutil
import unicodedata
from pathlib import Path

from utils.strings import ExpressionHandler
from utils.video_formats import VIDEO_EXTENSIONS


def _strip_accents(text):
    replaced = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    return "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )


def _lookup_key(text):
    return re.sub(r"[^a-z0-9]", "", _strip_accents(str(text)).casefold())


def build_known_class_choices():
    """Return sorted (class_key, display_label) pairs for admin labeling."""
    return sorted(
        (
            (key, display)
            for key, display in ExpressionHandler.MAPPING.items()
            if key != "bình_thường"
        ),
        key=lambda item: item[1].casefold(),
    )


def sanitize_class_name(raw_label):
    """Normalize a user/admin label into a safe class folder name."""
    cleaned = str(raw_label or "").strip()
    if not cleaned:
        raise ValueError("Tên lớp ký hiệu không được để trống.")
    if ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        raise ValueError("Tên lớp ký hiệu chứa ký tự đường dẫn không hợp lệ.")

    if cleaned in ExpressionHandler.MAPPING and cleaned != "bình_thường":
        return cleaned

    target_lookup = _lookup_key(cleaned)
    if not target_lookup:
        raise ValueError("Tên lớp ký hiệu cần chứa chữ cái hoặc chữ số.")

    canonical_matches = []
    for key, display in ExpressionHandler.MAPPING.items():
        if key == "bình_thường":
            continue
        if _lookup_key(key) == target_lookup or _lookup_key(display) == target_lookup:
            canonical_matches.append(key)
    if len(canonical_matches) == 1:
        return canonical_matches[0]

    ascii_label = _strip_accents(cleaned)
    folder_name = re.sub(r"[^A-Za-z0-9]+", "_", ascii_label).strip("_")
    if not folder_name or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", folder_name):
        raise ValueError("Tên lớp ký hiệu không hợp lệ.")
    return folder_name


def next_numbered_video_path(target_dir, suffix):
    """Choose the next sequential 01.ext filename inside target_dir."""
    normalized_suffix = suffix.lower()
    if normalized_suffix not in VIDEO_EXTENSIONS:
        raise ValueError(f"Định dạng video không được hỗ trợ: {suffix}")

    target_dir.mkdir(parents=True, exist_ok=True)
    max_index = 0
    for path in target_dir.iterdir():
        if path.is_file() and path.stem.isdigit():
            max_index = max(max_index, int(path.stem))

    candidate_index = max_index + 1
    while True:
        candidate = target_dir / f"{candidate_index:02d}{normalized_suffix}"
        if not candidate.exists():
            return candidate
        candidate_index += 1


def promote_video_file(
    source_path,
    raw_label,
    train_root=None,
    sample_root=None,
):
    """Copy an approved video into normalized train and/or sample class folders."""
    source = Path(source_path)
    if not source.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp video nguồn: {source}")
    if train_root is None and sample_root is None:
        raise ValueError("Cần chọn ít nhất một thư mục đích (Videos_Train hoặc Video_mau).")

    class_name = sanitize_class_name(raw_label)
    suffix = source.suffix.lower()
    created_paths = {}

    if train_root is not None:
        destination = next_numbered_video_path(Path(train_root) / class_name, suffix)
        shutil.copy2(source, destination)
        created_paths["train"] = destination

    if sample_root is not None:
        destination = next_numbered_video_path(Path(sample_root) / class_name, suffix)
        shutil.copy2(source, destination)
        created_paths["sample"] = destination

    return class_name, created_paths
