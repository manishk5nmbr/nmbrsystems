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
sudo apt -y install docker.io
sudo docker --version

# install pgadmin for postgres db
# configure nginx conf files

# clone repo
# follow repo's deploy.sh