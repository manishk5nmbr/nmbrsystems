# INFO - WHY NOT TO USE ALPINE
## https://pythonspeed.com/articles/alpine-docker-python/
#
# Built with BuildKit (needs `docker-buildx` on the host). Layers are ordered from
# least to most frequently changed, so a normal deploy only re-runs `COPY . /app`:
#   1. OS packages + Python      -> rebuilt only when this block changes
#   2. pip install requirements  -> rebuilt only when requirements.txt changes, and
#      even then pip reuses the downloaded/built wheels from the cache mount
#   3. app source                -> every deploy (seconds)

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
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/share/zoneinfo/Asia/Kolkata /etc/localtime \
    && echo "Asia/Kolkata" > /etc/timezone

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN --mount=type=cache,target=/root/.cache/pip \
    python3.13 -m venv /opt/venv \
    && pip install --upgrade pip

WORKDIR /app

COPY requirements.txt .
# The pip cache lives in BuildKit's cache, not in the image, so it adds no size.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt

COPY . /app
RUN mkdir -p /app/staticfiles/ && chmod +x /app/staticfiles/ /app/django-entrypoint.sh

EXPOSE 3001
ENTRYPOINT ["/app/django-entrypoint.sh"]
