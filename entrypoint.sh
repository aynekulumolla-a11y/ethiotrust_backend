#!/bin/sh

# 1. Wait for Database availability
if [ "$DB_HOST" = "db" ]; then
  echo "Waiting for local PostgreSQL container..."
  while ! nc -z db 5432; do
    sleep 0.1
  done
  echo "Local PostgreSQL started successfully."
else
  echo "Using remote database ($DB_HOST)... skipping local wait."
fi

# 2. Apply Schema Migrations
echo "Applying database migrations..."
python manage.py migrate --noinput

# 3. Collect Static Assets for Production (Admin & UI)
echo "Collecting static files..."
python manage.py collectstatic --noinput

# 4. Launch Application Server
echo "Starting Gunicorn server..."
exec "$@"