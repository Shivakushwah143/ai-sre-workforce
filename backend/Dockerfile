FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app/backend
ARG SRE_REQUIRE_LOCKS=0
COPY backend/requirements*.txt /tmp/requirements/
RUN if [ -f /tmp/requirements/requirements.lock.txt ]; then pip install --require-hashes -r /tmp/requirements/requirements.lock.txt; elif [ "$SRE_REQUIRE_LOCKS" = 1 ]; then echo "Resolved Python lock required" >&2; exit 1; else pip install -r /tmp/requirements/requirements.txt; fi && pip check
RUN groupadd -g 10001 sre && useradd -u 10001 -g sre -m sre && mkdir /data && chown sre:sre /data
COPY backend/sre ./sre
COPY datasets /app/datasets
USER sre
EXPOSE 8000
CMD ["uvicorn","sre.main:app","--host","0.0.0.0","--port","8000","--workers","1"]
