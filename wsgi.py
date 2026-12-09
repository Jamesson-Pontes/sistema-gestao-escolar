"""Entrypoint WSGI canonico para producao (Gunicorn / Render).

Garante que o ambiente padrao em producao seja sempre 'production'
(nunca 'development').
"""

import os
from app import create_app

config_name = os.environ.get("FLASK_CONFIG") or "production"
app = create_app(config_name)
