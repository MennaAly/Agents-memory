from rest_framework import permissions

from core.utils import (
    is_allowed_change_to_target_role,
    is_allowed_to_remove,
    is_owner_or_admin,
)

from .models import Member


class ProjectRolePermission(permissions.BasePermission): 
    """
    - list / retrieve: any authenticated user (UserScopedMixin filters list)
    - create / update / delete : OWNER or ADMIN
    """
    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if view.action == "create":
            return Member.objects.filter(
                user=request.user,
                organisation_id=view.kwargs["org_id"],
                role__in=[Member.Role.OWNER, Member.Role.ADMIN],
            ).exists()

        return True
    
    def has_object_permission(self, request, view, project):
        membership = project.organisation.memberships.filter(user=request.user).first()
        if not membership:
            return False

        if view.action == "retrieve":
            return True
            
        if view.action in ("destroy", "update", "partial_update"):
            return membership.role in (Member.Role.OWNER, Member.Role.ADMIN)

        return False

class MemberRolePermission(permissions.BasePermission):  
    def has_object_permission(self, request, view, member):
        org_id = member.organisation_id
        current_member = Member.objects.filter(organisation=org_id,user=request.user.id).first()
        if view.action == "retrieve":
            return True
        
        if view.action == "destroy" :
            if is_allowed_to_remove(current_member, member):
                return True
        
        if view.action == "change_role":
            target_role = request.data.get("role")
            if (
                is_owner_or_admin(request.user, None, org_id)
                and target_role is not None
                and is_allowed_change_to_target_role(current_member, member, target_role)
                and request.user.id != member.user_id
            ):
                return True
        return False
        
