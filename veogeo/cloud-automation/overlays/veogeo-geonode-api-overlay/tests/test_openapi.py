from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit

from django.test import RequestFactory, SimpleTestCase, override_settings
from django.http import Http404, QueryDict
from django.urls import resolve
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.test import APIClient
from veogeo_geonode_api.public_docs import _public_contract, public_asset, public_schema, public_swagger
from veogeo_geonode_api.parameters import parse_boolean, parse_page, validate_query_parameters
from veogeo_geonode_api.query import parse_sort_fields
from veogeo_geonode_api_resources.api.v4.urls import schema_contracts as resource_contracts
from veogeo_geonode_api_resources.api.v4.views import FILTERS, resource_filter_fields


@override_settings(ALLOWED_HOSTS=["api", "testserver"], MIDDLEWARE=[])
class OpenAPIDocumentationTests(SimpleTestCase):
    def get_api(self, path):
        return self.client.get(path, HTTP_HOST="api")

    def test_shared_pagination_parser_applies_identical_validation(self):
        self.assertEqual(parse_page(QueryDict("")), (1, 25))
        self.assertEqual(parse_page(QueryDict("page%5Bnumber%5D=3&page%5Bsize%5D=100")), (3, 100))
        self.assertEqual(parse_page(QueryDict("page%5Bsize%5D=10"), default_size=10), (1, 10))
        for query in ("page%5Bnumber%5D=0", "page%5Bsize%5D=101", "page%5Bnumber%5D=1&page%5Bnumber%5D=2", "page%5Bsize%5D=abc"):
            with self.subTest(query=query), self.assertRaises(ValidationError):
                parse_page(QueryDict(query))

    def test_shared_query_validation_rejects_unknown_filters(self):
        validate_query_parameters(
            QueryDict("filter%5Bsearch%5D=rain&page%5Bnumber%5D=1"),
            allowed={"page[number]"}, filter_names={"search"},
        )
        with self.assertRaises(ValidationError):
            validate_query_parameters(QueryDict("filter%5Bsearchh%5D=rain"), filter_names={"search"})
        with self.assertRaises(ValidationError):
            validate_query_parameters(QueryDict("sort=title&sort=-title"), allowed={"sort"})
        validate_query_parameters(
            QueryDict("key=synthetic-a&key=synthetic-b"), allowed={"key"}, repeatable={"key"},
        )

    def test_shared_boolean_filter_parser_is_case_insensitive_and_strict(self):
        self.assertTrue(parse_boolean("TRUE", key="filter[enabled]"))
        self.assertFalse(parse_boolean("false", key="filter[enabled]"))
        for value in ("yes", "1", "on", ""):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                parse_boolean(value, key="filter[enabled]")

    def test_openapi_schema_describes_installed_dataset_and_style_routes(self):
        response = self.get_api("/api/v4/openapi.json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"].split(";")[0], "application/vnd.oai.openapi+json")
        schema = response.json()
        self.assertEqual(schema["openapi"], "3.1.0")
        self.assertEqual(schema["servers"][0]["url"], "/api/v4")
        self.assertIn("/datasets/", schema["paths"])
        self.assertIn("/groups/", schema["paths"])
        self.assertIn("/group-categories/", schema["paths"])
        self.assertIn("/styles/", schema["paths"])
        self.assertIn("/{collection}/schema/", schema["paths"])
        self.assertNotIn("/schema/{collection}/", schema["paths"])
        self.assertIn("/metadata/form-schema/", schema["paths"])
        self.assertTrue(any(path in schema["paths"] for path in ("/resources/{pk}/thumbnail/", "/resources/{id}/thumbnail/")))
        if (
            find_spec("geonoxt") is not None
            and find_spec("geonoxt.oidc_logout") is not None
        ):
            self.assertIn("/o/.well-known/openid-configuration/", schema["paths"])
            discovery = schema["paths"][
                "/o/.well-known/openid-configuration/"
            ]["get"]["responses"]["200"]["content"]
            self.assertIn("application/json", discovery)
            self.assertNotIn("application/vnd.api+json", discovery)
        content = schema["paths"]["/datasets/"]["get"]["responses"]["200"]["content"]
        self.assertIn("application/vnd.api+json", content)
        path = "/reqrules/"
        self.assertIn(path, schema["paths"])
        response_content = schema["paths"][path]["get"]["responses"]["200"]["content"]
        self.assertIn("application/json", response_content)
        response_schema = response_content["application/json"]["schema"]
        if "$ref" in response_schema:
            component = response_schema["$ref"].rsplit("/", 1)[-1]
            response_schema = schema["components"]["schemas"][component]
        self.assertIn("rules", response_schema["properties"])

    def test_resource_discovery_schema_lists_client_fields_and_execution_relationship(self):
        response = self.get_api("/api/v4/resources/schema/")
        self.assertEqual(response.status_code, 200)
        contract = response.json()["resource"]
        self.assertIn("raw-abstract", contract["properties"]["attributes"]["properties"])
        self.assertIn("executions", contract["properties"]["relationships"]["properties"])

    def test_catalog_discovery_schema_lists_group_category_count_projection(self):
        contract = self.get_api("/api/v4/group-categories/schema/").json()["resource"]
        fields = contract["properties"]["attributes"]["properties"]
        self.assertTrue({"group-count", "resource-counts", "detail-url"}.issubset(fields))

    def test_openapi_schema_accepts_application_json(self):
        response = self.client.get("/api/v4/openapi.json", HTTP_HOST="api", HTTP_ACCEPT="application/json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"].split(";")[0], "application/json")
        self.assertEqual(response.json()["openapi"], "3.1.0")

    def test_query_contracts_are_documented_with_shared_jsonapi_pagination(self):
        response = self.get_api("/api/v4/openapi.json")
        self.assertEqual(response.status_code, 200)
        paths = response.json()["paths"]

        def query(path, method="get"):
            operation = paths[path][method]
            return {
                parameter["name"]: parameter
                for parameter in operation.get("parameters", [])
                if parameter.get("in") == "query"
            }

        paginated = (
            "/assets/", "/categories/", "/datasets/", "/documents/", "/executions/",
            "/facets/{facet}/", "/favorites/", "/geoapps/", "/group-categories/", "/groups/",
            "/groups/{id}/{relation}/", "/harvesters/", "/harvesters/{id}/harvestable-resources/",
            "/harvesting-sessions/", "/keywords/", "/licenses/", "/management/jobs/", "/maps/",
            "/metadata/options/{kind}/", "/regions/", "/resources/", "/restriction-code-types/",
            "/spatial-representation-types/", "/styles/", "/thesaurus-keywords/",
            "/uploads/limits/parallelism/", "/uploads/limits/sizes/", "/users/",
            "/users/{id}/{relation}/", "/resources/{id}/linked-resources/",
        )
        for path in paginated:
            with self.subTest(path=path):
                parameters = query(path)
                self.assertTrue({"page[number]", "page[size]"}.issubset(parameters))
                self.assertIn("One-based", parameters["page[number]"]["description"])
                self.assertIn("defaults to 25", parameters["page[size]"]["description"])
                self.assertIn("1 to 100", parameters["page[size]"]["description"])
                self.assertEqual(
                    parameters["page[number]"]["schema"],
                    {"type": "integer", "minimum": 1, "default": 1},
                )
                self.assertEqual(
                    parameters["page[size]"]["schema"],
                    {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
                )

        expected = {
            "/assets/": {"filter[ids]", "filter[title]", "filter[type]"},
            "/executions/": {"filter[resource]"},
            "/facets/": {"include-topics", "include-config", "include-links", "lang", "filter[search]"},
            "/facets/{facet}/": {"key", "topic-contains", "lang", "include-config", "filter[search]"},
            "/favorites/": {"filter[search]", "sort", "fields[resources]", "preset"},
            "/datasets/{id}/attributes/": {"include"},
            "/harvesters/": {"filter[name]", "filter[status]"},
            "/harvesting-sessions/": {"filter[harvester]", "sort"},
            "/management/jobs/": {"filter[command]"},
            "/metadata/form-schema/": {"lang"},
            "/metadata/instances/{id}/": {"lang"},
            "/metadata/instances/{id}/schema/": {"lang"},
            "/metadata/options/{kind}/": {"q", "filter[search]", "thesaurus", "sysid", "exclude"},
            "/resources/{id}/linked-resources/": {"filter[direction]", "filter[search]", "sort", "fields[resources]", "preset"},
            "/identity/users/": {"page", "page[number]", "page[size]"},
        }
        for path, names in expected.items():
            with self.subTest(path=path):
                self.assertTrue(names.issubset(query(path)))

        identity_page_size = query("/identity/users/")["page[size]"]["schema"]
        self.assertEqual(
            identity_page_size,
            {"type": "integer", "minimum": 1, "maximum": 100, "default": 100},
        )
        identity_page_number = query("/identity/users/")["page[number]"]["schema"]
        self.assertEqual(
            identity_page_number,
            {"type": "integer", "minimum": 1, "maximum": 1000000, "default": 1},
        )
        identity_page_alias = query("/identity/users/")["page"]["schema"]
        self.assertEqual(
            identity_page_alias,
            {"type": "integer", "minimum": 1, "maximum": 1000000, "default": 1},
        )

        resource_query = query("/resources/")
        self.assertEqual(resource_query["filter[approved]"]["schema"]["type"], "boolean")
        self.assertEqual(resource_query["filter[published]"]["schema"]["type"], "boolean")
        self.assertEqual(resource_query["filter[metadata-only]"]["schema"]["type"], "string")
        self.assertIn("true selects metadata-only resources", resource_query["filter[metadata-only]"]["description"])
        self.assertIn("false selects regular resources", resource_query["filter[metadata-only]"]["description"])
        self.assertIn("any opts into the detail visibility rules", resource_query["filter[metadata-only]"]["description"])
        group_query = query("/groups/")
        self.assertEqual(group_query["filter[title]"]["schema"]["type"], "string")
        self.assertIn("Exact GroupProfile title", group_query["filter[title]"]["description"])
        self.assertIn("auth.Group", group_query["filter[auth-group-ids]"]["description"])
        self.assertNotIn("filter[with-resources]", group_query)
        for path in ("/categories/", "/restriction-code-types/", "/spatial-representation-types/"):
            self.assertEqual(query(path)["filter[is-choice]"]["schema"]["type"], "boolean")
        self.assertEqual(query("/regions/")["filter[parent]"]["schema"]["type"], "integer")
        for name in ("filter[id]", "filter[layer]", "filter[dataset]"):
            self.assertEqual(query("/styles/")[name]["schema"]["type"], "integer")
        execution_query = query("/executions/")
        self.assertEqual(execution_query["filter[resource]"]["schema"]["type"], "integer")
        self.assertIn("comma-separated", execution_query["filter[action]"]["description"])
        self.assertIn("sort", execution_query)
        user_query = query("/users/")
        self.assertIn("service", user_query["filter[resource-type]"]["description"])
        self.assertIn("layer aliases dataset", user_query["filter[resource-type]"]["description"])
        harvester_query = query("/harvesters/")
        self.assertIn("ready", harvester_query["filter[status]"]["description"])
        self.assertIn("checking-availability", harvester_query["filter[status]"]["description"])
        self.assertIn("related resource kind", query("/categories/")["filter[resource-type]"]["description"])
        self.assertIn("dataset", query("/styles/")["filter[layer]"]["description"])
        self.assertIn("Resource filters require this to be true", query("/facets/")["include-topics"]["description"])
        self.assertIn("One-based", query("/resources/{id}/linked-resources/")["page[number]"]["description"])

        for path in (
            "/harvesters/{id}/", "/harvesting-sessions/{id}/", "/uploads/limits/parallelism/{id}/",
            "/uploads/limits/sizes/{id}/", "/identity/users/{identifier}/",
        ):
            with self.subTest(path=path):
                self.assertFalse(query(path))

        self.assertNotIn("sort", query("/facets/"))
        self.assertNotIn("sort", query("/facets/{facet}/"))
        self.assertNotIn("page[size]", query("/harvesting-sessions/{id}/"))
        methods = {"get", "post", "put", "patch", "delete"}
        self.assertEqual(methods & set(paths["/harvesters/"]), {"get", "post"})
        self.assertEqual(methods & set(paths["/harvesters/{id}/"]), {"get", "put", "patch", "delete"})
        self.assertEqual(methods & set(paths["/uploads/limits/sizes/"]), {"get", "post"})
        self.assertEqual(methods & set(paths["/uploads/limits/sizes/{id}/"]), {"get"})

    def test_discovery_and_openapi_filter_sets_match_each_collection_contract(self):
        openapi = self.get_api("/api/v4/openapi.json").json()
        root = self.get_api("/api/v4/").json()
        expected_filter_contracts = {
            "assets": {"filter[ids]", "filter[title]", "filter[type]"},
            "executions": {"filter[resource]", "filter[action]"},
            "facets": {f"filter[{name}]" for name in resource_filter_fields()},
            "harvesters": {"filter[name]", "filter[status]"},
            "harvesting-sessions": {"filter[harvester]"},
        }
        for collection, expected in expected_filter_contracts.items():
            self.assertIn(collection, root["collections"])
            contract_response = self.client.get(urlsplit(root["collections"][collection]).path, HTTP_HOST="api")
            self.assertEqual(contract_response.status_code, 200, collection)
            self.assertEqual(set(contract_response.json().get("filters", [])), expected, collection)

        for collection, url in root["collections"].items():
            contract_response = self.client.get(urlsplit(url).path, HTTP_HOST="api")
            self.assertEqual(contract_response.status_code, 200, collection)
            contract = contract_response.json()
            if "filters" not in contract or f"/{collection}/" not in openapi["paths"]:
                continue
            operation = openapi["paths"][f"/{collection}/"].get("get", {})
            documented = {
                parameter["name"] for parameter in operation.get("parameters", [])
                if parameter.get("in") == "query" and parameter.get("name", "").startswith("filter[")
            }
            with self.subTest(collection=collection):
                self.assertEqual(documented, set(contract["filters"]))

    def test_filter_sets_are_scoped_to_users_and_resource_subtypes(self):
        openapi = self.get_api("/api/v4/openapi.json").json()["paths"]

        def filter_names(path):
            return {
                parameter["name"] for parameter in openapi[path]["get"].get("parameters", [])
                if parameter.get("in") == "query" and parameter.get("name", "").startswith("filter[")
            }

        user_filters = {
            "filter[ids]", "filter[exclude-ids]", "filter[owners-only]", "filter[is-superuser]",
            "filter[resource-type]", "filter[resource-title]", "filter[group]", "filter[username]",
            "filter[search]",
        }
        self.assertEqual(filter_names("/users/"), user_filters)
        self.assertNotIn("filter[bbox]", filter_names("/users/"))
        self.assertIn("filter[bbox]", filter_names("/resources/"))
        common_resource_filters = {
            "id", "ids", "exclude-ids", "owner-ids", "categories", "keywords", "regions", "uuid",
            "title", "owner", "category", "group", "keyword", "keyword-all", "thesaurus-keyword",
            "region", "published", "approved", "featured", "advertised", "favorite", "search", "bbox",
            "metadata-only",
        }
        scoped_resource_filters = {
            "resources": common_resource_filters | {
                "alternate", "alternates", "resource-type", "resource-types", "application-type",
                "application-types", "subtype", "subtypes",
            },
            "datasets": common_resource_filters | {"alternate", "alternates", "subtype", "subtypes"},
            "maps": common_resource_filters,
            "documents": common_resource_filters | {"subtype", "subtypes"},
            "geoapps": common_resource_filters | {"application-type", "application-types"},
        }
        resource_kinds = {"resources": None, "datasets": "dataset", "maps": "map", "documents": "document", "geoapps": "geoapp"}
        for collection, resource_kind in resource_kinds.items():
            with self.subTest(collection=collection):
                declared = set(resource_contracts[collection]["filters"])
                expected = scoped_resource_filters[collection]
                self.assertEqual(resource_filter_fields(resource_kind), expected)
                self.assertEqual(declared, {f"filter[{name}]" for name in expected})
                self.assertEqual(filter_names(f"/{collection}/"), declared)

        self.assertNotIn("filter[type]", filter_names("/resources/"))
        self.assertNotIn("filter[resource-type]", filter_names("/datasets/"))
        self.assertNotIn("filter[application-type]", filter_names("/documents/"))
        self.assertNotIn("filter[subtype]", filter_names("/maps/"))
        self.assertIn("filter[application-type]", filter_names("/geoapps/"))

        user_contract = self.get_api("/api/v4/users/schema/").json()
        self.assertEqual(set(user_contract["filters"]), user_filters)
        self.assertIn("service-count", user_contract["resource"]["properties"]["attributes"]["properties"])
        user_parameters = {
            parameter["name"]: parameter
            for parameter in openapi["/users/"]["get"].get("parameters", [])
            if parameter.get("in") == "query"
        }
        self.assertIn("visible-resource counts", user_parameters["filter[resource-type]"]["description"])
        self.assertIn("visible-resource counts", user_parameters["filter[resource-title]"]["description"])

    def test_filter_sets_match_every_collection_domain(self):
        openapi = self.get_api("/api/v4/openapi.json").json()["paths"]

        def filter_names(path):
            return {
                parameter["name"] for parameter in openapi[path]["get"].get("parameters", [])
                if parameter.get("in") == "query" and parameter.get("name", "").startswith("filter[")
            }

        resource_filters = {f"filter[{name}]" for name in resource_filter_fields()}
        expected = {
            "/assets/": {"filter[ids]", "filter[title]", "filter[type]"},
            "/categories/": {"filter[ids]", "filter[identifier]", "filter[is-choice]", "filter[search]", "filter[with-resources]", "filter[resource-type]", "filter[resource-title]"},
            "/regions/": {"filter[ids]", "filter[code]", "filter[name]", "filter[parent]", "filter[search]", "filter[with-resources]", "filter[resource-type]", "filter[resource-title]"},
            "/keywords/": {"filter[ids]", "filter[slug]", "filter[name]", "filter[search]", "filter[with-resources]", "filter[resource-type]", "filter[resource-title]"},
            "/thesaurus-keywords/": {"filter[ids]", "filter[id]", "filter[alt-label]", "filter[thesaurus]", "filter[search]", "filter[with-resources]", "filter[resource-type]", "filter[resource-title]"},
            "/group-categories/": {"filter[ids]", "filter[slug]", "filter[name]", "filter[search]", "filter[with-resources]", "filter[resource-type]", "filter[resource-title]"},
            "/licenses/": {"filter[ids]", "filter[identifier]", "filter[name]", "filter[search]"},
            "/restriction-code-types/": {"filter[ids]", "filter[identifier]", "filter[is-choice]", "filter[search]"},
            "/spatial-representation-types/": {"filter[ids]", "filter[identifier]", "filter[is-choice]", "filter[search]"},
            "/users/": {"filter[ids]", "filter[exclude-ids]", "filter[owners-only]", "filter[is-superuser]", "filter[resource-type]", "filter[resource-title]", "filter[group]", "filter[username]", "filter[search]"},
            "/groups/": {"filter[ids]", "filter[exclude-ids]", "filter[auth-group-ids]", "filter[title]", "filter[slug]", "filter[access]", "filter[category]", "filter[category-ids]", "filter[category-slugs]", "filter[search]"},
            "/styles/": {"filter[ids]", "filter[id]", "filter[title]", "filter[name]", "filter[layer]", "filter[dataset]"},
            "/executions/": {"filter[resource]", "filter[action]"},
            "/facets/": resource_filters,
            "/facets/{facet}/": resource_filters,
            "/favorites/": resource_filters - {"filter[favorite]"},
            "/harvesters/": {"filter[name]", "filter[status]"},
            "/harvesting-sessions/": {"filter[harvester]"},
            "/management/jobs/": {"filter[command]"},
            "/metadata/options/{kind}/": {"filter[search]"},
            "/resources/{id}/linked-resources/": resource_filters | {"filter[direction]"},
        }
        for path, filters in expected.items():
            with self.subTest(path=path):
                self.assertEqual(filter_names(path), filters)

    def test_metadata_option_parameters_document_their_kind_scope(self):
        operation = self.get_api("/api/v4/openapi.json").json()["paths"]["/metadata/options/{kind}/"]["get"]
        parameters = {
            parameter["name"]: parameter
            for parameter in operation.get("parameters", [])
            if parameter.get("in") == "query"
        }
        self.assertIn("only when kind=thesaurus-keywords", parameters["thesaurus"]["description"])
        self.assertIn("only when kind=thesaurus-keywords", parameters["sysid"]["description"])
        self.assertIn("only when kind=resources", parameters["exclude"]["description"])

    def test_detail_routes_reject_collection_filters_and_hide_them_from_openapi(self):
        openapi = self.get_api("/api/v4/openapi.json").json()["paths"]
        detail_collections = (
            "resources", "datasets", "maps", "documents", "geoapps", "users", "categories", "regions",
            "keywords", "thesaurus-keywords", "group-categories", "licenses", "restriction-code-types",
            "spatial-representation-types", "styles",
        )
        for collection in detail_collections:
            path = next(
                candidate for candidate in openapi
                if candidate.startswith(f"/{collection}/{{") and candidate.endswith("}/")
            )
            query_names = {
                parameter["name"] for parameter in openapi[path]["get"].get("parameters", [])
                if parameter.get("in") == "query"
            }
            with self.subTest(collection=collection):
                self.assertFalse(any(name.startswith("filter[") for name in query_names))
                self.assertNotIn("sort", query_names)
                self.assertNotIn("page[number]", query_names)
                self.assertNotIn("page[size]", query_names)

        rejected_detail_queries = (
            "/api/v4/users/1/?filter%5Bbbox%5D=0%2C0%2C1%2C1",
            "/api/v4/categories/1/?filter%5Bbbox%5D=0%2C0%2C1%2C1",
            "/api/v4/styles/1/?filter%5Bbbox%5D=0%2C0%2C1%2C1",
            "/api/v4/maps/synthetic/?filter%5Balternate%5D=synthetic",
            "/api/v4/resources/1/?sort=title",
        )
        for path in rejected_detail_queries:
            with self.subTest(path=path):
                response = self.get_api(path)
                self.assertEqual(response.status_code, 400)
                self.assertIn("errors", response.json())

    def test_runtime_rejects_filters_from_other_resource_scopes_before_querying(self):
        for path, query in (
            # Collection filters must stay within the data domain of each route.
            ("/api/v4/users/", "filter%5Bbbox%5D=0%2C0%2C1%2C1"),
            ("/api/v4/groups/", "filter%5Bbbox%5D=0%2C0%2C1%2C1"),
            ("/api/v4/categories/", "filter%5Bbbox%5D=0%2C0%2C1%2C1"),
            ("/api/v4/group-categories/", "filter%5Baccess%5D=private"),
            ("/api/v4/regions/", "filter%5Bpublished%5D=true"),
            ("/api/v4/keywords/", "filter%5Bstatus%5D=active"),
            ("/api/v4/thesaurus-keywords/", "filter%5Baccess%5D=public"),
            ("/api/v4/group-categories/", "filter%5Bowners-only%5D=true"),
            ("/api/v4/licenses/", "filter%5Bbbox%5D=0%2C0%2C1%2C1"),
            ("/api/v4/restriction-code-types/", "filter%5Bresource-type%5D=dataset"),
            ("/api/v4/spatial-representation-types/", "filter%5Bresource-type%5D=dataset"),
            ("/api/v4/styles/", "filter%5Bbbox%5D=0%2C0%2C1%2C1"),
            ("/api/v4/styles/", "filter%5Bcommand%5D=import"),
            ("/api/v4/assets/", "filter%5Bbbox%5D=0%2C0%2C1%2C1"),
            ("/api/v4/assets/", "filter%5Bresource-type%5D=dataset"),
            ("/api/v4/facets/?include-topics=true", "filter%5Bstatus%5D=active"),
            ("/api/v4/harvesting-sessions/", "filter%5Bname%5D=synthetic"),
            ("/api/v4/metadata/options/resources/", "filter%5Bstatus%5D=active"),
            ("/api/v4/metadata/options/thesaurus-keywords/", "filter%5Bharvester%5D=1"),
            ("/api/v4/maps/", "filter%5Balternate%5D=synthetic"),
            ("/api/v4/documents/", "filter%5Balternates%5D=synthetic"),
            ("/api/v4/geoapps/", "filter%5Balternate%5D=synthetic"),
            ("/api/v4/resources/", "filter%5Btype%5D=dataset"),
            ("/api/v4/datasets/", "filter%5Bresource-type%5D=dataset"),
            ("/api/v4/datasets/", "filter%5Bapplication-type%5D=dataset"),
            ("/api/v4/maps/", "filter%5Bsubtype%5D=vector"),
            ("/api/v4/documents/", "filter%5Bapplication-type%5D=document"),
            ("/api/v4/geoapps/", "filter%5Bsubtype%5D=vector"),
            ("/api/v4/geoapps/", "filter%5Bresource-type%5D=geoapp"),
        ):
            with self.subTest(path=path, query=query):
                path, *query_prefix = path.split("?", 1)
                query_string = "&".join([*query_prefix, query])
                response = self.get_api(f"{path}?{query_string}")
                self.assertEqual(response.status_code, 400)
                self.assertIn("errors", response.json())

    def test_runtime_filter_allowlists_match_every_collection_operation(self):
        paths = self.get_api("/api/v4/openapi.json").json()["paths"]
        collection_operations = (
            ("/assets/", "/assets/"),
            ("/categories/", "/categories/"),
            ("/datasets/", "/datasets/"),
            ("/documents/", "/documents/"),
            ("/executions/", "/executions/"),
            ("/facets/", "/facets/"),
            ("/facets/categories/", "/facets/{facet}/"),
            ("/favorites/", "/favorites/"),
            ("/geoapps/", "/geoapps/"),
            ("/group-categories/", "/group-categories/"),
            ("/groups/", "/groups/"),
            ("/harvesters/", "/harvesters/"),
            ("/harvesting-sessions/", "/harvesting-sessions/"),
            ("/identity/users/", "/identity/users/"),
            ("/keywords/", "/keywords/"),
            ("/licenses/", "/licenses/"),
            ("/management/jobs/", "/management/jobs/"),
            ("/maps/", "/maps/"),
            ("/metadata/options/resources/", "/metadata/options/{kind}/"),
            ("/regions/", "/regions/"),
            ("/resources/", "/resources/"),
            ("/restriction-code-types/", "/restriction-code-types/"),
            ("/spatial-representation-types/", "/spatial-representation-types/"),
            ("/styles/", "/styles/"),
            ("/thesaurus-keywords/", "/thesaurus-keywords/"),
            ("/users/", "/users/"),
        )

        def filters_for(operation_path):
            return {
                parameter["name"][7:-1]
                for parameter in paths[operation_path]["get"].get("parameters", [])
                if parameter.get("in") == "query"
                and parameter.get("name", "").startswith("filter[")
                and parameter["name"].endswith("]")
            }

        all_filters = set().union(*(filters_for(operation) for _, operation in collection_operations))
        all_filters.add("__unsupported__")
        client = APIClient()
        client.force_authenticate(user=SimpleNamespace(
            pk=1,
            id=1,
            username="api-v4-contract-admin",
            is_authenticated=True,
            is_anonymous=False,
            is_active=True,
            is_staff=True,
            is_superuser=True,
            has_perm=lambda *_args, **_kwargs: True,
            has_module_perms=lambda *_args, **_kwargs: True,
        ))

        for request_path, operation_path in collection_operations:
            supported = filters_for(operation_path)
            for name in sorted(all_filters - supported):
                query = urlencode({f"filter[{name}]": "synthetic"})
                if request_path == "/facets/":
                    query = f"include-topics=true&{query}"
                with self.subTest(path=request_path, filter=name):
                    response = client.get(f"/api/v4{request_path}?{query}", HTTP_HOST="api")
                    self.assertEqual(response.status_code, 400)
                    if request_path == "/identity/users/":
                        # This machine-to-machine route deliberately keeps its
                        # documented non-JSON:API response shape for GeoServer.
                        self.assertTrue(response.json())
                    else:
                        self.assertIn("errors", response.json())

    def test_each_typed_resource_collection_rejects_every_out_of_scope_resource_filter(self):
        for collection, resource_kind in (
            ("datasets", "dataset"),
            ("maps", "map"),
            ("documents", "document"),
            ("geoapps", "geoapp"),
        ):
            allowed = resource_filter_fields(resource_kind)
            for name in FILTERS - allowed:
                with self.subTest(collection=collection, filter=name):
                    response = self.get_api(
                        f"/api/v4/{collection}/?filter%5B{name}%5D=synthetic"
                    )
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("errors", response.json())

    def test_sort_grammar_is_shared_and_rejects_duplicate_or_empty_fields(self):
        self.assertEqual(parse_sort_fields("title,-created"), ["title", "-created"])
        self.assertEqual(parse_sort_fields(None, default="-created"), ["-created"])
        for invalid in ("", "title,", "title,-title", "title,title"):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                parse_sort_fields(invalid)

    def test_user_collection_and_detail_methods_match_dispatch(self):
        schema = self.get_api("/api/v4/openapi.json").json()["paths"]
        methods = {"get", "post", "put", "patch", "delete"}
        self.assertEqual(methods & set(schema["/users/"]), {"get", "post"})
        self.assertEqual(methods & set(schema["/users/{id}/"]), {"get", "patch", "delete"})

        unsupported = (
            (self.client.patch, "/api/v4/users/"),
            (self.client.delete, "/api/v4/users/"),
            (self.client.post, "/api/v4/users/1/"),
        )
        for request, path in unsupported:
            with self.subTest(path=path, method=request.__name__):
                response = request(path, data="{}", content_type="application/json", HTTP_HOST="api")
                self.assertEqual(response.status_code, 405)

    @override_settings(ROOT_URLCONF="geonoxt.urls_gsxt_api_v4_overlay")
    def test_injected_root_urlconf_composes_v4_with_existing_routes(self):
        self.assertEqual(resolve("/api/v4/openapi.json").url_name, "api-v4-openapi")
        resolve("/api/v2/metadata/schema/")
        self.assertEqual(
            resolve("/gsxt/datasets/123/netcdf/").url_name,
            "gsxt_dataset_netcdf_export",
        )
        self.assertEqual(resolve("/o/logout/").url_name, "gsxt_oidc_logout")

    def test_public_docs_pages_use_first_party_assets(self):
        for name, script in (("swagger", "swagger-ui-bundle.js"), ("redoc", "redoc.standalone.js")):
            with self.subTest(name=name):
                response = self.get_api(f"/api/v4/{name}/")
                self.assertContains(response, f"../docs-assets/{script}")
                self.assertIn("connect-src 'self'", response.headers["Content-Security-Policy"])
                asset = self.get_api(f"/api/v4/docs-assets/{script}")
                self.assertEqual(asset.status_code, 200)
                self.assertEqual(asset.headers["X-Content-Type-Options"], "nosniff")
        with self.assertRaises(Http404):
            public_asset(RequestFactory().get("/api/v4/docs-assets/unlisted.js"), "unlisted.js")

    @override_settings(API_LOCKDOWN=True)
    def test_lockdown_keeps_operations_protected_but_reference_is_complete(self):
        canonical = self.get_api("/api/v4/openapi.json")
        self.assertEqual(canonical.status_code, 200)
        self.assertEqual(self.get_api("/api/v4/").status_code, 200)
        self.assertEqual(self.get_api("/api/v4/schema/").status_code, 200)
        for name in ("swagger/", "redoc/"):
            response = self.get_api(f"/api/v4/{name}")
            self.assertContains(response, "../openapi.json")
            self.assertIn("no-store", response["Cache-Control"])

        response = self.get_api("/api/v4/openapi-public.json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        public = response.json()
        self.assertEqual(canonical.json(), public)
        self.assertEqual(public["openapi"], "3.1.0")
        self.assertEqual(public["servers"], [{"url": "/api/v4"}])

        def operations(schema):
            return {(path, method) for path, item in schema["paths"].items()
                    for method in item if method in {"get", "post", "put", "patch", "delete"}}

        self.assertGreater(len(operations(public)), 100)
        self.assertIn("filter[ids]", str(public["paths"]["/resources/"]))
        self.assertIn("post", public["paths"]["/resources/"])
        self.assertTrue(any("delete" in public["paths"].get(path, {}) for path in ("/resources/{pk}/", "/resources/{id}/")))
        self.assertIn("post", public["paths"]["/identity/token-info/"])
        self.assertIn("get", public["paths"]["/management/jobs/"])
        self.assertIn("get", public["paths"]["/styles/"])
        self.assertTrue(public["paths"]["/userinfo/"]["get"]["security"])
        self.assertNotIn({}, public["paths"]["/userinfo/"]["get"]["security"])
        self.assertTrue(all(not path.startswith(("/api/v2/", "/admin/", "/api/v4/"))
                            for path in public["paths"]))
        # Having the contract does not allow access to privileged operations.
        self.assertIn(self.get_api("/api/v4/userinfo/").status_code, (401, 403))
        self.assertIn(self.client.post("/api/v4/identity/token-info/", HTTP_HOST="api",
                                       data={"token": "fixture"}).status_code, (401, 403))

    def test_public_redaction_does_not_drop_named_properties_or_responses(self):
        schema = {
            "servers": [{"url": "https://internal.example"}],
            "paths": {"/items/": {"post": {
                "example": {"secret": "FIXTURE-SENSITIVE"},
                "parameters": [
                    {"in": "query", "name": "page[size]", "schema": {"type": "integer", "default": 25}},
                    {"in": "query", "name": "filter[secret]", "schema": {"type": "string", "default": "FIXTURE-SENSITIVE"}},
                ],
                "responses": {"default": {"description": "Fallback response"}},
            }}},
            "components": {"schemas": {"Item": {
                "properties": {
                    "default": {"type": "string", "default": "FIXTURE-SENSITIVE"},
                    "examples": {"type": "object", "examples": ["FIXTURE-SENSITIVE"]},
                },
            }}},
        }
        public = _public_contract(schema)
        self.assertEqual(public["servers"], [{"url": "/api/v4"}])
        self.assertNotIn("FIXTURE-SENSITIVE", str(public))
        parameters = public["paths"]["/items/"]["post"]["parameters"]
        self.assertEqual(parameters[0]["schema"]["default"], 25)
        self.assertNotIn("default", parameters[1]["schema"])
        self.assertIn("default", public["paths"]["/items/"]["post"]["responses"])
        self.assertEqual(set(public["components"]["schemas"]["Item"]["properties"]), {"default", "examples"})

    @override_settings(API_LOCKDOWN=True)
    def test_public_generation_uses_no_caller_context(self):
        with patch("veogeo_geonode_api.public_docs.OpenAPISchemaView.generator_class") as factory:
            factory.return_value.get_schema.return_value = {
                "openapi": "3.1.0", "info": {"title": "fixture"}, "paths": {},
            }
            response = public_schema(RequestFactory().get("/api/v4/openapi-public.json",
                                                         HTTP_AUTHORIZATION="Bearer FIXTURE"))
            self.assertIsInstance(response, Response)
            self.assertEqual(response.accepted_renderer.media_type, "application/vnd.oai.openapi+json")
            self.assertEqual(response.status_code, 200)
            factory.assert_called_once_with(urlconf="veogeo_geonode_api.api_urls")
            factory.return_value.get_schema.assert_called_once_with(request=None, public=True)

    @override_settings(CSRF_COOKIE_HTTPONLY=True)
    def test_swagger_only_embeds_masked_csrf_in_signed_in_https(self):
        cases = [(False, True, True, False), (False, False, True, False),
                 (True, False, True, True), (True, False, False, False),
                 (True, True, False, False), (True, True, True, True)]
        for signed_in, full, secure, expected in cases:
            with self.subTest(signed_in=signed_in, full=full, secure=secure):
                path = "/api/v4/swagger/?" + ("schema=full" if full else "")
                request = RequestFactory().get(path, secure=secure)
                request.user = SimpleNamespace(is_authenticated=signed_in)
                response = public_swagger(request)
                self.assertIn("no-store", response["Cache-Control"])
                if expected:
                    self.assertRegex(response.content.decode(), r'data-csrf-token="[A-Za-z0-9]{64}"')
                    self.assertIn(b'data-csrf-header="X-CSRFTOKEN"', response.content)
                else:
                    self.assertNotIn(b"data-csrf-token", response.content)
                    self.assertNotIn(b"data-csrf-header", response.content)
