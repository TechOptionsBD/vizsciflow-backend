# syntax=docker/dockerfile:1
#
# vizsciflow-backend — multi-stage build.
#
# The virtualenv is built in a full toolchain image, then copied into a slim
# runtime image that carries only the shared libraries needed at run time. This
# drops the build toolchain, the JDK, unused system packages (GDAL/LDAP/
# memcached), and the ~1.1 GB duplicate that `chown -R` on the venv used to
# create — taking the image from ~6.4 GB to well under half that.

# --------------------------------------------------------------------------
# Stage 1: builder — compile and install the virtualenv
# --------------------------------------------------------------------------
FROM python:3.10-bullseye AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential gcc python3-dev \
        libffi-dev libssl-dev libjpeg-dev zlib1g-dev \
        libbz2-dev liblzma-dev libcurl4-openssl-dev \
        libxml2-dev libxslt1-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /home/venvs/.venv
ENV PATH="/home/venvs/.venv/bin:$PATH"

COPY src/requirements/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /tmp/requirements.txt

# --------------------------------------------------------------------------
# Stage 2: runtime — lean image with only what is needed to run
# --------------------------------------------------------------------------
FROM python:3.10-slim-bullseye

ARG UID=1000
ENV HOME=/home/vizsciflow

# Runtime shared libraries only (no build toolchain):
#   libgomp1              OpenMP runtime for numpy / scipy (OpenBLAS)
#   libcurl4              htslib / pysam remote access
#   default-jre-headless  java-based tool plugins
#   ca-certificates       outbound TLS (requests, elasticsearch)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgomp1 libcurl4 ca-certificates default-jre-headless \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc/* /usr/share/man/*

# App user; docker group so the mounted docker.sock is usable by the docker SDK.
RUN useradd -u ${UID} -m vizsciflow \
    && groupadd -f docker \
    && usermod -aG docker vizsciflow

# The ready-built virtualenv, owned by the app user — a single COPY layer, no
# chown -R duplication.
COPY --from=builder --chown=vizsciflow:vizsciflow /home/venvs/.venv /home/venvs/.venv

WORKDIR ${HOME}
COPY --chown=vizsciflow:vizsciflow ./src ./src

ENV PATH="/home/venvs/.venv/bin:$PATH" \
    FLASK_APP=manage.py \
    FLASK_CONFIG=production

USER vizsciflow
WORKDIR ${HOME}/src
