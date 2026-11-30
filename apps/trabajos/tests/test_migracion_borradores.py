"""Quitar el estado Borrador con borradores ya guardados (lo que pasa en producción). En CI corre sobre PostgreSQL."""

from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class MigracionBorradoresTests(TransactionTestCase):
    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        self.migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_borra_los_que_no_tienen_cliente_y_numera_los_demas(self):
        apps = self.migrar([("trabajos", "0015_cliente_escrito_en_borrador")])
        Proforma = apps.get_model("trabajos", "Proforma")
        Linea = apps.get_model("trabajos", "LineaProforma")
        empresa = apps.get_model("configuracion", "Empresa").objects.create(nombre="Ascensores")
        cliente = apps.get_model("clientes", "Cliente").objects.create(empresa_id=empresa.pk, nombre="Edificio")
        normal = Proforma.objects.create(empresa_id=empresa.pk, cliente_id=cliente.pk, numero="PF-00007", estado="AUTORIZADA")
        Linea.objects.create(proforma=normal, descripcion="Servicio", precio_unitario=Decimal("10"))
        for nombre in ("Nueva Aurora", ""):
            b = Proforma.objects.create(empresa_id=empresa.pk, cliente_provisional=nombre, numero="", estado="BORRADOR")
            Linea.objects.create(proforma=b, descripcion="Bate", precio_unitario=Decimal("30"))
        con_cliente = Proforma.objects.create(empresa_id=empresa.pk, cliente_id=cliente.pk, numero="", estado="BORRADOR")

        apps = self.migrar([("trabajos", "0017_proforma_sin_borrador")])
        Proforma = apps.get_model("trabajos", "Proforma")
        self.assertEqual(
            list(Proforma.objects.order_by("pk").values_list("pk", "numero", "estado")),
            [(normal.pk, "PF-00007", "AUTORIZADA"), (con_cliente.pk, "PF-00008", "POR_AUTORIZAR")],
        )
        self.assertEqual(apps.get_model("trabajos", "LineaProforma").objects.count(), 1)
