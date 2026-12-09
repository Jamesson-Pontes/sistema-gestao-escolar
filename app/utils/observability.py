"""Middleware de Observabilidade (Server-Timing W3C) e Query Budget Guard.

Recursos:
- Server-Timing (W3C): expoe duracao de SQL, quantidade de queries, tempo de
  SSR/Python e latencia total diretamente na aba Network -> Timing do DevTools.
- Query Budget Guard: detecta regressoes de consultas N+1 em desenvolvimento e
  testes automatizados (pytest), listando as queries mais repetidas por request.
- Thread-safe (compativel com Gunicorn gthread) e idempotente contra registros
  duplicados de listeners SQLAlchemy em suites de teste.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from typing import Iterable, Optional

from flask import Flask, g, request
from sqlalchemy import event
from sqlalchemy.engine import Engine

logger = logging.getLogger("sge.observability")

# Endpoints estaticos ou tecnicos ignorados pelo Query Budget Guard
DEFAULT_IGNORED_PREFIXES = ("/static/", "/healthz", "/favicon.ico")


class QueryBudgetExceededError(AssertionError):
    """Lancada em modo estrito (TESTING) quando uma rota estoura o orcamento SQL."""


def _normalize_sql(statement: str, max_len: int = 140) -> str:
    """Compacta espacos e limita tamanho da query para logs legiveis."""
    compact = " ".join(statement.split())
    if len(compact) > max_len:
        return compact[: max_len - 3] + "..."
    return compact


def _should_ignore_path(path: str, prefixes: Iterable[str]) -> bool:
    return any(path.startswith(prefix) for prefix in prefixes)


def init_observability(
    app: Flask,
    db,
    *,
    max_queries: int = 8,
    strict_in_testing: Optional[bool] = None,
    expose_server_timing: Optional[bool] = None,
    ignored_prefixes: Iterable[str] = DEFAULT_IGNORED_PREFIXES,
) -> None:
    """Registra Server-Timing e Query Budget Guard na aplicacao Flask.

    Parametros configuraveis via app.config:
    - QUERY_BUDGET_MAX (int): limite padrao de queries por request (default: 8).
    - QUERY_BUDGET_STRICT (bool): se True, lanca QueryBudgetExceededError em
      TESTING ao exceder o limite (default: False; ative em testes de regressao).
    - SERVER_TIMING_ENABLED (bool): habilita cabecalho Server-Timing (default: True).
    """
    budget_limit = int(app.config.get("QUERY_BUDGET_MAX", max_queries))
    strict_mode = (
        strict_in_testing
        if strict_in_testing is not None
        else bool(app.config.get("QUERY_BUDGET_STRICT", False))
    )
    timing_enabled = (
        expose_server_timing
        if expose_server_timing is not None
        else bool(app.config.get("SERVER_TIMING_ENABLED", True))
    )
    is_dev_or_test = bool(app.debug or app.testing)
    ignored = tuple(ignored_prefixes)

    # Evita registrar listeners duplicados se create_app() rodar varias vezes
    with app.app_context():
        engine: Engine = db.engine
        if not getattr(engine, "_sge_observability_attached", False):

            @event.listens_for(engine, "before_cursor_execute")
            def _before_cursor_execute(
                conn, cursor, statement, parameters, context, executemany
            ):
                # Pilha por conexao garante thread-safety e suporte a queries aninhadas
                conn.info.setdefault("_sge_query_start_stack", []).append(
                    time.perf_counter()
                )

            @event.listens_for(engine, "after_cursor_execute")
            def _after_cursor_execute(
                conn, cursor, statement, parameters, context, executemany
            ):
                stack = conn.info.get("_sge_query_start_stack")
                elapsed = time.perf_counter() - stack.pop() if stack else 0.0

                # Acumula metricas apenas se houver contexto de request ativo
                if hasattr(g, "_sge_req_start"):
                    g._sge_db_time += elapsed
                    g._sge_db_queries += 1
                    if is_dev_or_test:
                        g._sge_sql_statements.append(_normalize_sql(statement))

            setattr(engine, "_sge_observability_attached", True)

    @app.before_request
    def _obs_before_request():
        g._sge_req_start = time.perf_counter()
        g._sge_db_time = 0.0
        g._sge_db_queries = 0
        g._sge_sql_statements = []
        g._sge_query_budget_override = None

    @app.after_request
    def _obs_after_request(response):
        req_start = getattr(g, "_sge_req_start", None)
        if req_start is None:
            return response

        total_ms = (time.perf_counter() - req_start) * 1000.0
        db_ms = getattr(g, "_sge_db_time", 0.0) * 1000.0
        ssr_ms = max(0.0, total_ms - db_ms)
        q_count = getattr(g, "_sge_db_queries", 0)

        if timing_enabled:
            db_desc = f"SQL ({q_count}q)" if is_dev_or_test else "Database"
            header_value = (
                f'db;dur={db_ms:.1f};desc="{db_desc}", '
                f'ssr;dur={ssr_ms:.1f};desc="App/Jinja", '
                f'total;dur={total_ms:.1f};desc="Total"'
            )
            existing = response.headers.get("Server-Timing")
            response.headers["Server-Timing"] = (
                f"{existing}, {header_value}" if existing else header_value
            )

        # Query Budget Guard: ativo somente em dev/testes e fora de assets estaticos
        if is_dev_or_test and not _should_ignore_path(request.path, ignored):
            response.headers["X-SQL-Queries"] = str(q_count)
            effective_budget = (
                g._sge_query_budget_override
                if getattr(g, "_sge_query_budget_override", None) is not None
                else budget_limit
            )

            if q_count > effective_budget:
                counts = Counter(getattr(g, "_sge_sql_statements", []))
                top_repeated = ", ".join(
                    f"[{n}x] {sql}" for sql, n in counts.most_common(3)
                )
                msg = (
                    f"QUERY BUDGET EXCEEDED em {request.method} {request.path}: "
                    f"{q_count} queries (limite={effective_budget}) | "
                    f"Top SQL: {top_repeated}"
                )
                logger.warning(msg)
                response.headers["X-SQL-Budget-Exceeded"] = "1"

                if app.testing and strict_mode:
                    raise QueryBudgetExceededError(msg)

        return response


def set_route_query_budget(limit: int) -> None:
    """Permite sobrescrever o limite de queries em uma rota especifica."""
    g._sge_query_budget_override = int(limit)
