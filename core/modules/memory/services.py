from rest_framework.exceptions import ValidationError

from core.exceptions import Conflict

from .models import IngestJob

IDEMPOTENCY_KEY_MAX_LENGTH = IngestJob._meta.get_field("idempotency_key").max_length


def validate_idemp_key(idemp_key):
    if not idemp_key:
        raise ValidationError({"Idempotency-Key": "This header is required."})
    if len(idemp_key) > IDEMPOTENCY_KEY_MAX_LENGTH:
        raise ValidationError(
            {"Idempotency-Key": f"Must be at most {IDEMPOTENCY_KEY_MAX_LENGTH} characters."}
        )


def get_existed_job(project, idemp_key, payload):
    """The job already made with this key in this project, or None if the key is new.

    Same key + same payload  -> the client is retrying: return the old job.
    Same key + other payload -> the client reused a key by mistake: 409.
    """
    job = IngestJob.objects.filter(project=project, idempotency_key=idemp_key).first()
    if job is not None and job.payload != payload:
        raise Conflict("This Idempotency-Key was already used with a different payload.")
    return job
