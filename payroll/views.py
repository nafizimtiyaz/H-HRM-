"""Payroll screens: the 5-step wizard, payslip print, payment files,
salary structures, visiting fees and tax slabs."""
import csv
from datetime import timedelta
from decimal import Decimal

from django.urls import path
from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import View

from attendance.models import CorrectionRequest
from common.access import RoleRequiredMixin
from common.context import get_lang
from common.crud import CrudConfig, crud_urls
from common.translations import translate
from common.utils import audit, csv_download, month_options, to_bdt
from employees.models import Employee
from organization.models import Department, PolicySetting
from payroll.models import (
    ConsultantVisit, PayrollRun, Payslip, SalaryStructure, TaxSlab,
)
from payroll.services import calculate_run, month_end

PAYROLL_ROLES = ["superadmin", "payroll", "hr_manager"]
ALL_MONEY_ROLES = PAYROLL_ROLES + ["management", "auditor"]


class RunListView(RoleRequiredMixin, View):
    allowed_roles = PAYROLL_ROLES
    template_name = "payroll/runs.html"

    def get(self, request):
        runs = PayrollRun.objects.all()
        form = RunForm()
        return render(request, self.template_name, {"runs": runs, "form": form, "months": month_options()})

    def post(self, request):
        form = RunForm(request.POST)
        if form.is_valid():
            run = form.save(commit=False)
            if PayrollRun.objects.filter(month=run.month,
                                         department=run.department,
                                         status__in=["draft", "calculated", "approved_hr", "approved_final"]).exists():
                messages.error(request, translate(
                    "A payroll for this month and scope already exists. Open it instead.",
                    get_lang(request)))
                return redirect("payroll_runs")
            run.save()
            audit("payroll_new_run", request, run)
            return redirect("payroll_run", pk=run.pk)
        return render(request, self.template_name, {"runs": PayrollRun.objects.all(), "form": form})


class RunForm(forms.Form):
    month = forms.ChoiceField(choices=[(m[0].isoformat(), m[1]) for m in month_options()], label="Salary month")
    department = forms.ModelChoiceField(queryset=Department.objects.all(), required=False,
                                        empty_label="All departments", label="Scope")
    include_bonus = forms.BooleanField(required=False, initial=False, label="Include festival (Eid) bonus")
    bonus_multiplier = forms.DecimalField(initial=1, min_value=0, max_value=3, decimal_places=2, label="Bonus = basic ×")

    def clean_month(self):
        from datetime import date
        return date.fromisoformat(self.cleaned_data["month"]).replace(day=1)

    def save(self, commit=True):
        from datetime import date
        run = PayrollRun(
            month=self.cleaned_data["month"],
            department=self.cleaned_data.get("department"),
            include_bonus=self.cleaned_data.get("include_bonus", False),
            bonus_multiplier=self.cleaned_data.get("bonus_multiplier") or 1)
        if commit:
            run.save()
        return run


class RunDetailView(RoleRequiredMixin, View):
    """The 5-step wizard lives on one page that changes with status."""
    allowed_roles = PAYROLL_ROLES + ["management"]
    template_name = "payroll/run_detail.html"

    def get(self, request, pk):
        run = get_object_or_404(PayrollRun, pk=pk)
        slips = run.payslips.select_related("employee")
        prev_month = (run.month - timedelta(days=1)).replace(day=1)
        prev = {p.employee_id: p.net_pay for p in Payslip.objects.filter(run__month=prev_month)}
        pending_corrections = CorrectionRequest.objects.filter(status="pending").count()
        changes = 0
        for slip in slips:
            old = prev.get(slip.employee_id)
            slip.change = None if old is None else slip.net_pay - old
            if slip.change not in (None, 0):
                changes += 1
        step_done = {
            "draft": 0, "calculated": 1, "approved_hr": 2,
            "approved_final": 3, "locked": 4}
        steps_all = ["Attendance locked", "Review changes", "Calculate", "Approve", "Pay"]
        wizard_steps = [
            (label, idx <= step_done.get(run.status, 0))
            for idx, label in enumerate(steps_all)
        ]
        return render(request, self.template_name, {
            "run": run, "slips": slips, "changes": changes,
            "wizard_steps": wizard_steps,
            "pending_corrections": pending_corrections,
            "can_approve_hr": request.user.role in ("superadmin", "hr_manager"),
            "can_final": request.user.role in ("superadmin", "management"),
            "prev_month": prev_month,
        })

    def post(self, request, pk):
        run = get_object_or_404(PayrollRun, pk=pk)
        action = request.POST.get("action")
        lang = get_lang(request)
        if run.status == "locked" and action != "unlock":
            messages.error(request, translate("This payroll is locked. Later changes go to next month as arrears.", lang))
            return redirect("payroll_run", pk=run.pk)
        if action == "calculate":
            run._current_user = request.user
            calculate_run(run)
            audit("payroll_calculate", request, run)
            messages.success(request, translate(
                f"Salary calculated for {run.payslips.count()} staff.", lang))
        elif action == "hr_approve" and request.user.role in ("superadmin", "hr_manager"):
            run.status = "approved_hr"
            run.hr_by = request.user
            run.save(update_fields=["status", "hr_by"])
            audit("payroll_hr_approve", request, run)
            messages.success(request, translate("HR approved. Waiting for final approval.", lang))
        elif action == "final_approve" and request.user.role in ("superadmin", "management"):
            run.status = "approved_final"
            run.final_by = request.user
            run.save(update_fields=["status", "final_by"])
            audit("payroll_final_approve", request, run)
            messages.success(request, translate("Final approved. Payment files are ready.", lang))
        elif action == "mark_paid":
            today = timezone.localdate()
            run.payslips.update(paid=True, paid_date=today)
            run.status = "locked"
            run.locked_at = timezone.now()
            run.save(update_fields=["status", "locked_at"])
            audit("payroll_lock", request, run)
            messages.success(request, translate("Payroll paid and locked.", lang))
        elif action == "delete":
            if run.status != "draft":
                messages.error(request, translate("Only a draft run can be deleted.", lang))
            else:
                run.delete()
                return redirect("payroll_runs")
        return redirect("payroll_run", pk=run.pk)


class PayslipView(View):
    template_name = "payroll/payslip_print.html"

    def get(self, request, pk):
        slip = get_object_or_404(Payslip, pk=pk)
        emp = getattr(request.user, "employee", None)
        if request.user.role not in ALL_MONEY_ROLES and emp != slip.employee:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied("Payslips are private.")
        hosp = None
        from organization.models import Hospital
        hosp = Hospital.objects.first()
        return render(request, self.template_name, {"slip": slip, "hospital": hosp})


class PaymentFileView(RoleRequiredMixin, View):
    """Bank advice / bKash / Nagad / cash files for the chosen method."""
    allowed_roles = PAYROLL_ROLES

    def get(self, request, pk, method):
        run = get_object_or_404(PayrollRun, pk=pk)
        slips = run.payslips.select_related("employee").filter(payment_method=method)
        if method == "bank":
            header = ["Employee code", "Name", "Bank", "Account number", "Amount BDT"]
            rows = [[s.employee.employee_code, s.employee.name_en,
                     s.employee.bank_name, s.employee.bank_account, s.net_pay]
                    for s in slips if s.employee.bank_account]
            return csv_download(f"bank_advice_{run.month:%Y_%m}.csv", header, rows)
        if method in ("bkash", "nagad"):
            header = ["Wallet number", "Name", "Amount BDT", "Reference"]
            rows = [[s.employee.wallet_number, s.employee.name_en, s.net_pay,
                     f"SAL {run.month:%Y%m} {s.employee.employee_code}"]
                    for s in slips if s.employee.wallet_number]
            return csv_download(f"{method}_list_{run.month:%Y_%m}.csv", header, rows)
        # cash sheet (printable)
        header = ["Employee code", "Name", "Department", "Amount BDT", "Signature"]
        rows = [[s.employee.employee_code, s.employee.name_en,
                 s.employee.department.name if s.employee.department else "", s.net_pay, ""]
                for s in slips]
        return csv_download(f"cash_sheet_{run.month:%Y_%m}.csv", header, rows)


class SalarySheetCSVView(RoleRequiredMixin, View):
    allowed_roles = ALL_MONEY_ROLES

    def get(self, request, pk):
        run = get_object_or_404(PayrollRun, pk=pk)
        header = ["Code", "Name", "Department", "Basic", "House rent", "Medical",
                  "Conveyance", "Special", "OT amount", "Allowances", "Bonus",
                  "Absent deduction", "PF (employee)", "PF (employer)", "Tax",
                  "Loan", "Other deduction", "Gross", "Total deductions", "Net pay"]
        rows = []
        for s in run.payslips.select_related("employee"):
            rows.append([s.employee.employee_code, s.employee.name_en,
                         s.employee.department.name if s.employee.department else "",
                         s.basic, s.house_rent, s.medical, s.conveyance, s.special,
                         s.ot_amount, s.allowance_amount, s.bonus, s.absent_deduction,
                         s.pf_employee, s.pf_employer, s.tax, s.loan_instalment,
                         s.other_deduction, s.gross, s.total_deductions, s.net_pay])
        return csv_download(f"salary_sheet_{run.month:%Y_%m}.csv", header, rows)


class StructureListView(RoleRequiredMixin, View):
    allowed_roles = PAYROLL_ROLES
    template_name = "payroll/structures.html"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        emps = Employee.objects.filter(employment_type__in=["permanent", "probation", "contract", "part_time", "intern"])
        if q:
            from django.db.models import Q
            emps = emps.filter(Q(name_en__icontains=q) | Q(employee_code__icontains=q))
        page = Paginator(emps, 25).get_page(request.GET.get("page"))
        rows = []
        for emp in page.object_list:
            rows.append({"emp": emp, "struct": SalaryStructure.current_for(emp, timezone.localdate())})
        return render(request, self.template_name, {"rows": rows, "page": page, "q": q})


class StructureForm(forms.ModelForm):
    class Meta:
        model = SalaryStructure
        fields = ("employee", "effective_from", "basic", "house_rent",
                  "medical", "conveyance", "special_allowance")
        widgets = {"effective_from": forms.DateInput(attrs={"type": "date"})}


class StructureEditView(RoleRequiredMixin, View):
    allowed_roles = PAYROLL_ROLES
    template_name = "payroll/structure_form.html"

    def get(self, request, emp_pk=None, pk=None):
        emp = get_object_or_404(Employee, pk=emp_pk) if emp_pk else None
        initial = {}
        if emp:
            policy = PolicySetting.load()
            current = SalaryStructure.current_for(emp, timezone.localdate())
            basic = current.basic if current else emp.basic_salary
            from payroll.services import structure_from_policy
            initial = structure_from_policy(basic, policy)
            initial.update({"employee": emp, "basic": basic})
        obj = get_object_or_404(SalaryStructure, pk=pk) if pk else None
        form = StructureForm(instance=obj, initial=initial)
        return render(request, self.template_name, {"form": form, "obj": obj, "emp": emp})

    def post(self, request, emp_pk=None, pk=None):
        obj = get_object_or_404(SalaryStructure, pk=pk) if pk else None
        form = StructureForm(request.POST, instance=obj)
        if form.is_valid():
            struct = form.save()
            struct.employee.basic_salary = struct.basic
            struct.employee.save(update_fields=["basic_salary"])
            audit("structure_save", request, struct)
            messages.success(request, translate("Salary structure saved.", get_lang(request)))
            return redirect("structure_list")
        return render(request, self.template_name, {"form": form, "obj": obj})


class VisitFeeListView(RoleRequiredMixin, View):
    allowed_roles = PAYROLL_ROLES + ["auditor"]
    template_name = "payroll/visitfees.html"

    def get(self, request):
        qs = ConsultantVisit.objects.select_related("employee")
        month = request.GET.get("month", timezone.localdate().strftime("%Y-%m"))
        try:
            m = timezone.datetime.strptime(month, "%Y-%m").date()
            qs = qs.filter(date__year=m.year, date__month=m.month)
        except ValueError:
            m = timezone.localdate()
        unpaid_total = sum(v.amount for v in qs if not v.paid)
        page = Paginator(qs.order_by("-date"), 30).get_page(request.GET.get("page"))
        consultants = Employee.objects.filter(employment_type="visiting", status="active")
        return render(request, self.template_name, {
            "page": page, "month": month, "unpaid_total": unpaid_total,
            "consultants": consultants,
        })

    def post(self, request):
        action = request.POST.get("action")
        if action == "add":
            emp = Employee.objects.filter(pk=request.POST.get("employee")).first()
            try:
                visits = int(request.POST.get("visits", "1"))
                rate = Decimal(request.POST.get("rate", "0"))
                d = timezone.datetime.strptime(request.POST.get("date"), "%Y-%m-%d").date()
                ConsultantVisit.objects.create(
                    employee=emp, date=d, visits=visits, rate=rate,
                    note=request.POST.get("note", ""))
                messages.success(request, "Visit fee recorded.")
            except (ValueError, TypeError, AttributeError):
                messages.error(request, "Check the values: employee, date, visits, rate.")
        elif action == "mark_paid":
            ids = request.POST.getlist("pick")
            today = timezone.localdate()
            ConsultantVisit.objects.filter(pk__in=ids, paid=False).update(paid=True, paid_date=today)
            messages.success(request, f"{len(ids)} visit fees marked paid.")
        return redirect("visitfee_list")


class VisitFeeCSVView(RoleRequiredMixin, View):
    allowed_roles = PAYROLL_ROLES + ["auditor"]

    def get(self, request):
        month = request.GET.get("month", timezone.localdate().strftime("%Y-%m"))
        m = timezone.datetime.strptime(month, "%Y-%m").date()
        qs = ConsultantVisit.objects.filter(date__year=m.year, date__month=m.month).select_related("employee")
        header = ["Code", "Consultant", "Date", "Visits", "Rate", "Amount", "Paid"]
        rows = [[v.employee.employee_code, v.employee.name_en, v.date, v.visits,
                 v.rate, v.amount, "Yes" if v.paid else "No"] for v in qs]
        return csv_download(f"visiting_fees_{month}.csv", header, rows)


taxslab_cfg = CrudConfig(
    model=TaxSlab, url_base="taxslab", title="Tax Slabs", singular="Tax Slab",
    columns=(("fiscal_label", "Fiscal year"), ("from_amount", "From"),
             ("to_amount", "To"), ("rate_pct", "Rate %")),
    fields=("fiscal_label", "from_amount", "to_amount", "rate_pct"),
    search_fields=("fiscal_label",), roles=["superadmin", "payroll", "hr_manager"])


urlpatterns = [
    path("runs/", RunListView.as_view(), name="payroll_runs"),
    path("runs/<int:pk>/", RunDetailView.as_view(), name="payroll_run"),
    path("runs/<int:pk>/sheet.csv", SalarySheetCSVView.as_view(), name="payroll_sheet_csv"),
    path("runs/<int:pk>/file/<str:method>/", PaymentFileView.as_view(), name="payroll_file"),
    path("payslip/<int:pk>/", PayslipView.as_view(), name="payslip"),
    path("structures/", StructureListView.as_view(), name="structure_list"),
    path("structures/add/", StructureEditView.as_view(), name="structure_add"),
    path("structures/<int:emp_pk>/", StructureEditView.as_view(), name="structure_edit_emp"),
    path("visitfees/", VisitFeeListView.as_view(), name="visitfee_list"),
    path("visitfees.csv", VisitFeeCSVView.as_view(), name="visitfee_csv"),
]
