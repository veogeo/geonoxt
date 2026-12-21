from django.urls import path

from .api_urls import urlpatterns as api_urlpatterns
from .openapi import OpenAPISchemaView
from .public_docs import public_asset, public_redoc, public_schema, public_swagger

urlpatterns = [
    *api_urlpatterns,
    path("openapi.json", OpenAPISchemaView.as_view(), name="api-v4-openapi"),
    path("openapi-public.json", public_schema, name="api-v4-public-openapi"),
    path("swagger/", public_swagger, name="api-v4-swagger"),
    path("redoc/", public_redoc, name="api-v4-redoc"),
    path("docs-assets/<str:name>", public_asset, name="api-v4-docs-assets"),
]
