FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim AS backend
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY backend/requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/resolve ./resolve
COPY --from=frontend /frontend/dist ./public
ENV RESOLVE_STATIC_DIR=/app/public
USER 10001
CMD ["uvicorn", "resolve.app:app", "--host", "0.0.0.0", "--port", "8000"]

FROM backend AS test
USER root
RUN pip install --no-cache-dir -r requirements-test.txt
COPY backend/tests ./tests
USER 10001
CMD ["python", "-m", "unittest", "discover", "-s", "tests", "-v"]
