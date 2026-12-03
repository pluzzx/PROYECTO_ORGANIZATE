from django.urls import path
from . import views

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('recuperar/', views.solicitar_recuperacion, name='solicitar_recuperacion'),
    path('restablecer/<str:token>/', views.restablecer_contrasena, name='restablecer_contrasena'),
    path('privada/', views.privada, name='privada'),
    path('cerrar-sesion/', views.cerrar_sesion, name='cerrar_sesion'),
    path('tareas/', views.tareas_lista, name='tareas_lista'),
    path('tareas/nueva/', views.tarea_crear, name='tarea_crear'),
    path('tareas/<int:pk>/', views.tarea_detalle, name='tarea_detalle'),
    path('tareas/<int:pk>/editar/', views.tarea_editar, name='tarea_editar'),
    path('tareas/<int:pk>/eliminar/', views.tarea_eliminar, name='tarea_eliminar'),
    path('calendario/', views.calendario, name='calendario'),
    path('tablero/', views.tablero, name='tablero'),
    path('tareas/<int:pk>/estado/', views.tarea_cambiar_estado, name='tarea_cambiar_estado'),
]