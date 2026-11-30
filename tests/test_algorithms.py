from qgis.core import QgsApplication

from dhis2_geometry.provider import Dhis2Provider


def test_provider_registers():
    registry = QgsApplication.processingRegistry()
    provider = Dhis2Provider()
    registry.addProvider(provider)
    try:
        assert registry.providerById("dhis2").name() == "DHIS2"
    finally:
        registry.removeProvider(provider)
