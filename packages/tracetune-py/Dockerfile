FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --system --no-create-home --uid 10001 app
COPY examples ./examples
USER app
ENTRYPOINT ["tracetune"]
