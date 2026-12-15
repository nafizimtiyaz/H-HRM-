"""Module 1: hospital structure, shifts, holidays and HR policy settings.

Labour-law numbers (leave days, maternity, PF, bonus, tax) are stored here
as CONFIGURABLE DEFAULTS — HR edits them in the Policy Settings screen,
never in code. Confirm final values with the hospital's legal adviser.
"""
from datetime import date

from django.core.validators import RegexValidator
from django.db import models

phone_validator = RegexValidator(
    regex=r"^01\d{9}$|^\+8801\d{9}$",
    message="Use a Bangladeshi mobile number like 01712345678.")


class Hospital(models.Model):
    name = models.CharField(max_length=150)
    name_bn = models.CharField(max_length=150, blank=True)
    hospital_type = models.CharField(
        max_length=20, default="private",
        choices=[("government", "Government"), ("private", "Private"),
                 ("ngo", "NGO / Trust")])
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    bin_no = models.CharField("BIN / TIN", max_length=30, blank=True)
    logo = models.ImageField(upload_to="hospital/", blank=True, null=True)
    letter_footer = models.TextField(blank=True)

    def __str__(self):
        return self.name


class Branch(models.Model):
    name = models.CharField(max_length=100)
    name_bn = models.CharField(max_length=100, blank=True)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class CostCentre(models.Model):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Department(models.Model):
    name = models.CharField(max_length=100)
    name_bn = models.CharField(max_length=100, blank=True)
    code = models.CharField(max_length=20, blank=True)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL)
    cost_centre = models.ForeignKey(CostCentre, null=True, blank=True, on_delete=models.SET_NULL)
    head = models.ForeignKey(
        "employees.Employee", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="headed_departments")
    # Comma list of weekday numbers with 0=Mon..6=Sun, e.g. "4" (Friday off)
    weekend_days = models.CharField(max_length=20, default="4",
                                    help_text="Weekend weekday numbers, 0=Mon ... 6=Sun, comma separated")
    min_nurses_day = models.PositiveIntegerField(default=2)
    min_nurses_night = models.PositiveIntegerField(default=2)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def weekend_list(self):
        return [int(x) for x in self.weekend_days.split(",") if x.strip().isdigit()]


class Designation(models.Model):
    name = models.CharField(max_length=100)
    name_bn = models.CharField(max_length=100, blank=True)
    grade = models.CharField(max_length=10, blank=True, help_text="Grade code, e.g. A, B, C")
    category = models.CharField(
        max_length=20, default="support",
        choices=[("doctor", "Doctor"), ("nurse", "Nurse"), ("technologist", "Technologist"),
                 ("admin", "Admin / HR"), ("support", "Support Staff")])
    rank = models.PositiveIntegerField(default=10, help_text="Lower number = senior")

    class Meta:
        ordering = ["rank", "name"]

    def __str__(self):
        return self.name


class Shift(models.Model):
    COLOR_CHOICES = [
        ("teal", "Teal"), ("sky", "Sky Blue"), ("amber", "Amber"),
        ("violet", "Violet"), ("rose", "Rose"), ("slate", "Slate"),
    ]
    name = models.CharField(max_length=60)
    name_bn = models.CharField(max_length=60, blank=True)
    code = models.CharField(max_length=3, help_text="Short code on the roster, e.g. M, E, N")
    color = models.CharField(max_length=10, choices=COLOR_CHOICES, default="teal")
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_on_call = models.BooleanField(default=False)
    allowance_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        help_text="Allowance per shift for payroll (night duty / on-call).")

    class Meta:
        ordering = ["start_time"]

    def __str__(self):
        return f"{self.name} ({self.start_time:%H:%M}-{self.end_time:%H:%M})"

    @property
    def crosses_midnight(self):
        return self.end_time <= self.start_time

    @property
    def hours(self):
        minutes = ((self.end_time.hour * 60 + self.end_time.minute)
                   - (self.start_time.hour * 60 + self.start_time.minute)) % (24 * 60)
        return round(minutes / 60, 2)


class Holiday(models.Model):
    """Eid and festival dates move every year, so HR edits this list yearly."""
    date = models.DateField(unique=True)
    name = models.CharField(max_length=100)
    name_bn = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date:%d %b %Y} - {self.name}"


class PolicySetting(models.Model):
    """One row of hospital HR policy. Loaded with PolicySetting.load()."""
    # Leave entitlements (working days per year)
    casual_leave = models.PositiveIntegerField(default=20)
    sick_leave = models.PositiveIntegerField(default=14)
    annual_leave = models.PositiveIntegerField(default=20)
    festival_leave = models.PositiveIntegerField(default=2)
    maternity_leave_days = models.PositiveIntegerField(default=180)
    paternity_leave_days = models.PositiveIntegerField(default=14)
    max_carry_forward = models.PositiveIntegerField(default=10)
    probation_months = models.PositiveIntegerField(default=6)

    # Money
    pf_employee_pct = models.DecimalField(max_digits=5, decimal_places=2, default=5)
    pf_employer_pct = models.DecimalField(max_digits=5, decimal_places=2, default=5)
    gratuity_min_years = models.DecimalField(max_digits=4, decimal_places=1, default=5)
    house_rent_pct = models.DecimalField(max_digits=5, decimal_places=2, default=40)
    medical_pct = models.DecimalField(max_digits=5, decimal_places=2, default=10)
    conveyance_fixed = models.DecimalField(max_digits=10, decimal_places=2, default=1500)
    ot_hour_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=2)
    festival_bonus_count = models.PositiveSmallIntegerField(default=2)
    tax_free_income = models.DecimalField(
        max_digits=12, decimal_places=2, default=350000,
        help_text="Yearly tax-free income threshold (BDT).")

    # Attendance rules
    late_grace_minutes = models.PositiveSmallIntegerField(default=10)
    half_day_hours = models.DecimalField(max_digits=4, decimal_places=1, default=4)
    absent_deduction_days = models.PositiveSmallIntegerField(default=1)
    max_consecutive_duty = models.PositiveSmallIntegerField(default=3)
    min_rest_hours = models.PositiveSmallIntegerField(default=8)

    # Misc
    fiscal_note = models.CharField(max_length=120, default="Fiscal year: July to June")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Policy Settings"
        verbose_name_plural = "Policy Settings"

    def __str__(self):
        return "Hospital HR Policy"

    @classmethod
    def load(cls):
        obj = cls.objects.first()
        if obj is None:
            obj = cls.objects.create()
        return obj

    def max_leave_for_type(self, code, employment_type):
        """Configurable default yearly days per leave type (Section 8 of doc)."""
        defaults = {
            "casual": self.casual_leave,
            "sick": self.sick_leave,
            "annual": self.annual_leave,
            "festival": self.festival_leave,
            "maternity": self.maternity_leave_days,
            "paternity": self.paternity_leave_days,
        }
        return defaults.get(code, 0)
