"""Testes de regressao para correcoes de rotas, templates e isolamento OLA/RBAC."""

from datetime import date, datetime, time
from app.extensions import db
from app.models import (
    Role, User, Student, Teacher, SchoolClass, SchoolYear,
    Subject, Period, Enrollment, ClassTeacher, ClassSubject,
    Assessment, Activity, Schedule, Attendance
)
from app.services.seed_service import seed_all_permissions


def _setup_school(app):
    with app.app_context():
        seed_all_permissions()
        roles = {r.name: r for r in Role.query.all()}

        u_admin = User(username='reg_admin', email='reg_admin@test.com', role_id=roles['admin'].id, active=True)
        u_admin.set_password('senha12345')
        u_prof1 = User(username='reg_prof1', email='reg_prof1@test.com', role_id=roles['professor'].id, active=True)
        u_prof1.set_password('senha12345')
        u_prof2 = User(username='reg_prof2', email='reg_prof2@test.com', role_id=roles['professor'].id, active=True)
        u_prof2.set_password('senha12345')
        u_prof_noprof = User(username='reg_prof_sp', email='reg_prof_sp@test.com', role_id=roles['professor'].id, active=True)
        u_prof_noprof.set_password('senha12345')
        u_aluno1 = User(username='reg_aluno1', email='reg_aluno1@test.com', role_id=roles['aluno'].id, active=True)
        u_aluno1.set_password('senha12345')
        u_aluno2 = User(username='reg_aluno2', email='reg_aluno2@test.com', role_id=roles['aluno'].id, active=True)
        u_aluno2.set_password('senha12345')
        u_aluno_noprof = User(username='reg_aluno_sp', email='reg_aluno_sp@test.com', role_id=roles['aluno'].id, active=True)
        u_aluno_noprof.set_password('senha12345')
        db.session.add_all([u_admin, u_prof1, u_prof2, u_prof_noprof, u_aluno1, u_aluno2, u_aluno_noprof])
        db.session.flush()

        sy = SchoolYear(year=2026, name='Ano 2026', start_date=date(2026, 2, 1), end_date=date(2026, 12, 20), active=True)
        db.session.add(sy)
        db.session.flush()
        p1 = Period(school_year_id=sy.id, name='1º Bimestre', sequence=1, start_date=date(2026, 2, 1), end_date=date(2026, 4, 30))
        subj1 = Subject(name='Matemática', code='MAT_REG', workload=80, status='ativa')
        subj2 = Subject(name='História', code='HIS_REG', workload=80, status='ativa')
        cls1 = SchoolClass(name='6º A Reg', school_year_id=sy.id, grade='6º Ano', shift='Manhã', capacity=30, status='ativa')
        cls2 = SchoolClass(name='7º B Reg', school_year_id=sy.id, grade='7º Ano', shift='Tarde', capacity=30, status='ativa')
        db.session.add_all([p1, subj1, subj2, cls1, cls2])
        db.session.flush()

        db.session.add_all([
            ClassSubject(class_id=cls1.id, subject_id=subj1.id),
            ClassSubject(class_id=cls2.id, subject_id=subj2.id),
        ])

        t1 = Teacher(user_id=u_prof1.id, full_name='Prof Um', cpf='10000000001', registration='P001', status='ativo')
        t2 = Teacher(user_id=u_prof2.id, full_name='Prof Dois', cpf='10000000002', registration='P002', status='ativo')
        s1 = Student(user_id=u_aluno1.id, full_name='Aluno Um', cpf='20000000001', birth_date=date(2014, 1, 1), status='ativo')
        s2 = Student(user_id=u_aluno2.id, full_name='Aluno Dois', cpf='20000000002', birth_date=date(2014, 2, 2), status='ativo')
        db.session.add_all([t1, t2, s1, s2])
        db.session.flush()

        db.session.add_all([
            ClassTeacher(class_id=cls1.id, teacher_id=t1.id),
            ClassTeacher(class_id=cls2.id, teacher_id=t2.id),
            Enrollment(student_id=s1.id, school_class_id=cls1.id, school_year_id=sy.id, enrollment_date=date(2026, 2, 2), status='ativa'),
            Enrollment(student_id=s2.id, school_class_id=cls2.id, school_year_id=sy.id, enrollment_date=date(2026, 2, 2), status='ativa'),
        ])

        act1 = Activity(title='Ativ Turma 1', activity_type='Dever', school_class_id=cls1.id, subject_id=subj1.id, teacher_id=t1.id, status='publicada')
        act2 = Activity(title='Ativ Turma 2', activity_type='Dever', school_class_id=cls2.id, subject_id=subj2.id, teacher_id=t2.id, status='publicada')
        sch1 = Schedule(school_class_id=cls1.id, subject_id=subj1.id, teacher_id=t1.id, day_of_week='Segunda-feira', start_time=time(7, 30), end_time=time(8, 20))
        db.session.add_all([act1, act2, sch1])
        db.session.commit()

        return {
            'cls1': cls1.id, 'cls2': cls2.id,
            's1': s1.id, 's2': s2.id,
            't1': t1.id, 't2': t2.id,
            'act1': act1.id, 'act2': act2.id,
            'sch1': sch1.id,
            'enr1': Enrollment.query.filter_by(student_id=s1.id).first().id,
        }


def _login(client, username):
    return client.post('/login', data={'login': username, 'password': 'senha12345'}, follow_redirects=True)


def test_fixed_500_routes_render_cleanly(app, client):
    ids = _setup_school(app)

    # Admin: schedules create/edit, reports students/boletim, empty attendance student_report
    _login(client, 'reg_admin')
    assert client.get(f"/horarios/turma/{ids['cls1']}").status_code == 200
    assert client.get(f"/horarios/turma/{ids['cls1']}/novo").status_code == 200
    assert client.get(f"/horarios/{ids['sch1']}/editar").status_code == 200
    assert client.get('/relatorios/alunos').status_code == 200
    assert client.get('/relatorios/alunos?format=csv').status_code == 200
    assert client.get(f"/relatorios/boletim/{ids['s1']}").status_code == 200
    assert client.get(f"/frequencia/aluno/{ids['s2']}").status_code == 200
    client.get('/logout')

    # Aluno: class detail, my_schedule, own report & attendance
    _login(client, 'reg_aluno1')
    assert client.get(f"/turmas/{ids['cls1']}").status_code == 200
    assert client.get('/horarios/meu-horario', follow_redirects=True).status_code == 200
    assert client.get(f"/frequencia/aluno/{ids['s1']}").status_code == 200
    assert client.get(f"/academico/aluno/{ids['s1']}/boletim").status_code == 200


def test_ola_isolation_for_aluno_and_professor(app, client):
    ids = _setup_school(app)

    # Aluno 1 isolation
    _login(client, 'reg_aluno1')
    resp_list = client.get('/alunos/')
    assert resp_list.status_code == 200
    assert b'Aluno Um' in resp_list.data
    assert b'Aluno Dois' not in resp_list.data

    assert client.get(f"/turmas/{ids['cls2']}").status_code == 403
    assert client.get(f"/atividades/{ids['act2']}").status_code == 403
    assert client.get(f"/academico/turma/{ids['cls1']}/desempenho").status_code == 403
    assert client.post(f"/matriculas/{ids['enr1']}/cancelar", data={}).status_code == 403
    client.get('/logout')

    # Professor 1 isolation against Prof 2 / Turma 2 / Aluno 2
    _login(client, 'reg_prof1')
    assert client.get(f"/atividades/{ids['act2']}").status_code == 403
    assert client.get(f"/atividades/{ids['act2']}/cancelar").status_code == 403
    assert client.post(f"/atividades/{ids['act2']}/excluir", data={}).status_code == 403
    assert client.get(f"/academico/aluno/{ids['s2']}/boletim").status_code == 403
    assert client.get(f"/academico/turma/{ids['cls2']}/desempenho").status_code == 403
    assert client.get(f"/frequencia/aluno/{ids['s2']}").status_code == 403
    assert client.get(f"/horarios/turma/{ids['cls2']}").status_code == 403


def test_unlinked_profiles_do_not_crash(app, client):
    ids = _setup_school(app)

    _login(client, 'reg_aluno_sp')
    assert client.get('/alunos/').status_code == 200
    assert client.get('/matriculas/').status_code == 200
    assert client.get('/atividades/').status_code == 200
    assert client.get(f"/turmas/{ids['cls1']}").status_code == 403
    client.get('/logout')

    _login(client, 'reg_prof_sp')
    assert client.get('/turmas/').status_code == 200
    assert client.get('/matriculas/').status_code == 200
    assert client.get('/relatorios/alunos').status_code == 200
    assert client.get('/frequencia/', follow_redirects=True).status_code == 200


def test_bootstrap_prod_populates_demo_when_empty(app, monkeypatch):
    monkeypatch.setenv('INITIAL_ADMIN_PASSWORD', 'SenhaForteProd123!')
    monkeypatch.delenv('SEED_DEMO_DATA', raising=False)
    runner = app.test_cli_runner()
    res = runner.invoke(args=['bootstrap-prod'])
    assert res.exit_code == 0

    with app.app_context():
        assert User.query.filter_by(username='admin').first() is not None
        assert User.query.filter_by(username='professor').first() is not None
        assert User.query.filter_by(username='aluno').first() is not None
        assert Subject.query.count() == 8
        assert Teacher.query.count() == 5
        assert SchoolClass.query.count() == 4
        assert Student.query.count() == 6
        assert Enrollment.query.count() == 6
        assert Schedule.query.count() == 2

    # Idempotente na segunda execucao
    res2 = runner.invoke(args=['bootstrap-prod'])
    assert res2.exit_code == 0
    with app.app_context():
        assert Teacher.query.count() == 5
        assert Student.query.count() == 6
