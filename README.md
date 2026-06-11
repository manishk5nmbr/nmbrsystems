# BMSICL App

Monorepo for the BMSICL web application.

## Structure

```
bmsicl-app/
├── backend/      # Django API (Python 3.13, Django 5.2)
├── frontend/     # Angular SPA (Node 24)
└── deployment/   # Nginx, Docker, and deploy scripts
```

## Quick start

### Prerequisites

- Node.js 24 (`nvm use 24`)
- Python 3.13
- PostgreSQL
- Redis (for Celery)

### Backend

```bash
cd backend
python3.13 -m venv venv_3.13
source venv_3.13/bin/activate
pip install --upgrade pip setuptools wheel
pip install -r requirements.txt

# Create database
sudo -u postgres psql -c "CREATE DATABASE bmsicl;"

python manage.py migrate
python manage.py createadmin
python manage.py runserver
```

API runs at `http://localhost:3001`.

### Frontend

```bash
cd frontend
nvm use 24
npm install
npm start
```

App runs at `http://localhost:4200`.

## Deployment

See [deployment/deploy.md](./deployment/deploy.md).
