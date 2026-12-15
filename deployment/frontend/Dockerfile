FROM node:22-bookworm-slim AS build

WORKDIR /src
COPY deployment/frontend/package.json deployment/frontend/package-lock.json ./
RUN npm ci
COPY deployment/frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine

COPY deployment/frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html

EXPOSE 80
