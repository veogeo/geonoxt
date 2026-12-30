# Upload settings API v4 contract

The upload-settings plugin exposes size and parallelism limits at:

| Route | Methods |
| --- | --- |
| `/api/v4/uploads/limits/sizes/` | `GET` collection, staff/superuser `POST` create |
| `/api/v4/uploads/limits/sizes/{slug}/` | `GET` detail |
| `/api/v4/uploads/limits/parallelism/` | `GET` collection, staff/superuser `POST` create |
| `/api/v4/uploads/limits/parallelism/{slug}/` | `GET` detail |

Create accepts only the model fields: `slug`, `description`, and `max-size` for
size limits; `slug`, `description`, and `max-number` for parallelism limits.
The server maps kebab-case v4 fields to Django model names and validates with
`full_clean()`. Duplicate slugs return 409. Responses use the shared JSON:API
resource envelope and return the detail URL in both `Location` and `links.self`.
Collections use one-based `page[number]` and `page[size]` (default 25,
maximum 100); detail routes accept no query parameters.

The pinned upstream viewsets permit GET and POST only. V4 intentionally does not
add update or delete operations. Model defaults apply when the numeric limit is
omitted. Anonymous GET reads the same configured limits as the legacy endpoint;
`API_LOCKDOWN` does not turn a public collection into an empty result. POST
continues to require staff or superuser authorization.
