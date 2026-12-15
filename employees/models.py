"""Module 2 & 3 & 5: the 360-degree employee record.

One profile holds personal data, identity, professional registration
(BMDC / BNMC with expiry alerts), job details, family & nominee, bank /
mobile wallet, documents and history. Employment type controls which
rules apply (leave, pay, benefits).
"""
from decimal import Decimal

from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from common.constants import (
    BLOOD_GROUPS, EMPLOYMENT_TYPES, EMPLOYEE_STATUS, GENDERS,
    REGISTRATION_TYPES,
)

phone_validator = RegexValidator(
    regex=r"^01\d{9}$|^\+8801\d{9}$",
    message="Use a Bangladeshi mobile number like 01712345678.")


class Employee(models.Model):
    employee_code = models.CharField(max_length=20, unique=True)
    # Personal
    name_en = models.CharField("Full name (English)", max_length=120)
    name_bn = models.CharField("নাম (বাংলা)", max_length=120, blank=True)
    photo = models.ImageField(upload_to="employees/", blank=True, null=True)
    dob = models.DateField("Date of birth", null=True, blank=True)
    gender = models.CharField(max_length=10, choices=GENDERS, blank=True)
    blood_group = models.CharField(max_length=3, choices=[(b, b) for b in BLOOD_GROUPS], blank=True)
    marital_status = models.CharField(
        max_length=10, blank=True,
        choices=[("single", "Single"), ("married", "Married"), ("other", "Other")])
    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    emergency_name = models.CharField(max_length=100, blank=True)
    emergency_phone = models.CharField(max_length=20, blank=True)
    present_address = models.TextField(blank=True)
    permanent_address = models.TextField(blank=True)
    # Identity
    nid = models.CharField("NID / Birth registration", max_length=30, blank=True)
    passport_no = models.CharField(max_length=20, blank=True)
    tin = models.CharField("TIN", max_length=20, blank=True)
    # Job
    department = models.ForeignKey("organization.Department", null=True, blank=True, on_delete=models.SET_NULL)
    designation = models.ForeignKey("organization.Designation", null=True, blank=True, on_delete=models.SET_NULL)
    branch = models.ForeignKey("organization.Branch", null=True, blank=True, on_delete=models.SET_NULL)
    employment_type = models.CharField(max_length=20, choices=EMPLOYMENT_TYPES, default="permanent")
    status = models.CharField(max_length=15, choices=EMPLOYEE_STATUS, default="active")
    joining_date = models.DateField(null=True, blank=True)
    confirmation_date = models.DateField(null=True, blank=True)
    probation_until = models.DateField(null=True, blank=True)
    contract_end_date = models.DateField(null=True, blank=True)
    reporting_manager = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="team_members")
    # Money
    basic_salary = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    salary_method = models.CharField(
        max_length=10, default="bank",
        choices=[("bank", "Bank Transfer"), ("bkash", "bKash"), ("nagad", "Nagad"), ("cash", "Cash")])
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account = models.CharField(max_length=30, blank=True)
    wallet_number = models.CharField("bKash / Nagad number", max_length=20, blank=True)
    visiting_fee_rate = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        help_text="Visiting consultants: fee per visit / share (BDT).")
    # Extra
    agency_name = models.CharField(max_length=100, blank=True,
                                   help_text="For outsourced staff only")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["employee_code"]

    def __str__(self):
        return f"{self.employee_code} - {self.name_en}"

    @property
    def display_name(self):
        return self.name_bn or self.name_en

    @property
    def years_of_service(self):
        if not self.joining_date:
            return 0
        today = timezone.localdate()
        return max(0, today.year - self.joining_date.year
                   - ((today.month, today.day) < (self.joining_date.month, self.joining_date.day)))

    def profile_completeness(self):
        """A simple completeness bar so HR sees missing data (rule: tabs + bar)."""
        checks = [
            self.photo, self.dob, self.gender, self.blood_group, self.phone,
            self.emergency_phone, self.present_address, self.nid, self.department,
            self.designation, self.joining_date, self.basic_salary,
            self.bank_account or self.wallet_number, self.licences.exists(),
            self.documents.exists(), self.nominees.exists(),
        ]
        return round(100 * sum(1 for c in checks if c) / len(checks))

    def licences_expiring(self, days=90):
        today = timezone.localdate()
        return [lic for lic in self.licences.all()
                if lic.expiry_date and 0 <= (lic.expiry_date - today).days <= days]

    def has_expired_licence(self):
        today = timezone.localdate()
        return any(lic.expiry_date and lic.expiry_date < today for lic in self.licences.all())


class Licence(models.Model):
    """BMDC / BNMC / pharmacy council registration. Nobody works expired."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="licences")
    reg_type = models.CharField(max_length=30, choices=REGISTRATION_TYPES)
    number = models.CharField(max_length=50)
    issue_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    specialty = models.CharField(max_length=100, blank=True,
                                 help_text="Doctor specialty / clinical privilege")
    document = models.FileField(upload_to="licences/", blank=True, null=True)

    class Meta:
        ordering = ["-expiry_date"]

    def __str__(self):
        return f"{self.reg_type} {self.number} ({self.employee.employee_code})"


class EmployeeDocument(models.Model):
    DOC_TYPES = [
        ("appointment", "Appointment Letter"), ("nid", "NID Copy"),
        ("certificate", "Certificate"), ("contract", "Contract"),
        ("medical", "Medical Report"), ("other", "Other"),
    ]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=20, choices=DOC_TYPES, default="other")
    title = models.CharField(max_length=120)
    file = models.FileField(upload_to="employee_docs/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.title} ({self.employee.employee_code})"


class Nominee(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="nominees")
    name = models.CharField(max_length=120)
    relation = models.CharField(max_length=30)
    phone = models.CharField(max_length=20, blank=True)
    nid = models.CharField(max_length=30, blank=True)
    is_nominee = models.BooleanField(default=True, help_text="Nominee for PF / gratuity / insurance")

    def __str__(self):
        return f"{self.name} ({self.relation})"


class WorkHistory(models.Model):
    """Jobs held before joining this hospital."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="work_history")
    employer = models.CharField(max_length=150)
    role = models.CharField(max_length=100, blank=True)
    from_date = models.DateField(null=True, blank=True)
    to_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.employer} - {self.employee.employee_code}"


class ChangeRequest(models.Model):
    """Employee asks for a data fix; HR approves before it applies."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="change_requests")
    field = models.CharField(max_length=50)
    new_value = models.CharField(max_length=300)
    reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, default="pending",
                              choices=[("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")])
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return f"{self.employee.employee_code} {self.field}: {self.new_value}"
