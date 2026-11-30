import pytest

from dhis2_geometry.client import (
    Dhis2AuthError,
    Dhis2Client,
    Dhis2HttpError,
    Dhis2VersionError,
)
from tests.conftest import FakeTransport

PAT = "ApiToken d2p_abc"


def client_with(responses, base="https://dhis2.example.org"):
    fake = FakeTransport(responses)
    return Dhis2Client(base, PAT, fake), fake


def test_check_version_243_ok():
    client, fake = client_with({("GET", "/api/system/info"): (200, {"version": "2.43.1"})})
    assert client.check_version() == "2.43.1"
    assert fake.calls[0].headers["Authorization"] == PAT


def test_check_version_rejects_242():
    client, _ = client_with({("GET", "/api/system/info"): (200, {"version": "2.42.7"})})
    with pytest.raises(Dhis2VersionError) as err:
        client.check_version()
    assert "2.42.7" in str(err.value)
    assert "2.43" in str(err.value)


def test_401_is_auth_error():
    client, _ = client_with({("GET", "/api/system/info"): (401, b"{}")})
    with pytest.raises(Dhis2AuthError, match="personal access token"):
        client.check_version()


def test_500_is_http_error():
    client, _ = client_with({("GET", "/api/system/info"): (500, b"boom")})
    with pytest.raises(Dhis2HttpError) as err:
        client.check_version()
    assert err.value.status == 500
    assert err.value.body == "boom"


def test_get_json_passes_params():
    client, fake = client_with({("GET", "/api/organisationUnits"): (200, {"organisationUnits": []})})
    client.get_json("/api/organisationUnits", [("level", 3), ("paging", "false")])
    assert fake.calls[0].param("level") == ["3"]
    assert fake.calls[0].param("paging") == ["false"]
    assert fake.calls[0].timeout_ms == 120000


def test_post_uses_long_timeout_and_geojson_content_type():
    client, fake = client_with({("POST", "/api/organisationUnits/geometry"): (200, {"status": "OK"})})
    result = client.post_geojson("/api/organisationUnits/geometry", {"dryRun": "true"}, '{"a":1}')
    call = fake.calls[-1]
    assert result == {"status": "OK"}
    assert call.timeout_ms == 600000
    assert call.headers["Content-Type"] == "application/geo+json"
    assert call.body == b'{"a":1}'
    assert call.param("dryRun") == ["true"]


def test_base_url_trailing_slash():
    client, fake = client_with(
        {("GET", "/api/system/info"): (200, {"version": "2.43.0"})}, base="https://dhis2.example.org/"
    )
    client.check_version()
    assert fake.calls[0].url == "https://dhis2.example.org/api/system/info"
