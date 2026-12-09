#!/usr/bin/env bash
# Script de build para o Render / CI
set -o errexit

pip install -r requirements.txt

export FLASK_APP=run.py
export FLASK_CONFIG="${FLASK_CONFIG:-production}"

# Executa migrações no banco de dados de produção
flask db upgrade

# Garante roles, permissões e usuário administrador inicial (idempotente)
flask seed-permissions
python -c "
from app import create_app
from app.models.user import User
import seed
app = create_app('production')
with app.app_context():
    if not User.query.filter_by(username='admin').first():
        seed.seed_admin_user()
        seed.seed_school_year()
"
