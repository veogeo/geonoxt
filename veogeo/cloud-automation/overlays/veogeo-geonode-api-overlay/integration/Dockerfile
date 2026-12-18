# syntax=docker/dockerfile:1
ARG GEONODE_IMAGE
FROM ${GEONODE_IMAGE}
# Same prepared context used by the GeoNoXT Cloud Run build.
COPY --from=geonode_context source/ /usr/src/geonode/
COPY --from=geonode_context requirements.txt taskferry-celery-requirements.txt /tmp/v4-cloud-deps/
COPY --from=api_packages . /suite/packages/
COPY --from=api_overlay tests/ /suite/tests/
COPY . /suite/integration/
WORKDIR /usr/src/geonode
RUN python -m pip install --no-cache-dir --no-deps -e /usr/src/geonode \
 && python -m pip install --no-cache-dir -r /tmp/v4-cloud-deps/taskferry-celery-requirements.txt /suite/packages/* \
 && python -c 'import django; from importlib.metadata import version; assert django.VERSION[:2] == (6, 1), django.get_version(); assert version("django-autocomplete-light") == "5.0.0"'
ENV PYTHONPATH=/suite:/suite/integration:/usr/src/geonode
ENV DJANGO_SETTINGS_MODULE=v4_it_settings
