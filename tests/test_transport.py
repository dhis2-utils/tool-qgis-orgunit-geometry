"""QgsTransport against a real local HTTP server (no DHIS2 needed)."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from qgis.core import QgsNetworkAccessManager

from dhis2_geometry.client import Dhis2Error, QgsTransport


class SlowHandler(BaseHTTPRequestHandler):
    delay = 2.0

    def do_GET(self):  # noqa: N802
        time.sleep(self.delay)
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def slow_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
def short_global_timeout():
    original = QgsNetworkAccessManager.timeout()
    QgsNetworkAccessManager.setTimeout(1000)
    yield 1000
    QgsNetworkAccessManager.setTimeout(original)


def test_request_timeout_overrides_short_global_timeout(slow_server, short_global_timeout):
    status, body = QgsTransport().request("GET", slow_server + "/x", {}, None, 10_000)
    assert status == 200
    assert body == b'{"ok": true}'
    assert QgsNetworkAccessManager.timeout() == short_global_timeout


def test_timeout_error_says_what_happened(slow_server, short_global_timeout):
    with pytest.raises(Dhis2Error, match="timed out|[Tt]imeout|cancel"):
        QgsTransport().request("GET", slow_server + "/x", {}, None, 500)
    assert QgsNetworkAccessManager.timeout() == short_global_timeout
