#!/bin/sh

# Wait for PostgreSQL to be ready before starting the app
echo "Waiting for postgres..."

while ! nc -z db 5432; do
  sleep 0.1
done

echo "PostgreSQL started"

# Run database migrations automatically
echo "Applying database migrations..."
python manage.py migrate --noinput

# Start the main application (Django development server)
echo "Starting server..."
exec "$@"