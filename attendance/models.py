"""Module 7: attendance records, punches, corrections and overtime.

Shift-aware: a night duty crossing midnight keeps the duty date, the
check-out may fall on the next calendar day.
"""
from decimal import Decimal
from datetime import datetime, timedelta

from django.db import models
from django.utils import timezone

from organization.models import Shift


class AttendanceRecord(models.Model):
    STATUS = [
        ("present", "Present"), ("late", "Late"), ("absent", "Absent"),
        ("half_day", "Half Day"), ("leave", "Leave"), ("holiday", "Holiday"),
        ("weekend", "Weekend"), ("missed_punch", "Missed Punch"),
        ("on_duty", "On Duty (Field)"),
    ]
    employee = models.ForeignKey(
        "employees.Employee", on_delete=models.CASCADE, related_name="attendance")
    date = models.DateField(db_index=True)
    shift = models.ForeignKey(Shift, null=True, blank=True, on_delete=models.SET_NULL)
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=15, choices=STATUS, default="present")
    late_minutes = models.PositiveIntegerField(default=0)
    overtime_minutes = models.PositiveIntegerField(default=0)
    source = models.CharField(
        max_length=12, default="manual",
        choices=[("manual", "Manual"), ("biometric", "Biometric"),
                 ("mobile", "Mobile GPS"), ("system", "System")])
    note = models.CharField(max_length=140, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "employee__employee_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "date", "shift"],
                name="uniq_attendance_emp_date_shift"),
        ]

    def __str__(self):
        return f"{self.employee.employee_code} {self.date} {self.status}"

    @classmethod
    def from_punch(cls, employee, dt, shift=None, source="biometric"):
        """Create/update a record from a raw punch (Module 7 shift-aware)."""
        policy_tz_date = dt.date()
        rec, created = cls.objects.get_or_create(
            employee=employee, date=policy_tz_date, shift=shift,
            defaults={"check_in": dt, "source": source})
        if created:
            return rec
        if rec.check_out is None or dt > rec.check_out:
            rec.check_out = dt
        rec.save(update_fields=["check_out"])
        return rec

    def evaluate(self, policy):
        """Set status/late/overtime from the roster shift and punches."""
        if not self.shift:
            return
        tz = timezone.get_current_timezone()
        start = datetime.combine(self.date, self.shift.start_time, tzinfo=tz)
        end_dt = datetime.combine(self.date, self.shift.end_time, tzinfo=tz)
        if self.shift.crosses_midnight:
            end_dt += timedelta(days=1)
        grace = policy.late_grace_minutes
        self.late_minutes = 0
        self.overtime_minutes = 0
        if self.check_in:
            delta = (self.check_in - start).total_seconds() / 60
            self.late_minutes = max(0, int(delta - grace))
        if self.check_in and self.check_out:
            worked = (self.check_out - self.check_in).total_seconds() / 60
            planned = (end_dt - start).total_seconds() / 60
            if worked > planned:
                self.overtime_minutes = int(worked - planned)
            if self.late_minutes > grace * 2:
                self.status = "late"
            elif worked < float(policy.half_day_hours) * 60:
                self.status = "half_day"
            else:
                self.status = "present"
        elif self.check_in:
            self.status = "present"
        else:
            self.status = "missed_punch"
        self.save()


class PunchLog(models.Model):
    """Raw device punches kept for audit; biometric devices POST here."""
    employee = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="punches")
    timestamp = models.DateTimeField(db_index=True)
    source = models.CharField(
        max_length=12, default="biometric",
        choices=[("biometric", "Biometric"), ("mobile", "Mobile GPS"), ("manual", "Manual")])
    device_id = models.CharField(max_length=60, blank=True)
    location = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.employee.employee_code} punch {self.timestamp:%d %b %H:%M}"


class CorrectionRequest(models.Model):
    """Missed punch fix: employee/manager requests, HR approves."""
    employee = models.ForeignKey("employees.Employee", on_delete=models.CASCADE)
    date = models.DateField()
    shift = models.ForeignKey(Shift, null=True, blank=True, on_delete=models.SET_NULL)
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    reason = models.CharField(max_length=200)
    status = models.CharField(
        max_length=10, default="pending",
        choices=[("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")])
    requested_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL)
    decided_by = models.ForeignKey(
        "accounts.User", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="correction_decided")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee.employee_code} correction {self.date}"

    def apply(self):
        """Approved correction writes the record immediately."""
        tz = timezone.get_current_timezone()
        rec, _ = AttendanceRecord.objects.get_or_create(
            employee=self.employee, date=self.date, shift=self.shift)
        if self.check_in:
            rec.check_in = datetime.combine(self.date, self.check_in, tzinfo=tz)
        if self.check_out:
            end_date = self.date
            if self.shift and self.shift.crosses_midnight and self.check_out <= self.shift.start_time:
                end_date += timedelta(days=1)
            rec.check_out = datetime.combine(end_date, self.check_out, tzinfo=tz)
        rec.source = "manual"
        rec.evaluate(Policy_load())
        return rec


def Policy_load():
    from organization.models import PolicySetting
    return PolicySetting.load()
