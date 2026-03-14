#!/bin/sh

# 1. ዳታቤዝ መጠበቅ
if [ "$DB_HOST" = "db" ]; then
  echo "Waiting for local postgres container..."
  while ! nc -z db 5432; do
    sleep 0.1
  done
  echo "Local PostgreSQL started"
else
  echo "Using remote database ($DB_HOST)... skipping local wait."
fi

# 2. ማይግሬሽን መስራት
echo "Applying database migrations..."
python manage.py migrate --noinput

# 3. Static files መሰብሰብ (ለ Production አስፈላጊ ነው)
echo "Collecting static files..."
python manage.py collectstatic --noinput

# 4. ትክክለኛው የሰርቨር ማስጀመሪያ
echo "Starting application..."
exec "$@"