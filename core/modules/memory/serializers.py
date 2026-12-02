from rest_framework import serializers

from .models import IngestJob


class IngestJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = IngestJob
        fields = ["id", "status", "error", "payload", "created_at", "updated_at", "idempotency_key"]
        read_only_fields = [
            "id", "status", "error", "created_at", "updated_at", "idempotency_key"
        ]