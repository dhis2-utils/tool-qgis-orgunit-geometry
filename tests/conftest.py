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
