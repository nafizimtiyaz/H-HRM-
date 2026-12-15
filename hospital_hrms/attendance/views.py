"""Attendance screens: exceptions-first daily board, records with filters,
manual entry, corrections inbox, punch API for biometric devices and a
CSV importer for fingerprint device exports."""
import csv
from datetime import datetime, timedelta

from django.urls import path
from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.views.generic import View

from attendance.models import AttendanceRecord, CorrectionRequest, PunchLog
from common.access import RoleRequiredMixin, scoped_employees
from common.context import get_lang
from common.translations import translate
from common.utils import audit, csv_download
from employees.models import Employee
from organization.models import Department, PolicySetting, Shift

MANAGER_ROLES = ["superadmin", "hr_manager", "hr_officer", "dept_head"]


class AttendanceBoardView(RoleRequiredMixin, View):
    """Roster vs attendance for one day. The manager sees problems first:
    planned duty with no attendance shows red, late shows amber (Module 7)."""
    allowed_roles = MANAGER_ROLES + ["management", "auditor"]
    template_name = "attendance/board.html"

    def get(self, request):
        d = timezone.localdate()
        if request.GET.get("date"):
            try:
                d = datetime.strptime(request.GET["date"], "%Y-%m-%d").date()
            except ValueError:
                pass
        department = None
        if request.GET.get("department"):
            department = Department.objects.filter(pk=request.GET["department"]).first()
        employees = scoped_employees(request.user, Employee)
        if department:
            employees = employees.filter(department=department)
        employees = employees.filter(
            status__in=["active", "on_leave", "probation"]).order_by("employee_code")
        duties = {}
        from roster.models import DutyAssignment
        for duty in DutyAssignment.objects.filter(date=d).select_related("shift"):
            duties[duty.employee_id] = duty
        records = {}
        for rec in AttendanceRecord.objects.filter(date=d).select_related("shift"):
            records.setdefault(rec.employee_id, []).append(rec)
        holidays = set()
        from organization.models import Holiday
        holidays.add(d)
        is_holiday = Holiday.objects.filter(date=d).exists()
        # weekend detection per department
        weekend_ids = {dep.id for dep in Department.objects.all() if d.weekday() in dep.weekend_list}
        rows = []
        summary = {"present": 0, "late": 0, "absent": 0, "leave": 0, "missing": 0, "off": 0}
        for emp in employees:
            duty = duties.get(emp.id)
            recs = records.get(emp.id, [])
            rec = recs[0] if recs else None
            state = "missing"
            if emp.status in ("resigned", "terminated", "suspended"):
                state = "off"
            elif rec:
                state = rec.status
            elif not duty:
                emp_weekend = emp.department_id in weekend_ids
                if is_holiday:
                    state = "holiday"
                elif emp_weekend:
                    state = "weekend"
                else:
                    # no duty planned, no attendance -> not a problem
                    state = "off"
            elif duty:
                state = "absent"  # planned but nothing recorded
            if state == "present":
                summary["present"] += 1
            elif state == "late":
                summary["late"] += 1
            elif state == "absent":
                summary["absent"] += 1
            elif state == "leave":
                summary["leave"] += 1
            elif state == "missing":
                summary["missing"] += 1
            elif state == "off":
                summary["off"] += 1
            rows.append({"emp": emp, "duty": duty, "rec": rec, "state": state})
        return render(request, self.template_name, {
            "date": d, "today": timezone.localdate(), "rows": rows, "summary": summary,
            "departments": Department.objects.all(), "department": department,
            "prev": d - timedelta(days=1), "next": d + timedelta(days=1),
        })


class AttendanceListView(RoleRequiredMixin, View):
    allowed_roles = ["superadmin", "hr_manager", "hr_officer", "auditor", "payroll"]
    template_name = "attendance/list.html"

    def get(self, request):
        qs = AttendanceRecord.objects.select_related("employee", "shift")
        from_d = request.GET.get("from", "")
        to_d = request.GET.get("to", "")
        if from_d:
            qs = qs.filter(date__gte=from_d)
        if to_d:
            qs = qs.filter(date__lte=to_d)
        q = request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(employee__name_en__icontains=q)
                           | Q(employee__employee_code__icontains=q))
        status = request.GET.get("status", "")
        if status:
            qs = qs.filter(status=status)
        page = Paginator(qs.order_by("-date"), 30).get_page(request.GET.get("page"))
        return render(request, self.template_name, {
            "page": page, "statuses": AttendanceRecord.STATUS,
            "f_from": from_d, "f_to": to_d, "f_status": status, "q": q})


class AttendanceForm(forms.ModelForm):
    class Meta:
        model = AttendanceRecord
        fields = ("employee", "date", "shift", "check_in", "check_out", "status", "note")
        widgets = {"date": forms.DateInput(attrs={"type": "date"}),
                   "check_in": forms.DateTimeInput(attrs={"type": "datetime-local"}),
                   "check_out": forms.DateTimeInput(attrs={"type": "datetime-local"})}


class AttendanceEditView(RoleRequiredMixin, View):
    """Manual entry / correction with a reason (kept in audit log)."""
    allowed_roles = ["superadmin", "hr_manager", "hr_officer"]
    template_name = "attendance/form.html"

    def get(self, request, pk=None):
        obj = get_object_or_404(AttendanceRecord, pk=pk) if pk else None
        return render(request, self.template_name, {"form": AttendanceForm(instance=obj), "obj": obj})

    def post(self, request, pk=None):
        obj = get_object_or_404(AttendanceRecord, pk=pk) if pk else None
        form = AttendanceForm(request.POST, instance=obj)
        if form.is_valid():
            rec = form.save(commit=False)
            rec.source = "manual"
            rec.evaluate(PolicySetting.load())
            audit("attendance_manual", request, rec, request.POST.get("note", ""))
            messages.success(request, translate("Attendance saved.", get_lang(request)))
            return redirect("attendance_list")
        return render(request, self.template_name, {"form": form, "obj": obj})


class CorrectionListView(RoleRequiredMixin, View):
    allowed_roles = MANAGER_ROLES + ["employee"]
    template_name = "attendance/corrections.html"

    def get(self, request):
        emp = getattr(request.user, "employee", None)
        mine = CorrectionRequest.objects.filter(employee=emp) if emp else CorrectionRequest.objects.none()
        inbox = CorrectionRequest.objects.exclude(employee=emp)
        if request.user.role == "dept_head" and request.user.department_id:
            inbox = inbox.filter(employee__department_id=request.user.department_id)
        elif request.user.role not in MANAGER_ROLES:
            inbox = CorrectionRequest.objects.none()
        return render(request, self.template_name, {
            "mine": mine[:15], "inbox": inbox.filter(status="pending"),
            "history": inbox.exclude(status="pending")[:15],
            "shifts": Shift.objects.all()})

    def post(self, request):
        emp = getattr(request.user, "employee", None)
        action = request.POST.get("action", "request")
        if action == "request":
            if not emp:
                messages.error(request, "Your login has no employee profile.")
                return redirect("correction_list")
            cr = CorrectionRequest.objects.create(
                employee=emp, date=request.POST.get("date"),
                shift_id=request.POST.get("shift") or None,
                check_in=request.POST.get("check_in") or None,
                check_out=request.POST.get("check_out") or None,
                reason=request.POST.get("reason", "missed punch"),
                requested_by=request.user)
            messages.success(request, translate("Correction request sent.", get_lang(request)))
        elif action in ("approve", "reject") and request.user.role in MANAGER_ROLES:
            cr = get_object_or_404(CorrectionRequest, pk=request.POST.get("cr"))
            if action == "approve":
                cr.status = "approved"
                cr.apply()
                messages.success(request, translate("Correction applied.", get_lang(request)))
            else:
                cr.status = "rejected"
                messages.success(request, translate("Correction rejected.", get_lang(request)))
            cr.decided_by = request.user
            cr.decided_at = timezone.now()
            cr.save()
            audit("correction_" + action, request, cr)
        return redirect("correction_list")


@csrf_exempt
@require_POST
def punch_api(request):
    """POST endpoint for biometric devices / mobile app:
    POST employee_code, timestamp=ISO, source, device_id, location."""
    code = request.POST.get("employee_code", "").strip()
    emp = Employee.objects.filter(employee_code=code, status="active").first()
    if not emp:
        return JsonResponse({"ok": False, "error": "unknown employee_code"}, status=404)
    ts_raw = request.POST.get("timestamp", "")
    try:
        ts = datetime.fromisoformat(ts_raw) if ts_raw else timezone.now()
    except ValueError:
        ts = timezone.now()
    PunchLog.objects.create(
        employee=emp, timestamp=ts,
        source=request.POST.get("source", "biometric"),
        device_id=request.POST.get("device_id", ""),
        location=request.POST.get("location", "")[:200])
    # pick the planned shift that covers the punch time
    duty_shift = None
    from roster.models import DutyAssignment
    duty = DutyAssignment.objects.filter(employee=emp, date=ts.date()).select_related("shift").first()
    if duty:
        duty_shift = duty.shift
    AttendanceRecord.from_punch(emp, ts, shift=duty_shift, source="biometric")
    return JsonResponse({"ok": True, "employee": emp.employee_code, "shift": duty_shift.code if duty_shift else None})


class BiometricImportView(RoleRequiredMixin, View):
    """Import a CSV from the device vendor: columns employee_code,timestamp."""
    allowed_roles = ["superadmin", "hr_manager", "hr_officer"]
    template_name = "attendance/import.html"

    def get(self, request):
        return render(request, self.template_name, {})

    def post(self, request):
        f = request.FILES.get("file")
        if not f:
            messages.error(request, "Choose a CSV file.")
            return redirect("attendance_import")
        made = 0
        try:
            for row in csv.DictReader(f.read().decode("utf-8-sig").splitlines()):
                code = (row.get("employee_code") or row.get("code") or "").strip()
                emp = Employee.objects.filter(employee_code=code).first()
                if not emp:
                    continue
                ts_raw = (row.get("timestamp") or row.get("time") or "").strip()
                try:
                    ts = datetime.fromisoformat(ts_raw)
                except ValueError:
                    try:
                        ts = datetime.strptime(ts_raw, "%Y-%m-%d %H:%M:%S")
                    except ValueError:
                        continue
                PunchLog.objects.create(employee=emp, timestamp=ts)
                duty_shift = None
                from roster.models import DutyAssignment
                duty = DutyAssignment.objects.filter(
                    employee=emp, date=ts.date()).select_related("shift").first()
                if duty:
                    duty_shift = duty.shift
                AttendanceRecord.from_punch(emp, ts, shift=duty_shift)
                made += 1
        except UnicodeDecodeError:
            messages.error(request, "Save the CSV as UTF-8 and try again.")
            return redirect("attendance_import")
        messages.success(request, f"Imported {made} punches.")
        return redirect("attendance_board")


urlpatterns = [
    path("board/", AttendanceBoardView.as_view(), name="attendance_board"),
    path("records/", AttendanceListView.as_view(), name="attendance_list"),
    path("records/add/", AttendanceEditView.as_view(), name="attendance_add"),
    path("records/<int:pk>/", AttendanceEditView.as_view(), name="attendance_edit"),
    path("corrections/", CorrectionListView.as_view(), name="correction_list"),
    path("import/", BiometricImportView.as_view(), name="attendance_import"),
    path("api/punch/", punch_api, name="punch_api"),
]
