from django.urls import include, path

from common.crud import crud_urls
from payroll.views import taxslab_cfg, urlpatterns as payroll_pages

urlpatterns = [
    path("taxslabs/", include(crud_urls(taxslab_cfg))),
] + payroll_pages
