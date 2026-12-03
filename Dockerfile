# syntax=docker/dockerfile:1
FROM node:22-bookworm-slim AS frontend
WORKDIR /src/demo-ui
COPY demo-ui/package*.json ./
RUN npm ci
COPY demo-ui/ ./
RUN npm run build

FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements-runtime.lock requirements.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements-runtime.lock
RUN groupadd --gid 10001 dcr && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin dcr
COPY dcrai/ dcrai/
COPY faq_search/api.py faq_search/contract.py faq_search/embed_faq_data.py faq_search/embeddings.py faq_search/knowledge_release.py faq_search/retriever.py faq_search/
COPY config/ config/
COPY prompts/ prompts/

FROM base AS app
COPY app.py ./
COPY --from=frontend /src/static/demo/ static/demo/
USER 10001:10001
EXPOSE 8080
CMD ["python", "app.py"]

FROM base AS retrieval
USER 10001:10001
EXPOSE 8090
CMD ["python", "-m", "faq_search.api", "--host", "0.0.0.0"]

# The publisher supplies only the five reviewed, checked bundle files in this
# named build context. Local app/retrieval targets use a read-only bind mount.
FROM scratch AS knowledge
COPY --from=release_bundle /manifest.json /faq_qa_records.json /faq_embeddings.npy /faq_embeddings_meta.json /questions_answers.txt /

FROM app AS app-release
ENV KNOWLEDGE_BUNDLE_DIR=/knowledge/current
COPY --from=knowledge / /knowledge/current/

FROM retrieval AS retrieval-release
ENV KNOWLEDGE_BUNDLE_DIR=/knowledge/current
COPY --from=knowledge / /knowledge/current/
RUN python -m faq_search.knowledge_release validate /knowledge/current


FROM nginx:1.30.8-alpine AS gateway
COPY deploy/gateway/nginx.conf /etc/nginx/conf.d/default.conf

FROM nginx:1.30.8-alpine AS lightsail-gateway
COPY deploy/lightsail/nginx.conf /etc/nginx/conf.d/default.conf

FROM app AS local-app
