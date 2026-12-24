"""Read-only differential checks against a deployed GeoNoXT API.

Usage: python integration/compare_public.py BASE_URL > public-audit.json
The output contains counts, IDs and mismatch names, not response bodies.
"""

import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone


FAMILIES = {
    "base": ("resources", ""),
    "categories": ("categories", ""),
    "datasets": ("datasets", ""),
    "documents": ("documents", ""),
    "featured": ("resources", "&filter[featured]=true"),
    "geoapps": ("geoapps", ""),
    "group_profile": ("groups", ""),
    "groupcategory": ("group-categories", ""),
    "groups": ("groups", ""),
    "keywords": ("keywords", ""),
    "maps": ("maps", ""),
    "owners": ("users", "&filter[owners-only]=true"),
    "profiles": ("users", ""),
    "regions": ("regions", ""),
    "styles": ("styles", ""),
    "thesaurus/keywords": ("thesaurus-keywords", ""),
}
DETAIL_FAMILIES = ("base", "datasets", "documents", "geoapps", "maps")
FIELDS = {
    "abstract": "abstract", "advertised": "advertised", "created": "created", "date": "date",
    "date_type": "date-type", "featured": "featured", "is_approved": "is-approved",
    "is_published": "is-published", "language": "language", "last_updated": "last-updated",
    "metadata_only": "metadata-only", "srid": "srid", "subtype": "subtype",
    "temporal_extent_start": "temporal-extent-start", "temporal_extent_end": "temporal-extent-end",
    "thumbnail_url": "thumbnail-url", "title": "title", "uuid": "uuid",
    "resource_type": "application-type",
}


def fetch(base, path, *, v4=False):
    request = urllib.request.Request(
        base + path,
        headers={"Accept": "application/vnd.api+json" if v4 else "application/json"},
    )
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read()
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    data = None
                return {"status": response.status, "data": data}
        except urllib.error.HTTPError as error:
            return {"status": error.code, "data": None}
        except (TimeoutError, urllib.error.URLError):
            if attempt:
                return {"status": "NETWORK_ERROR", "data": None}
            time.sleep(0.3)


def page(base, family, *, v4=False, size=2, number=1):
    target, filters = FAMILIES[family]
    if v4:
        path = f"/api/v4/{target}/?page[number]={number}&page[size]={size}{filters}"
    else:
        path = f"/api/{family}/?limit={size}&offset={(number - 1) * size}"
    response = fetch(base, path, v4=v4)
    data = response["data"] or {}
    rows = data.get("data" if v4 else "objects", [])
    meta = data.get("meta", {})
    total = meta.get("page", {}).get("total") if v4 else meta.get("total_count")
    return {"status": response["status"], "total": total, "ids": [str(row["id"]) for row in rows]}


def all_ids(base, family, *, v4=False):
    first = page(base, family, v4=v4, size=100)
    if first["status"] != 200:
        return first
    ids = list(first["ids"])
    for number in range(2, (first["total"] - 1) // 100 + 2):
        next_page = page(base, family, v4=v4, size=100, number=number)
        if next_page["status"] != 200:
            return {"status": next_page["status"], "total": first["total"], "ids": ids}
        ids.extend(next_page["ids"])
    return {"status": 200, "total": first["total"], "ids": ids}


def equal_value(key, old, new):
    if old == new:
        return True
    # Tastypie omits the UTC marker that DRF appends to the same timestamp.
    return (key in {"created", "date", "last_updated"} and isinstance(old, str)
            and isinstance(new, str) and old + "Z" == new)


def compare_detail(base, family, pk):
    target = FAMILIES[family][0]
    old = fetch(base, f"/api/{family}/{pk}/")
    new = fetch(base, f"/api/v4/{target}/{pk}/", v4=True)
    if old["status"] != 200 or new["status"] != 200:
        return {"id": pk, "status": [old["status"], new["status"]]}
    legacy = old["data"]
    resource = new["data"]["data"]
    attrs = resource["attributes"]
    mismatches = [
        key for key, translated in FIELDS.items()
        if key in legacy and (translated not in attrs or not equal_value(key, legacy[key], attrs[translated]))
    ]
    if str(legacy.get("id")) != str(resource.get("id")):
        mismatches.append("id")
    return {"id": pk, "status": [200, 200], "mismatches": mismatches}


def main(base):
    base = base.rstrip("/")
    old_root = fetch(base, "/api/")
    new_root = fetch(base, "/api/v4/")
    if old_root["status"] != 200 or new_root["status"] != 200:
        raise RuntimeError("Both API indexes must respond 200")
    result = {
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "base_url": base,
        "authentication": "anonymous",
        "old_index_families": sorted(old_root["data"]),
        "v4_index_collections": sorted(new_root["data"]["collections"]),
        "lists": {}, "details": {}, "probes": {},
    }
    for family in FAMILIES:
        result["lists"][family] = {
            "target": FAMILIES[family][0],
            "legacy": page(base, family),
            "v4": page(base, family, v4=True),
        }
    for family in DETAIL_FAMILIES:
        old = all_ids(base, family)
        new = all_ids(base, family, v4=True)
        ids = sorted(set(old["ids"]) & set(new["ids"]), key=int)
        with ThreadPoolExecutor(max_workers=4) as pool:
            checks = list(pool.map(lambda pk: compare_detail(base, family, pk), ids))
        result["details"][family] = {
            "legacy_total": old["total"], "v4_total": new["total"],
            "ids_equal": set(old["ids"]) == set(new["ids"]),
            "checked": len(checks),
            "problems": [check for check in checks if check.get("mismatches") or check["status"] != [200, 200]],
        }
    result["probes"]["styles_full_legacy"] = fetch(base, "/api/styles/")["status"]
    result["probes"]["styles_full_v4"] = fetch(base, "/api/v4/styles/?page[size]=100", v4=True)["status"]
    for name, old, new in (
        ("reqrules", "/api/v2/reqrules", "/api/v4/reqrules/"),
        ("oidc_config", "/api/v2/oidc/config", "/api/v4/oidc/config"),
    ):
        a, b = fetch(base, old), fetch(base, new)
        result["probes"][name] = {
            "status": [a["status"], b["status"]],
            "json_equal": a["data"] == b["data"] if a["status"] == b["status"] == 200 else None,
        }
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        raise SystemExit("Usage: python integration/compare_public.py https://HOST")
    main(sys.argv[1])
