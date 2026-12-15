"""Loan screens: request (employee), approve (HR), auto-deduction happens
in payroll; block a new loan while one is open (policy)."""
from decimal import Decimal

from django.urls import path
from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import View

from common.access import RoleRequiredMixin
from common.context import get_lang
from common.translations import translate
from common.utils import audit
from employees.models import Employee
from loans.models import Loan

MONEY_ROLES = ["superadmin", "payroll", "hr_manager"]


class LoanForm(forms.Form):
    kind = forms.ChoiceField(choices=[("loan", "Staff Loan"), ("advance", "Salary Advance")])
    amount = forms.DecimalField(min_value=500, decimal_places=2)
    instalment_amount = forms.DecimalField(min_value=100, decimal_places=2)
    start_month = forms.DateField(widget=forms.DateInput(attrs={"type": "month"}))
    reason = forms.CharField(max_length=200, required=False)


class LoanListView(RoleRequiredMixin, View):
    allowed_roles = MONEY_ROLES + ["employee"]
    template_name = "loans/list.html"

    def get(self, request):
        if request.user.role in MONEY_ROLES:
            loans = Loan.objects.select_related("employee")
            pending = loans.filter(status="pending")
        else:
            emp = getattr(request.user, "employee", None)
            loans = Loan.objects.filter(employee=emp) if emp else Loan.objects.none()
            pending = Loan.objects.none()
        open_loans = loans.filter(status__in=["active", "pending"])
        has_open = open_loans.exists()
        return render(request, self.template_name, {
            "loans": loans[:50], "pending": pending, "has_open": has_open,
            "can_approve": request.user.role in MONEY_ROLES,
        })

    def post(self, request):
        if request.user.role in MONEY_ROLES:
            loan = get_object_or_404(Loan, pk=request.POST.get("loan"))
            if request.POST.get("action") == "approve":
                loan.approve(request.user)
                audit("loan_approve", request, loan)
                messages.success(request, translate(
                    "Loan approved. Instalments will be deducted monthly.", get_lang(request)))
            elif request.POST.get("action") == "reject":
                loan.status = "rejected"
                loan.approved_by = request.user
                loan.save(update_fields=["status", "approved_by"])
                messages.success(request, translate("Loan rejected.", get_lang(request)))
            return redirect("loan_list")
        # employee request; block while another loan is open (policy rule)
        emp = getattr(request.user, "employee", None)
        if not emp:
            messages.error(request, "Your login has no employee profile.")
            return redirect("dashboard")
        if Loan.objects.filter(employee=emp, status__in=["pending", "active"]).exists():
            messages.error(request, translate(
                "You already have an open loan. It must be closed before a new one.", get_lang(request)))
            return redirect("loan_list")
        form = LoanForm(request.POST)
        if form.is_valid():
            if form.cleaned_data["instalment_amount"] > form.cleaned_data["amount"]:
                messages.error(request, translate(
                    "Monthly instalment cannot be bigger than the loan amount.", get_lang(request)))
                return redirect("loan_list")
            Loan.objects.create(
                employee=emp, kind=form.cleaned_data["kind"],
                amount=form.cleaned_data["amount"],
                instalment_amount=form.cleaned_data["instalment_amount"],
                start_month=form.cleaned_data["start_month"].replace(day=1),
                reason=form.cleaned_data.get("reason", ""))
            messages.success(request, translate(
                "Loan request sent to HR for approval.", get_lang(request)))
        return redirect("loan_list")


urlpatterns = [
    path("", LoanListView.as_view(), name="loan_list"),
]
