from urllib.parse import urlencode

from django.conf import settings
from django.http import QueryDict
from django.http import Http404
from django.urls import reverse
from geonode.facets.models import facet_registry
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from geonode.security.utils import get_visible_resources
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, filter_parameters, pagination_parameters, parse_boolean, parse_page, validate_query_parameters
from veogeo_geonode_api_resources.api.v4.views import FILTERS, RESOURCE_FILTER_DESCRIPTIONS, ResourceView

MAX_FACET_PAGE_SIZE = MAX_PAGE_SIZE


class FacetViewBase(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def _boolean(request, key, default=False):
        raw = request.query_params.get(key)
        if raw is None:
            return default
        return parse_boolean(raw, key=key)

    @staticmethod
    def _language(request):
        return request.query_params.get("lang") or getattr(request, "LANGUAGE_CODE", settings.LANGUAGE_CODE).split("-")[0]

    @staticmethod
    def _queryset(request):
        # Reuse the canonical v4 resource filters and visibility scope. This
        # deliberately avoids the old Dynamic REST ResourceBaseViewSet. Strip
        # facet-only controls first: the resource filter parser must see only
        # resource filters and resource projection options.
        facet_only = {
            "include-topics", "include-config", "include-links", "lang",
            "key", "topic-contains",
        }
        resource_query = QueryDict("", mutable=True)
        for key in request.query_params:
            if key in facet_only:
                continue
            for value in request.query_params.getlist(key):
                resource_query.appendlist(key, value)
        resource_request = type("FacetResourceRequest", (), {
            "user": request.user,
            "query_params": resource_query,
        })()
        queryset = ResourceView().filter_queryset(resource_request)
        return get_visible_resources(queryset=queryset, user=request.user)

    @staticmethod
    def _topics(provider, queryset, page, page_size, language, topic_contains=None, keys=None, **kwargs):
        start = (page - 1) * page_size
        end = start + page_size
        keys = set(keys or ())
        total, items = provider.get_facet_items(
            queryset, start=start, end=end, lang=language,
            topic_contains=topic_contains, keys=keys, **kwargs,
        )
        remaining_keys = keys.difference({str(item["key"]) for item in items})
        if remaining_keys:
            extra = provider.get_topics(remaining_keys, language)
            items.extend(extra)
            total += len(extra)
        return {"page": page, "page-size": page_size, "start": start, "total": total, "items": items}

    @staticmethod
    def _facet_resource(info, topics=None, links=None, config=None):
        name = info["name"]
        attributes = {key: value for key, value in info.items() if key not in {"config", "topics", "link", "prev", "next"}}
        resource = {"type": "facets", "id": str(name), "attributes": attributes}
        meta = {}
        if topics is not None:
            meta["topics"] = topics
        if config is not None:
            meta["config"] = config
        if meta:
            resource["meta"] = meta
        if links:
            resource["links"] = links
        return resource

    @staticmethod
    def _facet_url(request, name, params=None):
        path = reverse("veogeo_facets_v4:facet-detail", kwargs={"facet": name})
        if params:
            query = params.urlencode() if hasattr(params, "urlencode") else urlencode(params, doseq=True)
            path += "?" + query
        return request.build_absolute_uri(path)

    @staticmethod
    def _page_params(request, page, page_size):
        params = request.query_params.copy()
        params.pop("include-config", None)
        params.pop("include-links", None)
        params.pop("include-topics", None)
        params["page[number]"] = page
        params["page[size]"] = page_size
        return params

    @staticmethod
    def _validate_parameters(request, allowed, *, repeatable=()):
        validate_query_parameters(
            request.query_params,
            allowed=allowed,
            filter_names=FILTERS,
            repeatable=repeatable,
        )


class FacetCollectionView(FacetViewBase):
    @extend_schema(parameters=[
        OpenApiParameter("include-topics", OpenApiTypes.BOOL, description="Include the first 25 topics for each facet. Resource filters require this to be true."),
        OpenApiParameter("include-config", OpenApiTypes.BOOL, description="Include each provider's configuration in resource meta."),
        OpenApiParameter("include-links", OpenApiTypes.BOOL, description="Include links to each facet detail endpoint."),
        OpenApiParameter("lang", OpenApiTypes.STR, description="Language code used for provider labels."),
        *filter_parameters(FILTERS, RESOURCE_FILTER_DESCRIPTIONS),
    ])
    def get(self, request):
        self._validate_parameters(request, {"include-topics", "include-config", "include-links", "lang"})
        include_topics = self._boolean(request, "include-topics")
        include_config = self._boolean(request, "include-config")
        add_links = self._boolean(request, "include-links")
        if not include_topics and any(key.startswith("filter[") for key in request.query_params):
            raise ValidationError({"filter": "Resource filters require include-topics=true."})
        language = self._language(request)
        queryset = None
        facets = []
        for provider in facet_registry.get_providers():
            info = provider.get_info(lang=language)
            topics = None
            if include_topics:
                if queryset is None:
                    queryset = self._queryset(request)
                topics = self._topics(
                    provider, queryset, page=1, page_size=DEFAULT_PAGE_SIZE,
                    language=language, user=request.user,
                )
            facet_params = request.query_params.copy()
            for key in ("include-topics", "include-config", "include-links"):
                facet_params.pop(key, None)
            links = {"self": self._facet_url(request, info["name"], facet_params)} if add_links else None
            facets.append(self._facet_resource(info, topics, links, provider.config if include_config else None))
        return Response({"jsonapi": {"version": "1.1"}, "data": facets})


class FacetDetailView(FacetViewBase):
    @extend_schema(parameters=[
        *pagination_parameters(),
        OpenApiParameter("lang", OpenApiTypes.STR, description="Language code used for topic labels."),
        OpenApiParameter("key", OpenApiTypes.STR, many=True, description="Include a topic by key; may be repeated."),
        OpenApiParameter("topic-contains", OpenApiTypes.STR, description="Filter topic labels by substring."),
        OpenApiParameter("include-config", OpenApiTypes.BOOL, description="Include provider configuration in resource meta."),
        *filter_parameters(FILTERS, RESOURCE_FILTER_DESCRIPTIONS),
    ])
    def get(self, request, facet):
        self._validate_parameters(request, {
            "page[number]", "page[size]", "lang", "key", "topic-contains", "include-config",
        }, repeatable={"key"})
        provider = facet_registry.get_provider(facet)
        if provider is None:
            raise Http404
        page, page_size = parse_page(request.query_params, default_size=DEFAULT_PAGE_SIZE, max_size=MAX_FACET_PAGE_SIZE)
        language = self._language(request)
        queryset = self._queryset(request)
        info = provider.get_info(lang=language)
        keys = request.query_params.getlist("key")
        topic_contains = request.query_params.get("topic-contains")
        topics = self._topics(
            provider, queryset, page=page, page_size=page_size, language=language,
            topic_contains=topic_contains, keys=keys, user=request.user,
        )
        include_config = self._boolean(request, "include-config")
        links = {"self": request.build_absolute_uri()}
        if page > 1:
            links["prev"] = self._facet_url(request, facet, self._page_params(request, page - 1, page_size))
        if topics["total"] > page * page_size:
            links["next"] = self._facet_url(request, facet, self._page_params(request, page + 1, page_size))
        if topic_contains:
            info["topic-contains"] = topic_contains
        resource = self._facet_resource(
            info, topics=topics, links=links, config=provider.config if include_config else None,
        )
        return Response({"jsonapi": {"version": "1.1"}, "data": resource})
