import socket
import pytest
import requests

import worker.runner as runner


class _DummyResponse:
    def __init__(self, status_code=200, headers=None, body=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body
        self.encoding = "utf-8"

    @property
    def is_redirect(self):
        return self.status_code in (301, 302, 303, 307, 308) and "Location" in self.headers

    @property
    def is_permanent_redirect(self):
        return self.status_code in (301, 308) and "Location" in self.headers

    def iter_content(self, chunk_size=8192):
        yield self._body

    def close(self):
        pass


@pytest.mark.parametrize("url", [
    "http://169.254.169.254/computeMetadata/v1/",
    "http://127.0.0.1:8080/admin",
    "http://10.0.0.1/",
    "http://192.168.1.1/",
    "http://172.16.0.1/",
    "http://[::1]/",
    "http://[::ffff:169.254.169.254]/computeMetadata/v1/",
    "http://metadata.google.internal/computeMetadata/v1/",
    "http://localhost/secret",
    "file:///etc/passwd",
])
def test_fetch_url_blocks_ssrf_targets(monkeypatch, url):
    monkeypatch.setattr(runner, "_EMAIL_TAINTED", False)
    called = False

    def _boom(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("requests.get should not be called for blocked URLs")

    monkeypatch.setattr(requests, "get", _boom)
    out = runner.fetch_url(url)
    assert out.startswith("error="), f"expected error for {url}, got: {out}"
    assert not called


def test_fetch_url_blocks_redirect_to_metadata(monkeypatch):
    monkeypatch.setattr(runner, "_EMAIL_TAINTED", False)
    real_getaddrinfo = socket.getaddrinfo

    def _fake_dns(host, port, *args, **kwargs):
        if host == "example.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
        return real_getaddrinfo(host, port, *args, **kwargs)

    calls = []

    def _fake_get(url, **kwargs):
        calls.append(url)
        return _DummyResponse(302, {"Location": "http://169.254.169.254/computeMetadata/v1/"})

    monkeypatch.setattr(socket, "getaddrinfo", _fake_dns)
    monkeypatch.setattr(requests, "get", _fake_get)

    out = runner.fetch_url("https://example.com/start")
    assert out.startswith("error=")
    assert calls == ["https://example.com/start"]


def test_fetch_url_allows_public_html(monkeypatch):
    monkeypatch.setattr(runner, "_EMAIL_TAINTED", False)

    def _fake_dns(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    def _fake_get(url, **kwargs):
        assert kwargs.get("allow_redirects") is False
        return _DummyResponse(
            200,
            {"Content-Type": "text/html; charset=utf-8"},
            b"<html><script>bad()</script><body><h1>Hello</h1><p>World</p></body></html>",
        )

    monkeypatch.setattr(socket, "getaddrinfo", _fake_dns)
    monkeypatch.setattr(requests, "get", _fake_get)

    out = runner.fetch_url("https://example.com/")
    assert out == "status=200\nHello World"
