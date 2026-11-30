import pytest

from dhis2_geometry.auth import read_pat
from dhis2_geometry.client import Dhis2AuthError
from tests.conftest import make_authcfg


def test_read_pat_accepts_apiheader_token(auth_manager):
    cfg = make_authcfg(auth_manager, "APIHeader", {"Authorization": "ApiToken d2p_abc"})
    assert read_pat(cfg) == "ApiToken d2p_abc"


def test_read_pat_rejects_basic(auth_manager):
    cfg = make_authcfg(auth_manager, "Basic", {"username": "admin", "password": "district"})
    with pytest.raises(Dhis2AuthError, match="API Header"):
        read_pat(cfg)


def test_read_pat_rejects_non_pat_header(auth_manager):
    cfg = make_authcfg(auth_manager, "APIHeader", {"Authorization": "Bearer x"})
    with pytest.raises(Dhis2AuthError, match="ApiToken"):
        read_pat(cfg)


def test_read_pat_rejects_missing_config(auth_manager):
    with pytest.raises(Dhis2AuthError):
        read_pat("nope123")


def test_read_pat_rejects_empty_id(auth_manager):
    with pytest.raises(Dhis2AuthError):
        read_pat("")
