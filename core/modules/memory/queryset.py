from core.queryset import TenantQuerySet


class IngestJobQuerySet(TenantQuerySet):
    project_path = "project"