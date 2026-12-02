"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.http import JsonResponse
from django.urls import path, include
from django.views.decorators.http import require_safe
from rest_framework_simplejwt.views import TokenBlacklistView

from core.views.auth import IniciarSesionView, RenovarSesionView

@require_safe
def health(request):
    """Healthcheck para Render/monitoreo: no toca la base de datos."""
    return JsonResponse({'status': 'ok'})


urlpatterns = [
    path('health/', health, name='health'),
    path('admin/', admin.site.urls),
    # Endpoints para obtener y refrescar tokens JWT (RF-2)
    path('api/auth/token/', IniciarSesionView.as_view(), name='token_obtain_pair'),
    path('api/auth/token/refresh/', RenovarSesionView.as_view(), name='token_refresh'),
    # Cerrar sesión: deja en la lista negra el token de renovación del teléfono
    path('api/auth/token/blacklist/', TokenBlacklistView.as_view(), name='token_blacklist'),
    # Endpoints del dominio de la app
    path('api/', include('core.urls')),
]
