FROM python:3.11-slim
WORKDIR /app
COPY src src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
CMD ["python", "-m", "rankrelay", "--db", "/tmp/rankrelay.sqlite3", "serve", "--host", "0.0.0.0"]
