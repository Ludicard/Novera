"""Gastos: lo que la empresa paga a sus proveedores (materiales, repuestos, servicios, combustible…).

Cada gasto se carga a una orden de trabajo, para saber cuánto costó realmente ese trabajo, o es un «gasto general»
de la empresa (oficina, alimentación, seguros…), que no pertenece a ninguna orden. En el Excel anterior los gastos
generales se cargaban a órdenes inventadas («GASTOS VARIOS», «OFICINA»); aquí van aparte, con su categoría.

Como en el Excel, una orden queda en alerta cuando lo gastado sin IVA supera el 70 % del valor cotizado sin IVA
(el subtotal de su proforma). Las órdenes sin proforma no tienen valor cotizado: de ellas solo se ve el gasto.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Count, DecimalField, ExpressionWrapper, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce, Lower, Round
from django.urls import reverse
from django.utils import timezone

from apps.clientes.models import validar_identificacion
from apps.configuracion.actual import DeEmpresa, por_empresa
from apps.facturas.models import redondear
from apps.trabajos.models import Auditoria, LineaProforma, OrdenTrabajo

CERO = Decimal("0.00")
MONEDA = DecimalField(max_digits=14, decimal_places=2)
# Proporción del valor cotizado a partir de la cual una orden queda en alerta (la regla del Excel).
UMBRAL_ALERTA = Decimal("0.70")


class Proveedor(DeEmpresa):
    nombre = models.CharField(max_length=200)
    identificacion = models.CharField("RUC / Cédula", max_length=13, blank=True, validators=[validar_identificacion])
    telefono = models.CharField("Teléfono", max_length=30, blank=True)
    activo = models.BooleanField(default=True, help_text="Los inactivos no se ofrecen al registrar gastos nuevos.")
    notas = models.TextField(blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    objects = por_empresa("empresa")

    class Meta:
        ordering = ["nombre"]
        verbose_name_plural = "proveedores"
        constraints = [
            models.UniqueConstraint(F("empresa"), Lower("nombre"), name="proveedor_nombre_unico_por_empresa"),
        ]

    def __str__(self):
        return self.nombre


class GastoQuerySet(models.QuerySet):
    def totales(self):
        """Sumas del conjunto: {'subtotal', 'iva', 'total', 'n'}."""
        t = self.aggregate(
            subtotal=Coalesce(Sum("subtotal"), Value(CERO), output_field=MONEDA),
            iva=Coalesce(Sum("iva"), Value(CERO), output_field=MONEDA),
            n=Count("pk"),
        )
        t["total"] = t["subtotal"] + t["iva"]
        return t


class Gasto(DeEmpresa, Auditoria):
    class Categoria(models.TextChoices):
        MATERIALES = "MATERIALES", "Materiales y repuestos"
        HERRAMIENTAS = "HERRAMIENTAS", "Herramientas y equipos"
        SERVICIOS = "SERVICIOS", "Servicios de terceros"
        TRANSPORTE = "TRANSPORTE", "Transporte y combustible"
        ALIMENTACION = "ALIMENTACION", "Alimentación y viáticos"
        OFICINA = "OFICINA", "Oficina y papelería"
        SEGUROS = "SEGUROS", "Seguros, permisos y trámites"
        OTROS = "OTROS", "Otros"

    fecha = models.DateField(default=timezone.localdate)
    # Vacía: gasto general de la empresa, que no pertenece a ninguna orden de trabajo.
    orden = models.ForeignKey(
        OrdenTrabajo, on_delete=models.PROTECT, null=True, blank=True, related_name="gastos", verbose_name="Orden de trabajo"
    )
    categoria = models.CharField("Categoría", max_length=15, choices=Categoria.choices, default=Categoria.MATERIALES)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, null=True, blank=True, related_name="gastos")
    numero_comprobante = models.CharField(
        "N.º de factura o comprobante", max_length=40, blank=True, help_text="Ej.: 001-002-000012345. Vacío si no hubo factura."
    )
    descripcion = models.CharField("Detalle", max_length=255, help_text="Qué se compró o pagó.")
    subtotal = models.DecimalField(
        "Valor sin IVA", max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    iva = models.DecimalField("IVA", max_digits=12, decimal_places=2, default=CERO, validators=[MinValueValidator(CERO)])
    notas = models.TextField(blank=True)

    objects = por_empresa("empresa", GastoQuerySet)

    class Meta:
        ordering = ["-fecha", "-pk"]
        indexes = [models.Index(fields=["empresa", "fecha"], name="gasto_empresa_fecha")]

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y} · {self.descripcion}"

    def get_absolute_url(self):
        return reverse("gastos:editar", args=[self.pk])

    @property
    def total(self):
        return self.subtotal + self.iva

    @property
    def es_general(self):
        return self.orden_id is None


# ---------------------------------------------------------------- costo de las órdenes


@dataclass
class Costos:
    """Valor cotizado (sin IVA) de una orden frente a lo gastado en ella (sin IVA)."""

    valor: Decimal | None
    gasto: Decimal

    @property
    def porcentaje(self):
        """Lo gastado como % del valor cotizado (entero), o None si la orden no tiene valor."""
        if not self.valor:
            return None
        return int(redondear(self.gasto * 100 / self.valor))

    @property
    def margen(self):
        return None if self.valor is None else self.valor - self.gasto

    @property
    def alerta(self):
        return bool(self.valor) and self.gasto > self.valor * UMBRAL_ALERTA


def costos_de(orden):
    """Costos de una orden: el valor sale del subtotal de su proforma."""
    valor = orden.proforma.subtotal if orden.proforma_id else None
    return Costos(valor, orden.gastos.totales()["subtotal"])


def ordenes_con_costos(qs=None):
    """Órdenes anotadas con `valor_cotizado` (subtotal de la proforma o None), `gasto_neto`, `gasto_total` y `n_gastos`.

    El valor se redondea línea a línea, igual que `Proforma.subtotal`, para que coincida con lo que muestra la proforma.
    """
    qs = OrdenTrabajo.objects.all() if qs is None else qs
    valor = (
        LineaProforma.objects.filter(proforma=OuterRef("proforma")).order_by().values("proforma")
        .annotate(s=Sum(Round(F("cantidad") * F("precio_unitario"), 2), output_field=MONEDA)).values("s")
    )
    gastos = Gasto.objects.filter(orden=OuterRef("pk")).order_by().values("orden")

    def suma(expresion):
        return Coalesce(Subquery(gastos.annotate(s=Sum(expresion, output_field=MONEDA)).values("s"), output_field=MONEDA),
                        Value(CERO), output_field=MONEDA)

    return qs.annotate(
        valor_cotizado=Subquery(valor, output_field=MONEDA),
        gasto_neto=suma("subtotal"),
        gasto_total=suma(F("subtotal") + F("iva")),
        n_gastos=Coalesce(Subquery(gastos.annotate(n=Count("pk")).values("n")), Value(0)),
    )


def en_alerta(qs):
    """De un queryset de `ordenes_con_costos`, las que gastaron más del 70 % de su valor cotizado.

    Se compara la diferencia con una tolerancia mínima: en SQLite (desarrollo) los decimales se operan como coma
    flotante y 335 × 0,70 da 234,4999…; con valores en centavos, una diferencia real es de al menos 0,0001.
    """
    exceso = ExpressionWrapper(F("gasto_neto") - F("valor_cotizado") * UMBRAL_ALERTA, output_field=MONEDA)
    return qs.annotate(exceso_alerta=exceso).filter(valor_cotizado__gt=0, exceso_alerta__gt=Decimal("0.00005"))
