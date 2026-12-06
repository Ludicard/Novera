from django.contrib import admin

from .models import Gasto, Proveedor


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ["nombre", "identificacion", "telefono", "activo"]
    list_filter = ["activo"]
    search_fields = ["nombre", "identificacion"]


@admin.register(Gasto)
class GastoAdmin(admin.ModelAdmin):
    list_display = ["fecha", "descripcion", "orden", "categoria", "proveedor", "subtotal", "iva"]
    list_filter = ["categoria", "fecha"]
    search_fields = ["descripcion", "numero_comprobante", "proveedor__nombre", "orden__numero"]
    autocomplete_fields = ["proveedor"]
    raw_id_fields = ["orden"]
