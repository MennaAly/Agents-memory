from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.generics import GenericAPIView, RetrieveAPIView
from rest_framework.response import Response

from core.mixins import ProjectScopedMixin
from core.modules.api_key.authentication import ApiKeyAuthentication
from core.modules.api_key.permissions import HasApiKey, HasScope
from core.utils import get_constraint

from .models import IngestJob
from .serializers import IngestJobSerializer
from .services import get_existed_job, validate_idemp_key
from .tasks import temp_celery_task


# TODO : hash the payload
class MemoryView(GenericAPIView):
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [HasApiKey, HasScope]
    required_scope = "write"
    serializer_class = IngestJobSerializer

    def post(self, request):
        # validate the idemp-key in request (required: every job must be safe to retry)
        idemp_key = request.headers.get("Idempotency-Key", "").strip()
        validate_idemp_key(idemp_key)
        project = request.auth.project  # ApiKeyAuthentication set request.auth
        # validate first, so we compare the cleaned payload, not the raw body
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data["payload"]

        job = get_existed_job(project, idemp_key, payload)  # 409 if same key, other payload
        if job is None:
            try:
                with transaction.atomic():
                    instance = serializer.save(project=project, idempotency_key=idemp_key)
                    # only the request that created the job queues the task
                    transaction.on_commit(
                        lambda: temp_celery_task.delay(instance.id, instance.idempotency_key)
                    )
                    response_data = serializer.data
            except IntegrityError as exc:
                if get_constraint(exc) == "unique_idempotency_key_per_project":
                    # race: another request saved this key after our lookup.
                    # Our savepoint rolled back cleanly; return the winner's job instead.
                    job = get_existed_job(project, idemp_key, payload)
                    response_data = self.get_serializer(job).data
                else:
                    raise  # any other DB error: don't hide it
        else:
            response_data = self.get_serializer(job).data
        return Response(response_data, status=status.HTTP_202_ACCEPTED)

class JobView(ProjectScopedMixin,RetrieveAPIView):
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [HasApiKey, HasScope]
    required_scope = "read"
    serializer_class = IngestJobSerializer
    queryset = IngestJob.objects.all()


