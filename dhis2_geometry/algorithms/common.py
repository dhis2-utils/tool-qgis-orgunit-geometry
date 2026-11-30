"""Parameters and helpers shared by the DHIS2 algorithms."""

import re
from contextlib import contextmanager

from qgis.core import (
    QgsField,
    QgsProcessingException,
    QgsProcessingParameterAuthConfig,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
)
from qgis.PyQt.QtCore import QMetaType

from ..auth import read_pat
from ..client import Dhis2Client, Dhis2Error, Dhis2HttpError, QgsTransport

# Tests set this to a FakeTransport; None means real QGIS networking.
TRANSPORT_OVERRIDE = None

DHIS2_URL = "DHIS2_URL"
AUTHCFG = "AUTHCFG"
LEVEL = "LEVEL"
PARENT = "PARENT"


def add_connection_params(alg):
    alg.addParameter(QgsProcessingParameterString(DHIS2_URL, "DHIS2 URL (e.g. https://dhis2.example.org)"))
    alg.addParameter(
        QgsProcessingParameterAuthConfig(
            AUTHCFG, "DHIS2 personal access token (QGIS 'API Header' auth config)"
        )
    )


def add_scope_params(alg):
    alg.addParameter(
        QgsProcessingParameterNumber(
            LEVEL, "Org unit level (1 = root)", QgsProcessingParameterNumber.Integer, minValue=1
        )
    )
    alg.addParameter(
        QgsProcessingParameterString(
            PARENT, "Only under these parent org unit UIDs (comma separated, optional)", optional=True
        )
    )


UID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9]{10}$")


def parse_parents(text: str) -> list:
    return [p.strip() for p in (text or "").split(",") if p.strip()]


def scope(alg, parameters, context, client):
    """(level, parent UIDs). Each parent must be an existing org unit above
    the level: DHIS2 treats an unknown parent as "everything", and a partial
    UID would match many paths, which would widen what gets written."""
    level = alg.parameterAsInt(parameters, LEVEL, context)
    parents = parse_parents(alg.parameterAsString(parameters, PARENT, context))
    for uid in parents:
        if not UID_PATTERN.match(uid):
            raise QgsProcessingException(f"Parent '{uid}' is not a valid org unit UID (11 characters).")
    for uid in parents:
        try:
            unit = client.get_json(f"/api/organisationUnits/{uid}", {"fields": "id,level"})
        except Dhis2HttpError as exc:
            if exc.status == 404:
                raise QgsProcessingException(f"Parent org unit {uid} was not found in DHIS2.") from exc
            raise QgsProcessingException(str(exc)) from exc
        except Dhis2Error as exc:
            raise QgsProcessingException(str(exc)) from exc
        if int(unit.get("level", 0)) >= level:
            raise QgsProcessingException(
                f"Parent org unit {uid} is at level {unit.get('level')}; it must be above level {level}."
            )
    return level, parents


def field(name: str, kind: str) -> QgsField:
    types = {"str": QMetaType.QString, "int": QMetaType.Int, "bool": QMetaType.Bool, "double": QMetaType.Double}
    return QgsField(name, types[kind])


@contextmanager
def dhis2_errors():
    """Report DHIS2 errors as processing errors with their message."""
    try:
        yield
    except Dhis2Error as exc:
        raise QgsProcessingException(str(exc)) from exc


def make_client(alg, parameters, context, feedback, transport=None) -> Dhis2Client:
    url = alg.parameterAsString(parameters, DHIS2_URL, context).strip()
    if not url:
        raise QgsProcessingException("DHIS2 URL is required.")
    authcfg = alg.parameterAsString(parameters, AUTHCFG, context)
    with dhis2_errors():
        pat = read_pat(authcfg)
        transport = transport or TRANSPORT_OVERRIDE or QgsTransport(feedback)
        client = Dhis2Client(url, pat, transport)
        version = client.check_version()
    feedback.pushInfo(f"Connected to DHIS2 {version} at {client.base_url}")
    return client
