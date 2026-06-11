# backend Deployment
in the ec2 machine - refresh the repo and branch and run below commands

```
cd backend
docker build -t api .
sudo docker stop api && sudo docker rm -f api

sudo docker run -d --network=host \
-e environment=PRODUCTION \
-e domain=https://bmsicl.org \
-e domain_suffix=bmsicl.org \
-e allowed_hosts=bmsicl.org,localhost,127.0.0.1 \
-e allowed_origins=https://*.bmsicl.org \
--log-opt max-size=1000m \
--name api api

docker logs -f api
```

# frontend deployment
## in your local machine
cd frontend
```
nvm use 24 && npm run build && chmod 777 dist/*
sudo scp -i ~/.ssh/smartscanvmkey.pem -r ./dist/* azureuser@20.244.27.92:/home/azureuser/dist/
cd ~/.ssh/ && ssh -i smartscanvmkey.pem azureuser@20.244.27.92
```

## inside ec2 machine
```
sudo su
sh deploy-frontend.sh
```

# for first time deployments in a new machine
```
#### DIST FOLDER CREATION FOR FRONTEND
mkdir dist
sudo chown -R azureuser:azureuser /home/azureuser/dist
sudo chmod -R 755 /home/azureuser/dist


#### DATABASE
sudo apt install postgresql postgresql-contrib
sudo systemctl start postgresql
sudo systemctl enable postgresql

sudo -i -u postgres
psql
ALTER USER postgres WITH PASSWORD 'postgres';

psql \
   --host=localhost \
   --port=5432 \
   --username=postgres \
   --password \
   --dbname=postgres 

to see databases 
> \l

> create database bmsicl;
```

### what deploy-frontend.sh contains
```
  echo "Deploying frontend"
  sudo chmod 777 /usr/share/nginx/html
  sudo rm -rf /usr/share/nginx/html/*
  
  # echo "moving fontawesome files to dist"
  # cp -r /home/ubuntu/fontawesome/ /home/ubuntu/dist/assets/

  echo "moving files to nginx"
  sudo mv -f /home/azureuser/dist/* /usr/share/nginx/html

  echo "restarting nginx"
  cd /usr/share/nginx/html/
  sudo chmod 777 -R *
  sudo service nginx restart
```