FROM node:24-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 ca-certificates && rm -rf /var/lib/apt/lists/* && npm install -g docmost-community-mcp@1.2.1
LABEL org.opencontainers.image.version="0.10.0"
WORKDIR /app
COPY graph.py app.py graph_mcp.py cache.py retrieval.py ./
COPY web ./web
RUN mkdir -p /app/data && chown node:node /app/data
USER node
ENV GRAPH_HOST=0.0.0.0 GRAPH_PORT=8080 DOCMOST_READ_ONLY=true GRAPH_DATA_DIR=/app/data
EXPOSE 8080
CMD ["python3","app.py"]
