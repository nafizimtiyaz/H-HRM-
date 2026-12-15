"""Module 8: leave types, yearly balances and applications."""
from datetime import timedelta

from django.db import models
from django.utils import timezone

from employees.models import Employee


class LeaveType(models.Model):
    name = models.CharField(max_length=60)
    name_bn = models.CharField(max_length=60, blank=True)
    code = models.CharField(max_length=20, unique=True,
                            help_text="casual / sick / annual / festival / maternity / paternity / study / unpaid / comp_off / hajj")
    default_days = models.PositiveIntegerField(default=0)
    paid = models.BooleanField(default=True)
    requires_document = models.BooleanField(default=False,
                                           help_text="Medical certificate etc.")
    half_day_allowed = models.BooleanField(default=True)
    applicable_to = models.CharField(
        max_length=120, default="permanent,probation,contract",
        help_text="Comma list of employment types this leave applies to.")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name

    def applies_to(self, employment_type):
        return employment_type in [x.strip() for x in self.applicable_to.split(",")]


class LeaveBalance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_balances")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE)
    year = models.PositiveIntegerField(db_index=True)
    allocated = models.DecimalField(max_digits=6, decimal_places=1, default=0)
    carried_forward = models.DecimalField(max_digits=6, decimal_places=1, default=0)
    used = models.DecimalField(max_digits=6, decimal_places=1, default=0)

    class Meta:
        unique_together = [("employee", "leave_type", "year")]

    def __str__(self):
        return f"{self.employee.employee_code} {self.leave_type.code} {self.year}"

    @property
    def remaining(self):
        return float(self.allocated) + float(self.carried_forward) - float(self.used)

    @classmethod
    def get(cls, employee, leave_type, year=None):
        year = year or timezone.localdate().year
        obj, _ = cls.objects.get_or_create(
            employee=employee, leave_type=leave_type, year=year)
        return obj

    @classmethod
    def allocate_for(cls, employee, leave_type, year):
        """Configurable default allocation by employment type (Module 3/8)."""
        policy_days = {
            "casual": 20, "sick": 14, "annual": 20, "festival": 2,
            "maternity": 180, "paternity": 14,
        }
        if leave_type.code == "comp_off":
            days = 0  # earned by extra duty, granted by HR
        elif leave_type.code in ("unpaid", "study", "hajj"):
            days = 0  # applied case-by-case, HR approves without balance
        else:
            days = policy_days.get(leave_type.code, leave_type.default_days)
        if days == 0:
            obj, _ = cls.objects.get_or_create(
                employee=employee, leave_type=leave_type, year=year)
            return obj
        etype = employee.employment_type
        factor = {
            "permanent": 1, "probation": 0.5, "contract": 0.75,
            "part_time": 0.5, "intern": 0, "visiting": 0,
            "outsourced": 0, "honorary": 0,
        }.get(etype, 1)
        obj, _ = cls.objects.get_or_create(
            employee=employee, leave_type=leave_type, year=year)
        if obj.allocated == 0:
            from decimal import Decimal
            obj.allocated = Decimal(str(days)) * Decimal(str(factor))
            obj.save(update_fields=["allocated"])
        return obj


class LeaveApplication(models.Model):
    STATUS = [
        ("pending", "Pending"), ("head_approved", "Dept Head Approved"),
        ("approved", "Approved"), ("rejected", "Rejected"),
        ("cancelled", "Cancelled"),
    ]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_apps")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT)
    from_date = models.DateField()
    to_date = models.DateField()
    days = models.DecimalField(max_digits=6, decimal_places=1, default=1)
    half_day = models.BooleanField(default=False)
    reason = models.CharField(max_length=300)
    document = models.FileField(upload_to="leave_docs/", blank=True, null=True)
    substitute = models.ForeignKey(
        Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="substitute_for")
    status = models.CharField(max_length=15, choices=STATUS, default="pending")
    head_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="leave_head_decided")
    head_at = models.DateTimeField(null=True, blank=True)
    head_note = models.CharField(max_length=200, blank=True)
    hr_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="leave_hr_decided")
    hr_at = models.DateTimeField(null=True, blank=True)
    hr_note = models.CharField(max_length=200, blank=True)
    applied_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-applied_at"]

    def __str__(self):
        return f"{self.employee.employee_code} {self.leave_type.code} {self.from_date}"

    def save(self, *args, **kwargs):
        if self.from_date and self.to_date:
            if not self.half_day and self.to_date >= self.from_date:
                self.days = (self.to_date - self.from_date).days + 1
            elif self.half_day:
                self.days = 0.5
                self.to_date = self.from_date
        super().save(*args, **kwargs)

    def approve_head(self, user, note=""):
        self.status = "head_approved"
        self.head_by = user
        self.head_at = timezone.now()
        self.head_note = note[:200]
        self.save(update_fields=["status", "head_by", "head_at", "head_note"])

    def approve_hr(self, user, note=""):
        """Final approval: deduct balance, mark attendance, notify."""
        balance = LeaveBalance.get(self.employee, self.leave_type)
        balance.used = float(balance.used) + float(self.days)
        balance.save(update_fields=["used"])
        self.status = "approved"
        self.hr_by = user
        self.hr_at = timezone.now()
        self.hr_note = note[:200]
        self.save(update_fields=["status", "hr_by", "hr_at", "hr_note"])
        d = self.from_date
        while d <= self.to_date:
            from attendance.models import AttendanceRecord
            rec, created = AttendanceRecord.objects.get_or_create(
                employee=self.employee, date=d, shift=None,
                defaults={"status": "leave", "source": "system"})
            if not created and rec.status not in ("leave",):
                rec.status = "leave"
                rec.save(update_fields=["status"])
            d += timedelta(days=1)
        if getattr(self.employee, "user_account", None):
            from comms.models import Notification
            Notification.objects.create(
                recipient=self.employee.user_account,
                verb="leave", message=f"Leave approved: {self.leave_type.name} "
                f"{self.from_date} to {self.to_date}", url="/leave/my/")
