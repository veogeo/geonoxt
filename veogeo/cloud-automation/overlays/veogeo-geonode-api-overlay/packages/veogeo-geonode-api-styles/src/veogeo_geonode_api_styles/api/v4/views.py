from urllib.parse import urlencode

from django.http import Http404
from django.urls import reverse
from geonode.layers.models import Dataset, Style
from geonode.security.utils import get_resources_with_perms
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE as PAGE_SIZE, parse_page, validate_query_parameters
from veogeo_geonode_api.query import IDS_FILTER, filter_ids, positive_id

STYLE_FILTERS = frozenset({"ids", "id", "title", "name", "layer", "dataset"})
STYLE_FILTER_DESCRIPTIONS = {
    "ids": "Comma-separated positive numeric style IDs.",
    "id": "Exact positive numeric style ID.",
    "title": "Case-insensitive substring of the SLD title.",
    "name": "Case-insensitive substring of the style name.",
    "layer": "Exact positive numeric ID of an associated visible dataset.",
    "dataset": "Alias for layer; exact positive numeric ID of an associated visible dataset.",
}


class StyleView(JSONAPIErrorMixin, APIView):
    """Read-only style projection; visibility follows associated datasets."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    openapi_filter_fields = STYLE_FILTERS
    openapi_filter_descriptions = STYLE_FILTER_DESCRIPTIONS
    collection = True

    def get_openapi_filter_fields(self):
        return STYLE_FILTERS if self.collection else ()

    def get_queryset(self, request):
        queryset = Style.objects.filter(
            dataset_styles__in=Dataset.objects.filter(pk__in=request._api_v4_visible_dataset_ids)
        )
        return queryset.select_related().prefetch_related("dataset_styles").distinct().order_by("name", "pk")

    def serialize(self, request, style, include_body=False):
        visible_ids = request._api_v4_visible_dataset_ids
        datasets = [dataset for dataset in style.dataset_styles.all() if dataset.pk in visible_ids]
        attributes = {
            "name": style.name,
            "title": style.sld_title,
            "version": style.sld_version,
            "style-url": style.sld_url,
            "workspace": style.workspace,
            "type": "sld",
        }
        # Match the old API's detail-only SLD body and keep collection payloads
        # small for deployments with many large styles.
        if include_body:
            attributes["body"] = style.sld_body
        return {
            "type": "styles",
            "id": str(style.pk),
            "attributes": attributes,
            "relationships": {
                "datasets": {"data": [{"type": "datasets", "id": str(dataset.pk)} for dataset in datasets]},
            },
            "links": {"self": request.build_absolute_uri(reverse(
                "veogeo_styles_v4:style-detail", kwargs={"pk": style.pk}
            ))},
        }

    def get(self, request, pk=None):
        validate_query_parameters(
            request.query_params,
            allowed=() if pk is not None else {"page[number]", "page[size]"},
            filter_names=STYLE_FILTERS if pk is None else (),
        )
        request._api_v4_visible_dataset_ids = set(
            get_resources_with_perms(request.user).filter(
                polymorphic_ctype__model="dataset"
            ).values_list("pk", flat=True)
        )
        queryset = filter_ids(self.get_queryset(request), request.query_params)
        supported = STYLE_FILTERS - {"ids"}
        for key, value in request.query_params.items():
            if key == IDS_FILTER:
                continue
            if key.startswith("filter"):
                if not (key.startswith("filter[") and key.endswith("]")):
                    raise ValidationError({key: "Use filter[field]=value."})
                name = key[7:-1]
                if name not in supported:
                    raise ValidationError({key: "Unsupported style filter."})
                if name == "id":
                    try:
                        queryset = queryset.filter(pk=positive_id(value))
                    except ValueError as error:
                        raise ValidationError({key: str(error)}) from error
                elif name == "title":
                    queryset = queryset.filter(sld_title__icontains=value)
                elif name == "name":
                    queryset = queryset.filter(name__icontains=value)
                else:
                    try:
                        dataset_id = positive_id(value)
                    except ValueError as error:
                        raise ValidationError({key: "Layer/dataset must be a positive numeric dataset ID."}) from error
                    queryset = queryset.filter(dataset_styles__pk=dataset_id)
        if pk is not None:
            try:
                style = queryset.get(pk=pk)
            except Style.DoesNotExist as error:
                raise Http404 from error
            return Response({"jsonapi": {"version": "1.1"}, "data": self.serialize(request, style, include_body=True)})

        number, size = parse_page(request.query_params, default_size=PAGE_SIZE)
        total = queryset.count()
        items = list(queryset[(number - 1) * size:number * size])
        pages = max(1, (total + size - 1) // size)
        query = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}

        def link(page):
            return request.build_absolute_uri(request.path + "?" + urlencode({
                **query, "page[number]": page, "page[size]": size,
            }))

        return Response({
            "jsonapi": {"version": "1.1"},
            "links": {"self": request.build_absolute_uri(), "first": link(1), "last": link(pages),
                      "prev": link(number - 1) if number > 1 else None,
                      "next": link(number + 1) if number < pages else None},
            "data": [self.serialize(request, item) for item in items],
            "meta": {"page": {"number": number, "size": size, "total": total, "pages": pages}},
        })
