from django.db import migrations

# Siembra el catálogo inicial de herramientas en las empresas que ya existen. Las empresas nuevas reciben el suyo al
# registrarse (Herramienta.crear_iniciales). Copia fija de la lista: una migración no debe depender del código actual.
INICIALES = [
    "Multímetro digital", "Pinza amperimétrica", "Juego de llaves combinadas", "Juego de destornilladores",
    "Taladro percutor", "Arnés de seguridad con línea de vida", "Tecle de cadena", "Nivel de burbuja",
    "Calibrador pie de rey", "Engrasadora manual",
]


def sembrar(apps, schema_editor):
    Empresa = apps.get_model("configuracion", "Empresa")
    Herramienta = apps.get_model("trabajos", "Herramienta")
    for empresa in Empresa.objects.all():
        for nombre in INICIALES:
            Herramienta.objects.get_or_create(empresa=empresa, nombre=nombre)


class Migration(migrations.Migration):
    dependencies = [("trabajos", "0019_herramientas")]
    operations = [migrations.RunPython(sembrar, migrations.RunPython.noop)]
