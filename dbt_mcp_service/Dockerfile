FROM python:3.13-slim AS builder
RUN apt-get update && apt-get install -y --no-install-recommends binutils \
    && python -m pip install --no-cache-dir uv==0.13.8
ENV VIRTUAL_ENV=/opt/venv UV_LINK_MODE=copy
COPY dbt_mcp_service/requirements.lock /tmp/requirements.lock
RUN --mount=type=cache,target=/root/.cache/uv \
    uv venv "$VIRTUAL_ENV" \
    && uv pip sync --strict /tmp/requirements.lock
# Keep runtime libraries and package metadata. Drop debug symbols and test fixtures.
RUN cd /opt/venv/lib/python3.13/site-packages \
    && rm -rf pyarrow/tests pyarrow/include jsonschema/tests \
    && find networkx -type d -name tests -prune -exec rm -rf {} + \
    && find . -type f -regextype posix-extended -regex '.*\.so(\.[0-9]+)*' -exec strip --strip-unneeded {} +

FROM python:3.13-slim
ENV PATH="/opt/venv/bin:$PATH" HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    DBT_LOG_PATH=/tmp/dbt-logs DBT_TARGET_PATH=/tmp/dbt-target
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY dbt/ dbt/
COPY dbt_mcp_service/*.py dbt_mcp_service/
COPY dbt_mcp_service/examples/localization_supply.sql dbt_mcp_service/examples/
USER 1000:1000
CMD ["python", "-m", "dbt_mcp_service.server"]
