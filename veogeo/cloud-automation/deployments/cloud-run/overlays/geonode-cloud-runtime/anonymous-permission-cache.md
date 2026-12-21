# Permission cache invalidation

The pinned GeoNoXT source a1b7778d562447df7b759fae7661c246ec481cea
can cache empty, anonymous, or virtual permissions that Guardian does not
enumerate. The maintained patch clears all cached identities for a changed
resource, all resource keys for an invalidated anonymous profile, and affected
group/member keys when a group changes. The operations use batches of 1000
keys. Other resource entries remain intact.

The patch runs in prepare_context.py after acl-test-compat.patch. The
Cloud Run promotion executes geonode.security.tests against the candidate
image, including test_delete_resource_permissions_cache_function.
