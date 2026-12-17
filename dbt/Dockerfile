FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DBT_PROFILES_DIR=/app/dbt \
    DBT_TARGET_PATH=/tmp/dbt-target \
    DBT_LOG_PATH=/tmp/dbt-logs \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false

WORKDIR /app/dbt
COPY requirements.txt ./
RUN python -m pip install -r requirements.txt
COPY . .

USER 1000:1000
ENTRYPOINT ["dbt"]
