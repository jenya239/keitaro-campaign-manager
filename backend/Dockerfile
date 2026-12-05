FROM python:3.12-slim

WORKDIR /srv
COPY pyproject.toml requirements.txt ./
COPY app ./app
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir --no-deps .

COPY alembic.ini ./alembic.ini
COPY alembic ./alembic
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
