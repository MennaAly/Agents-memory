from django.urls import path

from .views import MemberViewSet, OrganisationViewSet, ProjectViewSet

urlpatterns = [
    path(
        "api/v1/organisations/",
        OrganisationViewSet.as_view({"get": "list", "post": "create"}),
        name="organisation-list",
    ),
    path(
        "api/v1/organisations/<int:org_id>/projects/",
        ProjectViewSet.as_view({"get": "list", "post": "create"}),
        name="project-list",
    ),
    path(
        "api/v1/organisations/<int:org_id>/projects/<int:pk>/",
        ProjectViewSet.as_view(
            {"get": "retrieve", "put": "update", "patch": "partial_update", "delete": "destroy"}
        ),
        name="project-detail",
    ),
    path(
        "api/v1/organisations/<int:org_id>/members/",
        MemberViewSet.as_view({"get": "list", "post": "add_member_by_email"}),
        name="member-list",
    ),
    path(
        "api/v1/organisations/<int:org_id>/members/<int:pk>/",
        MemberViewSet.as_view({"delete": "destroy"}),
        name="member-detail",
    ),
    path(
        "api/v1/organisations/<int:org_id>/members/<int:member_id>/role/",
        MemberViewSet.as_view({"patch": "change_role"}),
        name="member-role",
    ),
]
