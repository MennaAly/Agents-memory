from celery import shared_task


@shared_task
def temp_celery_task(job_id):
    # placeholder: task 4 makes this load the IngestJob and process it
    return f"Processed job {job_id}"
