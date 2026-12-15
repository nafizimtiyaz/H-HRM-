"""Roster screens: weekly grid with paint mode, copy week, publish,
safety warnings, double/triple duty entry, and swap workflow."""
from datetime import timedelta

from django.urls import path
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import View

from common.access import RoleRequiredMixin, scoped_employees
from common.context import get_lang
from common.constants import WEEK_DAYS_SAT_FIRST
from common.translations import translate
from common.utils import audit, saturday_of_week
from employees.models import Employee
from organization.models import Department, PolicySetting, Shift
from roster.models import DutyAssignment, SwapRequest

MANAGER_ROLES = ["superadmin", "hr_manager", "hr_officer", "dept_head"]


def _week_days(start_date):
    return [start_date + timedelta(days=i) for i in range(7)]


def _week_issues(department, days):
    """Configurable safety checks (Section 5, Module 6) - warnings only."""
    issues = []
    policy = PolicySetting.load()
    emp_ids = list(DutyAssignment.objects.filter(date__in=days)
                   .values_list("employee_id", flat=True))
    # 1) approved leave clashes with planned duty
    from leaves.models import LeaveApplication
    clashes = LeaveApplication.objects.filter(
        status="approved", employee_id__in=set(emp_ids),
        from_date__lte=max(days), to_date__gte=min(days))
    for lv in clashes:
        for d in days:
            if lv.from_date <= d <= lv.to_date and DutyAssignment.objects.filter(
                    employee=lv.employee, date=d).exists():
                issues.append(f"{lv.employee.display_name}: duty on {d:%d %b} but leave is approved")
    # 2) more than max shifts in one day / consecutive duty
    for d in days:
        counts = (DutyAssignment.objects.filter(date=d).values("employee")
                  .order_by("employee"))
        from django.db.models import Count
        for row in DutyAssignment.objects.filter(date=d).values(
                "employee", "employee__name_en").annotate(c=Count("id")).filter(c__gt=2):
            issues.append(f"{row['employee__name_en']}: {row['c']} shifts on {d:%d %b}")
    # 3) consecutive duty beyond policy
    window_start = min(days) - timedelta(days=policy.max_consecutive_duty)
    for row in (DutyAssignment.objects.filter(
            date__gte=window_start, date__lte=max(days))
            .values("employee", "employee__name_en").annotate(c=Count("date", distinct=True))
            .filter(c__gt=policy.max_consecutive_duty)):
        issues.append(
            f"{row['employee__name_en']}: {row['c']} duty days in a row (policy max {policy.max_consecutive_duty})")
    return issues[:12]


class RosterWeekView(RoleRequiredMixin, View):
    allowed_roles = MANAGER_ROLES + ["employee", "payroll", "management", "auditor"]
    template_name = "roster/week.html"

    def _context(self, request):
        start = saturday_of_week(timezone.localdate())
        if request.GET.get("date"):
            try:
                start = saturday_of_week(timezone.datetime.strptime(
                    request.GET["date"], "%Y-%m-%d").date())
            except ValueError:
                pass
        days = _week_days(start)
        department = None
        if request.GET.get("department"):
            department = Department.objects.filter(pk=request.GET["department"]).first()
        employees = scoped_employees(request.user, Employee)
        if department:
            employees = employees.filter(department=department)
        employees = employees.select_related("department", "designation").order_by(
            "department__name", "employee_code")
        return start, days, department, employees

    def get(self, request):
        start, days, department, employees = self._context(request)
        duties = DutyAssignment.objects.filter(date__in=days).select_related("shift", "employee")
        grid = {}
        for duty in duties:
            grid.setdefault((duty.employee_id, duty.date), []).append(duty.shift)
        shifts = list(Shift.objects.all().order_by("start_time"))
        coverage = {shift.id: [0] * 7 for shift in shifts}
        for (emp_id, d), sh_list in grid.items():
            for shift in sh_list:
                if shift.id in coverage:
                    coverage[shift.id][days.index(d)] += 1
        coverage_rows = []
        for shift in shifts:
            coverage_rows.append({"shift": shift, "counts": coverage.get(shift.id, [0] * 7)})
        issues = _week_issues(department, days) if request.user.role in MANAGER_ROLES else []
        all_published = duties.exists() and not duties.filter(published=False).exists()
        return render(request, self.template_name, {
            "days": days, "start": start, "prev_week": start - timedelta(days=7),
            "next_week": start + timedelta(days=7), "today": timezone.localdate(),
            "employees": employees, "grid": grid, "shifts": shifts,
            "coverage": coverage, "coverage_rows": coverage_rows, "issues": issues,
            "paint": request.GET.get("paint"),
            "paint_shift": Shift.objects.filter(pk=request.GET.get("paint")).first(),
            "department": department,
            "departments": Department.objects.all(),
            "can_manage": request.user.role in MANAGER_ROLES,
            "all_published": all_published,
            "qs": request.GET.get("department", ""),
        })

    def post(self, request):
        start, days, department, employees = self._context(request)
        if request.user.role not in MANAGER_ROLES:
            messages.error(request, "Only managers can change the roster.")
            return redirect(request.get_full_path())
        action = request.POST.get("action", "toggle")
        back = request.get_full_path()
        if action == "toggle":
            emp_id, date_s, shift_id = request.POST["cell"].split(":")
            emp = employees.filter(pk=emp_id).first()
            shift = Shift.objects.filter(pk=shift_id).first()
            if emp and shift:
                existing = DutyAssignment.objects.filter(employee=emp, date=date_s, shift=shift).first()
                if existing:
                    existing.delete()
                    audit("roster_remove", request, emp, f"{date_s} {shift.code}")
                else:
                    DutyAssignment.objects.create(
                        employee=emp, date=date_s, shift=shift, created_by=request.user)
                    audit("roster_add", request, emp, f"{date_s} {shift.code}")
                    # rule 7: plain message when leave clashes
                    from leaves.models import LeaveApplication
                    if LeaveApplication.objects.filter(
                            employee=emp, status="approved",
                            from_date__lte=date_s, to_date__gte=date_s).exists():
                        messages.warning(request, translate(
                            f"Warning: {emp.display_name} has approved leave on {date_s}.",
                            get_lang(request)))
        elif action == "copy_last":
            prev_start = start - timedelta(days=7)
            prev = DutyAssignment.objects.filter(date__gte=prev_start, date__lt=start)
            copied = 0
            for duty in prev:
                new_date = duty.date + timedelta(days=7)
                if not DutyAssignment.objects.filter(
                        employee=duty.employee, date=new_date, shift=duty.shift).exists():
                    DutyAssignment.objects.create(
                        employee=duty.employee, date=new_date, shift=duty.shift,
                        created_by=request.user)
                    copied += 1
            audit("roster_copy", request, department, f"{copied} duties")
            messages.success(request, translate(
                f"Copied {copied} duties from last week. Check and publish.",
                get_lang(request)))
        elif action == "publish":
            week_duties = DutyAssignment.objects.filter(
                date__gte=start, date__lt=start + timedelta(days=7))
            if department:
                week_duties = week_duties.filter(employee__department=department)
            now = timezone.now()
            per_emp = {}
            for duty in week_duties:
                duty.published = True
                duty.published_at = now
                duty.save(update_fields=["published", "published_at"])
                per_emp.setdefault(duty.employee, []).append(duty)
            from comms.models import Notification
            for emp, dl in per_emp.items():
                lines = "; ".join(f"{d.date:%a %d %b} {d.shift.name}" for d in dl)
                if getattr(emp, "user_account", None):
                    Notification.objects.create(
                        recipient=emp.user_account,
                        verb="roster", message=f"Your duties: {lines}", url="/roster/")
            audit("roster_publish", request, department, f"{len(per_emp)} staff")
            messages.success(request, translate(
                f"Roster published. {len(per_emp)} staff were notified.", get_lang(request)))
        elif action == "add_extra":
            # Double / triple duty: one popup, one save (test table, Section 11)
            emp = employees.filter(pk=request.POST.get("employee")).first()
            shift = Shift.objects.filter(pk=request.POST.get("shift")).first()
            d = request.POST.get("extra_date")
            if emp and shift and d:
                try:
                    DutyAssignment.objects.create(
                        employee=emp, date=d, shift=shift, created_by=request.user)
                    messages.success(request, translate("Extra shift added.", get_lang(request)))
                except Exception:
                    messages.error(request, translate(
                        "That shift already exists for this person on this day.",
                        get_lang(request)))
        elif action == "add_days":
            # 2-7 consecutive days in ONE action
            emp = employees.filter(pk=request.POST.get("employee")).first()
            shift = Shift.objects.filter(pk=request.POST.get("shift")).first()
            from_d = request.POST.get("from_date")
            to_d = request.POST.get("to_date")
            if emp and shift and from_d and to_d:
                d = timezone.datetime.strptime(from_d, "%Y-%m-%d").date()
                end = timezone.datetime.strptime(to_d, "%Y-%m-%d").date()
                made = 0
                while d <= end and made < 31:
                    obj, created = DutyAssignment.objects.get_or_create(
                        employee=emp, date=d, shift=shift,
                        defaults={"created_by": request.user})
                    made += 1 if created else 0
                    d += timedelta(days=1)
                messages.success(request, translate(
                    f"{made} days of {shift.name} duty added for {emp.display_name}.",
                    get_lang(request)))
        keep = []
        if department:
            keep.append(f"department={department.pk}")
        if request.POST.get("paint"):
            keep.append(f"paint={request.POST['paint']}")
        url = "/roster/?date=" + str(start)
        if keep:
            url += "&" + "&".join(keep)
        return redirect(url)


class MyDutyView(RoleRequiredMixin, View):
    """Employee home: this week and next week duty."""
    template_name = "roster/my_duty.html"

    def get(self, request):
        emp = getattr(request.user, "employee", None)
        if not emp:
            return render(request, "roster/my_duty.html", {"weeks": []})
        this_sat = saturday_of_week(timezone.localdate())
        weeks = []
        for wstart in (this_sat, this_sat + timedelta(days=7)):
            days = _week_days(wstart)
            duties = emp.duties.filter(date__in=days).select_related("shift").order_by("date")
            weeks.append({"start": wstart, "days": days, "duties": {d.date: d for d in duties}})
        return render(request, self.template_name, {"weeks": weeks, "emp": emp})


class SwapListView(RoleRequiredMixin, View):
    allowed_roles = MANAGER_ROLES + ["employee", "payroll", "management", "auditor"]
    template_name = "roster/swaps.html"

    def get(self, request):
        emp = getattr(request.user, "employee", None)
        mine = SwapRequest.objects.filter(
            Q(requester=emp) | Q(to_employee=emp)) if emp else SwapRequest.objects.none()
        inbox = SwapRequest.objects.filter(status="pending", to_employee=emp) if emp else SwapRequest.objects.none()
        to_decide = SwapRequest.objects.none()
        if request.user.role in MANAGER_ROLES:
            to_decide = SwapRequest.objects.filter(status="pending")
        my_duties, colleagues = [], Employee.objects.none()
        if emp:
            from datetime import timedelta
            today = timezone.localdate()
            my_duties = emp.duties.filter(
                date__gte=today, date__lte=today + timedelta(days=14),
                published=True).select_related("shift")[:30]
            if emp.department_id:
                colleagues = Employee.objects.filter(
                    department_id=emp.department_id,
                    status__in=["active", "probation"]).exclude(pk=emp.pk)
        return render(request, self.template_name, {
            "emp": emp, "my_duties": my_duties, "colleagues": colleagues,
            "mine": mine[:20], "inbox": inbox, "to_decide": to_decide[:30]})

    def post(self, request):
        emp = getattr(request.user, "employee", None)
        action = request.POST.get("action")
        if action == "request" and emp:
            duty = DutyAssignment.objects.filter(
                pk=request.POST.get("assignment"), employee=emp).first()
            target = None
            if request.POST.get("to_employee"):
                target = Employee.objects.filter(
                    pk=request.POST["to_employee"]).first()
            if duty:
                SwapRequest.objects.create(
                    requester=emp, assignment=duty, to_employee=target,
                    reason=request.POST.get("reason", ""))
                # notify the manager of the department
                messages.success(request, translate(
                    "Swap request sent to your manager.", get_lang(request)))
        elif action in ("approve", "reject") and request.user.role in MANAGER_ROLES:
            swap = get_object_or_404(SwapRequest, pk=request.POST.get("swap"))
            if action == "approve":
                if swap.approve(request.user):
                    messages.success(request, translate("Swap approved. Duty moved.", get_lang(request)))
                else:
                    messages.error(request, translate(
                        swap.decided_note or "Could not move the duty.", get_lang(request)))
            else:
                swap.status = "rejected"
                swap.decided_by = request.user
                swap.decided_at = timezone.now()
                swap.save()
                messages.success(request, translate("Swap rejected.", get_lang(request)))
            audit("swap_" + action, request, swap)
        return redirect("swap_list")


urlpatterns = [
    path("", RosterWeekView.as_view(), name="roster_week"),
    path("my/", MyDutyView.as_view(), name="self_duty"),
    path("swaps/", SwapListView.as_view(), name="swap_list"),
]
