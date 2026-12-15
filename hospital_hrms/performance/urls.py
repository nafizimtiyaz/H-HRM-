from django.urls import include, path

from common.crud import crud_urls
from performance.views import sessionitem_cfg, training_cfg, urlpatterns as perf_pages

urlpatterns = [
    path("trainings/", include(crud_urls(training_cfg))),
    path("sessionitems/", include(crud_urls(sessionitem_cfg))),
] + perf_pages
