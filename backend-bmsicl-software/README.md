## Database Setup

```bash
sudo -i -u postgres
psql
ALTER USER postgres WITH PASSWORD 'postgres';
\l
CREATE DATABASE bmsicl;
\q
exit
```

## Backend Setup

Requires **Python 3.13**.

```bash
cd backend
python3.13 -m venv venv_3.13
source venv_3.13/bin/activate
pip install --upgrade pip setuptools wheel
pip install -r requirements.txt
```

Copy and configure environment variables in `BMSICL/.env` (a starter file is provided).

### Run locally

```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createadmin
python manage.py runserver
```

API listens on `http://localhost:3001`.

## Formatters and Linters

Backend uses Black, isort, and pre-commit (configured at repo root).

```bash
cd ..  # bmsicl-app root
pre-commit install
```

## Optional: Redis and Celery

```bash
# Redis
sudo docker run -d -p 6379:6379 --log-opt max-size=10m redis

# Celery
cd backend
chmod +x celery-start.sh celery-exit.sh
./celery-start.sh
```
