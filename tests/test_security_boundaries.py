"""Offline tests for local connection and SQL construction boundaries."""

import urllib.error
import urllib.request
from pathlib import Path

import pytest

from app.config import available_models
from bench.adapters.pgvector_baseline import create_table_sql
from corpus.fetch import download


@pytest.mark.parametrize(
    "url", ["file:///tmp/fixture", "ftp://example.invalid", "http://user:pw@localhost", "http://:pw@localhost"]
)
def test_ollama_version_probe_rejects_non_http_or_credentials(monkeypatch, url):
    def forbidden(*args, **kwargs):
        pytest.fail("must reject unsafe URL before I/O")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    monkeypatch.setenv("OLLAMA_API_BASE", url)
    assert available_models() == []


@pytest.mark.parametrize(
    "url", ["file:///tmp/fixture", "http://example.invalid", "https://user:pw@example.invalid", "https://:pw@example.invalid"]
)
def test_corpus_download_rejects_non_https_or_credentials_before_io(monkeypatch, tmp_path, url):
    def forbidden(*args, **kwargs):
        pytest.fail("must reject unsafe URL before I/O")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    target = tmp_path / "document.pdf"
    with pytest.raises(urllib.error.URLError, match="HTTPS"):
        download(url, str(target))
    assert not target.exists()
    assert not target.with_suffix(".pdf.part").exists()


@pytest.mark.parametrize("table", ["chunks; DROP TABLE users", "schema.table", 'a"b', ""])
def test_create_table_rejects_untrusted_identifier(table):
    with pytest.raises(ValueError, match="identifier"):
        create_table_sql(table, 768)


def test_create_table_rejects_nonpositive_dimension():
    with pytest.raises(ValueError, match="positive"):
        create_table_sql("chunks", 0)


def test_development_database_port_is_loopback_only():
    compose = (Path(__file__).resolve().parents[1] / "docker-compose.yml").read_text()
    assert '"127.0.0.1:5433:5432"' in compose
    assert '"5433:5432"' not in compose
