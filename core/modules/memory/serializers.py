from rest_framework import serializers

from .models import IngestJob


class IngestJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = IngestJob
        fields = ["id", "status", "error", "payload", "created_at", "updated_at", "idempotency_key"]
        read_only_fields = [
            "id", "status", "error", "created_at", "updated_at", "idempotency_key"
        ]
    
    def validate(self, attrs):
        project = self.context["project"]
        idemp_key = self.context["idempotency_key"]

        if IngestJob.objects.filter(project=project, idempotency_key=idemp_key).exists():
            raise serializers.ValidationError(
                {"idempotency_key": "This idempotency key has already been used for this project."}
            )
        return attrs