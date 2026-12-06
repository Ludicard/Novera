from decimal import Decimal

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from apps.clientes.models import Cliente
from apps.configuracion.actual import usar_empresa
from apps.configuracion.models import Empresa
from apps.gastos.models import Costos, Gasto, Proveedor, costos_de, en_alerta, ordenes_con_costos
from apps.trabajos.models import LineaProforma, OrdenTrabajo, Proforma
from apps.usuarios.roles import ADMINISTRADOR, MANAGER, TECNICO
from apps.usuarios.tests.utils import TestCase, entrar_como

HOY = timezone.localdate


def datos_gasto(**extra):
    d = {"destino": "orden", "orden": "", "fecha": HOY().isoformat(), "categoria": "MATERIALES", "proveedor": "",
         "numero_comprobante": "", "descripcion": "Cable de acero 10 mm", "subtotal": "100", "porcentaje_iva": "15",
         "iva": "", "notas": ""}
    d.update(extra)
    return d


class Base(TestCase):
    def setUp(self):
        self.cliente = Cliente.objects.create(nombre="Edificio Central")
        # Orden con proforma: subtotal 335.00 (8 h × 25 + 30 m × 4.50)
        self.proforma = Proforma.objects.create(cliente=self.cliente, titulo="Cambio de cables", estado=Proforma.Estado.APROBADA)
        LineaProforma.objects.create(proforma=self.proforma, tipo="SERVICIO", descripcion="Mano de obra", cantidad=8, precio_unitario=25)
        LineaProforma.objects.create(proforma=self.proforma, tipo="MATERIAL", descripcion="Cable", cantidad=30, precio_unitario=Decimal("4.5"))
        self.orden = OrdenTrabajo.objects.create(cliente=self.cliente, titulo="Cambio de cables", proforma=self.proforma)
        self.sin_proforma = OrdenTrabajo.objects.create(cliente=self.cliente, titulo="Emergencia")
        self.proveedor = Proveedor.objects.create(nombre="Ferretería El Tornillo", identificacion="1790012345001")
        self.manager = User.objects.create_user("mana", first_name="Mana")
        entrar_como(self.client, self.manager, MANAGER)


class AccesoTests(Base):
    def test_mosaico_para_manager_y_administrador(self):
        self.assertContains(self.client.get(reverse("inicio")), "Gestionar gastos")
        admin = User.objects.create_user("jefa")
        entrar_como(self.client, admin, ADMINISTRADOR)
        r = self.client.get(reverse("inicio"))
        self.assertContains(r, "Gestionar gastos")
        self.assertContains(r, reverse("gastos:lista"))

    def test_tecnico_no_entra(self):
        tec = User.objects.create_user("luis")
        entrar_como(self.client, tec, TECNICO)
        self.assertNotContains(self.client.get(reverse("inicio")), "Gestionar gastos")
        for url in (reverse("gastos:lista"), reverse("gastos:nuevo"), reverse("gastos:costos"), reverse("gastos:proveedores")):
            self.assertRedirects(self.client.get(url), reverse("inicio"))
        # En el detalle de una orden asignada, el técnico no ve los gastos
        self.orden.tecnicos.add(tec)
        r = self.client.get(self.orden.get_absolute_url())
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Gastos de la orden")


class RegistrarGastoTests(Base):
    def test_gasto_de_una_orden_calcula_iva_y_vuelve_a_la_orden(self):
        r = self.client.post(reverse("gastos:nuevo"), datos_gasto(orden=self.orden.pk, proveedor=self.proveedor.pk,
                                                                   numero_comprobante="001-002-000012345"))
        self.assertRedirects(r, self.orden.get_absolute_url())
        g = Gasto.objects.get()
        self.assertEqual((g.orden, g.subtotal, g.iva, g.total, g.creado_por), (self.orden, Decimal("100"), Decimal("15.00"), Decimal("115.00"), self.manager))
        self.assertEqual(g.empresa, self.empresa)
        r = self.client.get(self.orden.get_absolute_url())
        self.assertContains(r, "Gastos de la orden")
        self.assertContains(r, "Cable de acero 10 mm")
        self.assertContains(r, "$235.00")  # margen: 335 − 100

    def test_gasto_general_no_queda_en_ninguna_orden(self):
        r = self.client.post(reverse("gastos:nuevo"), datos_gasto(destino="general", orden=self.orden.pk, categoria="ALIMENTACION",
                                                                   porcentaje_iva="0", descripcion="Almuerzo del equipo"))
        self.assertRedirects(r, reverse("gastos:lista"))
        g = Gasto.objects.get()
        self.assertTrue(g.es_general)
        self.assertEqual(g.iva, Decimal("0.00"))
        r = self.client.get(reverse("gastos:lista") + "?tipo=generales")
        self.assertContains(r, "Almuerzo del equipo")
        self.assertNotContains(self.client.get(reverse("gastos:lista") + "?tipo=ordenes"), "Almuerzo del equipo")

    def test_de_orden_exige_elegir_la_orden(self):
        r = self.client.post(reverse("gastos:nuevo"), datos_gasto())
        self.assertEqual(r.status_code, 200)
        self.assertIn("orden", r.context["form"].errors)
        self.assertFalse(Gasto.objects.exists())

    def test_iva_con_otro_monto(self):
        self.client.post(reverse("gastos:nuevo"), datos_gasto(orden=self.orden.pk, subtotal="50", porcentaje_iva="otro", iva="3.21"))
        g = Gasto.objects.get()
        self.assertEqual((g.iva, g.total), (Decimal("3.21"), Decimal("53.21")))
        # Al editar se reconoce el % usado
        r = self.client.get(reverse("gastos:editar", args=[g.pk]))
        self.assertEqual(r.context["form"]["porcentaje_iva"].value(), "otro")
        g.iva = Decimal("7.50")
        g.save()
        r = self.client.get(reverse("gastos:editar", args=[g.pk]))
        self.assertEqual(r.context["form"]["porcentaje_iva"].value(), "15")

    def test_factura_repetida_en_la_misma_orden(self):
        datos = datos_gasto(orden=self.orden.pk, proveedor=self.proveedor.pk, numero_comprobante="001-002-000012345")
        self.client.post(reverse("gastos:nuevo"), datos)
        r = self.client.post(reverse("gastos:nuevo"), datos)
        self.assertEqual(r.status_code, 200)
        self.assertIn("ya está registrada", r.context["form"].errors["numero_comprobante"][0])
        # La misma factura repartida en otra orden sí se puede registrar
        self.client.post(reverse("gastos:nuevo"), {**datos, "orden": self.sin_proforma.pk})
        self.assertEqual(Gasto.objects.count(), 2)

    def test_guardar_y_registrar_otro(self):
        r = self.client.post(reverse("gastos:nuevo"), {**datos_gasto(orden=self.orden.pk), "otro": "1"})
        self.assertEqual(r.status_code, 302)
        self.assertIn(f"orden={self.orden.pk}", r["Location"])
        r = self.client.get(r["Location"])
        self.assertEqual(int(r.context["form"]["orden"].value()), self.orden.pk)

    def test_no_se_carga_a_una_orden_cancelada(self):
        self.sin_proforma.estado = OrdenTrabajo.Estado.CANCELADA
        self.sin_proforma.save()
        r = self.client.post(reverse("gastos:nuevo"), datos_gasto(orden=self.sin_proforma.pk))
        self.assertIn("orden", r.context["form"].errors)

    def test_editar_y_eliminar(self):
        self.client.post(reverse("gastos:nuevo"), datos_gasto(orden=self.orden.pk))
        g = Gasto.objects.get()
        self.client.post(reverse("gastos:editar", args=[g.pk]), datos_gasto(orden=self.orden.pk, subtotal="80", descripcion="Cable 8 mm"))
        g.refresh_from_db()
        self.assertEqual((g.subtotal, g.iva, g.descripcion), (Decimal("80"), Decimal("12.00"), "Cable 8 mm"))
        self.assertEqual(self.client.get(reverse("gastos:eliminar", args=[g.pk])).status_code, 405)
        self.assertRedirects(self.client.post(reverse("gastos:eliminar", args=[g.pk])), self.orden.get_absolute_url())
        self.assertFalse(Gasto.objects.exists())

    def test_lista_con_totales_y_filtros(self):
        Gasto.objects.create(orden=self.orden, descripcion="Poleas", subtotal=Decimal("40"), iva=Decimal("6"), proveedor=self.proveedor)
        Gasto.objects.create(descripcion="Gasolina", categoria="TRANSPORTE", subtotal=Decimal("20"), iva=Decimal("3"))
        r = self.client.get(reverse("gastos:lista"))
        self.assertEqual(r.context["totales"]["total"], Decimal("69"))
        r = self.client.get(reverse("gastos:lista") + "?categoria=TRANSPORTE")
        self.assertEqual(r.context["totales"]["n"], 1)
        r = self.client.get(reverse("gastos:lista") + "?q=tornillo")
        self.assertContains(r, "Poleas")
        self.assertNotContains(r, "Gasolina")
        r = self.client.get(reverse("gastos:lista") + f"?orden={self.orden.pk}")
        self.assertEqual(r.context["totales"]["n"], 1)


class CostosTests(Base):
    def test_valor_cotizado_es_el_subtotal_de_la_proforma(self):
        o = ordenes_con_costos().get(pk=self.orden.pk)
        self.assertEqual(o.valor_cotizado, Decimal("335.00"))
        self.assertEqual(o.valor_cotizado, self.proforma.subtotal)
        self.assertIsNone(ordenes_con_costos().get(pk=self.sin_proforma.pk).valor_cotizado)

    def test_alerta_al_pasar_del_70_por_ciento(self):
        # 70 % de 335 = 234.50: igual no es alerta; un centavo más, sí (la regla del Excel: gasto > 0.7 × valor)
        Gasto.objects.create(orden=self.orden, descripcion="Cable", subtotal=Decimal("234.50"), iva=Decimal("35.18"))
        self.assertFalse(costos_de(self.orden).alerta)
        self.assertFalse(en_alerta(ordenes_con_costos()).exists())
        Gasto.objects.create(orden=self.orden, descripcion="Grapas", subtotal=Decimal("0.01"))
        costos = costos_de(self.orden)
        self.assertTrue(costos.alerta)
        self.assertEqual((costos.porcentaje, costos.margen), (70, Decimal("100.49")))
        self.assertEqual(list(en_alerta(ordenes_con_costos())), [self.orden])
        self.assertContains(self.client.get(self.orden.get_absolute_url()), "Alerta:")
        r = self.client.get(reverse("gastos:costos") + "?filtro=alerta")
        self.assertContains(r, self.orden.numero)
        self.assertContains(self.client.get(reverse("inicio")), "1 orden sobre el 70 %")
        # Los gastos generales no cuentan para ninguna orden
        Gasto.objects.create(descripcion="Oficina", subtotal=Decimal("999"))
        self.assertEqual(costos_de(self.orden).gasto, Decimal("234.51"))

    def test_orden_sin_proforma_no_tiene_alerta(self):
        Gasto.objects.create(orden=self.sin_proforma, descripcion="Contactor", subtotal=Decimal("500"))
        c = costos_de(self.sin_proforma)
        self.assertEqual((c.valor, c.porcentaje, c.margen, c.alerta), (None, None, None, False))
        self.assertFalse(en_alerta(ordenes_con_costos()).exists())
        r = self.client.get(reverse("gastos:costos"))
        self.assertContains(r, self.sin_proforma.numero)
        self.assertContains(r, "sin proforma")

    def test_costos_sin_gastos(self):
        self.assertEqual(Costos(Decimal("100"), Decimal("0")).porcentaje, 0)
        self.assertNotContains(self.client.get(reverse("gastos:costos")), self.orden.numero)  # pestaña «Con gastos»
        self.assertContains(self.client.get(reverse("gastos:costos") + "?filtro=todas"), self.orden.numero)


class ProveedoresTests(Base):
    def test_alta_rapida_desde_el_gasto(self):
        r = self.client.post(reverse("gastos:proveedor_rapido"), {"nombre": "  Kywi   S.A. ", "identificacion": "1790041220001"})
        self.assertEqual(r.status_code, 200)
        p = Proveedor.objects.get(pk=r.json()["id"])
        self.assertEqual((p.nombre, p.empresa), ("Kywi S.A.", self.empresa))
        r = self.client.post(reverse("gastos:proveedor_rapido"), {"nombre": "kywi s.a."})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Ya hay un proveedor", r.json()["errores"][0])
        r = self.client.post(reverse("gastos:proveedor_rapido"), {"nombre": "Otro", "identificacion": "123"})
        self.assertEqual(r.status_code, 400)

    def test_catalogo_y_desactivar(self):
        self.client.post(reverse("gastos:proveedores"), {"nombre": "Otece", "identificacion": "", "telefono": "", "activo": "on", "notas": ""})
        self.assertTrue(Proveedor.objects.filter(nombre="Otece").exists())
        r = self.client.post(reverse("gastos:proveedores"), {"nombre": "Otro", "identificacion": "1790012345001", "activo": "on"})
        self.assertIn("ya es del proveedor", r.context["form"].errors["identificacion"][0])
        self.client.post(reverse("gastos:proveedor_activar", args=[self.proveedor.pk]))
        self.proveedor.refresh_from_db()
        self.assertFalse(self.proveedor.activo)
        r = self.client.get(reverse("gastos:nuevo"))
        self.assertNotIn(self.proveedor, r.context["form"].fields["proveedor"].queryset)


class EmpresasTests(Base):
    def test_cada_empresa_ve_solo_sus_gastos_y_proveedores(self):
        otra = Empresa.objects.create(nombre="Otra")
        with usar_empresa(otra):
            cliente = Cliente.objects.create(nombre="Cliente ajeno")
            orden = OrdenTrabajo.objects.create(cliente=cliente, titulo="Ajena")
            ajeno = Gasto.objects.create(orden=orden, descripcion="Gasto ajeno", subtotal=Decimal("10"))
            Proveedor.objects.create(nombre="Proveedor ajeno")
        self.assertNotContains(self.client.get(reverse("gastos:lista")), "Gasto ajeno")
        self.assertEqual(self.client.get(reverse("gastos:editar", args=[ajeno.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("gastos:proveedores")), "Proveedor ajeno")
        # No se puede cargar un gasto a una orden de otra empresa
        r = self.client.post(reverse("gastos:nuevo"), datos_gasto(orden=orden.pk))
        self.assertIn("orden", r.context["form"].errors)
        # Un proveedor de otra empresa puede llamarse igual
        self.client.post(reverse("gastos:proveedor_rapido"), {"nombre": "Proveedor ajeno"})
        self.assertEqual(Proveedor._base_manager.filter(nombre="Proveedor ajeno").count(), 2)
