from django.db import transaction
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import GenericAPIView, RetrieveAPIView
from rest_framework.response import Response

from core.mixins import ProjectScopedMixin
from core.modules.api_key.authentication import ApiKeyAuthentication
from core.modules.api_key.permissions import HasApiKey, HasScope

from .models import IngestJob
from .serializers import IngestJobSerializer
from .tasks import temp_celery_task

IDEMPOTENCY_KEY_MAX_LENGTH = IngestJob._meta.get_field("idempotency_key").max_length


class MemoryView(GenericAPIView):
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [HasApiKey, HasScope]
    required_scope = "write"
    serializer_class = IngestJobSerializer

    def get_serializer_context(self):
        # the serializer's validate() reads these
        context = super().get_serializer_context()
        context["project"] = self.request.auth.project  # ApiKeyAuthentication set request.auth
        context["idempotency_key"] = self.idemp_key
        return context

    def post(self, request):
        # validate the idemp-key in request (required: every job must be safe to retry)
        idemp_key = request.headers.get("Idempotency-Key", "").strip()
        if not idemp_key:
            raise ValidationError({"Idempotency-Key": "This header is required."})
        if len(idemp_key) > IDEMPOTENCY_KEY_MAX_LENGTH:
            raise ValidationError(
                {"Idempotency-Key": f"Must be at most {IDEMPOTENCY_KEY_MAX_LENGTH} characters."}
            )
        self.idemp_key = idemp_key

        # request.data includes (payload)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        job = serializer.save(project=request.auth.project, idempotency_key=idemp_key)
        # queue only after the job row is committed, so the worker can always find it
        transaction.on_commit(lambda: temp_celery_task.delay(job.id, job.idempotency_key))
        return Response(serializer.data, status=status.HTTP_202_ACCEPTED)

class JobView(ProjectScopedMixin,RetrieveAPIView):
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [HasApiKey, HasScope]
    required_scope = "read"
    serializer_class = IngestJobSerializer
    queryset = IngestJob.objects.all()


