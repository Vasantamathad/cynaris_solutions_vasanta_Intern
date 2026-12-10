"""
Apache Superset configuration for W6D4 Executive Reporting.
"""

import os

ROW_LIMIT = 50000
SUPERSET_WEBSERVER_PORT = 8088
SECRET_KEY = os.environ.get("SUPERSET_SECRET_KEY", "local-dev-superset-secret-change-me")

PREVENT_UNSAFE_DB_CONNECTIONS = False

FEATURE_FLAGS = {
    "DASHBOARD_NATIVE_FILTERS": True,
    "DASHBOARD_CROSS_FILTERS": True,
    "ENABLE_TEMPLATE_PROCESSING": True,
}

TALISMAN_ENABLED = False
WTF_CSRF_ENABLED = True

