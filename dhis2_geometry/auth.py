"""Read a DHIS2 personal access token from a QGIS auth config.

Only the QGIS "API Header" method holding `Authorization: ApiToken <token>`
is accepted: the plugin supports DHIS2 personal access tokens and nothing else.
"""

from qgis.core import QgsApplication, QgsAuthMethodConfig

from .client import Dhis2AuthError

PAT_PREFIX = "ApiToken "


def read_pat(authcfg: str) -> str:
    if not authcfg:
        raise Dhis2AuthError(
            "No authentication configuration selected. Create a QGIS 'API Header' "
            "auth config with header Authorization = 'ApiToken <your DHIS2 PAT>'."
        )
    cfg = QgsAuthMethodConfig()
    ok = QgsApplication.authManager().loadAuthenticationConfig(authcfg, cfg, True)
    if isinstance(ok, tuple):
        ok = ok[0]
    if not ok or not cfg.id():
        raise Dhis2AuthError(f"Authentication configuration '{authcfg}' could not be loaded.")
    if cfg.method() != "APIHeader":
        raise Dhis2AuthError(
            f"Authentication configuration '{cfg.name()}' uses the '{cfg.method()}' method. "
            "Only DHIS2 personal access tokens are supported: use the 'API Header' method "
            "with header Authorization = 'ApiToken <token>'."
        )
    value = None
    for key, val in cfg.configMap().items():
        if key.strip().lower() == "authorization":
            value = val.strip()
            break
    if not value or not value.startswith(PAT_PREFIX) or len(value) == len(PAT_PREFIX):
        raise Dhis2AuthError(
            f"Authentication configuration '{cfg.name()}' must set header Authorization "
            "to 'ApiToken <your DHIS2 personal access token>'."
        )
    return value
