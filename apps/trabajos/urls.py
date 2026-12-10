from django.urls import path

from . import views

app_name = "trabajos"

urlpatterns = [
    path("ordenes/", views.ordenes, name="ordenes"),
    path("ordenes/nueva/proformas/", views.proformas_para_orden, name="proformas_para_orden"),
    path("ordenes/nueva/", views.orden_nueva, name="orden_nueva"),
    path("ordenes/<int:pk>/", views.orden, name="orden"),
    path("ordenes/<int:pk>/editar/", views.orden_editar, name="orden_editar"),
    path("ordenes/<int:pk>/estado/", views.orden_estado, name="orden_estado"),
    path("proformas/", views.proformas, name="proformas"),
    path("proformas/nueva/", views.proforma_nueva, name="proforma_nueva"),
    path("proformas/<int:pk>/", views.proforma, name="proforma"),
    path("proformas/<int:pk>/editar/", views.proforma_editar, name="proforma_editar"),
    path("proformas/<int:pk>/estado/", views.proforma_estado, name="proforma_estado"),
    path("proformas/<int:pk>/registrar-cliente/", views.proforma_registrar_cliente, name="proforma_registrar_cliente"),
    path("proformas/<int:pk>/pdf/", views.proforma_pdf, name="proforma_pdf"),
    path("formas-pago/", views.formas_pago, name="formas_pago"),
    path("formas-pago/nueva/", views.forma_pago_rapida, name="forma_pago_rapida"),
    path("formas-pago/<int:pk>/", views.forma_pago_editar, name="forma_pago_editar"),
    path("formas-pago/<int:pk>/activar/", views.forma_pago_activar, name="forma_pago_activar"),
    path("productos/", views.productos, name="productos"),
    path("productos/elegir/", views.productos_para_proforma, name="productos_para_proforma"),
    path("productos/<int:pk>/", views.productos, name="producto_editar"),
    path("productos/<int:pk>/activar/", views.producto_activar, name="producto_activar"),
    path("productos/<int:pk>/eliminar/", views.producto_eliminar, name="producto_eliminar"),
    path("herramientas/", views.herramientas, name="herramientas"),
    path("herramientas/<int:pk>/", views.herramienta_editar, name="herramienta_editar"),
    path("herramientas/<int:pk>/activar/", views.herramienta_activar, name="herramienta_activar"),
    path("herramientas/<int:pk>/eliminar/", views.herramienta_eliminar, name="herramienta_eliminar"),
    path("informes/", views.informes, name="informes"),
    path("tecnicos/", views.tecnicos_lista, name="tecnicos"),
    path("tecnicos/nuevo/", views.tecnico_nuevo, name="tecnico_nuevo"),
    path("tecnicos/<int:pk>/", views.tecnico_editar, name="tecnico_editar"),
    path("tecnicos/<int:pk>/habilitar/", views.tecnico_habilitar, name="tecnico_habilitar"),
]
