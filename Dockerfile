FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV CHARM_DATA_DIR=/tmp/charm
ENV CHARM_SECRETS_DIR=/tmp/charm/secrets
ENV CHARM_DRIVE_ACCOUNT=personal
EXPOSE 8080
CMD ["./cloud_start.sh"]
