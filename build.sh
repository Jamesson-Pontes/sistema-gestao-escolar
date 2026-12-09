#!/usr/bin/env bash
# Script de build para o Render / CI
set -o errexit

pip install -r requirements.txt

export FLASK_APP=run.py
export FLASK_CONFIG="${FLASK_CONFIG:-production}"

# Executa migracoes no banco de dados de producao
flask db upgrade

# Inicializa roles, permissoes, configs e admin inicial (sem expor senha nos logs)
flask bootstrap-prod
