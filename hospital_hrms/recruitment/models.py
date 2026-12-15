from django.db import models

from employees.models import Employee
from organization.models import Department, Designation


class Vacancy(models.Model):
    department = models.ForeignKey(Department, on_delete=models.CASCADE)
    designation = models.ForeignKey(Designation, null=True, blank=True, on_delete=models.SET_NULL)
    headcount = models.PositiveSmallIntegerField(default=1)
    reason = models.CharField(max_length=200, blank=True)
    opened_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="vacancies_opened")
    approved_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="vacancies_approved")
    status = models.CharField(
        max_length=10, default="requested",
        choices=[("requested", "Requested"), ("approved", "Approved"),
                 ("rejected", "Rejected"), ("open", "Open"), ("closed", "Closed")])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.department} - {self.designation} x{self.headcount}"


class Applicant(models.Model):
    vacancy = models.ForeignKey(Vacancy, on_delete=models.CASCADE, related_name="applicants")
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    cv = models.FileField(upload_to="cv/", blank=True, null=True)
    expected_salary = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    status = models.CharField(
        max_length=12, default="applied",
        choices=[("applied", "Applied"), ("shortlisted", "Shortlisted"),
                 ("interviewed", "Interviewed"), ("offered", "Offered"),
                 ("joined", "Joined"), ("rejected", "Rejected")])
    applied_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-applied_at"]

    def __str__(self):
        return f"{self.name} ({self.vacancy})"


class Interview(models.Model):
    applicant = models.ForeignKey(Applicant, on_delete=models.CASCADE, related_name="interviews")
    date = models.DateTimeField()
    panel = models.CharField(max_length=200, blank=True, help_text="Interviewer names")
    score = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Score out of 10")
    recommendation = models.CharField(
        max_length=10, blank=True,
        choices=[("hire", "Hire"), ("hold", "Hold"), ("no", "No")])

    def __str__(self):
        return f"{self.applicant.name} {self.date:%d %b}"


class JoiningChecklist(models.Model):
    """Completed on joining day (Section 7.1 step 5)."""
    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name="joining_checklist")
    documents = models.BooleanField("Documents received", default=False)
    medical_check = models.BooleanField("Medical check done", default=False)
    id_card = models.BooleanField("ID card issued", default=False)
    uniform = models.BooleanField("Uniform issued", default=False)
    locker = models.BooleanField("Locker assigned", default=False)
    login = models.BooleanField("System login created", default=False)
    roster_added = models.BooleanField("Added to duty roster", default=False)
    updated_at = models.DateTimeField(auto_now=True)

    def progress(self):
        checks = [self.documents, self.medical_check, self.id_card, self.uniform,
                  self.locker, self.login, self.roster_added]
        return round(100 * sum(1 for c in checks if c) / len(checks))
