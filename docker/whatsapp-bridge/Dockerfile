FROM node:24-bookworm-slim
WORKDIR /bridge
COPY docker/whatsapp-bridge/package*.json ./
RUN npm ci --omit=dev
COPY docker/whatsapp-bridge/*.mjs ./
RUN mkdir -p /sessions && chown node:node /sessions
USER node
ENV WHATSAPP_SESSION_DIR=/sessions
EXPOSE 8020
CMD ["node", "server.mjs"]
