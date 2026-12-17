FROM apache/airflow:slim-3.4.1-python3.12

# Drivers for Airflow's metadata database. Keep job dependencies isolated.
RUN pip install --no-cache-dir psycopg2-binary==2.9.13 asyncpg==0.31.0
COPY requirements.txt /tmp/scraper-requirements.txt
COPY dbt/requirements.txt /tmp/dbt-requirements.txt
RUN python -m venv /opt/airflow/jobs && \
    /opt/airflow/jobs/bin/pip install --no-cache-dir \
      -r /tmp/scraper-requirements.txt -r /tmp/dbt-requirements.txt

RUN mkdir /opt/airflow/state
COPY src/drug_registry /opt/sfda/src/drug_registry
COPY dbt /opt/sfda/dbt
CMD ["standalone"]
