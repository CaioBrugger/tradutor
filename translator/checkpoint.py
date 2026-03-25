import json
import os


def _checkpoint_path(file_path: str) -> str:
    base, _ = os.path.splitext(file_path)
    return base + ".progress.json"


def save(file_path: str, data: dict):
    path = _checkpoint_path(file_path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load(file_path: str) -> dict | None:
    path = _checkpoint_path(file_path)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def delete(file_path: str):
    path = _checkpoint_path(file_path)
    if os.path.exists(path):
        os.remove(path)
