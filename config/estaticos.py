"""Estáticos en desarrollo: añade ?v=<fecha del archivo> para que el navegador no use una copia antigua.

En producción no hace falta: WhiteNoise ya pone una huella en el nombre de cada archivo.
"""

import os

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


class EstaticosDesarrollo(StaticFilesStorage):
    def url(self, name):
        direccion = super().url(name)
        ruta = finders.find(name) if name else None
        return f"{direccion}?v={int(os.path.getmtime(ruta))}" if ruta and os.path.isfile(ruta) else direccion
