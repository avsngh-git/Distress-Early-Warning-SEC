import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from src.ingest import http
from src.ingest.common import quarters
from src.ingest.download import form25nse_filenames, fsds_links
from src.ingest.manifest import Manifest

CONFIG = {"http": {"max_requests_per_second": 1000, "timeout_seconds": 5, "max_attempts": 3}}
MB = 1 << 20  # the client writes in 1 MB chunks
BODY = bytes(range(256)) * (3 * MB // 256)
CUT = 2 * MB + 500


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        body, requests, fail_first = BODY, [], False

        def do_GET(self):
            cls = type(self)
            cls.requests.append(dict(self.headers))
            start = 0
            if self.headers.get("Range") and self.headers.get("If-Range") == '"v1"':
                start = int(self.headers["Range"][6:-1])
            self.send_response(206 if start else 200)
            self.send_header("ETag", '"v1"')
            self.send_header("Content-Length", str(len(cls.body) - start))
            self.end_headers()
            cut = cls.fail_first and len(cls.requests) == 1
            self.wfile.write(cls.body[start : CUT if cut else None])

        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Handler.requests = []
    yield Handler, f"http://127.0.0.1:{srv.server_port}/f"
    srv.shutdown()


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(http, "RAW", tmp_path)
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    return tmp_path


def test_second_fetch_is_skipped(server, raw):
    handler, url = server
    manifest = Manifest(raw / "m.csv")
    client = http.Client(CONFIG)
    assert client.fetch(url, raw / "f", manifest) is True
    assert client.fetch(url, raw / "f", Manifest(raw / "m.csv")) is False
    assert len(handler.requests) == 1
    assert (raw / "f").read_bytes() == BODY


def test_truncated_download_resumes(server, raw):
    handler, url = server
    handler.fail_first = True
    http.Client(CONFIG).fetch(url, raw / "f", Manifest(raw / "m.csv"))
    assert (raw / "f").read_bytes() == BODY
    assert handler.requests[1]["Range"] == f"bytes={2 * MB}-"


def test_changed_source_does_not_replace_pinned_version(server, raw):
    handler, url = server
    manifest = Manifest(raw / "m.csv")
    client = http.Client(CONFIG)
    client.fetch(url, raw / "f", manifest)
    (raw / "f").unlink()
    handler.body = b"changed"
    with pytest.raises(http.DownloadError, match="pinned"):
        client.fetch(url, raw / "f", manifest)
    assert not (raw / "f").exists()


def test_sec_contact_is_required(tmp_path, monkeypatch):
    monkeypatch.setattr(http, "ROOT", tmp_path)
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(http.DownloadError, match="contact"):
        http.sec_user_agent()
    (tmp_path / ".env").write_text('SEC_USER_AGENT="A B a@b.org"\n')
    assert http.sec_user_agent() == "A B a@b.org"


def test_quarters():
    assert quarters("2009q3", "2010q2") == ["2009q3", "2009q4", "2010q1", "2010q2"]


def test_fsds_links_ignores_other_zips():
    page = '<a href="/files/x/2012q1.zip">a</a><a href="/files/x/2012q1_notes.zip">b</a>'
    assert fsds_links(page, "https://www.sec.gov/p") == {
        "2012q1": "https://www.sec.gov/files/x/2012q1.zip"
    }


def test_form25nse_listed_once_per_accession():
    lines = [
        "1|ISSUER|25-NSE|2012-01-03|edgar/data/1/0000-12-1.txt\n",
        "2|NYSE|25-NSE|2012-01-03|edgar/data/2/0000-12-1.txt\n",
        "1|ISSUER|25|2012-01-03|edgar/data/1/0000-12-2.txt\n",
    ]
    assert form25nse_filenames(lines) == {"edgar/data/1/0000-12-1.txt"}
