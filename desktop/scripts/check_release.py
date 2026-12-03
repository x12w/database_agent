"""Reject local state in staged resources. Never print credential values."""
import os
import sys
from pathlib import Path

PRIVATE = {"preferences.json", "profiles.json", "model.key", "mysql-client.cnf"}


def check(root: Path, key: str = "") -> int:
    needles = [key.encode(), key.encode("utf-16-le")] if key else []
    overlap = max(map(len, needles), default=1)
    count = 0
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        count += 1
        name = path.name.lower()
        if name.startswith(".env") or name in PRIVATE or name.endswith((".sqlite", ".sqlite3", ".pem.key")):
            raise SystemExit("Release contains a private configuration or database file")
        if needles:
            with path.open("rb") as stream:
                tail = b""
                while block := stream.read(1024 * 1024):
                    data = tail + block
                    if any(needle in data for needle in needles):
                        raise SystemExit("Release contains a local credential")
                    tail = data[-overlap:]
    if not count:
        raise SystemExit("Empty release")
    return count


if __name__ == "__main__":
    key_file = os.getenv("DBCHAT_VERIFY_KEY_FILE")
    key = Path(key_file).read_text(encoding="utf-8").strip() if key_file else ""
    if key_file and not key:
        raise SystemExit("Empty verification key file")
    print("Checked", check(Path(sys.argv[1]), key), "files. Local key comparison:", bool(key))
