"""Inventory the physical checkout and select a reader by dataset path."""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import subprocess

from .model import canonical


PIN = "3cfed5eebc228d1e5873160a139c9e3eee271046"


def adapter_name(path: str) -> str | None:
    file = Path(path)
    group = file.parts[0]
    if group == "database" and file.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
        return "database"
    if path in {"emails/emails.json", "slack/messages.json", "slack/channels.json", "slack/users.json"}:
        return "comms"
    if group == "logs" and file.suffix.lower() in {".log", ".csv", ".json"}:
        return "logs"
    if path == "README.md" or group == "documents" or path.startswith("emails/attachments/"):
        if file.suffix.lower() in {".pdf", ".docx", ".md", ".txt"}:
            return "documents"
    return None


def reader(name: str):
    from .adapters import comms, database, documents, logs
    return {"database": database, "comms": comms, "documents": documents, "logs": logs}[name].parse


def checksum(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def source_path(root: Path, relative: str) -> Path:
    path = (root / relative).resolve(strict=True)
    if not path.is_relative_to(root.resolve()) or Path(relative).is_absolute():
        raise ValueError(f"Source path escapes dataset: {relative}")
    return path


def protect_raw(root: Path, output: Path) -> None:
    if output.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Output must be outside the raw dataset: {output}")
    if output.is_file() and output.stat().st_nlink > 1:
        raise ValueError(f"Output has multiple hard links: {output}")


@dataclass
class Snapshot:
    files: list[dict]
    revision: str
    content_sha256: str
    issues: list[str]
    git_head: str | None


def _git(root: Path, *args: str) -> bytes:
    proc = subprocess.run(
        ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(root), *args],
        capture_output=True, check=False,
    )
    if proc.returncode:
        raise ValueError(f"Could not inspect dataset Git metadata: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout


def snapshot(root: Path) -> Snapshot:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"Expected a dataset directory: {root}")
    files = []
    issues = []

    def raise_error(error: OSError):
        raise error

    for directory, dirs, names in os.walk(root, onerror=raise_error):
        parent = Path(directory)
        if ".git" in dirs:
            dirs.remove(".git")
        for name in sorted(dirs + names):
            if name == ".git":
                continue
            path = parent / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink() or path.is_junction():
                issues.append(f"Linked source is outside the supported checkout format: {relative}")
                if name in dirs:
                    dirs.remove(name)
            elif name in names:
                files.append(dict(path=relative, bytes=path.stat().st_size, sha256=checksum(path),
                                  extension=path.suffix.lower(), adapter=adapter_name(relative)))
    files.sort(key=lambda item: item["path"])
    fingerprint = hashlib.sha256(canonical([[f["path"], f["sha256"]] for f in files]).encode()).hexdigest()
    head = None
    if (root / ".git").exists():
        head = _git(root, "rev-parse", "--verify", "HEAD").decode().strip()
        tracked = set(_git(root, "ls-tree", "-rz", "--name-only", "HEAD").decode("utf-8").split("\0")) - {""}
        actual = {f["path"] for f in files}
        for path in sorted(tracked - actual):
            issues.append(f"Missing tracked file: {path}")
        for path in sorted(actual - tracked):
            issues.append(f"File outside dataset commit: {path}")
        if _git(root, "status", "--porcelain=v1", "--untracked-files=no").strip():
            issues.append("Tracked dataset files differ from HEAD.")
    if not files:
        issues.append("Dataset contains no files.")
    revision = head if head and not issues else "sha256:" + fingerprint
    return Snapshot(files, revision, fingerprint, issues, head)
