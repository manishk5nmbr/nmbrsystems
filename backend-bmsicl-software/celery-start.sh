echo "
Execute the below command if this fails to start
> chmod +x ./celery-start.sh
"
echo "Redis must be running before running this script, command is below.
> sudo docker run -p 6379:6379 --log-opt max-size=10m redis
"

celery --app=BMSICL purge -f  # Clear old tasks

echo "Starting Celery with beat scheduler"
celery --app=BMSICL worker --beat --scheduler django --loglevel=info &
# Refer https://django-celery-beat.readthedocs.io/en/latest/ to understand params.

read -p "Pause time 5 seconds" -t 5

echo "Starting Flower to monitor celery tasks"
celery --app=BMSICL flower --loglevel=info &
