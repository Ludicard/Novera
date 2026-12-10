"""Proformas (cotizaciones), órdenes de trabajo e informes de los técnicos.

Flujo: Proforma (por autorizar → autorizada → enviada → procesada) → al procesarse se genera la Orden de trabajo,
que lleva técnicos asignados, instrucciones, materiales, herramientas, horas estimadas y fechas.
Los técnicos trabajan solo por órdenes de trabajo y reportan con Informes. Una factura puede incluir varias órdenes.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.clientes.models import Cliente
from apps.configuracion.actual import DeEmpresa, por_empresa
from apps.facturas.models import redondear

CERO = Decimal("0.00")


def siguiente_numero(modelo, prefijo, empresa):
    """PF-00001, OT-00001…: el siguiente número correlativo del prefijo dentro de la empresa."""
    ultimo = 0
    numeros = modelo._base_manager.filter(empresa=empresa, numero__startswith=f"{prefijo}-")
    for numero in numeros.values_list("numero", flat=True):
        sufijo = numero[len(prefijo) + 1:]
        if sufijo.isdigit():
            ultimo = max(ultimo, int(sufijo))
    return f"{prefijo}-{ultimo + 1:05d}"


class Auditoria(models.Model):
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        abstract = True


# ---------------------------------------------------------------- proformas


class UnidadTiempo(models.TextChoices):
    DIAS = "DIAS", "días"
    MESES = "MESES", "meses"
    ANIOS = "ANIOS", "años"


class UnidadEjecucion(models.TextChoices):
    DIAS_LABORABLES = "DIAS_LAB", "días laborables"
    DIAS = "DIAS", "días"
    SEMANAS = "SEMANAS", "semanas"
    MESES = "MESES", "meses"


FORMAS_PAGO_INICIALES = [
    "100% Contra entrega",
    "70% Anticipo 30% Al terminar",
    "50% Anticipo 50% Al terminar",
    "40% Anticipo 60% Al terminar",
]


class FormaPago(DeEmpresa):
    """Opciones de forma de pago para las proformas (catálogo editable de cada empresa)."""

    nombre = models.CharField(max_length=120)
    orden = models.PositiveSmallIntegerField(default=0, help_text="Posición en la lista (menor = primero).")
    activa = models.BooleanField(default=True, help_text="Las inactivas no se ofrecen en proformas nuevas.")

    objects = por_empresa("empresa")

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name = "forma de pago"
        verbose_name_plural = "formas de pago"
        constraints = [models.UniqueConstraint(fields=["empresa", "nombre"], name="forma_pago_unica_por_empresa")]

    def __str__(self):
        return self.nombre

    @classmethod
    def crear_iniciales(cls, empresa):
        for i, nombre in enumerate(FORMAS_PAGO_INICIALES, start=1):
            cls._base_manager.get_or_create(empresa=empresa, nombre=nombre, defaults={"orden": i * 10})


HERRAMIENTAS_INICIALES = [
    ("Multímetro digital", ""),
    ("Pinza amperimétrica", ""),
    ("Juego de llaves combinadas", ""),
    ("Juego de destornilladores", ""),
    ("Taladro percutor", ""),
    ("Arnés de seguridad con línea de vida", ""),
    ("Tecle de cadena", ""),
    ("Nivel de burbuja", ""),
    ("Calibrador pie de rey", ""),
    ("Engrasadora manual", ""),
]


class Herramienta(DeEmpresa):
    """Catálogo de herramientas de la empresa: en la orden de trabajo se eligen de aquí («Seleccionar herramienta»)."""

    nombre = models.CharField(max_length=120)
    detalle = models.CharField(
        max_length=200, blank=True, help_text="Marca, modelo, capacidad… Se copia a la orden junto con el nombre."
    )
    unidad = models.CharField(max_length=20, default="u")
    activa = models.BooleanField(default=True, help_text="Las inactivas no se ofrecen al hacer una orden.")

    objects = por_empresa("empresa")

    class Meta:
        ordering = ["nombre"]
        verbose_name_plural = "herramientas"
        constraints = [models.UniqueConstraint(fields=["empresa", "nombre"], name="herramienta_unica_por_empresa")]

    def __str__(self):
        return self.nombre

    @property
    def descripcion(self):
        """Lo que se copia a la línea de la orden: «Taladro percutor · Bosch 800 W»."""
        return f"{self.nombre} · {self.detalle}" if self.detalle else self.nombre

    @staticmethod
    def _clave(texto):
        return " ".join((texto or "").split()).casefold()

    @classmethod
    def conocidas(cls):
        """Textos que cuentan como herramienta del catálogo (activa o no): su nombre y su descripción completa."""
        claves = set()
        for h in cls.objects.all():
            claves.update({cls._clave(h.nombre), cls._clave(h.descripcion)})
        return claves

    @classmethod
    def guardar_nuevas(cls, lineas):
        """Agrega al catálogo las herramientas (descripción, unidad) que aún no están. Devuelve las agregadas."""
        conocidas, nuevas = cls.conocidas(), []
        for descripcion, unidad in lineas:
            nombre = " ".join(descripcion.split())[:120]
            if not nombre or cls._clave(nombre) in conocidas:
                continue
            nuevas.append(cls.objects.create(nombre=nombre, unidad=(unidad or "").strip() or "u"))
            conocidas.add(cls._clave(nombre))
        return nuevas

    @classmethod
    def crear_iniciales(cls, empresa):
        for nombre, detalle in HERRAMIENTAS_INICIALES:
            cls._base_manager.get_or_create(empresa=empresa, nombre=nombre, defaults={"detalle": detalle})


class TipoLinea(models.TextChoices):
    SERVICIO = "SERVICIO", "Mano de obra / servicio"
    MATERIAL = "MATERIAL", "Material"


class Producto(DeEmpresa):
    """Catálogo de productos de la empresa (mano de obra y materiales, con su precio) para el detalle de las proformas.

    Al agregarlo a una proforma se copian sus datos a la línea: cambiar el catálogo no altera las proformas hechas."""

    Tipo = TipoLinea

    tipo = models.CharField(max_length=10, choices=TipoLinea.choices, default=TipoLinea.SERVICIO)
    nombre = models.CharField(max_length=120)
    descripcion = models.CharField("Descripción", max_length=130, blank=True, help_text="Sale en la proforma junto al nombre.")
    unidad = models.CharField(max_length=20, default="u")
    precio = models.DecimalField("Precio unitario", max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    activo = models.BooleanField(default=True, help_text="Los inactivos no se ofrecen al hacer una proforma.")

    objects = por_empresa("empresa")

    class Meta:
        ordering = ["tipo", "nombre"]
        constraints = [models.UniqueConstraint(fields=["empresa", "nombre"], name="producto_unico_por_empresa")]

    def __str__(self):
        return self.nombre

    @property
    def texto_linea(self):
        """Lo que se copia a la descripción de la línea de la proforma (y sale en el PDF)."""
        return f"{self.nombre}: {self.descripcion}" if self.descripcion else self.nombre


class Proforma(DeEmpresa, Auditoria):
    """Flujo: se solicita autorización → el Manager la autoriza (o la devuelve con observaciones) →
    se envía al cliente → el Manager la «procesa» (el cliente la aceptó) → se genera la orden de trabajo.
    En cualquier momento tras enviarla puede marcarse como rechazada por el cliente."""

    class Estado(models.TextChoices):
        POR_AUTORIZAR = "POR_AUTORIZAR", "Por autorizar"
        DEVUELTA = "DEVUELTA", "Devuelta para corregir"
        AUTORIZADA = "AUTORIZADA", "Autorizada"
        ENVIADA = "ENVIADA", "Enviada al cliente"
        PROCESADA = "PROCESADA", "Procesada · lista para orden"
        APROBADA = "APROBADA", "Con orden de trabajo"
        RECHAZADA = "RECHAZADA", "Rechazada por el cliente"

    numero = models.CharField("Número", max_length=20, editable=False)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="proformas", null=True, blank=True)
    # Cuando el cliente no está registrado y se eligió no guardarlo: solo su nombre, para esta proforma.
    cliente_nombre = models.CharField("Cliente no registrado", max_length=200, blank=True)
    fecha = models.DateField(default=timezone.localdate)
    validez_dias = models.PositiveSmallIntegerField("Validez (días)", default=15)
    titulo = models.CharField("Resumen", max_length=200, blank=True, help_text="Se toma del detalle de la cotización.")
    descripcion = models.TextField("Detalle / alcance", blank=True)
    porcentaje_iva = models.DecimalField("% IVA", max_digits=5, decimal_places=2, default=Decimal("15"))
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.POR_AUTORIZAR)
    fecha_respuesta = models.DateField("Fecha de aprobación/rechazo", null=True, blank=True)
    autorizada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    fecha_autorizacion = models.DateTimeField(null=True, blank=True)
    observacion_autorizacion = models.TextField("Observaciones del Manager", blank=True)
    procesada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    fecha_procesada = models.DateTimeField(null=True, blank=True)
    forma_pago = models.CharField("Forma de pago", max_length=200, blank=True)
    garantia_cantidad = models.PositiveSmallIntegerField("Garantía", null=True, blank=True)
    garantia_unidad = models.CharField(max_length=6, choices=UnidadTiempo.choices, default=UnidadTiempo.MESES, blank=True)
    garantia_nota = models.TextField("Condiciones de la garantía", blank=True)
    ejecucion_cantidad = models.PositiveSmallIntegerField("Tiempo de ejecución", null=True, blank=True)
    ejecucion_unidad = models.CharField(
        max_length=8, choices=UnidadEjecucion.choices, default=UnidadEjecucion.DIAS_LABORABLES, blank=True
    )
    ejecucion_nota = models.CharField("Desde cuándo se cuenta", max_length=200, blank=True)
    condiciones_generales = models.TextField("Condiciones generales", blank=True)
    notas = models.TextField("Notas internas", blank=True, help_text="No salen en el PDF.")

    objects = por_empresa("empresa")

    class Meta:
        ordering = ["-fecha", "-numero"]
        constraints = [
            models.UniqueConstraint(fields=["empresa", "numero"], name="proforma_numero_unico_por_empresa"),
            models.CheckConstraint(
                condition=models.Q(cliente__isnull=False) | ~models.Q(cliente_nombre=""), name="proforma_con_cliente",
                violation_error_message="La proforma necesita un cliente.",
            ),
        ]

    def __str__(self):
        return f"{self.numero} · {self.titulo}"

    @property
    def nombre_cliente(self):
        """El cliente registrado o, si no lo está, el nombre escrito en la proforma."""
        return self.cliente.nombre if self.cliente else self.cliente_nombre

    def registrar_cliente(self):
        """Guarda en Clientes el nombre escrito en la proforma (o usa el que ya exista con ese nombre) y lo enlaza."""
        self.cliente = (
            Cliente.objects.filter(nombre__iexact=self.cliente_nombre).first()
            or Cliente.objects.create(nombre=self.cliente_nombre)
        )
        self.cliente_nombre = ""
        return self.cliente

    def get_absolute_url(self):
        return reverse("trabajos:proforma", args=[self.pk])

    def save(self, *args, **kwargs):
        self.asignar_empresa()
        if not self.numero:
            self.numero = siguiente_numero(Proforma, "PF", self.empresa)
        super().save(*args, **kwargs)

    @property
    def subtotal(self):
        return redondear(sum((l.importe for l in self.lineas.all()), CERO))

    @property
    def iva(self):
        return redondear(self.subtotal * self.porcentaje_iva / 100)

    @property
    def total(self):
        return self.subtotal + self.iva

    @property
    def garantia(self):
        """«3 meses», «1 año»… o vacío si no tiene garantía."""
        if not self.garantia_cantidad:
            return ""
        unidad = UnidadTiempo(self.garantia_unidad or UnidadTiempo.MESES).label
        if self.garantia_cantidad == 1:
            unidad = {"días": "día", "meses": "mes", "años": "año"}[unidad]
        return f"{self.garantia_cantidad} {unidad}"

    @property
    def tiempo_ejecucion(self):
        """«15 días laborables», «1 semana»… o vacío si no se indicó."""
        if not self.ejecucion_cantidad:
            return ""
        unidad = UnidadEjecucion(self.ejecucion_unidad or UnidadEjecucion.DIAS_LABORABLES).label
        if self.ejecucion_cantidad == 1:
            unidad = {"días laborables": "día laborable", "días": "día", "semanas": "semana", "meses": "mes"}[unidad]
        return f"{self.ejecucion_cantidad} {unidad}"

    @property
    def valida_hasta(self):
        from datetime import timedelta

        return self.fecha + timedelta(days=self.validez_dias)

    @property
    def editable(self):
        """Solo mientras no esté autorizada: lo que se envía al cliente es exactamente lo que autorizó el Manager.
        Para cambiar una autorizada, el Manager la desautoriza o la devuelve para corregir."""
        return self.estado in (self.Estado.POR_AUTORIZAR, self.Estado.DEVUELTA)

    @property
    def autorizada(self):
        return self.estado in (
            self.Estado.AUTORIZADA, self.Estado.ENVIADA, self.Estado.PROCESADA, self.Estado.APROBADA, self.Estado.RECHAZADA,
        )

    @property
    def lista_para_orden(self):
        """Procesada por el Manager y todavía sin orden de trabajo."""
        return self.estado == self.Estado.PROCESADA and not hasattr(self, "orden")

    def datos_para_orden(self):
        """Lo que la orden de trabajo toma de la proforma: cliente, trabajo, lugar y detalle (con la mano de obra)."""
        servicios = [
            f"- {l.descripcion} ({l.cantidad.normalize():f} {l.unidad})".replace(" )", ")")
            for l in self.lineas.filter(tipo=LineaProforma.Tipo.SERVICIO)
        ]
        partes = [self.descripcion.strip(), "Trabajos cotizados:\n" + "\n".join(servicios) if servicios else ""]
        return {
            "cliente": self.cliente, "titulo": self.titulo, "ubicacion": self.cliente.direccion if self.cliente else "",
            "descripcion": "\n\n".join(x for x in partes if x),
        }

    def materiales_para_orden(self):
        return [
            {"tipo": Recurso.Tipo.MATERIAL, "descripcion": l.descripcion, "cantidad": l.cantidad, "unidad": l.unidad}
            for l in self.lineas.filter(tipo=LineaProforma.Tipo.MATERIAL)
        ]

    def resumen_desde_lineas(self):
        """El «trabajo a realizar» ya no se escribe aparte: se toma de la primera línea del detalle."""
        primera = self.lineas.order_by("pk").first()
        texto = primera.descripcion if primera else f"Cotización para {self.nombre_cliente}"
        n = self.lineas.count()
        if n > 1:
            texto = f"{texto} y {n - 1} ítem{'s' if n > 2 else ''} más"
        return texto[:200]


class LineaProforma(models.Model):
    Tipo = TipoLinea

    proforma = models.ForeignKey(Proforma, on_delete=models.CASCADE, related_name="lineas")
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.SERVICIO)
    descripcion = models.CharField("Descripción", max_length=255)
    cantidad = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1"), validators=[MinValueValidator(Decimal("0.01"))])
    unidad = models.CharField(max_length=20, blank=True, default="u")
    precio_unitario = models.DecimalField("Precio unitario", max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])

    objects = por_empresa("proforma__empresa")

    class Meta:
        ordering = ["pk"]

    @property
    def importe(self):
        return redondear(self.cantidad * self.precio_unitario)


# ---------------------------------------------------------------- órdenes de trabajo


class OrdenTrabajo(DeEmpresa, Auditoria):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        EN_CURSO = "EN_CURSO", "En curso"
        TERMINADA = "TERMINADA", "Terminada"
        CANCELADA = "CANCELADA", "Cancelada"

    numero = models.CharField("Número", max_length=20, editable=False)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="ordenes")
    proforma = models.OneToOneField(Proforma, on_delete=models.SET_NULL, null=True, blank=True, related_name="orden")
    titulo = models.CharField("Trabajo a realizar", max_length=200)
    descripcion = models.TextField("Detalle", blank=True)
    ubicacion = models.CharField("Lugar / dirección", max_length=255, blank=True)
    equipos = models.ManyToManyField(
        "clientes.Equipo", blank=True, related_name="ordenes", verbose_name="Equipos", help_text="Equipos del cliente en los que se trabaja."
    )
    tecnicos = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="ordenes_asignadas", verbose_name="Técnicos asignados"
    )
    instrucciones = models.TextField(
        "Instrucciones y responsabilidades", blank=True, help_text="Qué debe hacer cada técnico en esta orden."
    )
    horas_estimadas = models.DecimalField("Horas estimadas", max_digits=7, decimal_places=1, null=True, blank=True)
    fecha_inicio = models.DateField("Fecha de inicio", null=True, blank=True)
    fecha_fin = models.DateField("Fecha de finalización", null=True, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    notas = models.TextField(blank=True)

    objects = por_empresa("empresa")

    class Meta:
        ordering = ["-creado"]
        constraints = [models.UniqueConstraint(fields=["empresa", "numero"], name="orden_numero_unico_por_empresa")]
        verbose_name = "orden de trabajo"
        verbose_name_plural = "órdenes de trabajo"

    def __str__(self):
        return f"{self.numero} · {self.titulo}"

    def get_absolute_url(self):
        return reverse("trabajos:orden", args=[self.pk])

    def save(self, *args, **kwargs):
        self.asignar_empresa()
        if not self.numero:
            self.numero = siguiente_numero(OrdenTrabajo, "OT", self.empresa)
        super().save(*args, **kwargs)

    @property
    def atrasada(self):
        return (
            self.fecha_fin is not None
            and self.fecha_fin < timezone.localdate()
            and self.estado in (self.Estado.PENDIENTE, self.Estado.EN_CURSO)
        )

    @classmethod
    def desde_proforma(cls, proforma, usuario=None):
        """Genera la orden de una proforma procesada (copia cliente, trabajo, mano de obra y materiales cotizados)."""
        orden = cls.objects.create(
            empresa=proforma.empresa, proforma=proforma, creado_por=usuario, **proforma.datos_para_orden(),
        )
        for material in proforma.materiales_para_orden():
            orden.recursos.create(**material)
        return orden


class Recurso(models.Model):
    """Material o herramienta que necesita una orden de trabajo."""

    class Tipo(models.TextChoices):
        MATERIAL = "MATERIAL", "Material"
        HERRAMIENTA = "HERRAMIENTA", "Herramienta"

    orden = models.ForeignKey(OrdenTrabajo, on_delete=models.CASCADE, related_name="recursos")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    descripcion = models.CharField("Descripción", max_length=255)
    cantidad = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1"), validators=[MinValueValidator(Decimal("0.01"))])
    unidad = models.CharField(max_length=20, blank=True, default="u")

    objects = por_empresa("orden__empresa")

    class Meta:
        ordering = ["tipo", "pk"]


class Informe(Auditoria):
    """Informe de trabajo que el técnico genera sobre una orden."""

    orden = models.ForeignKey(OrdenTrabajo, on_delete=models.CASCADE, related_name="informes")
    tecnico = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="informes")
    fecha = models.DateField(default=timezone.localdate)
    horas_trabajadas = models.DecimalField("Horas trabajadas", max_digits=6, decimal_places=1, null=True, blank=True)
    trabajo_realizado = models.TextField("Trabajo realizado")
    materiales_usados = models.TextField("Materiales usados", blank=True)
    observaciones = models.TextField("Observaciones / pendientes", blank=True)
    trabajo_terminado = models.BooleanField("El trabajo de la orden quedó terminado", default=False)

    objects = por_empresa("orden__empresa")

    class Meta:
        ordering = ["-fecha", "-creado"]

    def __str__(self):
        return f"Informe {self.orden.numero} · {self.fecha:%d/%m/%Y}"


class PerfilTecnico(models.Model):
    """Datos del técnico (solo los ve el Manager). El nombre, usuario y clave están en la cuenta."""

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil_tecnico")
    grado_academico = models.CharField("Grado académico", max_length=120, blank=True)
    capacidades = models.TextField(
        "Capacidades adicionales", blank=True, help_text="Certificaciones, especialidades, equipos que domina, licencias…"
    )
    telefono = models.CharField("Teléfono (contacto directo)", max_length=30, blank=True)
    direccion = models.CharField("Dirección", max_length=255, blank=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "perfil de técnico"
        verbose_name_plural = "perfiles de técnicos"

    def __str__(self):
        return f"Perfil de {self.usuario}"
