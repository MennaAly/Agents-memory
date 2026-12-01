from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class User(AbstractUser):
    """The person who logs in. Per-organization roles live on organisations.Member."""

    class Meta(AbstractUser.Meta):  # keep Django's User Meta (swappable, verbose_name)
        constraints = [
            # case-insensitive unique email; empty emails are allowed more than once
            models.UniqueConstraint(
                Lower("email"), condition=~models.Q(email=""), name="unique_user_email_ci"
            )
        ]
