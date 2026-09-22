#!/bin/bash

# run redis outside docker container always
#echo "Starting Redis"
#/usr/bin/redis-server &

echo "Starting Celery Worker"
# TODO --uid and --gid options are required but throwing permission errors
# else this warning will show up RuntimeWarning:You're running the worker with superuser privileges:this is absolutely not recommended
# celery --app=BMSICL worker --loglevel=info --uid=nobody --gid=nogroup &
#celery --app=BMSICL worker --loglevel=info &
celery --app=BMSICL worker --beat --scheduler django --loglevel=info &

echo "Collecting Static Files"
python3 manage.py collectstatic --noinput

echo "Applying database migrations"
python3 manage.py migrate
# if ! python3 manage.py migrate; then
#   echo "ERROR: migrate failed — refusing to start API"
#   exit 1
# fi

echo "Calling createadmin to create admin user if not present."
python3 manage.py createadmin

echo "Starting server"
#exec newrelic-admin run-program gunicorn BMSICL.wsgi:application --bind 0.0.0.0:3001 --workers 9 --worker-class=gthread --log-level=info --timeout 90

exec newrelic-admin run-program gunicorn BMSICL.wsgi:application \
  --bind 0.0.0.0:3001 \
  --workers $((2 * $(nproc) + 1)) \
  --worker-class=gthread \
  --threads 4 \
  --max-requests 1200 \
  --max-requests-jitter 200 \
  --timeout 600 \
  --keep-alive 5 \
  --log-level=info \
  --access-logfile - \
  --error-logfile - \
  --capture-output


#exec newrelic-admin run-program gunicorn BMSICL.wsgi:application \
#    --bind 0.0.0.0:3001 \
#    --workers $((2 * $(nproc) + 1)) \  # Calculates to 17 workers for 8 cores
#    --worker-class=gthread \
#    --threads 4 \  # Optimal for I/O-bound applications
#    --max-requests 1200 \
#    --max-requests-jitter 200 \  # Recycling between 1000-1400 requests
#    --timeout 600 \  # Large district-wise Excel parse/apply can exceed 90s
#    --log-level=info \
#    --keep-alive 5  # Helps with connection reuse
#    --backlog 2048  # Increased for better connection handling
#    --worker-tmp-dir /dev/shm  # Uses shared memory for worker temp files
