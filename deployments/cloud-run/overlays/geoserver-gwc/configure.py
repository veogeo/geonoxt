#!/usr/bin/env python3
"""Configure the shared GWC default blobstore through the authenticated REST API."""
import base64
import os
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

project = os.environ["GWC_PROJECT"]
bucket = os.environ["GWC_BUCKET"]
url = os.environ["GWC_URL"].rstrip("/") + "/gwc/rest/blobstores"
password = subprocess.check_output([
    "gcloud", "secrets", "versions", "access", "latest", "--project", project,
    "--secret", os.environ["GWC_ADMIN_SECRET"],
]).strip()
auth = base64.b64encode(b"admin:" + password).decode()


def request(path, method="GET", data=None):
    req = urllib.request.Request(url + path, data=data, method=method, headers={
        "Authorization": "Basic " + auth, "Accept": "application/xml",
        "Content-Type": "application/xml",
    })
    with urllib.request.urlopen(req, timeout=90) as response:
        return response.read()


for attempt in range(20):
    try:
        stores = ET.fromstring(request(".xml"))
        break
    except (urllib.error.URLError, TimeoutError):
        if attempt == 19:
            raise
        time.sleep(15)

for item in stores.findall(".//blobStore"):
    name = item.findtext("name") or item.findtext("id") or item.text
    if not name:
        continue
    info = ET.fromstring(request("/" + name + ".xml"))
    if info.get("default") == "true" and name != "gcs-cache":
        raise RuntimeError("An explicit default blobstore already exists: " + name)
    if name == "gcs-cache":
        if info.tag != "GoogleCloudStorageBlobStore" or info.findtext("bucket") != bucket:
            raise RuntimeError("Existing gcs-cache differs from the requested bucket")
        if info.get("default") == "true" and info.findtext("enabled") == "true":
            print("GWC GCS default already configured")
            raise SystemExit(0)
        raise RuntimeError("Existing gcs-cache is not the enabled default; inspect before changing")

root = ET.Element("GoogleCloudStorageBlobStore", {"default": "true"})
for key, value in {
    "id": "gcs-cache", "enabled": "true", "bucket": bucket, "prefix": "tiles",
    "projectId": project, "useDefaultCredentialsChain": "true",
}.items():
    ET.SubElement(root, key).text = value
request("/gcs-cache.xml", "PUT", ET.tostring(root, encoding="utf-8", xml_declaration=True))
info = ET.fromstring(request("/gcs-cache.xml"))
if info.get("default") != "true" or info.findtext("bucket") != bucket:
    raise RuntimeError("GWC did not persist the requested default")
print("GWC GCS default configured")
