"""Rotas de saude (/healthz) e pre-aquecimento oportunistico (/auth/warmup).

Arquitetura Split-Plane (Custo R$ 0):
1. GET /healthz:
   - NUNCA toca no banco de dados (0 queries, 0 CU-hours consumidas no Neon).
   - Usado pelo healthCheckPath do Render e por cron externo (ex.: cron-job.org)
     a cada 12 min durante o expediente escolar para impedir cold start do Render.

2. POST /auth/warmup:
   - Disparado silenciosamente via fetch() quando o usuario abre a tela /login.
   - Enquanto o usuario digita usuario e senha (4-8s), acorda o Neon em paralelo.
   - Protegido por cooldown global (20s) + rate limit por IP para impedir abuso
     ou drenagem da cota gratuita do Neon (100 CU-hours/mes).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Dict

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import text

logger = logging.getLogger("sge.health")

health_bp = Blueprint("health", __name__)

# Controle de cooldown e anti-abuso em memoria (compartilhado entre threads)
_warmup_lock = threading.Lock()
_last_db_warmup_ts: float = 0.0
_ip_last_call: Dict[str, float] = {}

GLOBAL_WARMUP_COOLDOWN_SECONDS = 20.0
PER_IP_COOLDOWN_SECONDS = 10.0
MAX_TRACKED_IPS = 2048


def _get_client_ip() -> str:
    """Extrai IP real considerando proxy reverso (Render / Cloudflare)."""
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


def _no_cache_response(payload: dict, status_code: int = 200):
    resp = jsonify(payload)
    resp.status_code = status_code
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp


@health_bp.route("/healthz", methods=["GET", "HEAD"])
def healthz():
    """Liveness probe ultraleve (ZERO acesso ao banco de dados)."""
    if request.method == "HEAD":
        resp = current_app.response_class(status=200)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    return _no_cache_response({"status": "ok", "service": "sge-web"}, 200)


@health_bp.route("/auth/warmup", methods=["POST"])
def auth_warmup():
    """Pre-aquece o compute do Neon oportunisticamente ao abrir /login."""
    global _last_db_warmup_ts

    # Verifica origem basica para evitar disparos triviais de terceiros
    if request.headers.get("X-Requested-With") != "fetch":
        return _no_cache_response({"status": "ignored"}, 202)

    now = time.monotonic()
    client_ip = _get_client_ip()

    with _warmup_lock:
        if len(_ip_last_call) > MAX_TRACKED_IPS:
            cutoff = now - PER_IP_COOLDOWN_SECONDS
            expired = [ip for ip, ts in _ip_last_call.items() if ts < cutoff]
            for ip in expired:
                del _ip_last_call[ip]
            if len(_ip_last_call) > MAX_TRACKED_IPS:
                _ip_last_call.clear()

        last_ip_ts = _ip_last_call.get(client_ip, 0.0)
        if (now - last_ip_ts) < PER_IP_COOLDOWN_SECONDS:
            return _no_cache_response({"status": "throttled"}, 202)

        _ip_last_call[client_ip] = now

        # Se outra thread ja aqueceu o banco nos ultimos 20s, nao faz query
        if (now - _last_db_warmup_ts) < GLOBAL_WARMUP_COOLDOWN_SECONDS:
            return _no_cache_response({"status": "already_warm"}, 200)

        _last_db_warmup_ts = now

    from app.extensions import db

    started = time.perf_counter()
    try:
        db.session.execute(text("SELECT 1"))
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
        return _no_cache_response({"status": "warmed", "db_ms": elapsed_ms}, 200)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Falha no pre-aquecimento do banco: %s", exc)
        with _warmup_lock:
            _last_db_warmup_ts = 0.0
        return _no_cache_response({"status": "degraded"}, 202)
