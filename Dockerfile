FROM python:3.12-slim
WORKDIR /app
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home app && mkdir /app/state && chown app:app /app/state
COPY monitor.py demo_service.py dashboard.html dashboard.css dashboard.js services.json services.docker.json ./
USER app
EXPOSE 8080
CMD ["python", "-u", "monitor.py", "--host", "0.0.0.0"]
