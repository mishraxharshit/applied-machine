FROM golang:1.22-alpine AS build
WORKDIR /src
COPY go.mod main.go ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /ingest .

FROM alpine:3.20
RUN adduser -D -H -u 10001 app && mkdir /data && chown app /data
COPY --from=build /ingest /usr/local/bin/ingest
USER app
VOLUME /data
ENV TRACES_FILE=/data/traces.jsonl
# Inside a container the collector must listen on all interfaces. It will refuse to
# start unless INGEST_TOKEN is set (or INGEST_ALLOW_NO_AUTH=true, see docker-compose.yml).
ENV ADDR=:8080
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD wget -qO- http://127.0.0.1:8080/healthz || exit 1
ENTRYPOINT ["ingest"]
