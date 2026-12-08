"""URL routes for the Django project."""

from django.urls import include, path


urlpatterns = [
    path("", include("webapp.urls")),
]
