"""Download the pinned benchmark files and verify their hashes."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx

from niyam.data.sources import SOURCES, SourceFile


class ChecksumError(RuntimeError):
    pass


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(source: SourceFile, dest_dir: Path, client: httpx.Client) -> Path:
    """Download one file unless a copy with the right hash is already there."""
    dest = dest_dir / source.name
    if dest.exists() and sha256_of(dest) == source.sha256:
        return dest
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with client.stream("GET", source.url, follow_redirects=True) as response:
        response.raise_for_status()
        with tmp.open("wb") as handle:
            for chunk in response.iter_bytes():
                handle.write(chunk)
    actual = sha256_of(tmp)
    if actual != source.sha256:
        tmp.unlink(missing_ok=True)
        raise ChecksumError(f"{source.name}: expected {source.sha256}, got {actual}")
    tmp.replace(dest)
    return dest


def download_corpus(corpus: str, data_dir: Path) -> list[Path]:
    if corpus not in SOURCES:
        raise KeyError(f"unknown corpus {corpus!r}; known: {sorted(SOURCES)}")
    with httpx.Client(timeout=120) as client:
        return [fetch(source, data_dir / corpus, client) for source in SOURCES[corpus]]
