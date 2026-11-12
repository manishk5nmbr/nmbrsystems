#!/usr/bin/bash

sudo apt update
sudo apt -y install nginx
sudo ufw app list 
sudo ufw allow 'Nginx HTTPS' 

# install docker
sudo apt-get remove docker docker-engine docker.io
sudo apt-get -y update
sudo apt-get -y install \
    ca-certificates \
    curl \
    gnupg \
    lsb-release
sudo apt -y install docker.io docker-buildx   # buildx = BuildKit, needed for cached builds
sudo docker --version

# install postgres (local, matches BMSICL/.env: db.name=bmsicl, db.user=postgres)
sudo apt -y install postgresql postgresql-contrib
sudo systemctl start postgresql
sudo systemctl enable postgresql
sudo -u postgres psql -c "ALTER USER postgres WITH PASSWORD 'postgres';"
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname = 'bmsicl'" | grep -q 1 \
  || sudo -u postgres psql -c "CREATE DATABASE bmsicl;"
sudo -u postgres psql -c '\l'

# configure nginx conf files

# clone repo
# follow repo's deploy.sh