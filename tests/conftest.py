import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qgis.core import QgsApplication  # noqa: E402

_APP = None


@pytest.fixture(scope="session", autouse=True)
def qgis_app():
    global _APP
    if _APP is None:
        _APP = QgsApplication([], False)
        _APP.initQgis()
        sys.path.append("/usr/share/qgis/python/plugins")
        from processing.core.Processing import Processing

        Processing.initialize()
    yield _APP


@pytest.fixture(scope="session")
def auth_manager(qgis_app):
    am = QgsApplication.authManager()
    if not am.masterPasswordIsSet():
        assert am.setMasterPassword("test-master", True)
    return am


def make_authcfg(auth_manager, method, config):
    """Store an auth config and return its id."""
    from qgis.core import QgsAuthMethodConfig

    cfg = QgsAuthMethodConfig(method)
    cfg.setName(f"test-{method}")
    for key, value in config.items():
        cfg.setConfig(key, value)
    ok, stored = auth_manager.storeAuthenticationConfig(cfg)
    assert ok
    return stored.id()


class Call:
    def __init__(self, method, url, headers, body, timeout_ms):
        from urllib.parse import parse_qsl, urlsplit

        self.method = method
        self.url = url
        self.headers = headers
        self.body = body
        self.timeout_ms = timeout_ms
        parts = urlsplit(url)
        self.path = parts.path
        self.query = parse_qsl(parts.query, keep_blank_values=True)

    def param(self, name):
        return [v for k, v in self.query if k == name]


class FakeTransport:
    """In-memory Transport. responses maps (method, path) to (status, body);
    body may be bytes, a dict/list (sent as JSON) or a callable taking the
    Call and returning (status, body)."""

    def __init__(self, responses=None):
        self.responses = dict(responses or {})
        self.calls = []

    def request(self, method, url, headers, body, timeout_ms):
        import json

        call = Call(method, url, headers, body, timeout_ms)
        self.calls.append(call)
        entry = self.responses.get((method, call.path))
        if entry is None:
            return 404, b'{"message":"not found in FakeTransport"}'
        if callable(entry):
            entry = entry(call)
        status, payload = entry
        if not isinstance(payload, bytes):
            payload = json.dumps(payload).encode("utf-8")
        return status, payload
