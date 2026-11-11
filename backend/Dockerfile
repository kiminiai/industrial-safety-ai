FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-search.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-search.txt && useradd --create-home appuser
COPY app ./app
COPY prompts ./prompts
RUN mkdir -p /app/var && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
