"""
Memory ingest: POST /api/v1/memories (queue a job), Idempotency-Key handling,
GET /api/v1/jobs/<id> (job status, scoped to the API key's project), and the task's atomic claim.
"""

import threading

import pytest
from django.db import IntegrityError, connection
from rest_framework.test import APIClient

from core.modules.memory import services, tasks, views
from core.modules.memory.models import IngestJob
from core.tests.factories import ApiKeyFactory

pytestmark = pytest.mark.django_db

MEMORIES_URL = "/api/v1/memories/"
BODY = {"payload": {"text": "I like tea"}}


def job_url(job_id):
    return f"/api/v1/jobs/{job_id}/"


def client_for(api_key):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {api_key.full_key}")
    return client


@pytest.fixture
def write_key(db):
    return ApiKeyFactory(can_write=True)


@pytest.fixture
def queued(monkeypatch):
    """Record task.delay() calls instead of sending them to Redis."""
    calls = []
    monkeypatch.setattr(tasks.temp_celery_task, "delay", lambda *args: calls.append(args))
    return calls


def post(client, body=BODY, key="key-1"):
    headers = {"HTTP_IDEMPOTENCY_KEY": key} if key is not None else {}
    return client.post(MEMORIES_URL, body, format="json", **headers)


# ---------- POST /memories ----------


def test_post_creates_job_and_queues_task(
    write_key, queued, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        response = post(client_for(write_key))

    assert response.status_code == 202
    job = IngestJob.objects.get(pk=response.data["id"])
    assert job.project == write_key.project
    assert job.status == IngestJob.Status.QUEUED
    assert job.payload == BODY["payload"]
    assert job.idempotency_key == "key-1"
    assert queued == [(job.id, "key-1")]  # queued once, after commit


def test_task_is_not_queued_before_commit(write_key, queued, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        post(client_for(write_key))

    assert queued == []  # nothing sent while the transaction is still open
    assert len(callbacks) == 1


def test_rolled_back_request_never_queues_a_job(
    write_key, queued, monkeypatch, django_capture_on_commit_callbacks
):
    def crash(*args):
        raise RuntimeError("boom after save")

    # crash after serializer.save(), still inside transaction.atomic()
    monkeypatch.setattr(views.IngestJobSerializer, "to_representation", crash)

    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(RuntimeError):
            post(client_for(write_key))

    assert not IngestJob.objects.exists()  # the save was rolled back
    assert queued == []  # and its on_commit callback was thrown away


def test_post_ignores_server_fields_in_body(write_key, queued):
    body = {**BODY, "status": "succeeded", "idempotency_key": "from-body", "project": 999}

    response = post(client_for(write_key), body)

    assert response.status_code == 202
    job = IngestJob.objects.get(pk=response.data["id"])
    assert job.status == IngestJob.Status.QUEUED
    assert job.idempotency_key == "key-1"
    assert job.project == write_key.project


@pytest.mark.parametrize(
    "key", [None, "", "   ", "x" * 65], ids=["missing", "empty", "blank", "too-long"]
)
def test_bad_idempotency_key_returns_400(write_key, queued, key):
    response = post(client_for(write_key), key=key)

    assert response.status_code == 400
    assert "Idempotency-Key" in response.data["errors"]
    assert not IngestJob.objects.exists()


def test_missing_payload_returns_400(write_key, queued):
    response = post(client_for(write_key), body={})

    assert response.status_code == 400
    assert "payload" in response.data["errors"]


def test_key_without_write_scope_returns_403(queued):
    response = post(client_for(ApiKeyFactory(can_write=False)))

    assert response.status_code == 403


def test_no_api_key_returns_401(queued):
    response = post(APIClient())

    assert response.status_code == 401


# ---------- Idempotency-Key ----------


def test_same_request_twice_returns_same_job_once(
    write_key, queued, django_capture_on_commit_callbacks
):
    client = client_for(write_key)
    with django_capture_on_commit_callbacks(execute=True):
        first = post(client)
        second = post(client)

    assert first.status_code == second.status_code == 202
    assert first.data["id"] == second.data["id"]
    assert IngestJob.objects.count() == 1
    assert len(queued) == 1  # the retry did not queue the task again


def test_same_key_different_payload_returns_409(write_key, queued):
    client = client_for(write_key)
    post(client)

    response = post(client, body={"payload": {"text": "something else"}})

    assert response.status_code == 409
    assert IngestJob.objects.count() == 1


def test_same_key_in_another_project_is_a_new_job(write_key, queued):
    other_key = ApiKeyFactory(can_write=True)

    first = post(client_for(write_key))
    second = post(client_for(other_key))

    assert first.status_code == second.status_code == 202
    assert first.data["id"] != second.data["id"]


def test_race_loser_gets_the_winners_job(
    write_key, queued, monkeypatch, django_capture_on_commit_callbacks
):
    winner = IngestJob.objects.create(
        project=write_key.project, payload=BODY["payload"], idempotency_key="key-1"
    )
    real_lookup = services.get_existed_job
    lookups = []

    def lookup_misses_first_time(*args):
        # pretend the winner saved its job just after our first lookup
        lookups.append(args)
        return None if len(lookups) == 1 else real_lookup(*args)

    monkeypatch.setattr(views, "get_existed_job", lookup_misses_first_time)

    with django_capture_on_commit_callbacks(execute=True):
        response = post(client_for(write_key))

    assert response.status_code == 202  # the DB constraint fired, but no 500 and no 409
    assert response.data["id"] == winner.id
    assert IngestJob.objects.count() == 1
    assert queued == []


def test_race_loser_with_other_payload_gets_409(write_key, queued, monkeypatch):
    IngestJob.objects.create(
        project=write_key.project, payload={"text": "winner"}, idempotency_key="key-1"
    )
    real_lookup = services.get_existed_job
    lookups = []

    def lookup_misses_first_time(*args):
        lookups.append(args)
        return None if len(lookups) == 1 else real_lookup(*args)

    monkeypatch.setattr(views, "get_existed_job", lookup_misses_first_time)

    response = post(client_for(write_key))

    assert response.status_code == 409


def test_other_integrity_errors_are_not_hidden(write_key, queued, monkeypatch):
    IngestJob.objects.create(
        project=write_key.project, payload=BODY["payload"], idempotency_key="key-1"
    )
    monkeypatch.setattr(views, "get_existed_job", lambda *args: None)  # force the insert
    monkeypatch.setattr(views, "get_constraint", lambda exc: "some_other_constraint")

    # only our own constraint becomes "return the existing job"; anything else must surface
    with pytest.raises(IntegrityError):
        post(client_for(write_key))


@pytest.mark.django_db(transaction=True)
def test_concurrent_same_requests_create_one_job(monkeypatch):
    monkeypatch.setattr(tasks.temp_celery_task, "delay", lambda *args: None)
    api_key = ApiKeyFactory(can_write=True)
    start = threading.Barrier(2)  # both threads wait here, then go at the same moment
    results = []

    def send():
        client = client_for(api_key)
        start.wait()
        response = post(client)
        results.append((response.status_code, response.data.get("id")))
        connection.close()  # each thread opened its own DB connection

    threads = [threading.Thread(target=send) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert [status for status, _ in results] == [202, 202]
    assert results[0][1] == results[1][1]  # both got the same job
    assert IngestJob.objects.count() == 1


# ---------- GET /jobs/<id> ----------


@pytest.fixture
def job(write_key):
    return IngestJob.objects.create(
        project=write_key.project, payload=BODY["payload"], idempotency_key="key-1"
    )


def test_get_own_job(write_key, job):
    response = client_for(write_key).get(job_url(job.id))

    assert response.status_code == 200
    assert response.data["id"] == job.id
    assert response.data["status"] == IngestJob.Status.QUEUED


def test_get_job_of_another_project_returns_404(job):
    other_key = ApiKeyFactory()

    response = client_for(other_key).get(job_url(job.id))

    assert response.status_code == 404


def test_get_missing_job_returns_404(write_key):
    response = client_for(write_key).get(job_url(999999))

    assert response.status_code == 404


def test_get_job_without_read_scope_returns_403(write_key, job):
    no_read = ApiKeyFactory(project=write_key.project, can_read=False)

    response = client_for(no_read).get(job_url(job.id))

    assert response.status_code == 403


# ---------- task: atomic claim ----------


def test_task_claims_and_finishes_a_queued_job(job):
    tasks.temp_celery_task(job.id, job.idempotency_key)  # run directly, no worker

    job.refresh_from_db()
    assert job.status == IngestJob.Status.SUCCEEDED


@pytest.mark.parametrize(
    "status", [IngestJob.Status.INPROGRESS, IngestJob.Status.SUCCEEDED, IngestJob.Status.FAILED]
)
def test_task_skips_a_job_that_is_not_queued(job, status):
    IngestJob.objects.filter(pk=job.pk).update(status=status)

    tasks.temp_celery_task(job.id, job.idempotency_key)

    job.refresh_from_db()
    assert job.status == status  # untouched: another worker owns it, or it's done


def test_task_claim_sets_updated_at(job, monkeypatch):
    before = job.updated_at
    monkeypatch.setattr(tasks, "llm_call", lambda: (_ for _ in ()).throw(RuntimeError("stop")))

    with pytest.raises(RuntimeError):
        tasks.temp_celery_task(job.id, job.idempotency_key)

    job.refresh_from_db()
    assert job.status == IngestJob.Status.INPROGRESS  # claimed, then the "LLM" crashed
    assert job.updated_at > before  # .update() skips auto_now, so the claim sets it itself


def test_task_failure_puts_job_back_in_queue_and_counts_the_attempt(job, monkeypatch):
    monkeypatch.setattr(tasks, "llm_call", lambda: False)

    tasks.temp_celery_task(job.id, job.idempotency_key)

    job.refresh_from_db()
    assert job.status == IngestJob.Status.QUEUED  # queued again, so the next try can claim it
    assert job.attempt_count == 1


def test_task_failure_on_last_attempt_marks_job_failed(job, monkeypatch):
    IngestJob.objects.filter(pk=job.pk).update(attempt_count=tasks.max_retries_const)
    monkeypatch.setattr(tasks, "llm_call", lambda: False)

    tasks.temp_celery_task(job.id, job.idempotency_key)

    job.refresh_from_db()
    assert job.status == IngestJob.Status.FAILED


def test_task_does_not_claim_a_job_over_the_attempt_limit(job):
    IngestJob.objects.filter(pk=job.pk).update(attempt_count=tasks.max_retries_const + 1)

    tasks.temp_celery_task(job.id, job.idempotency_key)

    job.refresh_from_db()
    assert job.status == IngestJob.Status.QUEUED


def test_job_str_is_its_status(job):
    assert str(job) == IngestJob.Status.QUEUED
