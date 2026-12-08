from django.urls import path

from . import views

app_name = "webapp"

urlpatterns = [
    path("", views.home, name="home"),
    path("assess/", views.new_assessment, name="new_assessment"),
    path("results/", views.results, name="results"),
]
