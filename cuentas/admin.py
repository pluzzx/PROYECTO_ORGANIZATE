from django.contrib import admin

from .models import AvisoLeido, Contacto, Grupo, Mensaje, PerfilUsuario, Tarea

admin.site.register(Tarea)
admin.site.register(PerfilUsuario)
admin.site.register(Grupo)
admin.site.register(Contacto)
admin.site.register(Mensaje)
admin.site.register(AvisoLeido)
