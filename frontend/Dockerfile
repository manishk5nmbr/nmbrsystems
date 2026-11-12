# Server-side Angular build (used by build-frontend.sh). deploy.sh skips this and
# uses Dockerfile.prebuilt instead. Built with BuildKit (needs `docker-buildx`).
# node_modules is a cached layer: it is reinstalled only when package.json changes,
# and npm then reuses downloaded packages from the cache mount.
FROM node:24-alpine AS build

WORKDIR /app

COPY package.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm install --no-audit --no-fund

COPY . .
RUN npm run build

FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist/bmsicl-frontend/browser /usr/share/nginx/html

EXPOSE 8080
CMD ["nginx", "-g", "daemon off;"]
