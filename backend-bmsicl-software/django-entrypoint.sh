#!/bin/bash

# run redis outside docker container always
#echo "Starting Redis"
#/usr/bin/redis-server &

echo "Starting Celery Worker"
# TODO --uid and --gid options are required but throwing permission errors
# else this warning will show up RuntimeWarning:You're running the worker with superuser privileges:this is absolutely not recommended
# celery --app=BMSICL worker --loglevel=info --uid=nobody --gid=nogroup &
#celery --app=BMSICL worker --loglevel=info &
# Sized for a 2 vCPU / 4 GB box. Tasks are light I/O (slack, email, gsheets), so one
# child process is enough. Children are recycled to stop memory from growing.
celery --app=BMSICL worker --beat --scheduler django --loglevel=info \
  --concurrency="${CELERY_CONCURRENCY:-1}" \
  --max-tasks-per-child="${CELERY_MAX_TASKS_PER_CHILD:-100}" \
  --max-memory-per-child="${CELERY_MAX_MEMORY_KB:-300000}" &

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

# Sized for a 2 vCPU / 4 GB box: one worker per vCPU (each worker loads the full app,
# ~150-250 MB, more during Excel/report work), threads for concurrent I/O.
# Workers are recycled more often so memory from large Excel parses is returned.
# New Relic only wraps gunicorn when a license key is configured.
NEWRELIC=""
if [ -n "${NEW_RELIC_LICENSE_KEY:-}" ] || [ -n "${NEW_RELIC_CONFIG_FILE:-}" ]; then
  NEWRELIC="newrelic-admin run-program"
fi

exec $NEWRELIC gunicorn BMSICL.wsgi:application \
  --bind 0.0.0.0:3001 \
  --workers "${GUNICORN_WORKERS:-2}" \
  --worker-class=gthread \
  --threads "${GUNICORN_THREADS:-4}" \
  --worker-tmp-dir /dev/shm \
  --max-requests "${GUNICORN_MAX_REQUESTS:-500}" \
  --max-requests-jitter 100 \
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
