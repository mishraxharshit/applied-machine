FROM rust:1 AS build
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY src ./src
RUN cargo build --release --locked

FROM debian:bookworm-slim
RUN useradd --system --no-create-home --uid 10001 app
COPY --from=build /src/target/release/tracecore /usr/local/bin/tracecore
USER app
ENTRYPOINT ["tracecore"]
