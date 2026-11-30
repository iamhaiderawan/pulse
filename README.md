# Pulse

A small uptime checker: it visits a list of websites and shows whether each one
is UP or DOWN, its HTTP status code and its response time. The page also shows
which version and Git commit is running.

Built to learn CI/CD: Docker (multi-stage build with a test stage), GitHub Actions,
and Google Cloud (Cloud Build, Artifact Registry, Cloud Run).

## Run the tests
    docker build --target test .

## Build and run
    docker build -t pulse --build-arg APP_VERSION=1.0.0 .
    docker run -d -p 5000:8080 pulse

Then open http://localhost:5000

## Settings
- `SITES`: comma-separated list of sites to check
- `PORT`: port to listen on (default 8080)
