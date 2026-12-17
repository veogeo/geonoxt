# GeoWebCache storage and browser cache

Cloud Run creates a private regional Standard GCS bucket and grants the GeoServer
service account object access. The configuration script installs an enabled GCS
default blobstore through GWC's authenticated REST API. Configuration is shared
through pgconfig. Explicit per-layer blobstore selections remain unchanged.

The gateway overlay adds private browser caching to successful GWC tile images
with Last-Modified validators and their 304 responses. Authorization and Cookie
vary the cache. The default lifetime is 300 seconds. After expiry, the next
request revalidates with the server. A forced reload can bypass the browser's
fresh copy. GWC tiles may also need truncation after a style or data change.

Cloud Run controls the lifetime with `gwc_browser_tile_cache_seconds`.
The Compose overlay uses `NOXT_BROWSER_TILE_CACHE_SECONDS` with the same
default. Both require the gateway image containing the overlay. Compose retains
its existing local GWC store unless explicitly configured for another backend.

GCS provides durable shared storage across instances. Latency depends on network,
object operations and the rendered tile size. Storage and operations incur GCS
charges. Browser hits during the fresh period avoid the gateway request entirely.
