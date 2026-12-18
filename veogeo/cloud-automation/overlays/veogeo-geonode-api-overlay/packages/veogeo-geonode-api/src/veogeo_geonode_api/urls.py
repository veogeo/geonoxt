from django.urls import path

from .api_urls import urlpatterns as api_urlpatterns
from .openapi import OpenAPISchemaView, RedocPageView, SwaggerUIPageView

urlpatterns = [
    *api_urlpatterns,
    path("openapi.json", OpenAPISchemaView.as_view(), name="api-v4-openapi"),
    path("swagger/", SwaggerUIPageView.as_view(), name="api-v4-swagger"),
    path("redoc/", RedocPageView.as_view(), name="api-v4-redoc"),
]
