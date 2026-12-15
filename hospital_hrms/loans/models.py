"""Module 10: salary advances and staff loans with auto instalments."""
from decimal import Decimal

from django.db import models
from django.utils import timezone

from employees.models import Employee


class Loan(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="loans")
    kind = models.CharField(max_length=10, default="loan",
                            choices=[("loan", "Staff Loan"), ("advance", "Salary Advance")])
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    instalment_amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.CharField(max_length=200, blank=True)
    status = models.CharField(
        max_length=10, default="pending",
        choices=[("pending", "Pending"), ("approved", "Approved"),
                 ("rejected", "Rejected"), ("active", "Active"), ("closed", "Closed")])
    start_month = models.DateField(help_text="First deduction month (any day of that month)")
    approved_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee.employee_code} {self.kind} {self.amount}"

    def outstanding(self):
        paid = self.instalments.filter(paid=True).aggregate(
            t=models.Sum("amount"))["t"] or Decimal(0)
        return self.amount - paid

    def next_instalment_month(self):
        nxt = self.instalments.filter(paid=False).order_by("month").first()
        return nxt.month if nxt else None

    def approve(self, user):
        self.status = "active"
        self.approved_by = user
        self.save(update_fields=["status", "approved_by"])
        # build the instalment schedule
        month = self.start_month.replace(day=1)
        remaining = self.amount
        from datetime import timedelta
        while remaining > 0:
            amt = min(self.instalment_amount, remaining)
            LoanInstalment.objects.create(loan=self, month=month, amount=amt)
            remaining -= amt
            month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)


class LoanInstalment(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="instalments")
    month = models.DateField(db_index=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    paid = models.BooleanField(default=False)
    payslip = models.ForeignKey("payroll.Payslip", null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["month"]

    def __str__(self):
        return f"{self.loan_id} {self.month:%b %Y} {self.amount}"
