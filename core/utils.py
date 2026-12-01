from core.modules.organisations.models import Member


def is_owner_or_admin(user, project=None, org_id=None):
    return Member.objects.filter(
        user=user,
        organisation=project.organisation if project else org_id,
        role__in=[Member.Role.OWNER, Member.Role.ADMIN],
    ).exists()

def get_constraint(exc): 
    return getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)

def is_allowed_change_to_target_role(actor, target, target_role):
    R = Member.Role
    if actor is None or actor.pk == target.pk:
        return False
    if actor.role == R.OWNER:  
        return True
    if actor.role == R.ADMIN:
        return target.role == R.MEMBER and target_role in (R.MEMBER, R.ADMIN)
    return False

def is_allowed_to_remove(actor, target):
    # same rules as changing a role: owners remove anyone, admins remove only members,
    # nobody removes themselves through this endpoint
    R = Member.Role
    if actor is None or actor.pk == target.pk:
        return False
    if actor.role == R.OWNER:
        return True
    if actor.role == R.ADMIN:
        return target.role == R.MEMBER
    return False