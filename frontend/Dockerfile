# The static build served by Caddy. Railway builds this with the service's variables as
# build arguments, so VITE_API_BASE (the backend origin, no trailing slash) must be set on
# the service before the first deploy: Vite inlines it, and vite.config.ts refuses a
# production build without it. Built from the repository root (`docker build -f
# frontend/Dockerfile .`): Railway uploads the whole repository and finds this file through
# the service's RAILWAY_DOCKERFILE_PATH variable, so every COPY path starts at the root.
FROM node:22-alpine AS build
ARG VITE_API_BASE
ENV VITE_API_BASE=$VITE_API_BASE
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

FROM caddy:2-alpine
COPY frontend/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
