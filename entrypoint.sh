#!/bin/sh

# ዳታቤዙ RDS ወይም ሌላ ውጫዊ ዳታቤዝ ከሆነ 'nc' (netcat) መጠበቁን እንዲዘለው እናደርጋለን
if [ "$DB_HOST" = "db" ]; then
  echo "Waiting for local postgres container..."
  while ! nc -z db 5432; do
    sleep 0.1
  done
  echo "Local PostgreSQL started"
else
  echo "Using remote database ($DB_HOST)... skipping local wait."
fi

# የዳታቤዝ ማይግሬሽን በራሱ እንዲያደርግ
echo "Applying database migrations..."
python manage.py migrate --noinput

# ሰርቨሩን ያስነሳል
echo "Starting server..."
exec "$@"