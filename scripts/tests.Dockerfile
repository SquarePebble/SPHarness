# Where the tests run in Docker: SPHarness/scripts/tests_place.py builds it, by its name, from this file,
# requirements.txt and .python-version, and gives PYTHON the version of the last one. It holds no file of the tree.
ARG PYTHON
FROM python:${PYTHON}-slim-trixie
# The git of the backports: Debian's own is older than the one of CI, and some tests fail with it. `ps` is in procps.
RUN echo 'deb http://deb.debian.org/debian trixie-backports main' >/etc/apt/sources.list.d/backports.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends -t trixie-backports git \
    && apt-get install -y --no-install-recommends bash procps \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home tests
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore -r /tmp/requirements.txt
# A test of a file that cannot be read or written needs a user whom the system refuses.
USER tests
