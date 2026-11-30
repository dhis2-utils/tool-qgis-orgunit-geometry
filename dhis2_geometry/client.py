"""Minimal DHIS2 Web API client over an injectable transport."""

import json
from typing import Optional, Protocol, Union
from urllib.parse import urlencode

GET_TIMEOUT_MS = 120_000
POST_TIMEOUT_MS = 600_000
SUPPORTED_VERSION_PREFIX = "2.43"


class Dhis2Error(Exception):
    """Base class for errors talking to DHIS2."""


class Dhis2AuthError(Dhis2Error):
    pass


class Dhis2VersionError(Dhis2Error):
    pass


class Dhis2HttpError(Dhis2Error):
    def __init__(self, status: int, body: str, url: str = ""):
        self.status = status
        self.body = body
        self.url = url
        super().__init__(f"DHIS2 returned HTTP {status} for {url}: {body[:500]}")


class Transport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        headers: dict,
        body: Optional[bytes],
        timeout_ms: int,
    ) -> tuple: ...


Params = Union[dict, list, None]


class Dhis2Client:
    def __init__(self, base_url: str, auth_header: str, transport: Transport):
        self.base_url = base_url.rstrip("/")
        self.auth_header = auth_header
        self.transport = transport

    def _url(self, path: str, params: Params) -> str:
        url = self.base_url + path
        if params:
            items = params.items() if isinstance(params, dict) else params
            url += "?" + urlencode([(k, str(v)) for k, v in items])
        return url

    def _send(self, method, path, params, body, content_type, timeout_ms) -> dict:
        url = self._url(path, params)
        headers = {"Authorization": self.auth_header, "Accept": "application/json"}
        if content_type:
            headers["Content-Type"] = content_type
        status, payload = self.transport.request(method, url, headers, body, timeout_ms)
        text = payload.decode("utf-8", errors="replace") if payload else ""
        if status == 401:
            raise Dhis2AuthError(
                "DHIS2 rejected the personal access token (HTTP 401). "
                "Check that the token is valid, not expired, and allowed for this server."
            )
        if not 200 <= status < 300:
            raise Dhis2HttpError(status, text, url)
        if not text:
            return {}
        try:
            return json.loads(text)
        except ValueError as exc:
            raise Dhis2Error(f"DHIS2 returned a non-JSON response for {url}: {text[:200]}") from exc

    def get_json(self, path: str, params: Params = None) -> dict:
        return self._send("GET", path, params, None, None, GET_TIMEOUT_MS)

    def post_geojson(self, path: str, params: Params, body: str) -> dict:
        return self._send(
            "POST", path, params, body.encode("utf-8"), "application/geo+json", POST_TIMEOUT_MS
        )

    def check_version(self) -> str:
        info = self.get_json("/api/system/info")
        version = str(info.get("version", ""))
        if not version.startswith(SUPPORTED_VERSION_PREFIX):
            raise Dhis2VersionError(
                f"DHIS2 version {version or 'unknown'} is not supported; "
                f"this plugin supports DHIS2 {SUPPORTED_VERSION_PREFIX} only."
            )
        return version


class QgsTransport:
    """Transport using QGIS networking (respects QGIS proxy and SSL settings)."""

    def __init__(self, feedback=None):
        self.feedback = feedback

    def request(self, method, url, headers, body, timeout_ms):
        from qgis.core import QgsBlockingNetworkRequest, QgsNetworkAccessManager
        from qgis.PyQt.QtCore import QUrl
        from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

        req = QNetworkRequest(QUrl(url))
        for name, value in headers.items():
            req.setRawHeader(name.encode("utf-8"), value.encode("utf-8"))
        req.setTransferTimeout(timeout_ms)
        blocking = QgsBlockingNetworkRequest()
        # QGIS aborts every request after its global network timeout (60 s by
        # default), whatever the request asks for. Raise it for this request
        # and restore it: setTimeout() is persisted in the QGIS settings.
        original_timeout = QgsNetworkAccessManager.timeout()
        QgsNetworkAccessManager.setTimeout(timeout_ms)
        try:
            if method == "GET":
                blocking.get(req, True, self.feedback)
            elif method == "POST":
                blocking.post(req, body or b"", True, self.feedback)
            else:
                raise ValueError(f"unsupported method {method}")
        finally:
            QgsNetworkAccessManager.setTimeout(original_timeout)
        reply = blocking.reply()
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if status is None:
            if reply.error() == QNetworkReply.OperationCanceledError:
                reason = f"the request timed out after {timeout_ms // 1000} s or was cancelled"
            else:
                reason = blocking.errorMessage() or reply.errorString() or f"network error {reply.error()}"
            message = f"No response from DHIS2 at {url}: {reason}."
            if method == "POST":
                message += (
                    " The upload may still have completed on the server: download the org "
                    "units to check before uploading again."
                )
            raise Dhis2Error(message)
        return int(status), bytes(reply.content())
