from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from core.exceptions import Conflict
from core.mixins import UserScopedMixin
from core.utils import get_constraint, is_owner_or_admin

from .models import Member, Organisation, Project
from .pagination import MemberCursorPagination, ProjectCursorPagination
from .permissions import MemberRolePermission, ProjectRolePermission
from .serializers import (
    MemberRoleSerializer,
    MemberSerializer,
    OrganisationSerializer,
    ProjectSerializer,
)


class OrganisationViewSet(
    UserScopedMixin, mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet
):
    permission_classes = [IsAuthenticated]
    # we will use UserScopedMixin to isolate tenants when we query inside the endpoints
    queryset = Organisation.objects.all() 
    serializer_class = OrganisationSerializer
   
    def perform_create(self, serializer):
        with transaction.atomic():
            organisation = serializer.save()
            Member.objects.create(
            user=self.request.user,
            organisation=organisation,
            role=Member.Role.OWNER,
        )

class ProjectViewSet(UserScopedMixin, ModelViewSet):
    permission_classes = [ProjectRolePermission]
    serializer_class = ProjectSerializer
    queryset = Project.objects.all() 
    pagination_class = ProjectCursorPagination

    def get_queryset(self):
        return super().get_queryset().filter(organisation_id=self.kwargs["org_id"])

    def perform_create(self, serializer):
        org = get_object_or_404(
            Organisation.objects.for_user(self.request.user), pk=self.kwargs["org_id"]
        )
        self._save_or_conflict(serializer, organisation=org)

    def perform_update(self, serializer):
        self._save_or_conflict(serializer)

    def _save_or_conflict(self, serializer, **kwargs):
        # validate_name catches most duplicates, but two requests at the same moment
        # can both pass it; then the DB unique constraint fails. Return 409, not 500.
        # atomic() rolls back only this block, so the request can still respond.
        try:
            with transaction.atomic():
                serializer.save(**kwargs)
        except IntegrityError:
            raise Conflict("A project with this name already exists.") from None

#  list, add by email, change role (owners only), remove
"""
TO-DO after I learn select_for_update() : next week Before demoting or removing an owner,
lock the org's owner rows with select_for_update() inside a transaction
and refuse (409) if it would leave zero owners.The lock stops two admins doing
it at the same time.
"""
class MemberViewSet(
    UserScopedMixin, mixins.DestroyModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet
):
    queryset = Member.objects.all()
    permission_classes = [IsAuthenticated, MemberRolePermission]
    pagination_class = MemberCursorPagination

    def get_queryset(self):
        return super().get_queryset().filter(organisation_id=self.kwargs["org_id"])
    
    def get_serializer_class(self):
        if self.action == "change_role":
            return MemberRoleSerializer
        return MemberSerializer

    def add_member_by_email(self, request, org_id=None):
        org = get_object_or_404(
            Organisation.objects.filter(id=org_id).for_user(self.request.user)
        )
        if not is_owner_or_admin(request.user, None, org.id):
            raise PermissionDenied("Only owners and admins can add members.")
        # email checks (missing, format, unknown user, already a member) live in the serializer
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        """
        2 integrity errors 1. same member race condition 
        2. add member and the org was deleted race condition
        """
        try:
            with transaction.atomic():
                serializer.save(organisation=org)  # read-only: decided by the server
        except IntegrityError as exc:
            constraint = get_constraint(exc)
            if constraint == "unique_member_per_organisation":
                raise Conflict("A member already exists in this org.") from None
            raise  # any other DB error: don't hide it
        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED
        ) 
  
    def change_role(self, request, org_id=None, member_id=None):
        # get_queryset() is already scoped to the user's orgs and this org_id -> 404 otherwise
        member = get_object_or_404(self.get_queryset(), id=member_id)
        serializer = self.get_serializer(
            member,
            data=request.data
        )
        # validate first: a missing/unknown role is a 400, not a 403 from the permission
        serializer.is_valid(raise_exception=True)
        self.check_object_permissions(request, member)
        serializer.save()
        return Response(MemberSerializer(member).data,  status=status.HTTP_200_OK)

