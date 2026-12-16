FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt     && groupadd --system app     && useradd --system --gid app app     && install -d -o app -g app /data
COPY common/ common/
COPY analyze/ analyze/
USER app
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--threads", "4", "analyze.app:app"]
