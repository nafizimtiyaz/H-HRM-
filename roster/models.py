"""Module 6: duty roster and shift management (the core hospital module)."""
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from organization.models import Department, Shift


class DutyAssignment(models.Model):
    """One person, one date, one shift. A person may hold several shifts
    on the same day (double / triple duty)."""
    employee = models.ForeignKey(
        "employees.Employee", on_delete=models.CASCADE, related_name="duties")
    date = models.DateField(db_index=True)
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    published = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=140, blank=True)
    created_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "employee__employee_code", "shift__start_time"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "date", "shift"],
                name="uniq_employee_date_shift"),
        ]

    def __str__(self):
        return f"{self.employee.employee_code} {self.date} {self.shift.code}"

    def save(self, *args, **kwargs):
        if self.employee_id and not self.department_id and self.employee.department_id:
            self.department_id = self.employee.department_id
        super().save(*args, **kwargs)


class SwapRequest(models.Model):
    """Employee asks to hand a duty to a colleague; manager approves."""
    requester = models.ForeignKey(
        "employees.Employee", on_delete=models.CASCADE, related_name="swap_requests")
    assignment = models.ForeignKey(DutyAssignment, on_delete=models.CASCADE)
    to_employee = models.ForeignKey(
        "employees.Employee", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="swap_incoming")
    reason = models.CharField(max_length=200, blank=True)
    status = models.CharField(
        max_length=10, default="pending",
        choices=[("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")])
    decided_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.requester.employee_code} swap {self.assignment}"

    def approve(self, user):
        """The duty moves automatically on approval."""
        if self.status != "pending":
            return False
        if self.to_employee_id:
            from django.db import IntegrityError
            duty = self.assignment
            duty.employee = self.to_employee
            try:
                duty.save()
            except (IntegrityError, ValidationError):
                self.decided_note = "Target person already has this shift."
                return False
        self.status = "approved"
        self.decided_by = user
        self.decided_at = timezone.now()
        self.save(update_fields=["status", "decided_by", "decided_at"])
        return True
