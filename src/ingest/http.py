"""Polite, resumable downloads. Every request to the SEC goes through this module."""

import os
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

from .common import RAW, ROOT
from .manifest import Manifest, sha256

GENERIC_AGENT = "distress-early-warning-research/0.1"
RETRY_STATUS = {429, 500, 502, 503, 504}


class DownloadError(RuntimeError):
    pass


def sec_user_agent() -> str:
    """The declared SEC contact, from the environment or .env."""
    value = os.environ.get("SEC_USER_AGENT", "")
    env_file = ROOT / ".env"
    if not value and env_file.exists():
        for line in env_file.read_text().splitlines():
            key, _, val = line.partition("=")
            if key.strip() == "SEC_USER_AGENT":
                value = val.strip().strip("\"'")
    if "@" not in value or value.endswith("@example.com"):
        raise DownloadError(
            "The SEC requires a contact email from automated clients. "
            "Copy .env.example to .env and set SEC_USER_AGENT."
        )
    return value


class Client:
    def __init__(self, config: dict):
        http = config["http"]
        self.interval = 1 / http["max_requests_per_second"]
        self.timeout = http["timeout_seconds"]
        self.max_attempts = http["max_attempts"]
        self.session = requests.Session()
        self.last_request = 0.0

    def _get(self, url: str, headers: dict) -> requests.Response:
        host = urlparse(url).hostname or ""
        is_sec = host == "sec.gov" or host.endswith(".sec.gov")
        agent = sec_user_agent() if is_sec else GENERIC_AGENT
        time.sleep(max(0.0, self.last_request + self.interval - time.monotonic()))
        self.last_request = time.monotonic()
        # "identity" keeps byte counts and Range offsets equal to the stored file.
        return self.session.get(
            url,
            headers={"User-Agent": agent, "Accept-Encoding": "identity", **headers},
            stream=True,
            timeout=self.timeout,
        )

    def get_json(self, url: str) -> dict:
        """A small JSON answer, such as an EDGAR full-text search page. Not stored as raw data.

        The search service answers 500 to "Accept-Encoding: identity", so compression is
        allowed here; nothing is written to disk, so byte counts do not matter.
        """
        for attempt in range(1, self.max_attempts + 1):
            try:
                r = self._get(url, {"Accept-Encoding": "gzip, deflate"})
                if r.status_code in RETRY_STATUS:
                    raise requests.ConnectionError(f"HTTP {r.status_code}")
                if r.status_code != 200:
                    raise DownloadError(f"HTTP {r.status_code} for {url}")
                return r.json()
            except (requests.ConnectionError, requests.Timeout) as e:
                if attempt == self.max_attempts:
                    raise DownloadError(f"{url}: {e}") from e
                time.sleep(2**attempt)
        raise AssertionError("unreachable")

    def fetch(self, url: str, dest: Path, manifest: Manifest) -> bool:
        """Download url to dest unless the manifest already has it. True if downloaded.

        A file that is in the manifest but missing on disk must come back with the pinned
        hash; if the source has changed, this fails instead of silently swapping versions.
        """
        key = str(dest.relative_to(RAW))
        pinned = manifest.rows.get(key)
        if pinned and dest.exists():
            if dest.stat().st_size != int(pinned["bytes"]):
                raise DownloadError(f"{key}: size on disk differs from the manifest")
            return False

        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        etag_file = dest.with_name(dest.name + ".etag")
        last_modified = self._download(url, part, etag_file)
        digest = sha256(part)
        if pinned and digest != pinned["sha256"]:
            raise DownloadError(
                f"{key}: the source no longer matches the pinned version. "
                "To accept the new version, delete its manifest row and record why."
            )
        size = part.stat().st_size
        os.replace(part, dest)
        etag_file.unlink(missing_ok=True)
        if not pinned:
            manifest.add(
                {
                    "path": key,
                    "url": url,
                    "downloaded_at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "last_modified": last_modified,
                    "bytes": size,
                    "sha256": digest,
                }
            )
            manifest.save()
        return True

    def _download(self, url: str, part: Path, etag_file: Path) -> str:
        for attempt in range(1, self.max_attempts + 1):
            # Resume only when the server can confirm the file has not changed since.
            etag = etag_file.read_text() if etag_file.exists() else ""
            offset = part.stat().st_size if part.exists() and etag else 0
            headers = {"Range": f"bytes={offset}-", "If-Range": etag} if offset else {}
            try:
                with self._get(url, headers) as r:
                    if r.status_code in RETRY_STATUS:
                        raise requests.ConnectionError(f"HTTP {r.status_code}")
                    if r.status_code == 416:
                        part.unlink()
                        raise requests.ConnectionError("stale partial file")
                    if r.status_code not in (200, 206):
                        raise DownloadError(f"HTTP {r.status_code} for {url}")
                    resumed = r.status_code == 206
                    if not resumed:
                        offset = 0
                        new_etag = r.headers.get("ETag", "")
                        strong = new_etag.startswith('"')
                        etag_file.write_text(new_etag if strong else "")
                    with part.open("ab" if resumed else "wb") as f:
                        for chunk in r.iter_content(1 << 20):
                            f.write(chunk)
                    length = r.headers.get("Content-Length")
                    if length and part.stat().st_size != offset + int(length):
                        raise requests.ConnectionError("truncated response")
                    return r.headers.get("Last-Modified", "")
            except (requests.ConnectionError, requests.Timeout,
                    requests.exceptions.ChunkedEncodingError) as e:
                if attempt == self.max_attempts:
                    raise DownloadError(f"{url}: {e}") from e
                time.sleep(2**attempt)
        raise AssertionError("unreachable")
