"""Performance & training screens: appraisal forms, session attendance,
certificate upload, CME totals and expiring certificates board."""
from django.urls import path
from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from datetime import timedelta
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import View

from common.access import RoleRequiredMixin
from common.context import get_lang
from common.crud import CrudConfig, crud_urls
from common.translations import translate
from common.utils import audit
from employees.models import Employee
from performance.models import Appraisal, Training, TrainingParticipant, TrainingSession

HR_ROLES = ["superadmin", "hr_manager", "hr_officer"]


class AppraisalForm(forms.ModelForm):
    class Meta:
        model = Appraisal
        fields = ("employee", "kind", "period", "self_rating", "manager_rating",
                  "strengths", "improvements", "result", "increment_pct", "status")


class AppraisalListView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES + ["dept_head", "employee"]
    template_name = "performance/appraisals.html"

    def get(self, request):
        if request.user.role == "employee":
            emp = getattr(request.user, "employee", None)
            appraisals = Appraisal.objects.filter(employee=emp) if emp else Appraisal.objects.none()
        else:
            appraisals = Appraisal.objects.select_related("employee")
        page = Paginator(appraisals, 20).get_page(request.GET.get("page"))
        return render(request, self.template_name, {"page": page})


class AppraisalEditView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES + ["dept_head"]
    template_name = "performance/appraisal_form.html"

    def get(self, request, pk=None):
        obj = get_object_or_404(Appraisal, pk=pk) if pk else None
        return render(request, self.template_name, {"form": AppraisalForm(instance=obj), "obj": obj})

    def post(self, request, pk=None):
        obj = get_object_or_404(Appraisal, pk=pk) if pk else None
        form = AppraisalForm(request.POST, instance=obj)
        if form.is_valid():
            app = form.save(commit=False)
            app.reviewer = request.user
            app.save()
            audit("appraisal", request, app)
            messages.success(request, translate("Appraisal saved.", get_lang(request)))
            return redirect("appraisal_list")
        return render(request, self.template_name, {"form": form, "obj": obj})


class SessionListView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "performance/sessions.html"

    def get(self, request):
        session = None
        if request.GET.get("session"):
            session = TrainingSession.objects.filter(pk=request.GET["session"]).first()
        participants = []
        if session:
            marked = {p.employee_id: p for p in session.participants.select_related("employee")}
            for emp in Employee.objects.filter(status__in=["active", "probation", "on_leave"]):
                participants.append((emp, marked.get(emp.id)))
        return render(request, self.template_name, {
            "sessions": TrainingSession.objects.select_related("training"),
            "session": session, "participants": participants,
            "participants_count": sum(1 for _e, p in participants if p and p.attended),
            "trainings": Training.objects.all()})

    def post(self, request):
        action = request.POST.get("action", "mark")
        if action == "mark" and request.GET.get("session"):
            session = get_object_or_404(TrainingSession, pk=request.GET["session"])
            picked = set(int(x) for x in request.POST.getlist("pick"))
            for emp in Employee.objects.filter(pk__in=picked):
                TrainingParticipant.objects.get_or_create(
                    session=session, employee=emp,
                    defaults={"attended": True})
            # unmark ones not picked
            session.participants.exclude(employee_id__in=picked).delete()
            messages.success(request, translate(
                f"{len(picked)} attendance marks saved.", get_lang(request)))
        return redirect(request.get_full_path())


class CertificateUploadView(RoleRequiredMixin, View):
    allowed_roles = HR_ROLES
    template_name = "performance/certificate_form.html"

    def get(self, request, emp_pk):
        emp = get_object_or_404(Employee, pk=emp_pk)
        sessions = TrainingSession.objects.order_by("-date")
        return render(request, self.template_name, {"emp": emp, "sessions": sessions})

    def post(self, request, emp_pk):
        emp = get_object_or_404(Employee, pk=emp_pk)
        session = TrainingSession.objects.filter(pk=request.POST.get("session")).first()
        cert = request.FILES.get("certificate")
        if session and emp:
            part, _ = TrainingParticipant.objects.get_or_create(session=session, employee=emp)
            part.attended = True
            if cert:
                part.certificate = cert
            part.save()
            audit("certificate", request, emp, session.training.title)
            messages.success(request, translate("Certificate saved. Expiry set automatically.", get_lang(request)))
        return redirect("/employees/%d/?tab=history" % emp.pk)


class CMEBoardView(RoleRequiredMixin, View):
    """Expiring certificates + CME totals per person."""
    allowed_roles = HR_ROLES
    template_name = "performance/cme.html"

    def get(self, request):
        today = timezone.localdate()
        expiring = TrainingParticipant.objects.filter(
            expires_on__isnull=False, expires_on__gte=today,
            expires_on__lte=today + timedelta(days=90)
        ).select_related("employee", "session", "session__training").order_by("expires_on")
        for p in expiring:
            p.days_left = (p.expires_on - today).days
        cme = (TrainingParticipant.objects.filter(attended=True)
               .values("employee__employee_code", "employee__name_en")
               .annotate(total=Sum("cme_earned")).order_by("-total")[:20])
        return render(request, self.template_name, {"expiring": expiring, "cme": cme})


training_cfg = CrudConfig(
    model=Training, url_base="training", title="Trainings", singular="Training",
    columns=(("title", "Title"), ("category", "Category"), ("mandatory", "Mandatory"),
             ("validity_months", "Valid months"), ("cme_points", "CME points")),
    fields=("title", "category", "mandatory", "validity_months", "cme_points", "description"),
    search_fields=("title", "category"), roles=HR_ROLES)

sessionitem_cfg = CrudConfig(
    model=TrainingSession, url_base="sessionitem", title="Training Sessions", singular="Session",
    columns=(("training", "Training"), ("date", "Date"), ("trainer", "Trainer"), ("location", "Location")),
    fields=("training", "date", "trainer", "location"),
    search_fields=("training__title",), order=("-date",), roles=HR_ROLES)


urlpatterns = [
    path("appraisals/", AppraisalListView.as_view(), name="appraisal_list"),
    path("appraisals/add/", AppraisalEditView.as_view(), name="appraisal_add"),
    path("appraisals/<int:pk>/", AppraisalEditView.as_view(), name="appraisal_edit"),
    path("sessions/", SessionListView.as_view(), name="session_list"),
    path("certificates/<int:emp_pk>/", CertificateUploadView.as_view(), name="certificate_upload"),
    path("cme/", CMEBoardView.as_view(), name="cme_board"),
]
