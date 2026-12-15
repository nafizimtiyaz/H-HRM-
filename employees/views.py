"""Employee screens: searchable list, 360° profile with tabs, add/edit,
CSV import, licence expiry board, documents/nominees/history, and
employee-initiated change requests."""
import csv
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.views.generic import View

from common.access import RoleRequiredMixin, scoped_employees
from common.constants import (
    EMPLOYMENT_TYPES, EMPLOYEE_STATUS, REGISTRATION_TYPES,
)
from common.context import get_lang
from common.crud import CrudConfig, crud_urls
from common.translations import translate
from common.utils import audit, csv_download, next_employee_code
from employees.models import (
    ChangeRequest, Employee, EmployeeDocument, Licence, Nominee, WorkHistory,
)
from organization.models import Department, PolicySetting

HR_ROLES = ["superadmin", "hr_manager", "hr_officer"]


class EmployeeForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = (
            "name_en", "name_bn", "photo", "dob", "gender", "blood_group", "marital_status",
            "phone", "emergency_name", "emergency_phone", "present_address", "permanent_address",
            "nid", "passport_no", "tin", "department", "designation", "branch",
            "employment_type", "status", "joining_date", "probation_until",
            "confirmation_date", "contract_end_date", "reporting_manager",
            "basic_salary", "salary_method", "bank_name", "bank_account",
            "wallet_number", "visiting_fee_rate", "agency_name", "notes",
        )
        widgets = {
            "dob": forms.DateInput(attrs={"type": "date"}),
            "joining_date": forms.DateInput(attrs={"type": "date"}),
            "probation_until": forms.DateInput(attrs={"type": "date"}),
            "confirmation_date": forms.DateInput(attrs={"type": "date"}),
            "contract_end_date": forms.DateInput(attrs={"type": "date"}),
            "present_address": forms.Textarea(attrs={"rows": 2}),
            "permanent_address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def clean_phone(self):
        return self.cleaned_data.get("phone", "").strip()


class EmployeeListView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES + ["dept_head", "management", "auditor", "payroll"]

    def get(self, request):
        qs = scoped_employees(request.user, Employee)
        q = request.GET.get("q", "").strip()
        if q:
            from django.db.models import Q
            qs = qs.filter(
                Q(name_en__icontains=q) | Q(name_bn__icontains=q)
                | Q(employee_code__icontains=q) | Q(phone__icontains=q)
                | Q(nid__icontains=q))
        dept = request.GET.get("department", "")
        if dept:
            qs = qs.filter(department_id=dept)
        etype = request.GET.get("employment_type", "")
        if etype:
            qs = qs.filter(employment_type=etype)
        status = request.GET.get("status", "")
        if status:
            qs = qs.filter(status=status)
        page = Paginator(qs, 25).get_page(request.GET.get("page"))
        return render(request, "employees/employee_list.html", {
            "page": page, "q": q,
            "departments": Department.objects.all(),
            "emp_types": EMPLOYMENT_TYPES, "statuses": EMPLOYEE_STATUS,
            "f_dept": dept, "f_type": etype, "f_status": status,
            "can_import": request.user.role in HR_ROLES,
        })


class EmployeeDetailView(RoleRequiredMixin, View):
    """One profile page with tabs: Personal, Job, Documents, Pay, History."""
    allowed_roles = HR_ROLES + ["dept_head", "management", "auditor", "payroll"]
    tab_fields = {
        "personal": ("photo", "dob", "gender", "blood_group", "marital_status", "phone",
                     "emergency_name", "emergency_phone", "present_address", "permanent_address",
                     "nid", "passport_no", "tin"),
        "job": ("department", "designation", "branch", "employment_type", "status",
                "joining_date", "probation_until", "confirmation_date", "contract_end_date",
                "reporting_manager", "agency_name"),
        "pay": ("basic_salary", "salary_method", "bank_name", "bank_account",
                "wallet_number", "visiting_fee_rate", "notes"),
    }

    def get(self, request, pk):
        emp = get_object_or_404(Employee, pk=pk)
        # department scoping for dept heads
        if request.user.role == "dept_head" and emp.department_id \
                and request.user.department_id != emp.department_id:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied("You can only see staff of your own department.")
        today = timezone.localdate()
        licences = []
        for lic in emp.licences.all():
            lic.days_left = (lic.expiry_date - today).days if lic.expiry_date else None
            if lic.days_left is not None and lic.days_left < 0:
                lic.state = "expired"
            elif lic.days_left is not None and lic.days_left <= 90:
                lic.state = "soon"
            else:
                lic.state = "ok"
            licences.append(lic)
        try:
            checklist = emp.joining_checklist
        except Exception:
            checklist = None
        checklist_fields = []
        if checklist:
            for field, label in (("documents", "Documents received"), ("medical_check", "Medical check done"),
                                 ("id_card", "ID card issued"), ("uniform", "Uniform issued"),
                                 ("locker", "Locker assigned"), ("login", "System login created"),
                                 ("roster_added", "Added to duty roster")):
                checklist_fields.append((field, getattr(checklist, field), label))
        return render(request, "employees/employee_detail.html", {
            "emp": emp, "licences": licences,
            "tab": request.GET.get("tab", "personal"),
            "tabs": (("personal", "Personal"), ("job", "Job"), ("documents", "Documents"),
                     ("pay", "Pay"), ("history", "History")),
            "today": today,
            "has_expiring": any(l.state == "soon" for l in licences),
            "has_expired": any(l.state == "expired" for l in licences),
            "joining_checklist": checklist, "checklist_fields": checklist_fields,
            "can_edit": request.user.role in HR_ROLES,
            "completeness": emp.profile_completeness(),
        })


class EmployeeEditView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "employees/employee_form.html"

    def _apply_policy_dates(self, emp, creating):
        policy = PolicySetting.load()
        if emp.joining_date and (creating or "joining_date" in self.changed):
            from common.utils import add_months
            if not emp.probation_until:
                emp.probation_until = add_months(emp.joining_date, policy.probation_months)
            if not emp.confirmation_date:
                emp.confirmation_date = emp.probation_until

    def get(self, request, pk=None):
        emp = get_object_or_404(Employee, pk=pk) if pk else None
        self.changed = ()
        form = EmployeeForm(instance=emp)
        return render(request, self.template_name, {"form": form, "obj": emp})

    def post(self, request, pk=None):
        emp = get_object_or_404(Employee, pk=pk) if pk else None
        creating = emp is None
        if creating:
            last = Employee.objects.order_by("-employee_code").values_list("employee_code", flat=True).first()
            emp = Employee(employee_code=next_employee_code(last))
        form = EmployeeForm(request.POST, request.FILES, instance=emp)
        if form.is_valid():
            self.changed = form.changed_data
            obj = form.save(commit=False)
            self._apply_policy_dates(obj, creating)
            obj.save()
            form.save_m2m()
            audit("employee_save", request, obj)
            messages.success(request, translate("Employee saved.", get_lang(request)))
            return redirect("employee_detail", pk=obj.pk)
        return render(request, self.template_name, {"form": form, "obj": emp})


class EmployeeImportView(RoleRequiredMixin, View):
    """Bulk import from Excel/CSV: code, name, department, designation,
    type, joining date, phone, NID, basic salary (Section 10)."""
    allowed_roles = HR_ROLES
    template_name = "employees/import_form.html"

    def get(self, request):
        return render(request, self.template_name, {})

    def post(self, request):
        f = request.FILES.get("file")
        if not f:
            messages.error(request, "Choose a CSV file first.")
            return redirect("employee_import")
        created, errors = 0, []
        try:
            data = f.read().decode("utf-8-sig").splitlines()
            reader = csv.DictReader(data)
            for i, row in enumerate(reader, start=2):
                name = (row.get("name") or row.get("Name") or "").strip()
                if not name:
                    errors.append(f"Row {i}: name is empty")
                    continue
                dept_name = (row.get("department") or "").strip()
                dept = Department.objects.filter(name__iexact=dept_name).first()
                if not dept:
                    errors.append(f"Row {i}: department '{dept_name}' not found")
                    continue
                from organization.models import Designation
                desig = Designation.objects.filter(
                    name__iexact=(row.get("designation") or "").strip()).first()
                etype = (row.get("employment_type") or "permanent").strip().lower()
                if etype not in dict(EMPLOYMENT_TYPES):
                    etype = "permanent"
                jd = (row.get("joining_date") or "").strip()
                try:
                    jd = timezone.localdate() if not jd else timezone.datetime.strptime(jd, "%Y-%m-%d").date()
                except ValueError:
                    jd = timezone.localdate()
                code = (row.get("code") or "").strip() or next_employee_code(
                    Employee.objects.order_by("-employee_code")
                    .values_list("employee_code", flat=True).first())
                basic = (row.get("basic_salary") or "0").strip() or "0"
                try:
                    emp = Employee.objects.create(
                        employee_code=code, name_en=name, name_bn=(row.get("name_bn") or "").strip(),
                        department=dept, designation=desig, employment_type=etype,
                        joining_date=jd, phone=(row.get("phone") or "").strip(),
                        nid=(row.get("nid") or "").strip(), basic_salary=basic)
                    created += 1
                except Exception as exc:
                    errors.append(f"Row {i}: {exc}")
        except UnicodeDecodeError:
            messages.error(request, "The file must be a CSV saved as UTF-8. "
                                    "In Excel: File > Save As > CSV UTF-8.")
            return redirect("employee_import")
        messages.success(request, f"Imported {created} employees."
                         + (f" {len(errors)} problems: " + "; ".join(errors[:5]) if errors else ""))
        return redirect("employee_list")


class EmployeeExportView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES + ["management", "auditor", "payroll"]

    def get(self, request):
        qs = scoped_employees(request.user, Employee)
        header = ["Code", "Name", "Name BN", "Department", "Designation", "Type",
                  "Status", "Joining", "Phone", "NID", "Basic salary"]
        rows = []
        for e in qs:
            rows.append([e.employee_code, e.name_en, e.name_bn,
                         e.department.name if e.department else "",
                         e.designation.name if e.designation else "",
                         e.get_employment_type_display(), e.get_status_display(),
                         e.joining_date or "", e.phone, e.nid, e.basic_salary])
        return csv_download("employees.csv", header, rows)


class LicenceForm(forms.ModelForm):
    class Meta:
        model = Licence
        fields = ("employee", "reg_type", "number", "issue_date", "expiry_date", "specialty", "document")
        widgets = {"issue_date": forms.DateInput(attrs={"type": "date"}),
                   "expiry_date": forms.DateInput(attrs={"type": "date"})}


class LicenceListView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES + ["management", "auditor"]
    template_name = "employees/licence_list.html"

    def get(self, request):
        qs = Licence.objects.select_related("employee")
        bucket = request.GET.get("bucket", "soon")
        today = timezone.localdate()
        if bucket == "expired":
            qs = qs.filter(expiry_date__lt=today)
        elif bucket == "30":
            qs = qs.filter(expiry_date__gte=today, expiry_date__lte=today + timedelta(days=30))
        elif bucket == "90":
            qs = qs.filter(expiry_date__gte=today, expiry_date__lte=today + timedelta(days=90))
        q = request.GET.get("q", "").strip()
        if q:
            from django.db.models import Q
            qs = qs.filter(Q(employee__name_en__icontains=q) | Q(employee__employee_code__icontains=q)
                           | Q(number__icontains=q))
        page = Paginator(qs.order_by("expiry_date"), 25).get_page(request.GET.get("page"))
        for lic in page.object_list:
            lic.days_left = (lic.expiry_date - today).days if lic.expiry_date else None
        counts = {
            "expired": Licence.objects.filter(expiry_date__lt=today).count(),
            "d30": Licence.objects.filter(expiry_date__gte=today, expiry_date__lte=today + timedelta(days=30)).count(),
            "d90": Licence.objects.filter(expiry_date__gte=today, expiry_date__lte=today + timedelta(days=90)).count(),
            "all": Licence.objects.count(),
        }
        return render(request, self.template_name, {
            "page": page, "bucket": bucket, "q": q, "counts": counts,
            "reg_types": REGISTRATION_TYPES,
        })


def licence_crud_save(request, obj, creating):
    # Alert HR when a licence is close to expiry is handled by the board;
    # here we just log the change.
    pass


licence_cfg = CrudConfig(
    model=Licence, url_base="licence", title="Licences", singular="Licence",
    columns=(("employee", "Employee"), ("reg_type", "Type"), ("number", "Number"),
             ("issue_date", "Issue"), ("expiry_date", "Expiry"), ("specialty", "Specialty")),
    fields=("employee", "reg_type", "number", "issue_date", "expiry_date", "specialty", "document"),
    search_fields=("employee__name_en", "employee__employee_code", "number"),
    order=("expiry_date",), roles=HR_ROLES)


class DocumentAddView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "employees/document_form.html"

    def get(self, request, emp_pk):
        emp = get_object_or_404(Employee, pk=emp_pk)
        return render(request, self.template_name, {"emp": emp, "doc_types": EmployeeDocument.DOC_TYPES})

    def post(self, request, emp_pk):
        emp = get_object_or_404(Employee, pk=emp_pk)
        title = request.POST.get("title", "").strip()
        f = request.FILES.get("file")
        if not title or not f:
            messages.error(request, "A title and a file are both required.")
        else:
            EmployeeDocument.objects.create(
                employee=emp, doc_type=request.POST.get("doc_type", "other"),
                title=title, file=f)
            audit("upload", request, emp, f"document {title}")
            messages.success(request, "Document uploaded.")
        return redirect(reverse("employee_detail", args=[emp.pk]) + "?tab=documents")


class DocumentDeleteView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES

    def get(self, request, pk):
        doc = get_object_or_404(EmployeeDocument, pk=pk)
        emp_pk = doc.employee.pk
        doc.file.delete(save=False)
        doc.delete()
        audit("delete", request, doc)
        messages.success(request, "Document removed.")
        return redirect(reverse("employee_detail", args=[emp_pk]) + "?tab=documents")


class NomineeForm(forms.ModelForm):
    class Meta:
        model = Nominee
        fields = ("name", "relation", "phone", "nid", "is_nominee")


class NomineeAddView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "employees/nominee_form.html"

    def get(self, request, emp_pk):
        emp = get_object_or_404(Employee, pk=emp_pk)
        return render(request, self.template_name, {"form": NomineeForm(), "emp": emp})

    def post(self, request, emp_pk):
        emp = get_object_or_404(Employee, pk=emp_pk)
        form = NomineeForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.employee = emp
            obj.save()
            audit("create", request, obj)
            messages.success(request, "Family / nominee saved.")
            return redirect(reverse("employee_detail", args=[emp.pk]) + "?tab=history")
        return render(request, self.template_name, {"form": form, "emp": emp})


class HistoryForm(forms.ModelForm):
    class Meta:
        model = WorkHistory
        fields = ("employer", "role", "from_date", "to_date")
        widgets = {"from_date": forms.DateInput(attrs={"type": "date"}),
                   "to_date": forms.DateInput(attrs={"type": "date"})}


class HistoryAddView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "employees/history_form.html"

    def get(self, request, emp_pk):
        emp = get_object_or_404(Employee, pk=emp_pk)
        return render(request, self.template_name, {"form": HistoryForm(), "emp": emp})

    def post(self, request, emp_pk):
        emp = get_object_or_404(Employee, pk=emp_pk)
        form = HistoryForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.employee = emp
            obj.save()
            audit("create", request, obj)
            messages.success(request, "Work history saved.")
            return redirect(reverse("employee_detail", args=[emp.pk]) + "?tab=history")
        return render(request, self.template_name, {"form": form, "emp": emp})


CHANGE_FIELDS = {
    "phone": ("phone", "Phone"), "present_address": ("present_address", "Present Address"),
    "permanent_address": ("permanent_address", "Permanent Address"),
    "emergency_name": ("emergency_name", "Emergency Contact Name"),
    "emergency_phone": ("emergency_phone", "Emergency Contact Phone"),
    "bank_account": ("bank_account", "Bank Account"), "wallet_number": ("wallet_number", "Wallet Number"),
}


class ChangeRequestView(View):
    """Employee asks HR to fix their own data (Module 16)."""
    template_name = "employees/change_request.html"

    def get(self, request):
        emp = getattr(request.user, "employee", None)
        if not emp:
            messages.error(request, "Your login is not linked to an employee profile.")
            return redirect("dashboard")
        mine = ChangeRequest.objects.filter(employee=emp).order_by("-id")[:20]
        return render(request, self.template_name, {"emp": emp, "mine": mine, "fields": CHANGE_FIELDS})

    def post(self, request):
        emp = getattr(request.user, "employee", None)
        field = request.POST.get("field", "")
        if field not in CHANGE_FIELDS:
            messages.error(request, "Pick a field to change.")
            return redirect("change_request")
        ChangeRequest.objects.create(
            employee=emp, field=field, new_value=request.POST.get("new_value", ""),
            reason=request.POST.get("reason", ""))
        messages.success(request, "Your request went to HR. You will see the result in this list.")
        return redirect("change_request")


class ChangeRequestDecideView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES

    def get(self, request):
        qs = ChangeRequest.objects.filter(status="pending").select_related("employee")
        page = Paginator(qs, 25).get_page(request.GET.get("page"))
        return render(request, "employees/change_requests.html", {"page": page})

    def post(self, request, pk, decision):
        req = get_object_or_404(ChangeRequest, pk=pk)
        if decision == "approve":
            attr = CHANGE_FIELDS.get(req.field, (None,))[0]
            if attr:
                setattr(req.employee, attr, req.new_value)
                req.employee.save()
            req.status = "approved"
        else:
            req.status = "rejected"
        req.decided_at = timezone.now()
        req.decided_by = request.user
        req.save()
        audit("change_request", request, req.employee, f"{req.field} -> {req.status}")
        messages.success(request, f"Request {decision}d.")
        return redirect("changerequest_list")


urlpatterns = [
    path("", EmployeeListView.as_view(), name="employee_list"),
    path("import/", EmployeeImportView.as_view(), name="employee_import"),
    path("export/", EmployeeExportView.as_view(), name="employee_export"),
    path("add/", EmployeeEditView.as_view(), name="employee_add"),
    path("licences/board/", LicenceListView.as_view(), name="licence_board"),
    path("<int:pk>/", EmployeeDetailView.as_view(), name="employee_detail"),
    path("<int:pk>/edit/", EmployeeEditView.as_view(), name="employee_edit"),
    path("<int:emp_pk>/documents/add/", DocumentAddView.as_view(), name="document_add"),
    path("documents/<int:pk>/delete/", DocumentDeleteView.as_view(), name="document_delete"),
    path("<int:emp_pk>/nominee/add/", NomineeAddView.as_view(), name="nominee_add"),
    path("<int:emp_pk>/history/add/", HistoryAddView.as_view(), name="history_add"),
    path("my-changes/", ChangeRequestView.as_view(), name="change_request"),
    path("change-requests/", ChangeRequestDecideView.as_view(), name="changerequest_list"),
    path("change-requests/<int:pk>/<str:decision>/", ChangeRequestDecideView.as_view(), name="changerequest_decide"),
]


nominee_cfg = CrudConfig(
    model=Nominee, url_base="nominee", title="Family / Nominee", singular="Nominee",
    columns=(("employee", "Employee"), ("name", "Name"), ("relation", "Relation"),
             ("phone", "Phone"), ("is_nominee", "Nominee")),
    fields=("employee", "name", "relation", "phone", "nid", "is_nominee"),
    search_fields=("name",), roles=HR_ROLES)

workhistory_cfg = CrudConfig(
    model=WorkHistory, url_base="workhistory", title="Work History", singular="Work History",
    columns=(("employee", "Employee"), ("employer", "Employer"), ("role", "Role"),
             ("from_date", "From"), ("to_date", "To")),
    fields=("employee", "employer", "role", "from_date", "to_date"),
    search_fields=("employer",), roles=HR_ROLES)
