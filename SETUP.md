## Setup

```
Knowing Django and Angular is a must before getting access to this repository.
```

Step 1 - [Linux basic installations](https://github.com/raunak-r/tech-notes/blob/master/ubuntu-firstinstall.sh)

Step 2 - [Backend](./backend/README.md)

Step 3 - [Frontend](./frontend/README.md)

### Tech Stack

```
- PSQL - Local DB - see backend/BMSICL/.env for database & schema name
- Redis
- Angular 21+ - frontend (Node 24)
- Python 3.13 / Django 5.2 - backend
```

### Bare Minimum Setup

```bash
# PostgreSQL
docker run -d --network=host \
  -e POSTGRES_PASSWORD=postgres \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_DB=bmsicl \
  postgres

# Redis
docker run -d -p 6379:6379 --log-opt max-size=10m redis

# Backend
cd backend
python3.13 -m venv venv_3.13 && source venv_3.13/bin/activate
pip install -r requirements.txt
python manage.py migrate && python manage.py createadmin && python manage.py runserver

# Frontend
cd frontend
nvm use 24 && npm install && npm start
```
