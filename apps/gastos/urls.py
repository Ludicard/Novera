from django.urls import path

from . import views

app_name = "gastos"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("nuevo/", views.nuevo, name="nuevo"),
    path("<int:pk>/", views.editar, name="editar"),
    path("<int:pk>/eliminar/", views.eliminar, name="eliminar"),
    path("por-orden/", views.costos, name="costos"),
    path("proveedores/", views.proveedores, name="proveedores"),
    path("proveedores/nuevo/", views.proveedor_rapido, name="proveedor_rapido"),
    path("proveedores/<int:pk>/", views.proveedor_editar, name="proveedor_editar"),
    path("proveedores/<int:pk>/activar/", views.proveedor_activar, name="proveedor_activar"),
]
