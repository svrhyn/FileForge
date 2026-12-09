FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts
COPY index.html vite.config.js tsconfig.json catalog.json ./
COPY src ./src
COPY public ./public
RUN npm run build

FROM python:3.13-slim-bookworm AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FILEFORGE_STATIC_DIR=/app/dist FILEFORGE_STORAGE=/work
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libreoffice-writer libreoffice-calc libreoffice-impress tesseract-ocr tesseract-ocr-eng \
    fonts-dejavu-core fonts-liberation ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 forge && useradd --uid 10001 --gid forge --home-dir /tmp forge \
    && mkdir /work && chown forge:forge /work
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=frontend /usr/local/bin/node /usr/local/bin/node
COPY backend ./backend
COPY catalog.json ./
COPY --from=frontend /build/dist ./dist
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD ["python","-c","import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=2).close()"]
CMD ["uvicorn","backend.app:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
