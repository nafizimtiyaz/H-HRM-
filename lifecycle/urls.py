from django.urls import include, path

from common.crud import crud_urls
from lifecycle.views import lettertemplate_cfg, urlpatterns as lifecycle_pages

urlpatterns = [
    path("lettertemplates/", include(crud_urls(lettertemplate_cfg))),
] + lifecycle_pages
