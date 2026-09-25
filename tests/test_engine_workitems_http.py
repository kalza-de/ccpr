"""Tests for `ccpr.engine.workitems.http`: the stdlib-urllib plumbing
shared by `ccpr.install.self_test` (the pre-IC-58 youtrack reachability
check) and `ccpr.engine.workitems.youtrack` (the IC-58 provider) --
neither ever risks a redirect leaking an `Authorization` header to an
unintended host.
"""

import http.server
import json
import threading

import pytest

from ccpr.engine.workitems import http as workitems_http


def test_no_redirect_handler_refuses_every_redirect():
    handler = workitems_http.NoRedirectHandler()

    assert handler.redirect_request("req", "fp", 302, "GET", {}, "http://elsewhere.invalid/") is None


class _EchoHandler(http.server.BaseHTTPRequestHandler):
    response_code = 200
    response_body = b"{}"
    seen_requests = []
    redirect_target = None

    def _handle(self):
        type(self).seen_requests.append(
            {
                "method": self.command,
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "body": self._read_body(),
            }
        )
        if type(self).redirect_target is not None:
            self.send_response(302)
            self.send_header("Location", type(self).redirect_target)
            self.end_headers()
            return
        self.send_response(type(self).response_code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(type(self).response_body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length).decode("utf-8") if length else None

    def do_GET(self):  # noqa: N802
        self._handle()

    def do_POST(self):  # noqa: N802
        self._handle()

    def log_message(self, format, *args):  # noqa: A002
        pass


@pytest.fixture
def echo_server():
    _EchoHandler.response_code = 200
    _EchoHandler.response_body = b"{}"
    _EchoHandler.seen_requests = []
    _EchoHandler.redirect_target = None
    server = http.server.HTTPServer(("127.0.0.1", 0), _EchoHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=5)


def _url(server, path=""):
    return f"http://127.0.0.1:{server.server_address[1]}{path}"


def test_request_json_sends_bearer_token_and_parses_json_response(echo_server):
    _EchoHandler.response_body = json.dumps({"login": "octocat"}).encode("utf-8")

    result = workitems_http.request_json(_url(echo_server, "/api/users/me"), token="s3cr3t")

    assert result == {"login": "octocat"}
    assert _EchoHandler.seen_requests[0]["authorization"] == "Bearer s3cr3t"


def test_request_json_sends_a_json_body_for_post(echo_server):
    workitems_http.request_json(_url(echo_server), token="s3cr3t", method="POST", body={"summary": "Add login"})

    sent = json.loads(_EchoHandler.seen_requests[0]["body"])
    assert sent == {"summary": "Add login"}
    assert _EchoHandler.seen_requests[0]["method"] == "POST"


def test_request_json_returns_none_for_an_empty_body(echo_server):
    _EchoHandler.response_body = b""

    assert workitems_http.request_json(_url(echo_server), token="s3cr3t") is None


def test_request_json_maps_404_to_not_found_error(echo_server):
    _EchoHandler.response_code = 404

    with pytest.raises(workitems_http.NotFoundError):
        workitems_http.request_json(_url(echo_server), token="s3cr3t")


@pytest.mark.parametrize("code", [401, 403])
def test_request_json_maps_401_and_403_to_auth_error(echo_server, code):
    _EchoHandler.response_code = code

    with pytest.raises(workitems_http.AuthError):
        workitems_http.request_json(_url(echo_server), token="s3cr3t")


def test_request_json_maps_500_to_transport_error(echo_server):
    _EchoHandler.response_code = 500

    with pytest.raises(workitems_http.TransportError):
        workitems_http.request_json(_url(echo_server), token="s3cr3t")


def test_request_json_never_follows_a_redirect(echo_server):
    _EchoHandler.redirect_target = "/elsewhere"

    with pytest.raises(workitems_http.TransportError):
        workitems_http.request_json(_url(echo_server), token="s3cr3t")

    assert len(_EchoHandler.seen_requests) == 1


def test_request_json_maps_unreachable_host_to_transport_error():
    with pytest.raises(workitems_http.TransportError):
        workitems_http.request_json("http://127.0.0.1:1/api/users/me", token="s3cr3t", timeout=1)


def test_request_json_never_leaks_the_token_on_a_malformed_token_error(echo_server):
    with pytest.raises(workitems_http.TransportError) as exc_info:
        workitems_http.request_json(_url(echo_server), token="has\nnewline")

    assert "has\nnewline" not in str(exc_info.value)


def test_request_json_caps_the_response_size(echo_server, monkeypatch):
    # Pentest MEDIUM-001: response.read() had no size limit -- an
    # unbounded/malicious response body could exhaust memory before
    # json.loads() ever runs.
    monkeypatch.setattr(workitems_http, "MAX_RESPONSE_BYTES", 10)
    _EchoHandler.response_body = b'{"x": "' + b"a" * 20 + b'"}'

    with pytest.raises(workitems_http.TransportError, match="exceeded"):
        workitems_http.request_json(_url(echo_server), token="s3cr3t")


def test_request_json_reports_a_clean_error_for_invalid_json(echo_server):
    # Pentest LOW-001: a JSON decode error is a ValueError subclass --
    # it must never fall into the header-injection branch's misleading
    # "token contains a character" message.
    _EchoHandler.response_body = b"not valid json"

    with pytest.raises(workitems_http.TransportError) as exc_info:
        workitems_http.request_json(_url(echo_server), token="s3cr3t")

    assert "token" not in str(exc_info.value)
    assert "JSON" in str(exc_info.value)


def test_request_json_reports_a_clean_error_for_deeply_nested_json(echo_server):
    # Pentest LOW-001: deeply nested JSON must be a clean TransportError,
    # not an uncaught RecursionError.
    _EchoHandler.response_body = b"[" * 200_000 + b"]" * 200_000

    with pytest.raises(workitems_http.TransportError) as exc_info:
        workitems_http.request_json(_url(echo_server), token="s3cr3t")

    assert "token" not in str(exc_info.value)
    assert "JSON" in str(exc_info.value)
