"""Module 18: notice board with read receipts and in-app notifications."""
from django.db import models
from django.utils import timezone

from employees.models import Employee
from organization.models import Department


class Notice(models.Model):
    title = models.CharField(max_length=200)
    title_bn = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    body_bn = models.TextField(blank=True)
    department = models.ForeignKey(
        Department, null=True, blank=True, on_delete=models.CASCADE,
        help_text="Empty = everyone")
    pinned = models.BooleanField(default=False)
    posted_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pinned", "-created_at"]

    def __str__(self):
        return self.title

    def audience_employees(self):
        qs = Employee.objects.filter(status__in=["active", "probation", "on_leave"])
        if self.department_id:
            qs = qs.filter(department_id=self.department_id)
        return qs


class NoticeRead(models.Model):
    notice = models.ForeignKey(Notice, on_delete=models.CASCADE, related_name="reads")
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("notice", "employee")]


class Notification(models.Model):
    """Small in-app message (roster published, leave approved, payslip...)."""
    recipient = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="notifications")
    verb = models.CharField(max_length=20, default="info")
    message = models.CharField(max_length=300)
    url = models.CharField(max_length=200, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @classmethod
    def push(cls, user, verb, message, url=""):
        if user is None:
            return None
        return cls.objects.create(recipient=user, verb=verb, message=message, url=url)
