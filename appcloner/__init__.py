"""AppCloner — clonador de apps para PC con sesiones independientes.

Cada "clon" lanza la aplicacion destino con un entorno redirigido
(AppData/LocalAppData/Temp propios) y, cuando aplica, con flags de perfil
especificos de la app, de modo que cada clon mantiene su propio inicio de
sesion sin interferir con los demas.
"""

__version__ = "4.2.0"
__app_name__ = "AppCloner"
