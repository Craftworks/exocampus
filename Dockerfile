# The environment for development, tests and CI. The curator runs the tool on the host.
FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv

FROM python:3.15.2-alpine@sha256:5958ff510401d845cd39ae2c4a56503425026b4a9b344d86df5454918adbee79
COPY --from=uv /uv /usr/local/bin/uv

# Fail when .python-version and the image disagree, instead of downloading a second Python.
ENV UV_PYTHON_DOWNLOADS=never
ENV PATH="/exocampus/.venv/bin:$PATH"
WORKDIR /exocampus

# Dependencies are a layer of their own, so that a change to the code does not reinstall them.
COPY .python-version pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project

COPY src src
COPY tests tests
COPY scripts scripts
RUN uv sync --locked
