FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 catalogo \
    && useradd --uid 10001 --gid catalogo --no-create-home catalogo \
    && install -d -o catalogo -g catalogo /data /media /app/staticfiles

COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY --chown=catalogo:catalogo . .
USER catalogo
RUN DJANGO_SECRET_KEY=static-build-only python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 1 --threads 4 --timeout 120"]
