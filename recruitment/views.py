"""Recruitment screens: the board Applied -> Shortlisted -> Interviewed ->
Offered -> Joined, interviews with score sheet, offer letter trigger and
the joining checklist."""
from datetime import datetime

from django.urls import path
from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import View

from common.access import RoleRequiredMixin
from common.context import get_lang
from common.crud import CrudConfig, crud_urls
from common.translations import translate
from common.utils import audit, next_employee_code
from employees.models import Employee
from organization.models import PolicySetting
from recruitment.models import Applicant, Interview, JoiningChecklist, Vacancy
HR_ROLES = ["superadmin", "hr_manager", "hr_officer", "dept_head"]


class VacancyForm(forms.ModelForm):
    class Meta:
        model = Vacancy
        fields = ("department", "designation", "headcount", "reason")


class VacancyListView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "recruitment/vacancies.html"

    def get(self, request):
        return render(request, self.template_name, {
            "vacancies": Vacancy.objects.all(),
            "form": VacancyForm()})

    def post(self, request):
        action = request.POST.get("action", "new")
        if action == "new":
            form = VacancyForm(request.POST)
            if form.is_valid():
                vac = form.save(commit=False)
                vac.opened_by = request.user
                vac.status = "requested"
                vac.save()
                messages.success(request, translate(
                    "Vacancy requested. HR Manager approves it.", get_lang(request)))
        else:
            vac = get_object_or_404(Vacancy, pk=request.POST.get("vacancy"))
            act = request.POST.get("vac_action")
            if act == "approve" and request.user.role in ("superadmin", "hr_manager"):
                vac.status = "approved"
                vac.approved_by = request.user
                vac.save()
            elif act == "reject" and request.user.role in ("superadmin", "hr_manager"):
                vac.status = "rejected"
                vac.approved_by = request.user
                vac.save()
            elif act == "open":
                vac.status = "open"
                vac.save()
            elif act == "close":
                vac.status = "closed"
                vac.save()
        return redirect("vacancy_list")


class ApplicantForm(forms.ModelForm):
    class Meta:
        model = Applicant
        fields = ("vacancy", "name", "phone", "email", "cv", "expected_salary")


class ApplicantBoardView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "recruitment/board.html"

    def get(self, request):
        vac_id = request.GET.get("vacancy", "")
        applicants = Applicant.objects.select_related("vacancy")
        if vac_id:
            applicants = applicants.filter(vacancy_id=vac_id)
        columns = {}
        for code, label in Applicant._meta.get_field("status").choices:
            if code == "joined":
                continue
            columns[code] = applicants.filter(status=code)
        return render(request, self.template_name, {
            "columns": columns, "vacancies": Vacancy.objects.all(), "vac_id": vac_id})

    def post(self, request):
        action = request.POST.get("action", "move")
        if action == "add":
            form = ApplicantForm(request.POST, request.FILES)
            if form.is_valid():
                app = form.save(commit=False)
                app.status = "applied"
                app.save()
                messages.success(request, translate("Applicant added.", get_lang(request)))
        elif action == "move":
            app = get_object_or_404(Applicant, pk=request.POST.get("applicant"))
            new = request.POST.get("to")
            if new in dict(Applicant._meta.get_field("status").choices):
                app.status = new
                app.save()
                audit("applicant_move", request, app, new)
        return redirect(request.get_full_path())


class ApplicantDetailView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "recruitment/applicant.html"

    def get(self, request, pk):
        app = get_object_or_404(Applicant, pk=pk)
        return render(request, self.template_name, {
            "app": app, "interviews": app.interviews.all()})

    def post(self, request, pk):
        app = get_object_or_404(Applicant, pk=pk)
        action = request.POST.get("action")
        if action == "interview":
            Interview.objects.create(
                applicant=app,
                date=datetime.fromisoformat(request.POST.get("date")),
                panel=request.POST.get("panel", ""),
                score=request.POST.get("score") or None,
                recommendation=request.POST.get("recommendation", ""))
            if app.status == "shortlisted":
                app.status = "interviewed"
                app.save()
            messages.success(request, "Interview recorded.")
        elif action == "reject":
            app.status = "rejected"
            app.note = request.POST.get("note", "")
            app.save()
            messages.success(request, "Applicant rejected.")
        return redirect("applicant_detail", pk=app.pk)


class JoinView(RoleRequiredMixin, View):
    """Joined: create the employee + checklist + probation plan (7.1)."""
    allowed_roles = ["superadmin", "hr_manager", "hr_officer"]
    template_name = "recruitment/join.html"

    def get(self, request, pk):
        app = get_object_or_404(Applicant, pk=pk)
        return render(request, self.template_name, {"app": app})

    def post(self, request, pk):
        app = get_object_or_404(Applicant, pk=pk)
        if app.status == "joined":
            return redirect("employee_detail", pk=app.employee.id)
        from common.utils import add_months
        policy = PolicySetting.load()
        joining = timezone.datetime.strptime(request.POST.get("joining_date"), "%Y-%m-%d").date()
        emp = Employee.objects.create(
            employee_code=next_employee_code(
                Employee.objects.order_by("-employee_code")
                .values_list("employee_code", flat=True).first()),
            name_en=app.name, phone=app.phone,
            department=app.vacancy.department, designation=app.vacancy.designation,
            employment_type="probation", joining_date=joining,
            probation_until=add_months(joining, policy.probation_months),
            confirmation_date=add_months(joining, policy.probation_months),
            basic_salary=app.expected_salary or 0,
            notes=f"Joined via vacancy #{app.vacancy.pk}")
        JoiningChecklist.objects.create(employee=emp)
        app.status = "joined"
        app.employee = emp
        app.save(update_fields=["status", "employee", "note"])
        audit("recruit_join", request, emp)
        messages.success(request, translate(
            f"{emp.name_en} joined as {emp.employee_code}. Joining checklist is on the profile.",
            get_lang(request)))
        return redirect("employee_detail", pk=emp.pk)


class ChecklistUpdateView(RoleRequiredMixin, View):
    allowed_roles = ["superadmin", "hr_manager", "hr_officer"]

    def post(self, request, emp_pk):
        emp = get_object_or_404(Employee, pk=emp_pk)
        cl, _ = JoiningChecklist.objects.get_or_create(employee=emp)
        for field in ("documents", "medical_check", "id_card", "uniform",
                      "locker", "login", "roster_added"):
            setattr(cl, field, bool(request.POST.get(field)))
        cl.save()
        messages.success(request, "Checklist updated.")
        return redirect("/employees/%d/?tab=history" % emp.pk)


urlpatterns = [
    path("vacancies/", VacancyListView.as_view(), name="vacancy_list"),
    path("board/", ApplicantBoardView.as_view(), name="applicant_board"),
    path("applicants/add/", ApplicantBoardView.as_view(), name="applicant_add"),
    path("applicants/<int:pk>/", ApplicantDetailView.as_view(), name="applicant_detail"),
    path("applicants/<int:pk>/join/", JoinView.as_view(), name="applicant_join"),
    path("checklist/<int:emp_pk>/", ChecklistUpdateView.as_view(), name="checklist_update"),
]
