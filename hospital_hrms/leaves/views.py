"""Leave screens: apply (4 fields), one-tap approvals, calendar, balances."""
from datetime import date, timedelta

from django.urls import path
from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import View

from common.access import RoleRequiredMixin, get_employee_or_404, scoped_employees
from common.context import get_lang
from common.crud import CrudConfig, crud_urls
from common.translations import translate
from common.utils import audit
from employees.models import Employee
from leaves.models import LeaveApplication, LeaveBalance, LeaveType
from organization.models import Department

MANAGER_ROLES = ["superadmin", "hr_manager", "hr_officer", "dept_head"]


class LeaveTypeCrud(CrudConfig):
    model = LeaveType  # (subclass carries the config via class attrs)
    url_base = "leavetype"
    title = "Leave Types"
    singular = "Leave Type"
    columns = (("name", "Name"), ("name_bn", "Name (Bangla)"), ("code", "Code"),
               ("default_days", "Default days"), ("paid", "Paid"), ("requires_document", "Document needed"))
    fields = ("name", "name_bn", "code", "default_days", "paid",
              "requires_document", "half_day_allowed", "applicable_to")
    search_fields = ("name", "code")
    roles = ["superadmin", "hr_manager"]


INPUT_CLS = ("w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm "
             "focus:border-teal-500 focus:outline-none focus:ring-2 focus:ring-teal-100")


class ApplyForm(forms.Form):
    leave_type = forms.ModelChoiceField(queryset=LeaveType.objects.none(), label="Leave Type")
    from_date = forms.DateField(label="From", widget=forms.DateInput(attrs={"type": "date", "class": INPUT_CLS}))
    to_date = forms.DateField(label="To", widget=forms.DateInput(attrs={"type": "date", "class": INPUT_CLS}))
    reason = forms.CharField(label="Reason", max_length=300)
    document = forms.FileField(label="Attach document (medical certificate)", required=False)

    def __init__(self, employee, *args, **kwargs):
        super().__init__(*args, **kwargs)
        types = [lt for lt in LeaveType.objects.all() if lt.applies_to(employee.employment_type)]
        self.fields["leave_type"].queryset = LeaveType.objects.filter(
            pk__in=[lt.pk for lt in types] or [lt.pk for lt in LeaveType.objects.all()])
        for name in ("leave_type", "reason", "document"):
            widget = self.fields[name].widget
            widget.attrs["class"] = (widget.attrs.get("class", "") + " " + INPUT_CLS).strip()


class LeaveApplyView(View):
    """The form has only 4 fields; balance shows before submit (rule: easy)."""
    template_name = "leaves/apply.html"

    def get(self, request):
        emp = getattr(request.user, "employee", None)
        if not emp:
            messages.error(request, "Your login is not linked to an employee profile.")
            return redirect("dashboard")
        balances = LeaveBalance.objects.filter(employee=emp, year=timezone.localdate().year).select_related("leave_type")
        return render(request, self.template_name, {
            "form": ApplyForm(emp), "emp": emp, "balances": balances,
            "today": timezone.localdate()})

    def post(self, request):
        emp = get_employee_or_404(request.user, Employee)
        form = ApplyForm(emp, request.POST, request.FILES)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form, "emp": emp, "balances": LeaveBalance.objects.none(), "today": timezone.localdate()})
        lt = form.cleaned_data["leave_type"]
        from_d = form.cleaned_data["from_date"]
        to_d = form.cleaned_data["to_date"]
        if to_d < from_d:
            messages.error(request, translate("The end date is before the start date.", get_lang(request)))
            return redirect("leave_apply")
        days = (to_d - from_d).days + 1
        balance = LeaveBalance.allocate_for(emp, lt)
        remaining = balance.remaining
        warning = ""
        if days > remaining:
            if lt.code in ("unpaid", "study", "hajj", "comp_off"):
                warning = translate(
                    f"Your {lt.name} balance is {remaining:.1f} day(s). HR will decide this request specially.",
                    get_lang(request))
            else:
                messages.error(request, translate(
                    f"Not enough balance: you have {remaining:.1f} day(s) of {lt.name}, you asked {days}.",
                    get_lang(request)))
                return redirect("leave_apply")
        # warn if the department will be short that day (rule 7)
        same_day = LeaveApplication.objects.filter(
            status__in=["pending", "head_approved", "approved"],
            employee__department=emp.department,
            from_date__lte=to_d, to_date__gte=from_d).count()
        if same_day >= 2:
            warning = translate(
                f"Careful: {same_day} colleagues already have leave overlapping these dates.",
                get_lang(request))
        app = LeaveApplication.objects.create(
            employee=emp, leave_type=lt, from_date=from_d, to_date=to_d,
            reason=form.cleaned_data["reason"], document=form.cleaned_data.get("document"))
        if warning:
            messages.warning(request, warning)
        messages.success(request, translate(
            "Leave application sent. You will see the result in My Leave.", get_lang(request)))
        audit("leave_apply", request, app)
        return redirect("leave_my")


class LeaveMyView(View):
    """Employee view: balance + history always visible (Module 8)."""
    template_name = "leaves/my.html"

    def get(self, request):
        emp = getattr(request.user, "employee", None)
        if not emp:
            return render(request, self.template_name, {"balances": [], "apps": []})
        year = timezone.localdate().year
        balances = LeaveBalance.objects.filter(employee=emp, year=year).select_related("leave_type")
        apps = emp.leave_apps.all()[:20]
        return render(request, self.template_name, {"balances": balances, "apps": apps, "emp": emp})


class LeaveListView(RoleRequiredMixin, View):
    """Approvals inbox: one list, one-tap approve/reject with reason."""
    allowed_roles = MANAGER_ROLES + ["payroll", "management", "auditor"]
    template_name = "leaves/list.html"

    def get(self, request):
        qs = LeaveApplication.objects.select_related(
            "employee", "employee__department", "leave_type")
        if request.user.role == "dept_head" and request.user.department_id:
            qs = qs.filter(employee__department_id=request.user.department_id)
        status = request.GET.get("status", "pending")
        if status:
            qs = qs.filter(status=status)
        page = Paginator(qs, 25).get_page(request.GET.get("page"))
        return render(request, self.template_name, {
            "page": page, "status": status, "statuses": LeaveApplication.STATUS})

    def post(self, request, pk, decision):
        app = get_object_or_404(LeaveApplication, pk=pk)
        note = request.POST.get("note", "")
        is_head = request.user.role == "dept_head"
        if decision == "approve":
            if is_head and app.status == "pending":
                app.approve_head(request.user, note)
                messages.success(request, translate(
                    "Approved by department head. HR gives the final approval.", get_lang(request)))
            elif request.user.role in ("superadmin", "hr_manager", "hr_officer"):
                if app.status == "pending":
                    app.approve_head(request.user, note)
                app.approve_hr(request.user, note)
                messages.success(request, translate(
                    "Leave approved. Balance and attendance updated.", get_lang(request)))
            else:
                messages.error(request, "You cannot approve this request.")
        else:
            app.status = "rejected"
            if is_head:
                app.head_by = request.user
                app.head_at = timezone.now()
                app.head_note = note[:200]
            else:
                app.hr_by = request.user
                app.hr_at = timezone.now()
                app.hr_note = note[:200]
            app.save()
            messages.success(request, translate("Leave rejected.", get_lang(request)))
        audit("leave_" + decision, request, app, note)
        return redirect("leave_list")


class LeaveDecideView(RoleRequiredMixin, View):
    allowed_roles = MANAGER_ROLES

    def post(self, request, pk, decision):
        return LeaveListView().post(request, pk, decision)


class LeaveCalendarView(RoleRequiredMixin, View):
    allowed_roles = MANAGER_ROLES + ["management"]
    template_name = "leaves/calendar.html"

    def get(self, request):
        today = timezone.localdate()
        month = today.replace(day=1)
        if request.GET.get("month"):
            try:
                month = date.fromisoformat(request.GET["month"] + "-01")
            except ValueError:
                pass
        department = None
        if request.GET.get("department"):
            department = Department.objects.filter(pk=request.GET["department"]).first()
        apps = LeaveApplication.objects.filter(
            status__in=["pending", "head_approved", "approved"],
            from_date__lte=month + timedelta(days=31),
            to_date__gte=month).select_related("employee", "leave_type")
        if department:
            apps = apps.filter(employee__department=department)
        days = [month + timedelta(days=i) for i in range(31) if (month + timedelta(days=i)).month == month.month]
        return render(request, self.template_name, {
            "month": month, "days": days, "apps": apps,
            "prev_month": (month - timedelta(days=1)).replace(day=1),
            "next_month": (month + timedelta(days=31)).replace(day=1),
            "departments": Department.objects.all(), "department": department,
        })


class OpenYearView(RoleRequiredMixin, View):
    """HR opens a new leave year: allocates balances, carries leftover days."""
    allowed_roles = ["superadmin", "hr_manager"]

    def post(self, request):
        year = int(request.POST.get("year", timezone.localdate().year + 1))
        policy = None
        from organization.models import PolicySetting
        policy = PolicySetting.load()
        made = 0
        for emp in Employee.objects.filter(status__in=["active", "on_leave", "probation"]):
            for lt in LeaveType.objects.all():
                if not lt.applies_to(emp.employment_type):
                    continue
                bal = LeaveBalance.allocate_for(emp, lt, year)
                prev = LeaveBalance.objects.filter(
                    employee=emp, leave_type=lt, year=year - 1).first()
                if prev:
                    leftover = max(0.0, prev.remaining)
                    carry = min(leftover, float(policy.max_carry_forward) if lt.code == "annual" else 0)
                    bal.carried_forward = carry
                bal.save()
                made += 1
        audit("leave_open_year", request, None, f"year {year}, {made} balances")
        messages.success(request, translate(
            f"Leave year {year} opened. {made} balances are ready.", get_lang(request)))
        return redirect("leavetype_list")


urlpatterns = [
    path("apply/", LeaveApplyView.as_view(), name="leave_apply"),
    path("my/", LeaveMyView.as_view(), name="leave_my"),
    path("", LeaveListView.as_view(), name="leave_list"),
    path("calendar/", LeaveCalendarView.as_view(), name="leave_calendar"),
    path("open-year/", OpenYearView.as_view(), name="leave_open_year"),
    path("<int:pk>/<str:decision>/", LeaveDecideView.as_view(), name="leave_decide"),
]
