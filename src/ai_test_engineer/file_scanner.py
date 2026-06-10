from __future__ import annotations

from pathlib import Path
from typing import Iterable


DEFAULT_IGNORES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    "coverage",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".pytest_cache",
    ".ai-test-engineer",
}


TEXT_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".vue",
    ".svelte",
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".xml",
    ".java",
    ".kt",
    ".cs",
    ".go",
    ".rb",
    ".php",
    ".rs",
    ".md",
    ".txt",
}


def iter_files(repo_path: Path, max_files: int = 8000) -> Iterable[Path]:
    count = 0
    for path in repo_path.rglob("*"):
        if count >= max_files:
            break
        if any(part in DEFAULT_IGNORES for part in path.parts):
            continue
        if not path.is_file():
            continue
        count += 1
        yield path


def read_text(path: Path, limit: int = 500_000) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    if len(data) > limit:
        data = data[:limit]
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return ""


def is_text_file(path: Path) -> bool:
    return path.suffix.lower() in TEXT_EXTENSIONS


def relative_to_repo(path: Path, repo_path: Path) -> str:
    try:
        return str(path.relative_to(repo_path))
    except ValueError:
        return str(path)
