"""Modules 13-15: discipline cases, grievances, resignation & exit, and
auto-generated letters from templates (Bangla/English)."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from employees.models import Employee


class DisciplineCase(models.Model):
    """Every action is logged and cannot be deleted (no delete buttons)."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="discipline_cases")
    case_type = models.CharField(max_length=15, default="verbal",
                                 choices=[("verbal", "Verbal Warning"), ("written", "Written Warning"),
                                          ("showcause", "Show-cause Notice"), ("enquiry", "Enquiry"),
                                          ("suspension", "Suspension"), ("termination", "Termination")])
    date = models.DateField(db_index=True)
    description = models.TextField()
    reply = models.TextField(blank=True, help_text="Employee's reply / show-cause answer")
    hearing_date = models.DateField(null=True, blank=True)
    decision = models.TextField(blank=True)
    status = models.CharField(max_length=10, default="open",
                              choices=[("open", "Open"), ("replied", "Replied"),
                                       ("decided", "Decided"), ("closed", "Closed")])
    confidential = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"{self.employee.employee_code} {self.case_type} {self.date}"


class Grievance(models.Model):
    """Staff complaint box with confidential option (Module 13)."""
    employee = models.ForeignKey(
        Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="grievances")
    subject = models.CharField(max_length=200)
    details = models.TextField()
    confidential = models.BooleanField(default=False)
    status = models.CharField(max_length=10, default="open",
                              choices=[("open", "Open"), ("reviewing", "Reviewing"), ("resolved", "Resolved")])
    resolution = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.subject


class Resignation(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="resignations")
    resignation_date = models.DateField(default=timezone.localdate)
    notice_start = models.DateField(null=True, blank=True)
    last_working_day = models.DateField(null=True, blank=True)
    reason = models.CharField(max_length=200, blank=True)
    status = models.CharField(
        max_length=10, default="submitted",
        choices=[("submitted", "Submitted"), ("accepted", "Accepted"),
                 ("cleared", "Cleared"), ("settled", "Settled"), ("closed", "Closed")])
    accepted_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL)
    # final settlement (Module 14)
    pending_salary = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    leave_encashment = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gratuity = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    pf_payable = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    other_deduction = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    settlement_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    settled_at = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee.employee_code} resignation"

    def save(self, *args, **kwargs):
        self.settlement_total = (self.pending_salary + self.leave_encashment
                                 + self.gratuity + self.pf_payable - self.other_deduction)
        super().save(*args, **kwargs)

    def close_employee(self):
        emp = self.employee
        emp.status = "resigned"
        emp.save(update_fields=["status"])
        if emp.user_account:
            emp.user_account.is_active = False
            emp.user_account.save(update_fields=["is_active"])


class ClearanceItem(models.Model):
    DEPTS = [("library", "Library"), ("pharmacy", "Pharmacy"), ("accounts", "Accounts"),
             ("it", "IT"), ("uniform", "Uniform"), ("id_card", "ID Card"), ("locker", "Locker")]
    resignation = models.ForeignKey(Resignation, on_delete=models.CASCADE, related_name="clearance")
    department = models.CharField(max_length=15, choices=DEPTS)
    cleared = models.BooleanField(default=False)
    cleared_by = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=140, blank=True)

    class Meta:
        unique_together = [("resignation", "department")]


class LetterTemplate(models.Model):
    code = models.CharField(max_length=30, unique=True,
                            help_text="appointment / confirmation / increment / promotion / transfer / warning / experience / salary_certificate / noc / release")
    title = models.CharField(max_length=120)
    title_bn = models.CharField(max_length=120, blank=True)
    body = models.TextField(
        help_text="Use {{employee_name}}, {{employee_code}}, {{department}}, {{designation}}, "
                  "{{joining_date}}, {{today}}, {{hospital_name}}, {{salary}}")
    language = models.CharField(max_length=2, default="en", choices=[("en", "English"), ("bn", "Bangla")])

    def __str__(self):
        return f"{self.title} ({self.language})"


class Letter(models.Model):
    template = models.ForeignKey(LetterTemplate, on_delete=models.PROTECT)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="letters")
    body = models.TextField(editable=False)
    issued_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL)
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issued_at"]

    def __str__(self):
        return f"{self.template.title} -> {self.employee.employee_code}"

    @classmethod
    def issue(cls, template, employee, user):
        context = {
            "employee_name": employee.name_en,
            "employee_name_bn": employee.name_bn or employee.name_en,
            "employee_code": employee.employee_code,
            "department": employee.department.name if employee.department else "____",
            "designation": employee.designation.name if employee.designation else "____",
            "joining_date": str(employee.joining_date or "____"),
            "today": timezone.localdate().strftime("%d %B %Y"),
            "hospital_name": "LiberalCare Hospital",
            "salary": str(employee.basic_salary),
        }
        body = template.body
        for key, value in context.items():
            body = body.replace("{{" + key + "}}", value)
        return cls.objects.create(template=template, employee=employee,
                                  body=body, issued_by=user)
