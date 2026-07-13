# project-level urls.py file

from django.contrib import admin
from django.urls import path, include  # 'include' is used to refer to app-level URLs
from django.http import JsonResponse


def health(_):
    return JsonResponse({"status": "ok"})

urlpatterns = [
    path('admin/', admin.site.urls),  # Default admin URL
    path('api/google-scraper/', include('scraper.urls')),  # Include the scraper URLs
    path('api/apple-scraper/', include('apple_scraper.urls')),
    path('api/auth/', include('authentication.urls')),
    path("__health__", health),
]
