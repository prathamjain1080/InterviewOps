"""Index an authorized GitHub snapshot without cloning or running its code."""

import base64
import re
from pathlib import PurePosixPath
from urllib.parse import quote

import httpx
from sqlalchemy import select

from .auth import connection, decrypt
from .config import settings
from .db import Record, transaction
from .integrations import require_ok
from .providers import ProviderError
from .retrieval import ingest

MAX_FILES = 300
MAX_FILE_BYTES = 160_000
MAX_TOTAL_BYTES = 8_000_000
SOURCE_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".java",
    ".kt",
    ".go",
    ".rs",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".rb",
    ".php",
    ".swift",
    ".scala",
    ".sh",
    ".sql",
    ".html",
    ".css",
    ".scss",
    ".vue",
    ".svelte",
    ".md",
    ".mdx",
    ".rst",
    ".txt",
    ".json",
    ".toml",
    ".yml",
    ".yaml",
    ".proto",
    ".graphql",
}
IGNORED_FOLDERS = {
    ".git",
    ".next",
    ".venv",
    "node_modules",
    "vendor",
    "dist",
    "build",
    "coverage",
    "target",
    "fixtures-secrets",
    ".aws",
    ".ssh",
    ".gnupg",
    "__pycache__",
}
SECRET_FILE = re.compile(
    r"(^|[._-])(?:secrets?|credentials?|private[-_]?keys?|service[-_]?account)([._-]|$)", re.IGNORECASE
)
SECRET_TEXT = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    rb"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9_]{20,}|"
    rb"sk-(?:or-v1-)?[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{35})\b"
)


def github_headers(owner, repository):
    if settings().demo:
        raise ProviderError("GitHub indexing requires live mode")
    stored = connection(owner, "github")
    if not stored or repository.casefold() not in {r.casefold() for r in stored.get("repositories", [])}:
        raise ProviderError("Connect a GitHub token and allow this repository before indexing")
    return {"Authorization": "Bearer " + decrypt(stored["token"]), "Accept": "application/vnd.github+json"}


def eligible_file(entry):
    path = PurePosixPath(entry["path"])
    name = path.name.lower()
    return (
        entry.get("type") == "blob"
        and entry.get("mode") in {"100644", "100755"}
        and 0 < entry.get("size", 0) <= MAX_FILE_BYTES
        and ".." not in path.parts
        and not path.is_absolute()
        and not IGNORED_FOLDERS.intersection(part.lower() for part in path.parts)
        and not name.startswith((".env", ".npmrc", ".pypirc", ".netrc"))
        and not SECRET_FILE.search(name)
        and not name.endswith((".lock", "-lock.json", "-lock.yaml", ".min.js", ".min.css"))
        and (path.suffix.lower() in SOURCE_EXTENSIONS or name in {"dockerfile", "makefile"})
    )


def github_json(client, path, **params):
    try:
        response = client.get(path, params=params)
    except httpx.TransportError as exc:
        raise ProviderError("GitHub connection interrupted", True) from exc
    return require_ok(response)


def repository_entries(client, tree_sha, folder):
    if folder:
        # Resolve the selected directory first so a large root tree does not
        # prevent indexing a manageable subtree.
        for part in folder.split("/"):
            tree = github_json(client, f"git/trees/{tree_sha}")
            if tree.get("truncated"):
                raise ProviderError("GitHub returned an incomplete file tree")
            directory = next(
                (entry for entry in tree["tree"] if entry["path"] == part and entry["type"] == "tree"),
                None,
            )
            if directory is None:
                raise ProviderError("This folder does not exist at the selected commit")
            tree_sha = directory["sha"]
    tree = github_json(client, f"git/trees/{tree_sha}", recursive=1)
    if tree.get("truncated"):
        raise ProviderError("GitHub returned an incomplete file tree. Choose a smaller folder.")
    return [
        {**entry, "path": f"{folder}/{entry['path']}" if folder else entry["path"]}
        for entry in tree["tree"]
        if entry.get("type") == "blob"
    ]


def index_repository(owner, run_id, repository, folder, opportunity_id, progress):
    headers = github_headers(owner, repository)
    progress = dict(progress or {})
    with httpx.Client(
        base_url=f"https://api.github.com/repos/{repository}", headers=headers, timeout=25
    ) as client:
        commit = progress.get("commit")
        if not commit:
            commits = github_json(client, "commits", per_page=1)
            if not commits:
                raise ProviderError("This GitHub repository has no commits")
            commit = commits[0]["sha"]
            progress["commit"] = commit
            progress["tree_sha"] = commits[0]["commit"]["tree"]["sha"]
            save_progress(run_id, progress, "Reading repository file list")
        entries = repository_entries(client, progress["tree_sha"], folder)
        files = sorted((entry for entry in entries if eligible_file(entry)), key=lambda entry: entry["path"])
        if not files:
            raise ProviderError("No eligible source files found. Check the folder and repository contents.")
        if len(files) > MAX_FILES or sum(entry["size"] for entry in files) > MAX_TOTAL_BYTES:
            raise ProviderError("This selection exceeds 300 files or 8 MB. Index it one folder at a time.")

        progress.setdefault("indexed", 0)
        progress.setdefault("skipped", len(entries) - len(files))
        skipped_paths = set(progress.get("skipped_paths", []))
        for position, entry in enumerate(files, start=1):
            if position <= progress.get("processed", 0):
                continue
            path = entry["path"]
            blob = github_json(client, f"git/blobs/{entry['sha']}")
            content = base64.b64decode(blob["content"])
            try:
                valid_text = bool(content.decode("utf-8").strip()) and b"\x00" not in content
            except UnicodeDecodeError:
                valid_text = False
            if (
                blob.get("encoding") != "base64"
                or len(content) > MAX_FILE_BYTES
                or not valid_text
                or SECRET_TEXT.search(content)
            ):
                progress["skipped"] += 1
                skipped_paths.add(path)
                progress["skipped_paths"] = sorted(skipped_paths)
            else:
                ingest(
                    owner,
                    f"{repository}/{path}",
                    content,
                    opportunity_id,
                    collection="project-code",
                    source_extra={
                        "repository": repository,
                        "path": path,
                        "commit": commit,
                        "repository_snapshot": True,
                        "url": f"https://github.com/{repository}/blob/{commit}/{quote(path, safe='/')}",
                    },
                )
                progress["indexed"] += 1
            progress["processed"] = position
            progress["total"] = len(files)
            save_progress(run_id, progress, f"Processed {position} of {len(files)} GitHub files")
        retire_missing_files(
            owner, repository, opportunity_id, folder, {entry["path"] for entry in files} - skipped_paths
        )
    progress.pop("skipped_paths", None)
    return progress


def retire_missing_files(owner, repository, opportunity_id, folder, current_paths):
    with transaction() as db:
        documents = db.scalars(
            select(Record).where(
                Record.owner_id == owner,
                Record.kind == "document",
                Record.opportunity_id == opportunity_id,
                Record.data["repository"].as_string() == repository,
                Record.data["repository_snapshot"].as_boolean().is_(True),
                Record.data["active"].as_boolean().is_(True),
            )
        ).all()
        for document in documents:
            path = document.data["path"]
            if (not folder or path.startswith(folder + "/")) and path not in current_paths:
                document.data = {**document.data, "active": False}


def save_progress(run_id, progress, stage):
    with transaction() as db:
        run = db.scalar(select(Record).where(Record.id == run_id))
        run.data = {**run.data, "result": dict(progress), "stage": stage, "status": "running"}
