import argparse
import base64
import json
import os
from pathlib import Path
import sqlite3

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

import backup_service


def _cipher_for_rotation(old_key: bytes, new_key: bytes) -> MultiFernet:
    new_cipher, old_cipher = Fernet(new_key), Fernet(old_key)
    if base64.urlsafe_b64decode(old_key) == base64.urlsafe_b64decode(new_key):
        raise ValueError("Der alte und der neue Schlüssel müssen verschieden sein.")
    return MultiFernet([new_cipher, old_cipher])


def _rotate_note(cipher: MultiFernet, title: str, content: str) -> tuple[str, str]:
    try:
        title_bytes = title.encode("ascii")
        content_bytes = content.encode("ascii")
        cipher.decrypt(title_bytes).decode("utf-8")
        cipher.decrypt(content_bytes).decode("utf-8")
        return cipher.rotate(title_bytes).decode("ascii"), cipher.rotate(content_bytes).decode("ascii")
    except (AttributeError, InvalidToken, UnicodeError) as error:
        raise ValueError("Eine Notiz kann mit den angegebenen Schlüsseln nicht gelesen werden.") from error


def rotate_copy(source: Path, destination: Path, old_key: bytes, new_key: bytes) -> int:
    cipher = _cipher_for_rotation(old_key, new_key)
    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError("Die Quelldatenbank ist keine Datei.")
    if any(os.path.lexists(str(destination) + suffix) for suffix in ("-wal", "-shm", "-journal")):
        raise FileExistsError("Für die Zieldatenbank existieren bereits SQLite-Begleitdateien.")

    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    completed = False
    try:
        source_conn = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
        try:
            copy_conn = sqlite3.connect(destination)
            try:
                source_conn.backup(copy_conn)
                if copy_conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Die kopierte Datenbank hat eine fehlgeschlagene Integritätsprüfung.")
                columns = copy_conn.execute("PRAGMA table_info(notes)").fetchall()
                if [row[1] for row in columns if row[5]] != ["id"]:
                    raise ValueError("Die Notiztabelle hat keinen unterstützten Primärschlüssel.")
                if copy_conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'notes'"
                ).fetchone():
                    raise ValueError("Die Notiztabelle enthält nicht unterstützte Trigger.")
                copy_conn.execute("PRAGMA secure_delete = ON")
                rows = copy_conn.execute("SELECT id, title, content FROM notes ORDER BY id").fetchall()
                with copy_conn:
                    for note_id, title, content in rows:
                        new_title, new_content = _rotate_note(cipher, title, content)
                        copy_conn.execute(
                            "UPDATE notes SET title = ?, content = ? WHERE id = ?",
                            (new_title, new_content, note_id),
                        )
                copy_conn.execute("VACUUM")
                if copy_conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Die umverschlüsselte Kopie hat eine fehlgeschlagene Integritätsprüfung.")
            finally:
                copy_conn.close()
        finally:
            source_conn.close()
        completed = True
        return len(rows)
    finally:
        if not completed:
            destination.unlink(missing_ok=True)


def rotate_backup_copy(source: Path, destination: Path, old_key: bytes, new_key: bytes) -> int:
    cipher = _cipher_for_rotation(old_key, new_key)
    payload = backup_service._load_backup(source)
    notes = next((table for table in payload["tables"] if table["name"] == "notes"), None)
    count = 0
    if notes is not None:
        try:
            title_index = notes["columns"].index("title")
            content_index = notes["columns"].index("content")
        except ValueError as error:
            raise ValueError("Die Notiztabelle im Backup ist nicht unterstützt.") from error
        for row in notes["rows"]:
            row[title_index], row[content_index] = _rotate_note(
                cipher, row[title_index], row[content_index]
            )
            count += 1

    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    completed = False
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as backup_file:
            json.dump(payload, backup_file, ensure_ascii=False, separators=(",", ":"))
            backup_file.write("\n")
            backup_file.flush()
            os.fsync(backup_file.fileno())
        completed = True
        return count
    finally:
        if not completed:
            destination.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Erstellt eine separate Kopie mit umverschlüsselten Notizen."
    )
    parser.add_argument("source", type=Path, help="Pfad zu einer stillgelegten Datenbank- oder Backupkopie")
    parser.add_argument("destination", type=Path, help="Pfad für die neu zu erstellende Datenbankkopie")
    parser.add_argument("--format", choices=("sqlite", "backup"), default="sqlite", help="Format der Quelldatei")
    parser.add_argument("--old-key-file", type=Path, required=True, help="Datei mit dem bisherigen Schlüssel")
    parser.add_argument("--new-key-file", type=Path, required=True, help="Datei mit dem neuen Schlüssel")
    args = parser.parse_args()
    try:
        rotate = rotate_backup_copy if args.format == "backup" else rotate_copy
        count = rotate(
            args.source, args.destination,
            args.old_key_file.read_bytes().strip(), args.new_key_file.read_bytes().strip(),
        )
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Umverschlüsselung fehlgeschlagen: {error}\n")
    print(f"Separate Kopie erstellt; {count} Notizen umverschlüsselt.")


if __name__ == "__main__":
    main()
