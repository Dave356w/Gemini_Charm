FROM python:3.12-slim

# Non-root sandbox user
RUN useradd -m -u 10001 worker && \
    apt-get update && \
    apt-get install -y --no-install-recommends git curl ca-certificates && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Optional: uncomment when you want headless Chromium / Playwright scraping
# RUN pip install --no-cache-dir playwright && playwright install --with-deps chromium

COPY runner.py .
RUN mkdir -p /tmp/work && chown -R worker:worker /tmp/work /app
USER worker

ENV WORKDIR=/tmp/work
ENTRYPOINT ["python3", "/app/runner.py"]
