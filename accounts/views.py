"""Login, logout, language switch, profile and user administration."""
from django import forms
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.generic import View

from accounts.models import AuditLog, User
from common.access import RoleRequiredMixin
from common.constants import ROLE_CHOICES
from common.context import get_lang
from common.translations import translate
from common.utils import audit


class LoginForm(forms.Form):
    email = forms.EmailField(label="Email")
    password = forms.CharField(label="Password", widget=forms.PasswordInput)


class LoginView(View):
    template_name = "accounts/login.html"

    def get(self, request):
        if request.user.is_authenticated:
            return redirect("/dashboard/")
        return render(request, self.template_name, {"form": LoginForm()})

    def post(self, request):
        form = LoginForm(request.POST)
        if form.is_valid():
            user = authenticate(
                request, email=form.cleaned_data["email"],
                password=form.cleaned_data["password"])
            if user and user.is_active:
                login(request, user)
                request.session["lang"] = user.language or request.session.get("lang", "en")
                audit("login", request, user)
                return redirect("/dashboard/")
        lang = get_lang(request)
        msg = "Wrong email or password. Please try again." if lang == "en" \
            else "ইমেইল বা পাসওয়ার্ড ভুল। আবার চেষ্টা করুন।"
        return render(request, self.template_name, {"form": form, "error": msg})


class LogoutView(View):
    def get(self, request):
        logout(request)
        return redirect("/login/")


class SetLanguageView(View):
    """One-click Bangla/English switch (rule 3)."""

    def get(self, request, lang):
        if lang in ("en", "bn"):
            request.session["lang"] = lang
            if request.user.is_authenticated:
                request.user.language = lang
                request.user.save(update_fields=["language"])
        nxt = request.GET.get("next") or request.META.get("HTTP_REFERER") or "/dashboard/"
        return redirect(nxt)


class ProfileView(RoleRequiredMixin, View):
    """Every user can see and edit their own contact details."""

    def get(self, request):
        return render(request, "accounts/profile.html", {"user_obj": request.user})

    def post(self, request):
        u = request.user
        u.full_name = request.POST.get("full_name", u.full_name)
        u.phone = request.POST.get("phone", u.phone)
        u.language = request.POST.get("language", u.language)
        request.session["lang"] = u.language
        if request.POST.get("password"):
            if len(request.POST["password"]) < 6:
                messages.error(request, translate("Password must be at least 6 letters.", get_lang(request)))
                return redirect("profile")
            u.set_password(request.POST["password"])
            update_session_auth_hash(request, u)
        u.save()
        audit("update", request, u, "profile")
        messages.success(request, translate("Profile saved.", get_lang(request)))
        return redirect("profile")


class UserForm(forms.ModelForm):
    password = forms.CharField(required=False, widget=forms.PasswordInput,
                               help_text="Leave empty to keep welcome123 / old password.")

    class Meta:
        model = User
        fields = ["email", "full_name", "phone", "role", "department", "employee", "is_active"]

    def save(self, commit=True):
        user = super().save(commit=False)
        pwd = self.cleaned_data.get("password")
        if pwd:
            user.set_password(pwd)
        elif not user.pk:
            user.set_password("welcome123")
        if commit:
            user.save()
        return user


class UserListView(RoleRequiredMixin, View):
    allowed_roles = ["superadmin"]

    def get(self, request):
        qs = User.objects.all().order_by("-id")
        q = request.GET.get("q", "").strip()
        if q:
            from django.db.models import Q
            qs = qs.filter(Q(email__icontains=q) | Q(full_name__icontains=q))
        page = Paginator(qs, 25).get_page(request.GET.get("page"))
        return render(request, "accounts/user_list.html", {"page": page, "q": q})


class UserEditView(RoleRequiredMixin, View):
    allowed_roles = ["superadmin"]
    template_name = "accounts/user_form.html"

    def get(self, request, pk=None):
        obj = get_object_or_404(User, pk=pk) if pk else None
        form = UserForm(instance=obj)
        return render(request, self.template_name, {"form": form, "obj": obj})

    def post(self, request, pk=None):
        obj = get_object_or_404(User, pk=pk) if pk else None
        form = UserForm(request.POST, instance=obj)
        if form.is_valid():
            user = form.save()
            audit("user_save", request, user)
            messages.success(request, "User saved.")
            return redirect("user_list")
        return render(request, self.template_name, {"form": form, "obj": obj})


class AuditListView(RoleRequiredMixin, View):
    allowed_roles = ["superadmin", "auditor"]

    def get(self, request):
        qs = AuditLog.objects.all()
        q = request.GET.get("q", "").strip()
        if q:
            from django.db.models import Q
            qs = qs.filter(Q(action__icontains=q) | Q(object_repr__icontains=q)
                           | Q(user__full_name__icontains=q))
        page = Paginator(qs, 50).get_page(request.GET.get("page"))
        return render(request, "accounts/audit_list.html", {"page": page, "q": q})
