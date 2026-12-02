.PHONY: test up down site install doctor demo verify
verify:          ## check everything before you push
	bash scripts/verify.sh
test:            ## run all tests
	cd packages/tracetune-py && PYTHONPATH=src python3 -m unittest discover -s tests -v
	cd services/ingest && go vet ./... && go test ./...
	cd crates/tracecore && cargo check
up:              ## start the local stack (collector on 127.0.0.1:8080)
	mkdir -p data
	APP_UID=$$(id -u) APP_GID=$$(id -g) docker compose up --build
down:
	docker compose down
site:            ## run the website locally
	cd apps/web && npm install && npm run dev
install:         ## set up Python venv and build Go/Rust (Linux)
	bash scripts/install.sh
doctor:          ## check which tools are installed
	bash scripts/doctor.sh
demo:           ## 60-second demo, Python only
	bash scripts/demo.sh
