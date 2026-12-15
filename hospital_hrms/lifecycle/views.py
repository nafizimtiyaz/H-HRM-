"""Discipline, grievance, exit and letter screens."""
from datetime import date

from django.urls import path
from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import View

from common.access import RoleRequiredMixin
from common.context import get_lang
from common.crud import CrudConfig, crud_urls
from common.translations import translate
from common.utils import audit
from employees.models import Employee
from lifecycle.models import (
    ClearanceItem, DisciplineCase, Grievance, Letter, LetterTemplate,
    Resignation,
)

HR_ROLES = ["superadmin", "hr_manager", "hr_officer"]


class DisciplineListView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES + ["management"]
    template_name = "lifecycle/discipline.html"

    def get(self, request):
        qs = DisciplineCase.objects.select_related("employee")
        status = request.GET.get("status", "")
        if status:
            qs = qs.filter(status=status)
        page = Paginator(qs, 20).get_page(request.GET.get("page"))
        form = CaseForm()
        return render(request, self.template_name, {"page": page, "form": form,
                                                    "statuses": DisciplineCase._meta.get_field("status").choices,
                                                    "f_status": status})

    def post(self, request):
        form = CaseForm(request.POST)
        if form.is_valid():
            case = form.save(commit=False)
            case.created_by = request.user
            case.save()
            audit("discipline_case", request, case)
            messages.success(request, translate("Case recorded. It cannot be deleted, only closed.", get_lang(request)))
        return redirect("discipline_list")


class CaseForm(forms.ModelForm):
    class Meta:
        model = DisciplineCase
        fields = ("employee", "case_type", "date", "description")
        widgets = {"date": forms.DateInput(attrs={"type": "date"}),
                   "description": forms.Textarea(attrs={"rows": 3})}


class DisciplineDetailView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES + ["management"]
    template_name = "lifecycle/case_detail.html"

    def get(self, request, pk):
        return render(request, self.template_name, {
            "case": get_object_or_404(DisciplineCase, pk=pk),
            "status_choices": DisciplineCase._meta.get_field("status").choices})

    def post(self, request, pk):
        case = get_object_or_404(DisciplineCase, pk=pk)
        for field in ("reply", "decision"):
            if request.POST.get(field):
                setattr(case, field, request.POST[field])
        if request.POST.get("hearing_date"):
            case.hearing_date = request.POST.get("hearing_date")
        if request.POST.get("status") in dict(DisciplineCase._meta.get_field("status").choices):
            case.status = request.POST["status"]
        case.save()
        audit("discipline_update", request, case)
        messages.success(request, "Case updated.")
        return redirect("discipline_detail", pk=case.pk)


class GrievanceListView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES + ["employee"]
    template_name = "lifecycle/grievances.html"

    def get(self, request):
        if request.user.role == "employee":
            emp = getattr(request.user, "employee", None)
            items = Grievance.objects.filter(employee=emp) if emp else Grievance.objects.none()
        else:
            items = Grievance.objects.select_related("employee")
        page = Paginator(items, 20).get_page(request.GET.get("page"))
        return render(request, self.template_name, {"page": page})

    def post(self, request):
        emp = getattr(request.user, "employee", None)
        Grievance.objects.create(
            employee=emp if not request.POST.get("anonymous") else None,
            subject=request.POST.get("subject", "")[:200],
            details=request.POST.get("details", ""),
            confidential=bool(request.POST.get("confidential")))
        messages.success(request, translate(
            "Your complaint is recorded. HR will review it.", get_lang(request)))
        return redirect("grievance_list")


class GrievanceResolveView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES

    def post(self, request, pk):
        g = get_object_or_404(Grievance, pk=pk)
        g.resolution = request.POST.get("resolution", "")
        g.status = request.POST.get("status", "reviewing")
        if g.status == "resolved":
            g.resolved_at = timezone.now()
        g.save()
        messages.success(request, "Grievance updated.")
        return redirect("grievance_list")


class ResignationListView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "lifecycle/resignations.html"

    def get(self, request):
        page = Paginator(Resignation.objects.select_related("employee"), 20).get_page(request.GET.get("page"))
        form = ResignationForm()
        return render(request, self.template_name, {"page": page, "form": form})

    def post(self, request):
        form = ResignationForm(request.POST)
        if form.is_valid():
            res = form.save()
            # default clearance items
            for dept, _label in ClearanceItem.DEPTS:
                ClearanceItem.objects.get_or_create(resignation=res, department=dept)
            audit("resignation_new", request, res)
            messages.success(request, translate("Resignation recorded. Notice period starts.", get_lang(request)))
        return redirect("resignation_list")


class ResignationForm(forms.ModelForm):
    class Meta:
        model = Resignation
        fields = ("employee", "resignation_date", "notice_start",
                  "last_working_day", "reason")
        widgets = {"resignation_date": forms.DateInput(attrs={"type": "date"}),
                   "notice_start": forms.DateInput(attrs={"type": "date"}),
                   "last_working_day": forms.DateInput(attrs={"type": "date"})}


class ResignationDetailView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "lifecycle/resignation_detail.html"

    def get(self, request, pk):
        res = get_object_or_404(Resignation, pk=pk)
        settle_fields = [
            ("pending_salary", "Pending salary"),
            ("leave_encashment", "Leave encashment"),
            ("gratuity", "Gratuity"),
            ("pf_payable", "PF payable"),
            ("other_deduction", "Other deduction"),
        ]
        settle_values = {f: getattr(res, f) for f, _l in settle_fields}
        return render(request, self.template_name, {
            "res": res, "settle_fields": settle_fields, "settle_values": settle_values})

    def post(self, request, pk):
        res = get_object_or_404(Resignation, pk=pk)
        action = request.POST.get("action")
        lang = get_lang(request)
        if action == "accept":
            res.status = "accepted"
            res.accepted_by = request.user
            res.save()
            messages.success(request, translate("Resignation accepted.", lang))
        elif action == "clearance":
            for item in res.clearance.all():
                item.cleared = bool(request.POST.get("clear_" + item.department))
                item.cleared_by = request.POST.get("by_" + item.department, "")
                item.save()
            if all(item.cleared for item in res.clearance.all()):
                res.status = "cleared"
                res.save()
            messages.success(request, translate("Clearance saved.", lang))
        elif action == "settle":
            for field in ("pending_salary", "leave_encashment", "gratuity",
                          "pf_payable", "other_deduction"):
                try:
                    setattr(res, field, request.POST.get(field, "0") or "0")
                except ValueError:
                    setattr(res, field, 0)
            res.status = "settled"
            res.settled_at = timezone.localdate()
            res.save()
            messages.success(request, translate(
                f"Final settlement: BDT {res.settlement_total}.", lang))
        elif action == "close":
            res.status = "closed"
            res.save()
            res.close_employee()
            audit("exit_close", request, res)
            messages.success(request, translate(
                "Exit closed. Profile is now 'Resigned' and the login is disabled.", lang))
        return redirect("resignation_detail", pk=res.pk)


class LetterIssueView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "lifecycle/letter_issue.html"

    def get(self, request):
        employees = Employee.objects.filter(status__in=["active", "probation", "on_leave"])
        return render(request, self.template_name, {
            "templates": LetterTemplate.objects.all(), "employees": employees})

    def post(self, request):
        tpl = get_object_or_404(LetterTemplate, pk=request.POST.get("template"))
        emp = get_object_or_404(Employee, pk=request.POST.get("employee"))
        letter = Letter.issue(tpl, emp, request.user)
        audit("letter_issue", request, letter)
        return redirect("letter_print", pk=letter.pk)


class LetterPrintView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "lifecycle/letter_print.html"

    def get(self, request, pk):
        return render(request, self.template_name, {
            "letter": get_object_or_404(Letter.objects.select_related("employee", "template"), pk=pk),
            "hospital": None})


class LetterListView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "lifecycle/letters.html"

    def get(self, request):
        page = Paginator(Letter.objects.select_related("employee", "template"), 20).get_page(request.GET.get("page"))
        return render(request, self.template_name, {"page": page})


lettertemplate_cfg = CrudConfig(
    model=LetterTemplate, url_base="lettertemplate", title="Letter Templates",
    singular="Letter Template",
    columns=(("code", "Code"), ("title", "Title"), ("title_bn", "Title (Bangla)"), ("language", "Language")),
    fields=("code", "title", "title_bn", "language", "body"),
    search_fields=("title", "code"), roles=["superadmin", "hr_manager"])


urlpatterns = [
    path("discipline/", DisciplineListView.as_view(), name="discipline_list"),
    path("discipline/<int:pk>/", DisciplineDetailView.as_view(), name="discipline_detail"),
    path("grievances/", GrievanceListView.as_view(), name="grievance_list"),
    path("grievances/<int:pk>/resolve/", GrievanceResolveView.as_view(), name="grievance_resolve"),
    path("resignations/", ResignationListView.as_view(), name="resignation_list"),
    path("resignations/<int:pk>/", ResignationDetailView.as_view(), name="resignation_detail"),
    path("letters/issue/", LetterIssueView.as_view(), name="letter_issue"),
    path("letters/<int:pk>/", LetterPrintView.as_view(), name="letter_print"),
    path("letters/", LetterListView.as_view(), name="letter_list"),
]
