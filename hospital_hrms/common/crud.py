"""
A tiny CRUD factory that powers most admin screens.

One CrudConfig per model gives list / add / edit / delete pages with
search, pagination, role guard and bilingual titles — so every simple
table (shifts, holidays, designations, leave types, trainings...) is
consistent and takes minutes to wire up.
"""
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.views.generic import View

from common.access import RoleRequiredMixin
from common.context import get_lang
from common.translations import translate
from common.utils import audit


class CrudConfig:
    model = None
    url_base = None            # e.g. "shift" -> shift_list / shift_add / ...
    title = ""                 # page title in English
    singular = ""              # used in buttons, e.g. "Add Shift"
    columns = ()               # ((attr, label), ...)
    fields = ()                # form fields; empty = all editable fields
    search_fields = ()
    filters = ()               # GET param names that map to same-named fields
    order = ("-id",)
    roles = None               # None = any logged-in user
    per_page = 25
    deletable = True
    scope = None               # callable(request, queryset) -> queryset
    save_hook = None           # callable(request, obj, creating)
    form_widgets = {}
    list_template = "common/generic_list.html"
    form_template = "common/generic_form.html"

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)


def _build_form(config, instance=None):
    fields = config.fields or [
        f.name for f in config.model._meta.get_fields()
        if getattr(f, "editable", False) and not getattr(f, "primary_key", False)
        and not getattr(f, "auto_created", False)
    ]
    fields = [f for f in fields if f not in ("id", "created_at", "updated_at")]
    return forms.modelform_factory(
        config.model, fields=fields, widgets=config.form_widgets or {})


class CrudListView(RoleRequiredMixin, View):
    cfg = None

    def get(self, request):
        cfg = self.cfg
        qs = cfg.model.objects.all().order_by(*cfg.order)
        if cfg.scope:
            qs = cfg.scope(request, qs)
        q = request.GET.get("q", "").strip()
        if q and cfg.search_fields:
            cond = Q()
            for f in cfg.search_fields:
                cond |= Q(**{f + "__icontains": q})
            qs = qs.filter(cond)
        for fname in cfg.filters:
            val = request.GET.get(fname, "").strip()
            if val:
                qs = qs.filter(**{fname: val})
        paginator = Paginator(qs, cfg.per_page)
        page = paginator.get_page(request.GET.get("page"))
        extra = {k: v for k, v in request.GET.items()
                 if k not in ("page",) and v}
        return render_list(request, cfg, page, q, extra)


class CrudCreateView(RoleRequiredMixin, View):
    cfg = None

    def get(self, request):
        return render_form(request, self.cfg, None, _build_form(self.cfg)())

    def post(self, request):
        form = _build_form(self.cfg)(request.POST, request.FILES)
        if form.is_valid():
            obj = form.save(commit=False)
            if self.cfg.save_hook:
                self.cfg.save_hook(request, obj, True)
            obj.save()
            audit("create", request, obj)
            messages.success(request, _msg(request, self.cfg.singular + " saved."))
            return redirect_cfg(self.cfg, obj)
        return render_form(request, self.cfg, None, form)


class CrudUpdateView(RoleRequiredMixin, View):
    cfg = None

    def get(self, request, pk):
        obj = get_object_or_404(self.cfg.model, pk=pk)
        return render_form(request, self.cfg, obj, _build_form(self.cfg)(instance=obj))

    def post(self, request, pk):
        obj = get_object_or_404(self.cfg.model, pk=pk)
        form = _build_form(self.cfg)(request.POST, request.FILES, instance=obj)
        if form.is_valid():
            obj = form.save(commit=False)
            if self.cfg.save_hook:
                self.cfg.save_hook(request, obj, False)
            obj.save()
            audit("update", request, obj)
            messages.success(request, _msg(request, self.cfg.singular + " updated."))
            return redirect_cfg(self.cfg, obj)
        return render_form(request, self.cfg, obj, form)


class CrudDeleteView(RoleRequiredMixin, View):
    cfg = None

    def get(self, request, pk):
        if not self.cfg.deletable:
            raise PermissionDenied("This record cannot be deleted.")
        obj = get_object_or_404(self.cfg.model, pk=pk)
        return render(request, "common/generic_confirm.html", {
            "cfg": self.cfg, "obj": obj,
            "confirm_url": reverse(self.cfg.url_base + "_delete", args=[pk]),
            "back_url": reverse(self.cfg.url_base + "_list"),
        })

    def post(self, request, pk):
        if not self.cfg.deletable:
            raise PermissionDenied("This record cannot be deleted.")
        obj = get_object_or_404(self.cfg.model, pk=pk)
        try:
            obj.delete()
            audit("delete", request, obj)
            messages.success(request, _msg(request, self.cfg.singular + " deleted."))
        except ProtectedError:
            messages.error(request, _msg(
                request,
                "This record is used somewhere else, so it cannot be deleted. Remove its links first."))
        return redirect(reverse(self.cfg.url_base + "_list"))


# ------------------------------------------------------------------ helpers
def _msg(request, en):
    return translate(en, get_lang(request))


def redirect_cfg(cfg, obj=None):
    return redirect(reverse(cfg.url_base + "_list"))


def render_list(request, cfg, page, q, extra):
    from django.shortcuts import render
    rows = []
    for obj in page.object_list:
        cells = []
        for attr, _label in cfg.columns:
            val = getattr(obj, attr, "")
            if callable(val):
                val = val()
            cells.append(val)
        rows.append({"obj": obj, "pk": obj.pk, "cells": cells})
    filter_choices = {}
    for fname in cfg.filters:
        choices = []
        field = cfg.model._meta.get_field(fname)
        if field.is_relation:
            model = field.related_model
            name_field = "name" if "name" in [f.name for f in model._meta.get_fields()] else "pk"
            for rel in model.objects.all()[:200]:
                choices.append((rel.pk, str(rel)))
        else:
            choices = [(c[0], c[1]) for c in field.choices]
        filter_choices[fname] = {"label": fname.replace("_", " ").title(),
                                 "choices": choices,
                                 "value": request.GET.get(fname, "")}
    return render(request, cfg.list_template, {
        "cfg": cfg, "page": page, "rows": rows, "q": q, "extra": extra,
        "filter_choices": filter_choices,
        "add_url": reverse(cfg.url_base + "_add") if cfg.url_base else "",
        "list_url": reverse(cfg.url_base + "_list"),
    })


def render_form(request, cfg, obj, form):
    from django.shortcuts import render
    return render(request, cfg.form_template, {
        "cfg": cfg, "form": form, "obj": obj,
        "list_url": reverse(cfg.url_base + "_list"),
    })


def crud_urls(cfg):
    """path() list for a CrudConfig: /prefix/ + /add/ + /<pk>/ + /<pk>/delete/."""
    base = cfg.url_base
    prefix_map = {
        "list": CrudListView.as_view(cfg=cfg),
        "add": CrudCreateView.as_view(cfg=cfg),
        "edit": CrudUpdateView.as_view(cfg=cfg),
        "delete": CrudDeleteView.as_view(cfg=cfg),
    }
    # attach config to views
    for key, view in prefix_map.items():
        view.cfg = cfg
    return [
        path("", prefix_map["list"], name=base + "_list"),
        path("add/", prefix_map["add"], name=base + "_add"),
        path("<int:pk>/", prefix_map["edit"], name=base + "_edit"),
        path("<int:pk>/delete/", prefix_map["delete"], name=base + "_delete"),
    ]
