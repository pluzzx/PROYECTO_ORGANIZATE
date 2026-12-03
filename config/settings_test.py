from .settings import *

# Pruebas rápidas y locales: no tocan la base de datos de Aiven
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}
