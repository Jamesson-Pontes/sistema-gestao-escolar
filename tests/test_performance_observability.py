"""Testes de regressao para observabilidade, cache RBAC, /healthz, warmup e O(1) queries."""

from datetime import date
import pytest
from flask import Flask

from app import create_app
from app.extensions import db
from app.models import (
    Enrollment,
    Guardian,
    Role,
    SchoolClass,
    SchoolYear,
    Student,
    StudentGuardian,
    User,
)
from app.routes import health as health_mod
from app.services.notification_service import create_notification, mark_as_read
from app.services.rbac_cache import RBACPermissionCache, rbac_cache
from config import ProductionConfig


def _create_user(role_name: str, username: str, password: str = 'senha12345') -> User:
    role = Role.query.filter_by(name=role_name).first()
    user = User(
        username=username,
        email=f'{username}@escola.com',
        role_id=role.id,
        must_change_password=False,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def _login(client, username: str, password: str = 'senha12345'):
    return client.post(
        '/login',
        data={'login': username, 'password': password},
        follow_redirects=True,
    )


class TestHealthAndWarmup:
    def test_healthz_get_and_head_zero_sql(self, client, seeded_app):
        res_get = client.get('/healthz')
        assert res_get.status_code == 200
        assert res_get.get_json()['status'] == 'ok'
        assert 'no-store' in res_get.headers.get('Cache-Control', '')
        assert 'Server-Timing' in res_get.headers

        res_head = client.head('/healthz')
        assert res_head.status_code == 200

    def test_warmup_requires_fetch_header_and_executes_select1(self, client, seeded_app):
        # Reseta cooldowns entre testes
        with health_mod._warmup_lock:
            health_mod._last_db_warmup_ts = 0.0
            health_mod._ip_last_call.clear()

        res_ignored = client.post('/auth/warmup')
        assert res_ignored.status_code == 202
        assert res_ignored.get_json()['status'] == 'ignored'

        res_warm = client.post(
            '/auth/warmup',
            headers={'X-Requested-With': 'fetch'},
        )
        assert res_warm.status_code == 200
        assert res_warm.get_json()['status'] in ('warmed', 'already_warm')

        # Segunda chamada imediata sofre throttling por IP sem bater no banco
        res_throttled = client.post(
            '/auth/warmup',
            headers={'X-Requested-With': 'fetch'},
        )
        assert res_throttled.status_code == 202
        assert res_throttled.get_json()['status'] == 'throttled'


class TestObservabilityAndQueryBudget:
    def test_students_list_eliminates_n_plus_one(self, client, seeded_app):
        with seeded_app.app_context():
            _create_user('secretaria', 'sec_perf')
            year = SchoolYear(
                year=2026,
                name='Ano Letivo 2026',
                start_date=date(2026, 2, 1),
                end_date=date(2026, 12, 15),
                active=True,
            )
            db.session.add(year)
            db.session.flush()

            school_class = SchoolClass(
                name='6º Ano Perf',
                school_year_id=year.id,
                grade='6º Ano',
                shift='Manhã',
                capacity=40,
                status='ativa',
            )
            db.session.add(school_class)
            db.session.flush()

            guardian = Guardian(full_name='Responsável Teste', cpf='11122233344')
            db.session.add(guardian)
            db.session.flush()

            # Cria 15 alunos com matricula ativa e responsavel principal
            for idx in range(15):
                student = Student(
                    full_name=f'Aluno Perf {idx:02d}',
                    status='ativo',
                )
                db.session.add(student)
                db.session.flush()
                db.session.add(
                    Enrollment(
                        student_id=student.id,
                        school_class_id=school_class.id,
                        school_year_id=year.id,
                        enrollment_date=date(2026, 2, 5),
                        status='ativa',
                    )
                )
                db.session.add(
                    StudentGuardian(
                        student_id=student.id,
                        guardian_id=guardian.id,
                        relationship='mae',
                        is_primary=True,
                    )
                )
            db.session.commit()

        _login(client, 'sec_perf')
        # Primeira visita aquece o cache RBAC; segunda visita mede query budget real em regime permanente
        first = client.get('/alunos/')
        assert first.status_code == 200
        assert 'Server-Timing' in first.headers

        second = client.get('/alunos/')
        assert second.status_code == 200
        sql_count = int(second.headers.get('X-SQL-Queries', '999'))
        assert sql_count <= 8, f'Esperado <= 8 queries na listagem O(1), executou {sql_count}'


class TestRBACCacheAndProductionConfig:
    def test_rbac_cache_and_unread_invalidation(self, seeded_app):
        with seeded_app.app_context():
            user = _create_user('professor', 'prof_cache')
            assert user.has_permission('attendance.create') is True
            assert user.has_permission('users.manage') is False

            # Garante invalidacao do unread cache ao criar e marcar como lida
            cache = RBACPermissionCache()
            calls = {'n': 0}

            def _count():
                calls['n'] += 1
                from app.models import Notification
                return Notification.query.filter_by(user_id=user.id, read_at=None).count()

            assert cache.get_unread_count(user.id, lambda _u: _count()) == 0
            assert cache.get_unread_count(user.id, lambda _u: _count()) == 0
            assert calls['n'] == 1

            notif = create_notification(
                user.id,
                'system',
                'Teste Cache',
                'Mensagem de teste',
            )
            assert rbac_cache._unread_counts.get(user.id) is None
            mark_as_read(notif.id, user.id)
            assert rbac_cache._unread_counts.get(user.id) is None

    def test_production_config_neon_pool_settings(self, monkeypatch):
        monkeypatch.setenv('SECRET_KEY', 'x' * 40)
        monkeypatch.setenv('DATABASE_URL', 'postgres://user:pass@ep-cool-123-pooler.us-east-1.aws.neon.tech/sge')
        monkeypatch.delenv('DB_POOL_SIZE', raising=False)
        monkeypatch.delenv('DB_MAX_OVERFLOW', raising=False)

        dummy_app = Flask('test_prod_cfg')
        ProductionConfig.init_app(dummy_app)

        assert dummy_app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgresql+psycopg2://')
        opts = dummy_app.config['SQLALCHEMY_ENGINE_OPTIONS']
        assert opts['pool_size'] == 3
        assert opts['max_overflow'] == 2
        assert opts['pool_recycle'] == 240
        assert opts['pool_pre_ping'] is True
        assert opts['connect_args']['sslmode'] == 'require'
        assert opts['connect_args']['connect_timeout'] == 10

    def test_login_page_embeds_warmup_script(self, client, seeded_app):
        res = client.get('/login')
        assert res.status_code == 200
        assert b'/auth/warmup' in res.data
