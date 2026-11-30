from qgis.core import QgsProcessingProvider

from .algorithms import ALGORITHMS


class Dhis2Provider(QgsProcessingProvider):
    def id(self):
        return "dhis2"

    def name(self):
        return "DHIS2"

    def longName(self):  # noqa: N802
        return "DHIS2 org unit geometry"

    def loadAlgorithms(self):  # noqa: N802
        for alg_class in ALGORITHMS:
            self.addAlgorithm(alg_class())
