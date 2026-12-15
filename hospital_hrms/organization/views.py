"""Organization screens: setup checklist, hospital info, policy settings
plus CRUD tables for branches, departments, designations, shifts,
holidays and cost centres."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import path
from django.views.generic import View

from common.access import RoleRequiredMixin
from common.context import get_lang
from common.crud import CrudConfig, crud_urls
from common.translations import translate
from common.utils import audit
from organization.models import (
    Branch, CostCentre, Department, Designation, Holiday, Hospital,
    PolicySetting, Shift,
)

HR2 = ["hr_manager", "hr_officer"]

branch_cfg = CrudConfig(
    model=Branch, url_base="org_branch", title="Branches", singular="Branch",
    columns=(("name", "Name"), ("name_bn", "Name (Bangla)"), ("address", "Address"), ("phone", "Phone")),
    fields=("name", "name_bn", "address", "phone"),
    search_fields=("name", "name_bn"), roles=["superadmin", "hr_manager"])

department_cfg = CrudConfig(
    model=Department, url_base="org_department", title="Departments", singular="Department",
    columns=(("name", "Name"), ("name_bn", "Name (Bangla)"), ("code", "Code"),
             ("branch", "Branch"), ("head", "Department Head")),
    fields=("name", "name_bn", "code", "branch", "head", "cost_centre",
            "weekend_days", "min_nurses_day", "min_nurses_night"),
    search_fields=("name", "name_bn", "code"), filters=("branch",),
    roles=["superadmin", "hr_manager", "hr_officer"])

designation_cfg = CrudConfig(
    model=Designation, url_base="org_designation", title="Designations", singular="Designation",
    columns=(("name", "Name"), ("name_bn", "Name (Bangla)"), ("category", "Category"), ("grade", "Grade")),
    fields=("name", "name_bn", "category", "grade", "rank"),
    search_fields=("name", "name_bn"), filters=("category",),
    roles=["superadmin", "hr_manager", "hr_officer"])

shift_cfg = CrudConfig(
    model=Shift, url_base="org_shift", title="Shifts", singular="Shift",
    columns=(("code", "Code"), ("name", "Name"), ("name_bn", "Name (Bangla)"),
             ("start_time", "Start"), ("end_time", "End"), ("allowance_amount", "Allowance (BDT)")),
    fields=("name", "name_bn", "code", "color", "start_time", "end_time", "is_on_call", "allowance_amount"),
    search_fields=("name", "name_bn", "code"), roles=["superadmin", "hr_manager"])

holiday_cfg = CrudConfig(
    model=Holiday, url_base="org_holiday", title="Holidays", singular="Holiday",
    columns=(("date", "Date"), ("name", "Name"), ("name_bn", "Name (Bangla)")),
    fields=("date", "name", "name_bn"), search_fields=("name", "name_bn"),
    order=("date",), roles=["superadmin", "hr_manager"])

costcentre_cfg = CrudConfig(
    model=CostCentre, url_base="org_costcentre", title="Cost Centres", singular="Cost Centre",
    columns=(("code", "Code"), ("name", "Name")),
    fields=("code", "name"), search_fields=("name", "code"),
    roles=["superadmin", "hr_manager", "payroll"])


class HospitalForm(forms.ModelForm):
    class Meta:
        model = Hospital
        fields = ("name", "name_bn", "hospital_type", "address", "phone",
                  "email", "bin_no", "logo", "letter_footer")


class HospitalView(RoleRequiredMixin, View):
    allowed_roles = ["superadmin", "hr_manager"]
    template_name = "organization/hospital_form.html"

    def get(self, request):
        hosp = Hospital.objects.first()
        return render(request, self.template_name, {"form": HospitalForm(instance=hosp), "obj": hosp})

    def post(self, request):
        hosp = Hospital.objects.first()
        form = HospitalForm(request.POST, request.FILES, instance=hosp)
        if form.is_valid():
            obj = form.save()
            audit("update", request, obj)
            messages.success(request, translate("Hospital information saved.", get_lang(request)))
            return redirect("org_hospital")
        return render(request, self.template_name, {"form": form, "obj": hosp})


class PolicyForm(forms.ModelForm):
    class Meta:
        model = PolicySetting
        fields = "__all__"
        widgets = {}


class PolicyView(RoleRequiredMixin, View):
    allowed_roles = ["superadmin", "hr_manager"]
    template_name = "organization/policy_form.html"

    def get(self, request):
        return render(request, self.template_name, {"form": PolicyForm(instance=PolicySetting.load())})

    def post(self, request):
        form = PolicyForm(request.POST, instance=PolicySetting.load())
        if form.is_valid():
            obj = form.save()
            audit("update", request, obj)
            messages.success(request, translate("Policy settings saved. HR can change these any time.", get_lang(request)))
            return redirect("org_policy")
        return render(request, self.template_name, {"form": form})


class SetupChecklistView(RoleRequiredMixin, View):
    """Guided setup: Step 1 of 6 (Module 1 - easy because it is a checklist)."""
    allowed_roles = ["superadmin", "hr_manager"]
    template_name = "organization/setup_checklist.html"

    def get(self, request):
        from employees.models import Employee
        steps = [
            ("Hospital information", Hospital.objects.exists(), "org_hospital"),
            ("Branches (if any)", Branch.objects.exists(), "org_branch_list"),
            ("Departments & units", Department.objects.exists(), "org_department_list"),
            ("Designations & grades", Designation.objects.exists(), "org_designation_list"),
            ("Shifts", Shift.objects.exists(), "org_shift_list"),
            ("Holiday calendar", Holiday.objects.exists(), "org_holiday_list"),
            ("HR policy values", PolicySetting.objects.exists(), "org_policy"),
            ("Employees", Employee.objects.exists(), "employee_list"),
        ]
        done = sum(1 for _, ok, _url in steps if ok)
        return render(request, self.template_name, {"steps": steps, "done": done, "total": len(steps)})


urlpatterns = [
    path("hospital/", HospitalView.as_view(), name="org_hospital"),
    path("policy/", PolicyView.as_view(), name="org_policy"),
    path("setup/", SetupChecklistView.as_view(), name="org_setup"),
]
