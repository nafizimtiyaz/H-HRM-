"""Modules 11-12: appraisals, probation reviews, trainings, sessions,
attendance, certificates with expiry and CME points."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from employees.models import Employee


class Appraisal(models.Model):
    """One page, a few rating questions - not a 10-page document."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="appraisals")
    kind = models.CharField(max_length=10, default="yearly",
                            choices=[("probation", "Probation Review"), ("yearly", "Yearly Appraisal")])
    period = models.CharField(max_length=30, help_text="e.g. 2026 or Jan-Jun 2026")
    reviewer = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="appraisals_given")
    self_rating = models.PositiveSmallIntegerField(null=True, blank=True,
                                                   help_text="1-5 stars")
    manager_rating = models.PositiveSmallIntegerField(null=True, blank=True)
    strengths = models.TextField(blank=True)
    improvements = models.TextField(blank=True)
    result = models.CharField(max_length=12, default="none",
                              choices=[("none", "No change"), ("increment", "Increment"),
                                       ("promotion", "Promotion"), ("training", "Training needed"),
                                       ("confirm", "Confirmed in job")])
    increment_pct = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    status = models.CharField(max_length=8, default="draft",
                              choices=[("draft", "Draft"), ("final", "Final")])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee.employee_code} {self.kind} {self.period}"


class Training(models.Model):
    title = models.CharField(max_length=120)
    category = models.CharField(max_length=30, blank=True,
                                help_text="infection control / fire safety / BLS / ACLS / hand hygiene / patient safety")
    mandatory = models.BooleanField(default=False)
    validity_months = models.PositiveSmallIntegerField(
        default=12, help_text="Certificate expiry window; 0 = never expires")
    cme_points = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title


class TrainingSession(models.Model):
    training = models.ForeignKey(Training, on_delete=models.CASCADE, related_name="sessions")
    date = models.DateField(db_index=True)
    trainer = models.CharField(max_length=120, blank=True)
    location = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"{self.training.title} {self.date:%d %b %Y}"


class TrainingParticipant(models.Model):
    session = models.ForeignKey(TrainingSession, on_delete=models.CASCADE, related_name="participants")
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="trainings")
    attended = models.BooleanField(default=False)
    certificate = models.FileField(upload_to="certificates/", blank=True, null=True)
    expires_on = models.DateField(null=True, blank=True, help_text="Filled on certificate upload")
    cme_earned = models.DecimalField(max_digits=5, decimal_places=1, default=0)

    class Meta:
        unique_together = [("session", "employee")]

    def __str__(self):
        return f"{self.employee.employee_code} @ {self.session_id}"

    def save(self, *args, **kwargs):
        # mandatory training expiry alert support (Module 12)
        if self.attended and self.certificate and not self.expires_on \
                and self.session.training.validity_months:
            from common.utils import add_months
            self.expires_on = add_months(timezone.localdate(), self.session.training.validity_months)
        if self.attended and not self.cme_earned:
            self.cme_earned = self.session.training.cme_points
        super().save(*args, **kwargs)
