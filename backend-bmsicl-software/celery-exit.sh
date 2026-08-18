echo "
Execute the below command if this fails to start
> chmod +x ./celery-exit.sh
"

echo "Exiting Flower"
lsof -ti tcp:5555 | xargs kill -9

echo "Exiting Celery"
pkill -f celery
