"""Desaparece el estado Borrador. Se borran los borradores sin cliente (confirmado por el dueño el 2026-11-30);
si alguno ya tenía cliente, pasa a «Por autorizar» con su número.

Va separada de 0017: PostgreSQL no admite borrar filas y cambiar la tabla en la misma transacción.
"""

from django.db import migrations
from django.db.models import Q


def quitar_borradores(apps, schema_editor):
    Proforma = apps.get_model("trabajos", "Proforma")
    Proforma.objects.filter(estado="BORRADOR", cliente__isnull=True).delete()
    for p in Proforma.objects.filter(Q(estado="BORRADOR") | Q(numero="")).order_by("pk"):
        if not p.numero:
            numeros = Proforma.objects.filter(empresa=p.empresa_id, numero__startswith="PF-").values_list("numero", flat=True)
            ultimo = max((int(n[3:]) for n in numeros if n[3:].isdigit()), default=0)
            p.numero = f"PF-{ultimo + 1:05d}"
        if p.estado == "BORRADOR":
            p.estado = "POR_AUTORIZAR"
        p.save(update_fields=["numero", "estado"])


class Migration(migrations.Migration):

    dependencies = [("trabajos", "0015_cliente_escrito_en_borrador")]

    operations = [migrations.RunPython(quitar_borradores, migrations.RunPython.noop)]
