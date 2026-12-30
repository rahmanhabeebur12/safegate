# The public demo. For local use, run ./start.sh instead.
FROM node:24-slim AS page
WORKDIR /page
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEPLOY_MODE=public
WORKDIR /safegate/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY backend/app ./app
COPY backend/eval ./eval
COPY --from=page /page/dist /safegate/frontend/dist
RUN useradd --system safegate && mkdir data && chown safegate data
USER safegate
# One process: sessions and the demo database live in it.
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --log-level warning"]
