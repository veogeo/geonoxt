from urllib.parse import urlencode

from django.conf import settings
from django.http import Http404
from django.urls import reverse
from geonode.facets.models import DEFAULT_FACET_PAGE_SIZE, facet_registry
from geonode.security.utils import get_visible_resources
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api_resources.api.v4.views import ResourceView

MAX_FACET_PAGE_SIZE = 200


class FacetViewBase(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def _boolean(request, key, default=False):
        raw = request.query_params.get(key)
        if raw is None:
            return default
        normalized = raw.lower()
        if normalized in {"true", "yes", "1", "y", "t"}:
            return True
        if normalized in {"false", "no", "0", "n", "f"}:
            return False
        raise ValidationError({key: "Use true or false."})

    @staticmethod
    def _language(request):
        return request.query_params.get("lang") or getattr(request, "LANGUAGE_CODE", settings.LANGUAGE_CODE).split("-")[0]

    @staticmethod
    def _queryset(request):
        # Reuse the canonical v4 resource filters and visibility scope. This
        # deliberately avoids the old Dynamic REST ResourceBaseViewSet.
        queryset = ResourceView().filter_queryset(request)
        return get_visible_resources(queryset=queryset, user=request.user)

    @staticmethod
    def _topics(provider, queryset, page, page_size, language, topic_contains=None, keys=None, **kwargs):
        start = page * page_size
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
    def _validate_parameters(request, allowed):
        unknown = [key for key in request.query_params if key not in allowed and not key.startswith("filter[")]
        if unknown:
            raise ValidationError({key: "Unsupported facet parameter." for key in unknown})


class FacetCollectionView(FacetViewBase):
    def get(self, request):
        self._validate_parameters(request, {"include-topics", "include-config", "include-links", "lang", "sort"})
        include_topics = self._boolean(request, "include-topics")
        include_config = self._boolean(request, "include-config")
        add_links = self._boolean(request, "include-links")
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
                    provider, queryset, page=0, page_size=DEFAULT_FACET_PAGE_SIZE,
                    language=language, user=request.user,
                )
            facet_params = request.query_params.copy()
            for key in ("include-topics", "include-config", "include-links"):
                facet_params.pop(key, None)
            links = {"self": self._facet_url(request, info["name"], facet_params)} if add_links else None
            facets.append(self._facet_resource(info, topics, links, provider.config if include_config else None))
        return Response({"jsonapi": {"version": "1.1"}, "data": facets})


class FacetDetailView(FacetViewBase):
    def get(self, request, facet):
        self._validate_parameters(request, {
            "page[number]", "page[size]", "lang", "key", "topic-contains", "include-config", "sort",
        })
        provider = facet_registry.get_provider(facet)
        if provider is None:
            raise Http404
        try:
            page = int(request.query_params.get("page[number]", "1"))
            page_size = int(request.query_params.get("page[size]", str(DEFAULT_FACET_PAGE_SIZE)))
        except ValueError as error:
            raise ValidationError({"page": "Page number and size must be integers."}) from error
        if page < 1 or page_size < 1 or page_size > MAX_FACET_PAGE_SIZE:
            raise ValidationError({"page": f"Page number must be positive and page size must be 1-{MAX_FACET_PAGE_SIZE}."})
        language = self._language(request)
        queryset = self._queryset(request)
        info = provider.get_info(lang=language)
        keys = request.query_params.getlist("key")
        topic_contains = request.query_params.get("topic-contains")
        topics = self._topics(
            provider, queryset, page=page - 1, page_size=page_size, language=language,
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
