FROM geonode/geonode-base:latest-ubuntu-26.04@sha256:9e4016861b222a064c504be0bccb09e5e478383a0ee0430aa8a7d05495f5f5e3
ARG MAPSTORE_CLIENT_WHEEL_SHA256=f644e074eca33782dbeb7f76c3cf945eaa691ef171d7153f93249145c07d1170

LABEL maintainer="GeoNode development team"

ENV LC_ALL=C.UTF-8 \
    LANG=C.UTF-8 \
    PIP_RETRIES=10 \
    PIP_DEFAULT_TIMEOUT=120
COPY python-constraints.txt /opt/noxt-python-constraints.txt
ENV PIP_INDEX_URL=https://pypi.org/simple \
    PIP_CONSTRAINT=/opt/noxt-python-constraints.txt
WORKDIR /usr/src/geonode
ENV STATIC_ROOT=/usr/src/geonode/staticfiles/

RUN find /etc/apt -type f \( -name '*.list' -o -name '*.sources' \) -exec sed -i \
        -e 's|http://archive.ubuntu.com/ubuntu|https://archive.ubuntu.com/ubuntu|g' \
        -e 's|http://security.ubuntu.com/ubuntu|https://security.ubuntu.com/ubuntu|g' {} + \
    && apt-get update -y \
    && apt-get install -y --no-install-recommends \
    curl=8.18.0-1ubuntu2.8 \
    wget=1.25.0-2ubuntu4.4 \
    unzip=6.0-29ubuntu1 \
    libc-bin=2.43-2ubuntu2.9 \
    dirmngr=2.4.8-4ubuntu3.2 \
    gnupg=2.4.8-4ubuntu3.2 \
    gnupg-l10n=2.4.8-4ubuntu3.2 \
    gnupg-utils=2.4.8-4ubuntu3.2 \
    gnupg2=2.4.8-4ubuntu3.2 \
    gpg=2.4.8-4ubuntu3.2 \
    gpg-agent=2.4.8-4ubuntu3.2 \
    gpgconf=2.4.8-4ubuntu3.2 \
    gpg-wks-client=2.4.8-4ubuntu3.2 \
    gpgsm=2.4.8-4ubuntu3.2 \
    locales=2.43-2ubuntu2.9 \
    netcat-openbsd=1.234-1 \
    && sed -i -e 's/# C.UTF-8 UTF-8/C.UTF-8 UTF-8/' /etc/locale.gen \
    && locale-gen \
    && apt-get autoremove --purge -y \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --no-cache-dir \
    "pip==26.2.2" \
    "setuptools==80.9.0" \
    "wheel==0.38.1"

COPY django_geonode_mapstore_client-5.1.0.dev0-py3-none-any.whl /tmp/django_geonode_mapstore_client-5.1.0.dev0-py3-none-any.whl

COPY source/celery-cmd /usr/bin/celery-cmd
RUN chmod +x /usr/bin/celery-cmd

COPY source/ /usr/src/geonode/
RUN chmod +x /usr/src/geonode/tasks.py /usr/src/geonode/entrypoint.sh

COPY requirements.txt /tmp/requirements-taskferry.txt
COPY requirements.txt /tmp/requirements.txt
COPY taskferry-requirements.txt /tmp/requirements-taskferry-cloudtasks.txt
COPY taskferry-celery-requirements.txt /tmp/requirements-taskferry-celery.txt
COPY veogeo-gcs-requirements.txt /tmp/requirements-veogeo-gcs.txt
COPY api-v4-packages/ /tmp/api-v4-packages/
COPY veogeo-storage-packages/ /tmp/veogeo-storage-packages/

RUN PIP_BUILD_CONSTRAINT=/opt/noxt-python-constraints.txt python -m pip install --no-cache-dir -e . \
    && python -m pip install --no-cache-dir "drf-spectacular==0.30.0" "drf-spectacular-sidecar==2026.10.1" \
    && echo "${MAPSTORE_CLIENT_WHEEL_SHA256}  /tmp/django_geonode_mapstore_client-5.1.0.dev0-py3-none-any.whl" | sha256sum -c - \
    && python -m pip install --no-cache-dir --no-deps --force-reinstall /tmp/django_geonode_mapstore_client-5.1.0.dev0-py3-none-any.whl \
    && python -m pip install --no-cache-dir --no-deps \
        "geonode-dynamic-rest==2.3.0.3" \
        "geonode-pinax-notifications==6.0.0.4" \
    && python -m pip install --no-cache-dir -r /tmp/requirements-taskferry.txt \
    && python -m pip install --no-cache-dir -r /tmp/requirements-taskferry-cloudtasks.txt \
    && python -m pip install --no-cache-dir -r /tmp/requirements-taskferry-celery.txt \
    && python -m pip install --no-cache-dir -r /tmp/requirements-veogeo-gcs.txt \
    && python -m pip install --no-cache-dir --no-deps --no-build-isolation /tmp/veogeo-storage-packages/veogeo-geonode-storages \
    && python -m pip install --no-cache-dir --no-deps --no-build-isolation /tmp/api-v4-packages/* \
    && python geonoxt/align_django_metadata.py \
    && python -m pip check

# WhiteNoise serves static files from the immutable image. Collect the assets
# from the pinned GeoNode and MapStore packages with a manifest-backed storage
# so templates resolve to hashed files. Skip CSS URL rewriting during the
# build: the packaged MapStore theme references an optional GIF absent in its
# wheel. Cloud Run still uses the standard WhiteNoise manifest storage.
RUN DATABASE_URL=postgresql://build:build@127.0.0.1:5432/geonode \
    GEODATABASE_URL=postgresql://build:build@127.0.0.1:5432/geonode_data \
    DJANGO_SETTINGS_MODULE=geonoxt.settings_gsxt_api_v4_overlay \
    CACHE_BUSTING_STATIC_ENABLED=True \
    VEOGEO_DJANGO_STORAGES='{"default":{"BACKEND":"django.core.files.storage.FileSystemStorage"},"media":{"BACKEND":"django.core.files.storage.FileSystemStorage"},"datasets":{"BACKEND":"django.core.files.storage.FileSystemStorage"},"legacy_assets":{"BACKEND":"django.core.files.storage.FileSystemStorage"},"staticfiles":{"BACKEND":"geonoxt_staticfiles_build.BuildManifestStaticFilesStorage"}}' \
    NOXT_GEOSERVER_CLOUD_ENABLED=True \
    NOXT_MEDIA_SERVING_MODE=django \
    NOXT_GEONODE_OIDC_PRIVATE_KEY=static-collection-build-only \
    SECRET_KEY=static-collection-build-only \
    STATIC_ROOT=/usr/src/geonode/staticfiles/ \
    python manage.py collectstatic --noinput

EXPOSE 8000
