# syntax=docker/dockerfile:1
#
# Team 2 web app (Next.js) - Step 15. Kubernetes-ready: 3 stages, non-root user, port 3000,
# only the "standalone" server in the final image (no node_modules, no source code).
#
#   docker build -t writeops/team2-web:dev web/
#
# The browser calls /api/... on this server, which forwards to the API (same address = cookies
# work, live stream works). The API address is fixed at BUILD time (next.config.ts is compiled):
# http://writeops-api:8000 = the API's service name in docker compose AND in Kubernetes.

FROM node:24-slim AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:24-slim AS build
WORKDIR /app
ARG WRITEOPS_API_URL=http://writeops-api:8000
ENV WRITEOPS_API_URL=$WRITEOPS_API_URL NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:24-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=3s --start-period=15s \
  CMD node -e "fetch('http://localhost:3000/login').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "server.js"]
