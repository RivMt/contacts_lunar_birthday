FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OAUTH_BIND_ADDRESS=0.0.0.0
WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY lunar_birthday.py .

USER 65532:65532
ENTRYPOINT ["python", "/app/lunar_birthday.py", "--config", "/config/config.json"]
