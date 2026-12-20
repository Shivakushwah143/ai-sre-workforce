FROM node:22-alpine AS build
WORKDIR /app
ARG SRE_REQUIRE_LOCKS=0
COPY package*.json ./
# Use a resolved lock when supplied; do not pretend a lock was generated offline.
RUN if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; elif [ "$SRE_REQUIRE_LOCKS" = 1 ]; then echo "Resolved npm lock required" >&2; exit 1; else npm install --no-audit --no-fund; fi
COPY . .
RUN npm test && npm run build
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
