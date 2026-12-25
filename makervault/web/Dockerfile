FROM node:22-alpine@sha256:fe4f6d74e20370acb04ad889077d14d0f64a9c8ea6a42bc60cddf1e844699914 AS dependencies
ARG SOURCE_DATE_EPOCH=0
ENV SOURCE_DATE_EPOCH="$SOURCE_DATE_EPOCH"
WORKDIR /app

COPY package*.json ./
RUN npm ci --no-audit --no-fund

FROM dependencies AS test
COPY . .
RUN npm run verify
CMD ["npm", "run", "verify"]

FROM dependencies AS build
COPY . .
RUN npm run build

# HTTP/static proxy only; image-processing/mail modules are not used by MakersVault.
FROM nginxinc/nginx-unprivileged:1.30-alpine-slim@sha256:5d8bb9437d74a600ec5dbf90c035451c724dc33eac8d3a71078f6f8612c345f6
ARG SOURCE_DATE_EPOCH=0
ENV SOURCE_DATE_EPOCH="$SOURCE_DATE_EPOCH"
ARG MAKERSVAULT_VERSION=development
ARG MAKERSVAULT_REVISION=unknown
ARG MAKERSVAULT_CREATED=unknown
LABEL org.opencontainers.image.title="MakersVault Web" \
  org.opencontainers.image.version="$MAKERSVAULT_VERSION" \
  org.opencontainers.image.revision="$MAKERSVAULT_REVISION" \
  org.opencontainers.image.created="$MAKERSVAULT_CREATED" \
  org.opencontainers.image.source="https://github.com/Veylaxis-Systems/MakersVault"
COPY nginx.conf /etc/nginx/conf.d/default.conf.template
USER root
COPY native-packages.lock /usr/local/share/makersvault/native-packages.lock
# Apply only these signed stable-branch fixes; no broad upgrade or untrusted APKs.
# The timestamped APK installation log is specific to this build.
RUN test -s /usr/local/share/makersvault/native-packages.lock \
  && xargs -r apk add --no-cache --upgrade < /usr/local/share/makersvault/native-packages.lock \
  && rm -f /var/log/apk.log
# Install application files after APK updates: upgrading Nginx removes its old
# package-owned index.html, even if a previous COPY replaced that file.
COPY --from=build /app/dist /usr/share/nginx/html
COPY 40-runtime-config.sh /docker-entrypoint.d/40-runtime-config.sh
RUN chmod +x /docker-entrypoint.d/40-runtime-config.sh \
  && rm -f /etc/nginx/conf.d/default.conf \
  && touch /etc/nginx/conf.d/default.conf \
  && chown 101:101 /etc/nginx/conf.d/default.conf \
  && chown -R 101:101 /usr/share/nginx/html
USER 101

EXPOSE 5173
CMD ["nginx", "-g", "daemon off;"]
