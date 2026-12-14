FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MEDIA_ROOT=/data/media
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . ./
RUN DJANGO_DEBUG=1 DB_ENGINE=sqlite python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["sh", "start.sh"]
