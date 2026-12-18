import json

from rest_framework.parsers import JSONParser
from rest_framework.renderers import BaseRenderer


class JSONAPIRenderer(BaseRenderer):
    media_type = "application/vnd.api+json"
    format = "jsonapi"
    charset = "utf-8"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if data is None:
            return b""
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str).encode(self.charset)


class JSONAPIParser(JSONParser):
    media_type = JSONAPIRenderer.media_type
