# INFO - WHY NOT TO USE ALPINE
## https://pythonspeed.com/articles/alpine-docker-python/

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    software-properties-common \
    && add-apt-repository -y ppa:deadsnakes/ppa \
    && apt-get update && apt-get install -y \
    build-essential \
    libsasl2-dev \
    python3.13 \
    python3.13-dev \
    python3.13-venv \
    libldap2-dev \
    libssl-dev \
    libffi-dev \
    libpq-dev \
    postgresql-client-16 \
    && rm -rf /var/lib/apt/lists/*

RUN python3.13 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY . /app

RUN mkdir -p /app/staticfiles/ && chmod +x /app/staticfiles/

EXPOSE 3001

RUN ln -sf /usr/share/zoneinfo/Asia/Kolkata /etc/localtime \
    && echo "Asia/Kolkata" > /etc/timezone

WORKDIR /app/
RUN chmod +x django-entrypoint.sh
ENTRYPOINT ["/app/django-entrypoint.sh"]
