from django.urls import path

from .views import JobView, MemoryView

urlpatterns = [
    path("api/v1/memories/", MemoryView.as_view(), name="memory-create"),
    path("api/v1/jobs/<int:pk>/", JobView.as_view(), name="job-detail"),
]
