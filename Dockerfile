FROM node:24-alpine AS ui
WORKDIR /ui
COPY frontend/ ./
RUN npm ci && npm run build
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home tracker && mkdir /data && chown tracker /data
COPY tracker/ tracker/
COPY --from=ui /ui/dist frontend/dist
USER tracker
ENV DATABASE_URL=sqlite:////data/usage.db
EXPOSE 8000
CMD ["uvicorn","tracker.api:create","--factory","--host","0.0.0.0","--port","8000"]
