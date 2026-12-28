FROM python:3.15-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --system app
USER app
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s --start-interval=3s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
# The app upgrades the database tables itself when it starts
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
