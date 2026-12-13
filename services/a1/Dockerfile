FROM python:3.12-slim-bookworm
ARG SERVICE
WORKDIR /app
COPY runtime.py /app/runtime.py
COPY ${SERVICE}/manifest.json /app/manifest.json
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "/app/runtime.py"]
