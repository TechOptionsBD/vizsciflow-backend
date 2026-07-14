"""API-only error handlers — always return JSON (no HTML rendering).

The HTML error pages are rendered by vizsciflow-frontend.
"""
from flask import jsonify
from . import main


@main.app_errorhandler(403)
def forbidden(e):
    return jsonify(error='forbidden'), 403


@main.app_errorhandler(404)
def page_not_found(e):
    return jsonify(error='not found'), 404


@main.app_errorhandler(500)
def internal_server_error(e):
    return jsonify(error='internal server error'), 500


@main.app_errorhandler(422)
def unprocessable_failure(e):
    return jsonify(error='unprocessable failure'), 422
