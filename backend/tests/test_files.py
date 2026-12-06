import hashlib
from pathlib import Path

import pytest

from app.config import settings
from app.services import decks, files


def test_put_is_idempotent_and_content_addressed(conn):
    data = b"\x89PNG slide bytes"
    sha = files.put(data, "image/png")
    assert sha == hashlib.sha256(data).hexdigest()
    assert files.put(data, "image/png") == sha
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 1
    path = files.path_of(sha)
    assert path == Path(settings.files_dir) / sha[:2] / sha
    assert path.read_bytes() == data
    assert files.url(sha) == f"/api/files/{sha}"
    # no temp file is left beside it
    assert [p.name for p in path.parent.iterdir()] == [sha]


def test_put_different_bytes_make_different_files(conn):
    a, b = files.put(b"a", "image/png"), files.put(b"b", "image/png")
    assert a != b
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 2


def test_file_route_headers(client):
    data = b"hello png"
    sha = files.put(data, "image/png")
    r = client.get(f"/api/files/{sha}")
    assert r.status_code == 200
    assert r.content == data
    assert r.headers["content-type"] == "image/png"
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_unknown_hash_is_404(client):
    assert client.get("/api/files/" + "a" * 64).status_code == 404


@pytest.mark.parametrize(
    "bad", ["..%2Fetc%2Fpasswd", "ABC", "a" * 63, "a" * 65, "A" * 64, "g" * 64]
)
def test_malformed_hash_is_404(client, bad):
    assert client.get(f"/api/files/{bad}").status_code == 404


def test_row_without_file_is_404(client, conn):
    sha = files.put(b"gone", "image/png")
    files.path_of(sha).unlink()
    assert client.get(f"/api/files/{sha}").status_code == 404


def test_html_file_is_not_served(client):
    sha = files.put(b"<script>1</script>", "text/html")
    assert client.get(f"/api/files/{sha}").status_code == 404


def test_png_is_served_sandboxed(client):
    sha = files.put(b"png bytes", "image/png")
    r = client.get(f"/api/files/{sha}")
    assert r.status_code == 200
    assert r.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "immutable" in r.headers["cache-control"]


@pytest.mark.parametrize("mime", ["image/png", "image/jpeg", "image/gif", "image/webp"])
def test_each_image_type_is_served_sandboxed(client, mime):
    sha = files.put(b"bytes for " + mime.encode(), mime)
    r = client.get(f"/api/files/{sha}")
    assert r.status_code == 200
    assert r.headers["content-type"] == mime
    assert r.headers["content-security-policy"] == "default-src 'none'; sandbox"


@pytest.mark.parametrize(
    "mime", ["text/html", "image/svg+xml", decks.PPTX_MIME]
)
def test_other_types_are_not_served(client, mime):
    sha = files.put(b"bytes for " + mime.encode(), mime)
    assert client.get(f"/api/files/{sha}").status_code == 404
