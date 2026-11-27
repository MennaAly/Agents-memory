from core.modules.organisations.models import Member


def is_owner_or_admin(user, project=None, org_id=None):
    return Member.objects.filter(
        user=user,
        organisation=project.organisation if project else org_id,
        role__in=[Member.Role.OWNER, Member.Role.ADMIN],
    ).exists()

def get_constraint(exc): 
    return getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)