#!/bin/sh

# 1. Wait for Database availability
if [ "$DB_HOST" = "db" ]; then
  echo "Waiting for PostgreSQL container (db:5432)..."
  MAX_RETRIES=60 
  COUNT=0
  
  
  until nc -z -v -w5 db 5432; do
    COUNT=$((COUNT+1))
    if [ $COUNT -ge $MAX_RETRIES ]; then
      echo "Error: Database is not responding after $MAX_RETRIES attempts. Exiting..."
      exit 1
    fi
    echo "PostgreSQL (db) is still unavailable or DNS not ready - sleeping 2s (Attempt: $COUNT)"
    sleep 2
  done
  echo "Database is up and running!"
else
  echo "Using remote database ($DB_HOST)... skipping wait."
fi

# 2. Apply Schema Migrations
echo "Applying database migrations..."
python manage.py migrate --noinput

# 3. Collect Static Assets
echo "Collecting static files..."
python manage.py collectstatic --noinput

# 4. Launch Application Server
echo "Starting server with command: $@"
exec "$@"