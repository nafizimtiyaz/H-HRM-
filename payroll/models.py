"""Module 9: salary structures, payroll runs, payslips, tax slabs and
visiting-consultant fees."""
from decimal import Decimal

from django.db import models
from django.utils import timezone

from employees.models import Employee


class SalaryStructure(models.Model):
    """Components per employee, effective from a date (increments keep history)."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="structures")
    effective_from = models.DateField(db_index=True)
    basic = models.DecimalField(max_digits=10, decimal_places=2)
    house_rent = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    medical = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    conveyance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    special_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        ordering = ["-effective_from"]

    def __str__(self):
        return f"{self.employee.employee_code} from {self.effective_from}"

    @classmethod
    def current_for(cls, employee, month_date):
        from datetime import timedelta
        month_end = (month_date.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        return cls.objects.filter(
            employee=employee, effective_from__lte=month_end).order_by("-effective_from").first()

    @property
    def gross(self):
        return (self.basic + self.house_rent + self.medical
                + self.conveyance + self.special_allowance)


class TaxSlab(models.Model):
    """Yearly income-tax slabs (BDT). Defaults follow common Bangladesh
    practice - confirm with the hospital's tax adviser."""
    fiscal_label = models.CharField(max_length=20, default="FY 2026-27",
                                    help_text="e.g. FY 2026-27 (July-June)")
    from_amount = models.DecimalField(max_digits=12, decimal_places=2)
    to_amount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Empty = no upper limit")
    rate_pct = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ["from_amount"]

    def __str__(self):
        top = self.to_amount if self.to_amount is not None else "∞"
        return f"{self.fiscal_label}: {self.from_amount}-{top} @ {self.rate_pct}%"


def yearly_tax(gross_yearly):
    """Progressive tax from the slabs; 0 when no slabs are configured."""
    from organization.models import PolicySetting
    policy = PolicySetting.load()
    taxable = Decimal(str(gross_yearly)) - policy.tax_free_income
    if taxable <= 0:
        return Decimal(0)
    tax = Decimal(0)
    lower = Decimal(0)
    for slab in TaxSlab.objects.all():
        upper = slab.to_amount if slab.to_amount is not None else None
        band_low = max(lower, policy.tax_free_income)
        band_high = upper if upper is not None else taxable
        if taxable <= band_low:
            break
        span = min(taxable, band_high) - band_low
        if span > 0:
            tax += span * slab.rate_pct / Decimal(100)
        lower = upper or lower
        if upper is None:
            break
    return tax.quantize(Decimal("1"))


class PayrollRun(models.Model):
    """One monthly payroll. 5 steps: draft → calculated → approved_hr →
    approved_final → paid/locked (Section 7.4)."""
    month = models.DateField(db_index=True, help_text="First day of the salary month")
    department = models.ForeignKey(
        "organization.Department", null=True, blank=True, on_delete=models.SET_NULL,
        help_text="Empty = all departments")
    include_bonus = models.BooleanField(default=False, help_text="Add festival (Eid) bonus")
    bonus_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=1,
                                           help_text="Bonus = basic × this")
    status = models.CharField(
        max_length=15, default="draft",
        choices=[("draft", "Draft"), ("calculated", "Calculated"),
                 ("approved_hr", "HR Approved"), ("approved_final", "Final Approved"),
                 ("locked", "Paid & Locked")])
    note = models.CharField(max_length=200, blank=True)
    total_gross = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_deductions = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_net = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    calculated_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="runs_calculated")
    hr_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="runs_hr")
    final_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="runs_final")
    locked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-month"]

    def __str__(self):
        scope = self.department.name if self.department else "All departments"
        return f"{self.month:%b %Y} - {scope} ({self.status})"


class Payslip(models.Model):
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="payslips")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT)
    basic = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    house_rent = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    medical = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    conveyance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    special = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    ot_hours = models.DecimalField(max_digits=8, decimal_places=1, default=0)
    ot_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    night_duty_count = models.PositiveIntegerField(default=0)
    allowance_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    bonus = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    absent_days = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    absent_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pf_employee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pf_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tax = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    loan_instalment = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    other_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    gross = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_deductions = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    net_pay = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_method = models.CharField(max_length=10, default="bank")
    paid = models.BooleanField(default=False)
    paid_date = models.DateField(null=True, blank=True)
    txn_ref = models.CharField(max_length=60, blank=True)

    class Meta:
        unique_together = [("run", "employee")]
        ordering = ["employee__employee_code"]

    def __str__(self):
        return f"{self.run.month:%b %Y} {self.employee.employee_code}"

    def recompute(self):
        self.gross = (self.basic + self.house_rent + self.medical + self.conveyance
                      + self.special + self.ot_amount + self.allowance_amount + self.bonus)
        self.total_deductions = (self.absent_deduction + self.pf_employee + self.tax
                                 + self.loan_instalment + self.other_deduction)
        self.net_pay = self.gross - self.total_deductions


class ConsultantVisit(models.Model):
    """Visiting doctors paid per visit / per patient - not monthly salary."""
    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE,
        limit_choices_to={"employment_type": "visiting"}, related_name="visits")
    date = models.DateField(db_index=True)
    visits = models.PositiveIntegerField(default=1)
    rate = models.DecimalField(max_digits=10, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2, editable=False)
    paid = models.BooleanField(default=False)
    paid_date = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=140, blank=True)

    class Meta:
        ordering = ["-date"]

    def save(self, *args, **kwargs):
        self.amount = self.visits * self.rate
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.employee.employee_code} {self.date} x{self.visits}"
