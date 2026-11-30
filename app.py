import os

from flask import Flask, jsonify, render_template

from checker import check_site

# The sites to check. Can be changed without touching the code,
# by setting the SITES environment variable (comma-separated).
DEFAULT_SITES = "https://www.google.com,https://github.com,https://this-site-does-not-exist.invalid"

app = Flask(__name__)


def get_sites():
    return [s.strip() for s in os.getenv("SITES", DEFAULT_SITES).split(",") if s.strip()]


def build_info():
    # Stamped into the image when it is built (see the Dockerfile).
    return {
        "version": os.getenv("APP_VERSION", "dev"),
        "commit": os.getenv("GIT_COMMIT", "local"),
        "built": os.getenv("BUILD_TIME", "unknown"),
    }


@app.route("/health")
def health():
    return "OK"


@app.route("/api/status")
def api_status():
    results = [check_site(url) for url in get_sites()]
    return jsonify(results=results, build=build_info())


@app.route("/")
def index():
    results = [check_site(url) for url in get_sites()]
    return render_template("index.html", results=results, build=build_info())
