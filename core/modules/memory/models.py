from django.db import models

from core.modules.organisations.models import Project

from .queryset import IngestJobQuerySet

"""
status, input payload, error, timestamps, idempocney key 
"""
class IngestJob(models.Model): 
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        INPROGRESS = "inprogress", "Inprogress"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
    
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    error = models.TextField(blank=True)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    project =  models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="jobs"
    )
    idempotency_key = models.CharField(max_length=64)
    attempt_count = models.IntegerField(default=0)
    objects = IngestJobQuerySet.as_manager()

    class Meta: 
        constraints = [
            models.UniqueConstraint(
                fields=["project", "idempotency_key"], name="unique_idempotency_key_per_project"
            ),
        ]
    def __str__(self):
        return self.status

