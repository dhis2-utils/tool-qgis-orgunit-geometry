"""Parameters and helpers shared by the DHIS2 algorithms."""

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
from ..client import Dhis2Client, Dhis2Error, QgsTransport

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


def parse_parents(text: str) -> list:
    return [p.strip() for p in (text or "").split(",") if p.strip()]


def scope(alg, parameters, context):
    return (
        alg.parameterAsInt(parameters, LEVEL, context),
        parse_parents(alg.parameterAsString(parameters, PARENT, context)),
    )


def field(name: str, kind: str) -> QgsField:
    types = {"str": QMetaType.QString, "int": QMetaType.Int, "bool": QMetaType.Bool}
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
