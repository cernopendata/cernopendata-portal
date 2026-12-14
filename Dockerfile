# -*- coding: utf-8 -*-
#
# This file is part of CERN Open Data Portal.
# Copyright (C) 2015, 2016, 2017, 2018, 2020, 2021, 2023, 2024, 2026 CERN.
#
# CERN Open Data Portal is free software; you can redistribute it
# and/or modify it under the terms of the GNU General Public License as
# published by the Free Software Foundation; either version 2 of the
# License, or (at your option) any later version.
#
# CERN Open Data Portal is distributed in the hope that it will be
# useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with CERN Open Data Portal; if not, write to the
# Free Software Foundation, Inc., 59 Temple Place, Suite 330, Boston,
# MA 02111-1307, USA.
#
# In applying this license, CERN does not
# waive the privileges and immunities granted to it by virtue of its status
# as an Intergovernmental Organization or submit itself to any jurisdiction.

# Four stages:
#
#   builder     Invenio's Debian image, which carries Python 3.14 and the
#               whole buildpack-deps tool-chain. Everything that needs a
#               compiler or a -dev package is built here: Boost.Python, the
#               gfal2 Python bindings, the virtualenv (uWSGI and M2Crypto are
#               compiled from sdists) and the webpack asset bundles.
#   app         Plain Debian plus the runtime shared libraries only. Python,
#               the virtualenv and the built assets are copied in from the
#               builder; no compiler, no header, no -dev package.
#   dev         `app` plus Node, pnpm, uv and the webpack build tree, so that
#               `cernopendata webpack run start` still works in a container
#               (see DEVELOPING.rst). Selected with `--target dev`;
#               docker-compose-dev.yml does that.
#   production  The default target: `app` with the uWSGI entry point.
#
# NOTE: the stages exchange native code, so they must all resolve to the same
# platform. They pin $BUILDPLATFORM for that reason; switching any one of them
# to $TARGETPLATFORM would make the copied libraries the wrong architecture.
ARG BUILDPLATFORM=linux/amd64

# Keep DEBIAN_SUITE in step with the Debian release the Invenio base image is
# built on, so that the builder and the runtime share library sonames.
ARG DEBIAN_SUITE=trixie
ARG PYTHON_MINOR=3.14

ARG BOOST_VERSION=1.88.0
ARG GFAL2_PYTHON_VERSION=1.13.0
ARG NODE_VERSION=24
ARG PNPM_VERSION=latest-11


###############################################################################
# builder -- everything that needs a compiler or development headers
###############################################################################

FROM --platform=$BUILDPLATFORM registry.cern.ch/inveniosoftware/debian:3.14 AS builder

ARG BOOST_VERSION
ARG GFAL2_PYTHON_VERSION
ARG PYTHON_MINOR

# This stage is discarded; only its build products are copied out.
# hadolint ignore=DL3002
USER root
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# cmake, libgfal2-dev and libglib2.0-dev build the gfal2 Python bindings;
# swig builds M2Crypto (pulled in by fts3) from its sdist; libpcre2-dev builds
# uWSGI with regex routing support; uuid-dev is needed by a few sdists in the
# dependency tree. Everything else comes from the base image.
#
# No `apt-get upgrade` here on purpose: the builder must not link against
# libraries newer than the ones the runtime stage installs.
# hadolint ignore=DL3008
RUN apt-get update && \
    apt-get install --yes --no-install-recommends \
        cmake \
        libgfal2-dev \
        libglib2.0-dev \
        libpcre2-dev \
        swig \
        uuid-dev && \
    rm -rf /var/lib/apt/lists/*

# Debian ships the gfal2 Python bindings only for its own interpreter
# (/usr/lib/python3/dist-packages/gfal2.cpython-313-*.so, and the package
# even declares "Depends: python3 (<< 3.14)"), so they are not importable by
# this image's Python 3.14 in /usr/local. Boost.Python has the same problem:
# both libboost-python1.83 and libboost-python1.88 ship libboost_python313.so
# only. Build both against 3.14 here.
WORKDIR /build
# hadolint ignore=DL3003
RUN BOOST_ARCHIVE="boost_${BOOST_VERSION//./_}" && \
    curl -fsSL -o boost.tar.gz \
        "https://archives.boost.io/release/${BOOST_VERSION}/source/${BOOST_ARCHIVE}.tar.gz" && \
    tar xzf boost.tar.gz && \
    cd "${BOOST_ARCHIVE}" && \
    ./bootstrap.sh --with-libraries=python --with-python="/usr/local/bin/python${PYTHON_MINOR}" && \
    ./b2 --with-python "python=${PYTHON_MINOR}" -j"$(nproc)" install && \
    ldconfig

WORKDIR /build/gfal2-python
RUN curl -fsSL -o gfal2-python.tar.gz \
        "https://files.pythonhosted.org/packages/source/g/gfal2-python/gfal2-python-${GFAL2_PYTHON_VERSION}.tar.gz" && \
    tar xzf gfal2-python.tar.gz --strip-components=1 && \
    cmake -B build \
        -DSKIP_TESTS=ON \
        -DCMAKE_PREFIX_PATH=/usr/local \
        -DPython_EXECUTABLE="/usr/local/bin/python${PYTHON_MINOR}" && \
    cmake --build build -j"$(nproc)" && \
    cp "$(find build -name 'gfal2*.so' | head -1)" /build/gfal2.so

# JavaScript libraries that are served as static files rather than bundled.
#
# node-sass is deliberately absent: invenio-assets declares sass (dart-sass)
# in its own webpack package.json, and node-sass 6 cannot build on Node 24.
# The `ln` makes a relative link, so that when the directory is copied into
# the instance's static folder, it still works.
RUN npm install -g clean-css@3.4.24 requirejs@2.3.6 uglify-js@3.12.1 d3@6.3.1 \
        @cernopendata/demobbed-viewer@v1.3.0 ispy-webgl@0.9.8-COD3.11 && \
    ln -s @cernopendata/demobbed-viewer /usr/lib/node_modules/

# The Debian base image creates the invenio user without a home directory (the
# AlmaLinux one did create /home/invenio), so anything that writes to $HOME --
# git config --global, uv's cache -- fails. Create it here.
ENV CODE_DIR=/code
RUN mkdir -p "${CODE_DIR}" /home/invenio && \
    chown invenio:root "${CODE_DIR}" /home/invenio && \
    chmod g=u /home/invenio

USER ${INVENIO_USER_ID}

ENV UV_NO_CACHE=1

# --seed provides pip inside the virtualenv. run-tests.sh --check-pytest calls
# `pip install -e ".[tests]"`, and without a venv pip that resolves to
# /usr/local/bin/pip, which cannot write to /usr/local and silently falls back
# to a ~/.local user install that the virtualenv then ignores -- re-resolving
# the whole dependency tree for nothing.
#
# The gfal2 bindings go straight into the virtualenv so that it does not need
# --system-site-packages.
RUN uv venv --seed "${WORKING_DIR}/src/.venv" && \
    cp /build/gfal2.so \
       "${WORKING_DIR}/src/.venv/lib/python${PYTHON_MINOR}/site-packages/gfal2.so"

WORKDIR ${CODE_DIR}
COPY --chown=invenio:root . ${CODE_DIR}

# Install CERN Open Data Portal sources.
#
# `insteadOf` is still required: the Flask-Markdown fork carries a git://
# submodule, a protocol GitHub disabled in 2022.
#
# setuptools is held below 81 because PyFilesystem2 (fs) still calls
# pkg_resources.declare_namespace() and invenio-accounts imports
# pkg_resources; setuptools 81+ no longer ships it.
#
# The install is editable even outside DEBUG. A non-editable install puts a
# copy under site-packages, create-instance.sh then imports it and leaves
# __pycache__ there; when --check-pytest later runs `pip install -e`, pip
# removes the .py files it recorded but not those .pyc files, and the orphaned
# tree -- having no __init__.py -- shadows the editable finder as a namespace
# package. Imports then resolve to __file__=None and coverage measures
# nothing. Installing editable once avoids the copy altogether, and makes
# coverage see /code/cernopendata, which is what Codecov expects.
# hadolint ignore=DL3013
RUN git config --global url.https://github.com/.insteadOf git://github.com/ && \
    uv pip install "setuptools<81" && \
    uv pip install -e ".[all]" && \
    uv pip check

# Collect the static files and build the webpack bundles. This populates
# ${INVENIO_INSTANCE_PATH}/static, which the runtime serves, and
# ${INVENIO_INSTANCE_PATH}/assets, which is the build tree and stays behind.
RUN scripts/create-instance.sh

# Drop what the runtime has no use for, so that the COPY instructions below
# can take whole directories:
#
#   - Boost's headers, CMake files and every library other than the
#     Boost.Python runtime that gfal2.so links against.
#   - pipenv and virtualenv, which the Invenio base image installs into the
#     system interpreter. The virtualenv is built with --seed and does not
#     include system site-packages, so nothing in /usr/local/lib is imported
#     at runtime anyway.
#   - tkinter, idlelib and turtle, which would otherwise drag Tcl/Tk and a
#     handful of X11 libraries into the runtime. Nothing in the dependency
#     tree imports them (IPython's optional Tk input hook aside).
#
# This stage is discarded, so it may end as root.
# hadolint ignore=DL3002
USER root
RUN find /usr/local/lib -maxdepth 1 -name 'libboost_*' \
        ! -name "libboost_python${PYTHON_MINOR//./}.so*" -delete && \
    rm -rf \
        /usr/local/include/boost \
        /usr/local/lib/cmake \
        "/usr/local/lib/python${PYTHON_MINOR}/site-packages/pipenv" \
        "/usr/local/lib/python${PYTHON_MINOR}/site-packages/pipenv-"* \
        "/usr/local/lib/python${PYTHON_MINOR}/site-packages/virtualenv" \
        "/usr/local/lib/python${PYTHON_MINOR}/site-packages/virtualenv-"* \
        /usr/local/bin/pipenv /usr/local/bin/pipenv-resolver /usr/local/bin/virtualenv \
        "/usr/local/lib/python${PYTHON_MINOR}/tkinter" \
        "/usr/local/lib/python${PYTHON_MINOR}/idlelib" \
        "/usr/local/lib/python${PYTHON_MINOR}/turtledemo" \
        "/usr/local/lib/python${PYTHON_MINOR}/turtle.py" \
        "/usr/local/lib/python${PYTHON_MINOR}/lib-dynload/_tkinter."*.so \
        /usr/local/bin/idle3 "/usr/local/bin/idle${PYTHON_MINOR}" /usr/local/bin/idle

# Nothing resets ownership or permissions at the end of this stage on purpose.
# The invenio user's primary group is root, so everything built above is
# already group-root and group-readable, which is what the OpenShift runtime
# (an arbitrary uid in group 0) needs. The COPY instructions in the next stage
# preserve both, and a recursive chmod over the virtualenv and the collected
# static files would cost an extra layer the size of the whole tree.


###############################################################################
# app -- the slim runtime, shared by `dev` and `production`
###############################################################################

FROM --platform=$BUILDPLATFORM debian:${DEBIAN_SUITE}-slim AS app

ARG PYTHON_MINOR

# Mirrors the environment the Invenio base image used to provide.
ENV WORKING_DIR=/opt/invenio \
    INVENIO_INSTANCE_PATH=/opt/invenio/var/instance \
    INVENIO_USER_ID=1000 \
    CODE_DIR=/code \
    PATH=/opt/invenio/src/.venv/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
    LANG=en_US.UTF-8 \
    LANGUAGE=en_US:en \
    LC_ALL=en_US.UTF-8

# gfal2-util-scripts provides the gfal-* command line tools; on Debian these
# are split out of python3-gfal2-util, which ships only a library for the
# distro's own interpreter. Those wrappers probe `python`/`python3` on PATH
# for an interpreter that can import both gfal2 and gfal2_util; since PATH
# leads with the virtualenv (which has gfal2 but not gfal2_util) they would
# fall through to a non-existent /usr/bin/python, so point them at Debian's
# interpreter explicitly. This only affects the gfal-* CLI, not the app.
ENV GFAL_PYTHONBIN=/usr/bin/python3

USER root

# Runtime dependencies only -- no compiler and no -dev package.
#
#   - The first block is what the application itself needs: gfal2 with its
#     HTTP plugin and command line tools, the IGTF/CERN grid CA certificates
#     (igtf-policy-classic replaces the EGI/IGTF yum repository and the
#     ca_CERN-Root-2 RPM: it installs CERN-Root-2.pem and CERN-GridCA.pem
#     under /etc/grid-security/certificates), VOMS proxy tools, libpcre2 for
#     uWSGI's regex routing, and curl for the container health check.
#   - The second block is what the Python 3.14 copied in below links against.
#     Most are already in debian-slim; they are listed so that a change in the
#     base image cannot silently remove one.
#   - git, jq, rlwrap and vim do not serve the site, but run-tests.sh and
#     day-to-day operations in a running container need them. git is not
#     optional: run-tests.sh --check-pytest reinstalls the project, and two of
#     its requirements are `@git+https://...` URLs at a mutable ref, which pip
#     re-clones on every install.
# hadolint ignore=DL3008
RUN apt-get update && \
    apt-get upgrade --yes && \
    apt-get install --yes --no-install-recommends \
        ca-certificates \
        curl \
        gfal2-plugin-http \
        gfal2-util-scripts \
        igtf-policy-classic \
        libpcre2-8-0 \
        netbase \
        voms-clients \
        libatomic1 \
        libbz2-1.0 \
        libdb5.3t64 \
        libexpat1 \
        libffi8 \
        libgdbm6t64 \
        liblzma5 \
        libncursesw6 \
        libreadline8t64 \
        libsqlite3-0 \
        libssl3t64 \
        libuuid1 \
        libzstd1 \
        zlib1g \
        git \
        jq \
        rlwrap \
        vim && \
    rm -rf /var/lib/apt/lists/*

# Python 3.14 and the Boost.Python 3.14 runtime, both built in the builder.
COPY --from=builder /usr/local /usr/local
RUN ldconfig

# Same layout and user as the Invenio base image, so that paths baked into the
# virtualenv keep resolving. The invenio user gets a home directory because
# the Debian base image did not create one.
RUN mkdir -p \
        "${WORKING_DIR}/src" \
        "${INVENIO_INSTANCE_PATH}/data" \
        "${INVENIO_INSTANCE_PATH}/archive" \
        "${INVENIO_INSTANCE_PATH}/static" \
        "${CODE_DIR}" \
        /home/invenio && \
    useradd invenio --uid "${INVENIO_USER_ID}" --gid 0 --home-dir /home/invenio && \
    chown -R invenio:root "${WORKING_DIR}" "${CODE_DIR}" /home/invenio && \
    chmod -R g=u "${WORKING_DIR}" /home/invenio

# The virtualenv (with the gfal2 bindings), the collected static files and the
# sources the editable install points at. ${INVENIO_INSTANCE_PATH}/assets, the
# webpack build tree, is deliberately left behind: only the `dev` stage needs
# it, and it is larger than everything else here put together.
COPY --from=builder ${WORKING_DIR}/src/.venv ${WORKING_DIR}/src/.venv
COPY --from=builder ${INVENIO_INSTANCE_PATH}/static ${INVENIO_INSTANCE_PATH}/static
COPY --from=builder ${CODE_DIR} ${CODE_DIR}

# run-tests.sh --check-pytest reinstalls the project, which makes pip re-clone
# the `@git+https://...` requirements, and the Flask-Markdown fork carries a
# git:// submodule -- a protocol GitHub disabled in 2022. The rewrite rule goes
# into /etc/gitconfig rather than a user's ~/.gitconfig so that it also applies
# under OpenShift, which runs the container as an arbitrary uid with no home.
RUN git config --system url.https://github.com/.insteadOf git://github.com/

USER ${INVENIO_USER_ID}
WORKDIR ${CODE_DIR}

# Debug off by default
ARG DEBUG=""
ENV DEBUG=${DEBUG:-""}


###############################################################################
# dev -- `app` plus the JavaScript tool-chain, for live asset editing
###############################################################################

FROM app AS dev

ARG NODE_VERSION
ARG PNPM_VERSION

USER root
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# hadolint ignore=DL3008
RUN apt-get update && \
    apt-get install --yes --no-install-recommends gnupg procps && \
    curl -fsSL "https://deb.nodesource.com/setup_${NODE_VERSION}.x" | bash - && \
    apt-get install --yes --no-install-recommends nodejs && \
    npm install -g "pnpm@${PNPM_VERSION}" && \
    rm -rf /var/lib/apt/lists/*

# The webpack build tree, the globally installed JavaScript libraries that
# scripts/create-instance.sh copies into the static folder, and uv, so that
# `cernopendata webpack ...` and `uv pip install` both work in a container.
COPY --from=builder --chown=invenio:root ${INVENIO_INSTANCE_PATH}/assets ${INVENIO_INSTANCE_PATH}/assets
COPY --from=builder /usr/lib/node_modules /usr/lib/node_modules
COPY --from=builder /bin/uv /bin/uvx /bin/

USER ${INVENIO_USER_ID}

ENV UV_NO_CACHE=1

CMD ["/code/scripts/start-server-debug.sh"]


###############################################################################
# production -- the default target
###############################################################################

FROM app AS production

# Configure uWSGI
ARG UWSGI_BUFFER_SIZE=8192
ENV UWSGI_BUFFER_SIZE=${UWSGI_BUFFER_SIZE:-8192}
ARG UWSGI_IDLE=60
ENV UWSGI_IDLE=${UWSGI_IDLE:-60}
ARG UWSGI_MAX_REQUESTS=1000
ENV UWSGI_MAX_REQUESTS=${UWSGI_MAX_REQUESTS:-1000}
ARG UWSGI_MAX_WORKER_LIFETIME=1800
ENV UWSGI_MAX_WORKER_LIFETIME=${UWSGI_MAX_WORKER_LIFETIME:-1800}
ARG UWSGI_PORT=5000
ENV UWSGI_PORT=${UWSGI_PORT:-5000}
ARG UWSGI_PROCESSES=4
ENV UWSGI_PROCESSES=${UWSGI_PROCESSES:-4}
ARG UWSGI_SOCKET_TIMEOUT=600
ENV UWSGI_SOCKET_TIMEOUT=${UWSGI_SOCKET_TIMEOUT:-600}
ARG UWSGI_THREADS=1
ENV UWSGI_THREADS=${UWSGI_THREADS:-1}
ARG UWSGI_WSGI_MODULE=cernopendata.wsgi:application
ENV UWSGI_WSGI_MODULE=${UWSGI_WSGI_MODULE:-cernopendata.wsgi:application}

# Start the CERN Open Data Portal application
# hadolint ignore=DL3025
CMD uwsgi \
        --buffer-size ${UWSGI_BUFFER_SIZE} \
        --cheap \
        --die-on-term \
        --enable-threads \
        --idle ${UWSGI_IDLE} \
        --master \
        --max-requests ${UWSGI_MAX_REQUESTS} \
        --max-worker-lifetime ${UWSGI_MAX_WORKER_LIFETIME} \
        --module ${UWSGI_WSGI_MODULE} \
        --need-app \
        --processes ${UWSGI_PROCESSES} \
        --py-utf8-mode \
        --single-interpreter \
        --socket 0.0.0.0:${UWSGI_PORT} \
        --stats /tmp/stats.socket \
        --threads ${UWSGI_THREADS} \
        --vacuum \
        --wsgi-disable-file-wrapper \
        --socket-timeout ${UWSGI_SOCKET_TIMEOUT}
