FROM node:22-alpine AS ui
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.lock.txt /app/backend/requirements.lock.txt
RUN pip install --no-cache-dir -r backend/requirements.lock.txt
COPY backend/ /app/backend/
COPY data/ /app/data/
COPY --from=ui /build/frontend/dist /app/frontend/dist
RUN mkdir -p /app/storage && useradd --system --uid 10001 freightpay && chown -R freightpay:freightpay /app
USER freightpay
ENV PYTHONPATH=/app/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn","app.main:app","--app-dir","backend","--host","0.0.0.0","--port","8000","--workers","1"]
