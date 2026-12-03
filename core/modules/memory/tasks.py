from celery import shared_task
from django.utils import timezone

from .models import IngestJob

"""
1. update and read the DB status for this idemp key
2. if it's in progress / suceeded you should return - do nothing 
3. if it's pending -> convert it to in progress
4. inprogress 
    -> failed (like LLM timeout) check the attempts if the attempts < max_retries 
    let celery handle the retry for u by defining the known errors on top of task func
    header. 
    -> failed and attempts > max_retries -> mark it as final fail
    -> succeed -> mark it as succeed
5. worker crash -> recovery task that check the latest_update and status 
                   if the latest update is less than the hard limit time and the status
                   in proress you need to put pending and add it in the queue.
"""
max_retries_const = 3
def llm_call(): 
    return True
@shared_task(
    # will add the known errors next week when i work on the LLM autoretry_for
    max_retries=max_retries_const,
    retry_backoff=True,
    acks_late=True,
)
def temp_celery_task(job_id, idemp_key):
    updated = (
        IngestJob.objects
        .filter(
            id=job_id,
            idempotency_key=idemp_key,
            status=IngestJob.Status.QUEUED,
            attempt_count__lte=max_retries_const,
        )
        .update(status=IngestJob.Status.INPROGRESS,updated_at=timezone.now())
    )
    if updated == 1: 
        job = IngestJob.objects.get(id=job_id, idempotency_key=idemp_key)
        # call the LLM or whatever task 
        result = llm_call()
        if result : # after the real llm call i tink this should be added as a try catch
            job.status = IngestJob.Status.SUCCEEDED
        else :
            if job.attempt_count == max_retries_const: 
                job.status = IngestJob.Status.FAILED
            else: 
                # not sure should i conver it to queued or inprogress ?
                job.status = IngestJob.Status.QUEUED
                job.attempt_count = job.attempt_count + 1
        job.save()
    return f"Processed job {job_id}"
