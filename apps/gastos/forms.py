from decimal import Decimal

from django import forms
from django.db.models import Q

from apps.facturas.models import redondear
from apps.trabajos.models import OrdenTrabajo

from .models import Gasto, Proveedor

FECHA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
TASAS_IVA = [("15", "15 %"), ("5", "5 %"), ("0", "0 % (sin IVA)"), ("otro", "Otro monto")]


def iva_de(subtotal, porcentaje):
    return redondear(subtotal * Decimal(porcentaje) / 100)


class GastoForm(forms.ModelForm):
    destino = forms.ChoiceField(
        label="¿A qué se carga?", widget=forms.RadioSelect, initial="orden",
        choices=[("orden", "A una orden de trabajo"), ("general", "Gasto general de la empresa")],
    )
    porcentaje_iva = forms.ChoiceField(label="% IVA", choices=TASAS_IVA, initial="15", required=False)

    class Meta:
        model = Gasto
        fields = ["destino", "orden", "fecha", "categoria", "proveedor", "numero_comprobante", "descripcion",
                  "subtotal", "porcentaje_iva", "iva", "notas"]
        widgets = {
            "fecha": FECHA,
            "orden": forms.Select(attrs={"data-buscar": "orden"}),
            "proveedor": forms.Select(attrs={"data-buscar": "proveedor"}),
            "descripcion": forms.TextInput(attrs={"placeholder": "Ej.: Cable de acero 10 mm, 30 m"}),
            "subtotal": forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "inputmode": "decimal"}),
            "iva": forms.NumberInput(attrs={"step": "0.01", "min": "0", "inputmode": "decimal"}),
            "notas": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        g = self.instance
        # Órdenes a las que se puede cargar: todas menos las canceladas (más la actual, si ya lo está).
        self.fields["orden"].queryset = (
            OrdenTrabajo.objects.filter(~Q(estado=OrdenTrabajo.Estado.CANCELADA) | Q(pk=g.orden_id))
            .select_related("cliente").order_by("-creado")
        )
        self.fields["orden"].label_from_instance = lambda o: f"{o.numero} · {o.titulo} ({o.cliente})"
        self.fields["orden"].empty_label = "Elige la orden de trabajo"
        self.fields["proveedor"].queryset = Proveedor.objects.filter(Q(activo=True) | Q(pk=g.proveedor_id))
        self.fields["proveedor"].empty_label = "Sin proveedor"
        self.fields["iva"].required = False
        self.fields["iva"].help_text = "Se calcula con el % elegido. Con «Otro monto», escríbelo tal como sale en la factura."
        if g.pk:
            self.initial["destino"] = "general" if g.es_general else "orden"
            self.initial["porcentaje_iva"] = next(
                (p for p, _ in TASAS_IVA[:-1] if iva_de(g.subtotal, p) == g.iva), "otro"
            )

    def clean_descripcion(self):
        return " ".join(self.cleaned_data["descripcion"].split())

    def clean_numero_comprobante(self):
        return " ".join(self.cleaned_data["numero_comprobante"].split())

    def clean(self):
        datos = super().clean()
        if datos.get("destino") == "general":
            datos["orden"] = None
        elif datos.get("destino") == "orden" and not datos.get("orden") and "orden" not in self.errors:
            self.add_error("orden", "Elige la orden de trabajo, o marca que es un gasto general.")

        subtotal, porcentaje = datos.get("subtotal"), datos.get("porcentaje_iva") or "15"
        if subtotal is not None and porcentaje != "otro":
            datos["iva"] = iva_de(subtotal, porcentaje)
        elif datos.get("iva") is None and "iva" not in self.errors:
            datos["iva"] = Decimal("0.00")

        # La misma factura del mismo proveedor dos veces en la misma orden (o dos veces como gasto general) es un
        # error de digitación. Una factura repartida entre varias órdenes sí se puede registrar una vez en cada una.
        numero, proveedor = datos.get("numero_comprobante"), datos.get("proveedor")
        if numero and proveedor and "orden" not in self.errors:
            repetido = (
                Gasto.objects.filter(proveedor=proveedor, numero_comprobante__iexact=numero, orden=datos.get("orden"))
                .exclude(pk=self.instance.pk).first()
            )
            if repetido:
                donde = repetido.orden.numero if repetido.orden_id else "los gastos generales"
                self.add_error(
                    "numero_comprobante",
                    f"La factura {numero} de {proveedor} ya está registrada en {donde} ({repetido.fecha:%d/%m/%Y}).",
                )
        return datos


class ProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = ["nombre", "identificacion", "telefono", "activo", "notas"]
        widgets = {
            "nombre": forms.TextInput(attrs={"placeholder": "Ej.: Ferretería El Tornillo"}),
            "identificacion": forms.TextInput(attrs={"inputmode": "numeric", "maxlength": "13"}),
            "notas": forms.Textarea(attrs={"rows": 2}),
        }

    def clean_nombre(self):
        nombre = " ".join(self.cleaned_data["nombre"].split())
        if Proveedor.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ya hay un proveedor con ese nombre.")
        return nombre

    def clean_identificacion(self):
        ident = self.cleaned_data["identificacion"].strip()
        otro = ident and Proveedor.objects.filter(identificacion=ident).exclude(pk=self.instance.pk).first()
        if otro:
            raise forms.ValidationError(f"Ese RUC o cédula ya es del proveedor «{otro}».")
        return ident
