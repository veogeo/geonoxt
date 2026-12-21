# Anonymous permission cache invalidation

The pinned GeoNoXT source a1b7778d562447df7b759fae7661c246ec481cea
can cache anonymous permissions obtained through groups or virtual rules.
Guardian may return no resources when asked for the anonymous profile's
direct permissions. The maintained patch clears anonymous resource keys in
batches of 1000 when that profile is invalidated. Other users' resource
keys retain the existing invalidation behavior. Group changes also clear
the affected group and member keys across resources, including cached empty
results that Guardian cannot enumerate. The scan uses batches of 1000.

The patch runs in prepare_context.py after acl-test-compat.patch. The
Cloud Run promotion executes geonode.security.tests against the candidate
image, including test_delete_resource_permissions_cache_function.
