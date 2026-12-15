"""Users, roles and the audit log."""
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models

from common.constants import ROLE_CHOICES


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        email = self.normalize_email(email).lower().strip()
        user = self.model(email=email, **extra)
        user.set_password(password or "welcome123")
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("role", "superadmin")
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """One login per staff member. The role decides what the user sees."""
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, blank=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="employee")
    department = models.ForeignKey(
        "organization.Department", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="users")
    employee = models.OneToOneField(
        "employees.Employee", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="user_account")
    language = models.CharField(max_length=2, default="en", choices=[("en", "English"), ("bn", "Bangla")])
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.email})"

    def get_short_name(self):
        return self.full_name.split(" ")[0] if self.full_name else self.email


class AuditLog(models.Model):
    """Who changed what, when (Module 21)."""
    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=200)
    model = models.CharField(max_length=60, blank=True)
    object_repr = models.CharField(max_length=200, blank=True)
    detail = models.TextField(blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at:%d %b %Y %H:%M} {self.user} {self.action}"
