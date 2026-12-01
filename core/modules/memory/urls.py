from django.urls import path

from .views import MemoryView

urlpatterns = [
    path("api/v1/memories/", MemoryView.as_view(), name="memory-create"),
]
