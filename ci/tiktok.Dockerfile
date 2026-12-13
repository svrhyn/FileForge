# Test-only extension; the production Dockerfile and CI pipeline are unchanged.
FROM fileforge-tiktok-base
USER root
COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY tests ./tests
COPY fileforge_local.py ./
COPY ci ./ci
USER 10001:10001
ENTRYPOINT ["python", "-B", "-m", "ci.tiktok_fixtures", "--inside"]
