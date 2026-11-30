"""DHIS2 Org Unit Geometry: QGIS Processing tools to download, compare and
upload DHIS2 organisation unit geometry."""


def classFactory(iface):  # noqa: N802 (QGIS API name)
    from .plugin import Dhis2GeometryPlugin

    return Dhis2GeometryPlugin(iface)
