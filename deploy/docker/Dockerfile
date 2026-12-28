FROM python:3.12-slim
# git and curl: git is for the self-updater (only used when GITHUB_TOKEN is set), curl for the health checks
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates curl && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/current
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY . .
# Outside /srv/current: the updater swaps that folder, and this must stay put while it does.
COPY deploy/docker/entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh
ENV DATA_DIR=/data PYTHONUNBUFFERED=1
# Not inside /srv/current: that folder gets moved during an update.
WORKDIR /
EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
