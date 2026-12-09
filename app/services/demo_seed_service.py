"""Seed idempotente de dados demonstrativos para desenvolvimento e ambientes demo."""
from datetime import date, datetime, time
from app.extensions import db
from app.models import (
    Role, User, SchoolYear, Period, Subject, Teacher, Student,
    SchoolClass, ClassSubject, ClassTeacher, Enrollment,
    Schedule, Assessment, Activity, Announcement, AnnouncementRecipient
)


def _get_or_create_school_year():
    sy = SchoolYear.query.filter_by(active=True).first()
    if sy:
        return sy

    year = date.today().year
    sy = SchoolYear.query.filter_by(year=year).first()
    if not sy:
        sy = SchoolYear(
            year=year,
            name=f'Ano Letivo {year}',
            start_date=date(year, 2, 1),
            end_date=date(year, 12, 20),
            active=True,
        )
        db.session.add(sy)
        db.session.flush()
        for seq, name, s_date, e_date in [
            (1, '1º Bimestre', date(year, 2, 1), date(year, 4, 30)),
            (2, '2º Bimestre', date(year, 5, 1), date(year, 7, 15)),
            (3, '3º Bimestre', date(year, 8, 1), date(year, 9, 30)),
            (4, '4º Bimestre', date(year, 10, 1), date(year, 12, 20)),
        ]:
            db.session.add(Period(
                school_year_id=sy.id,
                name=name,
                sequence=seq,
                start_date=s_date,
                end_date=e_date,
            ))
    else:
        sy.active = True
    db.session.commit()
    return sy


def seed_demo_data():
    """Popula disciplinas, professores, turmas, alunos, matrículas e agenda demo (idempotente)."""
    sy = _get_or_create_school_year()
    prof_role = Role.query.filter_by(name='professor').first()
    aluno_role = Role.query.filter_by(name='aluno').first()

    # 1. Disciplinas
    subjects_data = [
        ('MAT', 'Matemática', 160),
        ('POR', 'Português', 160),
        ('HIS', 'História', 80),
        ('GEO', 'Geografia', 80),
        ('CIE', 'Ciências', 80),
        ('ING', 'Inglês', 80),
        ('EDF', 'Educação Física', 80),
        ('ART', 'Artes', 40),
    ]
    for code, name, workload in subjects_data:
        if not Subject.query.filter_by(code=code).first():
            db.session.add(Subject(name=name, code=code, workload=workload, status='ativa'))
    db.session.commit()

    # 2. Professores (inclui conta 'professor' para testes)
    teachers_data = [
        ('Maria Silva', '11111111111', 'PROF001', 'maria.silva@escola.com', 'maria.silva', 'professor01', True),
        ('João Santos', '22222222222', 'PROF002', 'joao.santos@escola.com', 'joao.santos', 'professor01', True),
        ('Ana Oliveira', '33333333333', 'PROF003', 'ana.oliveira@escola.com', 'ana.oliveira', 'professor01', True),
        ('Carlos Pereira', '44444444444', 'PROF004', 'carlos.pereira@escola.com', 'carlos.pereira', 'professor01', True),
        ('Professor Teste', '10101010101', 'PROF999', 'professor@escola.com', 'professor', 'a1a2a3a4a5', False),
    ]
    if prof_role:
        for name, cpf, reg, email, username, pw, must_change in teachers_data:
            if Teacher.query.filter_by(cpf=cpf).first():
                continue
            user = User.query.filter_by(username=username).first()
            if not user:
                user = User(
                    username=username,
                    email=email,
                    role_id=prof_role.id,
                    active=True,
                    must_change_password=must_change,
                )
                user.set_password(pw)
                db.session.add(user)
                db.session.flush()
            teacher = Teacher.query.filter_by(user_id=user.id).first()
            if not teacher:
                db.session.add(Teacher(
                    user_id=user.id,
                    full_name=name,
                    cpf=cpf,
                    registration=reg,
                    email=email,
                    education='Licenciatura',
                    status='ativo',
                ))
        db.session.commit()

    # 3. Turmas + vínculos
    classes_data = [
        ('6º Ano A', '6º Ano', 'Manhã', 'Sala 101', 35),
        ('7º Ano A', '7º Ano', 'Manhã', 'Sala 102', 35),
        ('8º Ano A', '8º Ano', 'Tarde', 'Sala 201', 35),
        ('9º Ano A', '9º Ano', 'Tarde', 'Sala 202', 35),
    ]
    for name, grade, shift, room, capacity in classes_data:
        if not SchoolClass.query.filter_by(name=name, school_year_id=sy.id).first():
            db.session.add(SchoolClass(
                name=name,
                school_year_id=sy.id,
                grade=grade,
                shift=shift,
                room=room,
                capacity=capacity,
                status='ativa',
            ))
    db.session.commit()

    subjects = Subject.query.order_by(Subject.id.asc()).all()
    classes = SchoolClass.query.filter_by(school_year_id=sy.id).order_by(SchoolClass.id.asc()).all()
    teachers = Teacher.query.order_by(Teacher.id.asc()).all()

    for sc in classes:
        for subj in subjects:
            if not ClassSubject.query.filter_by(class_id=sc.id, subject_id=subj.id).first():
                db.session.add(ClassSubject(class_id=sc.id, subject_id=subj.id))

    for i, sc in enumerate(classes):
        if teachers and not ClassTeacher.query.filter_by(class_id=sc.id).first():
            t = teachers[i % len(teachers)]
            db.session.add(ClassTeacher(class_id=sc.id, teacher_id=t.id, is_coordinator=True))

    # Garante que 'Professor Teste' também esteja vinculado à primeira turma e primeira disciplina
    prof_teste = Teacher.query.filter_by(registration='PROF999').first()
    if prof_teste and classes and subjects:
        if not ClassTeacher.query.filter_by(class_id=classes[0].id, teacher_id=prof_teste.id).first():
            db.session.add(ClassTeacher(class_id=classes[0].id, teacher_id=prof_teste.id, is_coordinator=False))
        if subjects[0] not in prof_teste.subjects:
            prof_teste.subjects.append(subjects[0])
    db.session.commit()

    # 4. Alunos + matrículas
    students_data = [
        ('Pedro Henrique Costa', '55555555555', 'pedro.costa@escola.com', 'pedro.costa', 'estudante01', True),
        ('Julia Fernandes Lima', '66666666666', 'julia.lima@escola.com', 'julia.lima', 'estudante01', True),
        ('Lucas Almeida Souza', '77777777777', 'lucas.souza@escola.com', 'lucas.souza', 'estudante01', True),
        ('Isabela Rodrigues Martins', '88888888888', 'isabela.martins@escola.com', 'isabela.martins', 'estudante01', True),
        ('Gabriel Nascimento Dias', '99999999999', 'gabriel.dias@escola.com', 'gabriel.dias', 'estudante01', True),
        ('Aluno Teste', '20202020202', 'aluno@escola.com', 'aluno', 'a1a2a3a4a5', False),
    ]
    if aluno_role:
        for name, cpf, email, username, pw, must_change in students_data:
            if Student.query.filter_by(cpf=cpf).first():
                continue
            user = User.query.filter_by(username=username).first()
            if not user:
                user = User(
                    username=username,
                    email=email,
                    role_id=aluno_role.id,
                    active=True,
                    must_change_password=must_change,
                )
                user.set_password(pw)
                db.session.add(user)
                db.session.flush()
            student = Student.query.filter_by(user_id=user.id).first()
            if not student:
                db.session.add(Student(
                    user_id=user.id,
                    full_name=name,
                    cpf=cpf,
                    birth_date=date(2014, 5, 10),
                    email=email,
                    status='ativo',
                ))
        db.session.commit()

    if classes:
        first_class = classes[0]
        demo_cpfs = [cpf for _, cpf, *_ in students_data]
        for st in Student.query.filter(Student.cpf.in_(demo_cpfs)).all():
            if not Enrollment.query.filter_by(student_id=st.id, school_year_id=sy.id).first():
                db.session.add(Enrollment(
                    student_id=st.id,
                    school_class_id=first_class.id,
                    school_year_id=sy.id,
                    enrollment_date=date.today(),
                    status='ativa',
                ))
        db.session.commit()

        # 5. Horários, avaliação, atividade e comunicado iniciais (apenas se vazios)
        main_teacher = prof_teste or (teachers[0] if teachers else None)
        if main_teacher and subjects:
            if Schedule.query.count() == 0:
                db.session.add_all([
                    Schedule(
                        school_class_id=first_class.id,
                        subject_id=subjects[0].id,
                        teacher_id=main_teacher.id,
                        day_of_week='Segunda-feira',
                        start_time=time(7, 30),
                        end_time=time(8, 20),
                        room=first_class.room or 'Sala 101',
                    ),
                    Schedule(
                        school_class_id=first_class.id,
                        subject_id=subjects[1].id if len(subjects) > 1 else subjects[0].id,
                        teacher_id=teachers[0].id if teachers else main_teacher.id,
                        day_of_week='Quarta-feira',
                        start_time=time(8, 20),
                        end_time=time(9, 10),
                        room=first_class.room or 'Sala 101',
                    ),
                ])

            first_period = Period.query.filter_by(school_year_id=sy.id).order_by(Period.sequence.asc()).first()
            if first_period and Assessment.query.count() == 0:
                db.session.add(Assessment(
                    title='Avaliação Diagnóstica',
                    assessment_type='prova',
                    school_class_id=first_class.id,
                    subject_id=subjects[0].id,
                    teacher_id=main_teacher.id,
                    period_id=first_period.id,
                    date=date(sy.year, 12, 18),
                    max_value=10.0,
                    weight=1.0,
                    description='Avaliação inicial da disciplina.',
                    status='ativa',
                ))

            if Activity.query.count() == 0:
                db.session.add(Activity(
                    title='Lista de Exercícios 01',
                    description='Resolva os exercícios introdutórios no caderno.',
                    activity_type='Exercício',
                    subject_id=subjects[0].id,
                    school_class_id=first_class.id,
                    teacher_id=main_teacher.id,
                    published_at=datetime.utcnow(),
                    due_date=datetime(sy.year, 12, 22, 18, 0),
                    status='publicada',
                ))

        admin_user = User.query.filter_by(username='admin').first()
        if admin_user and Announcement.query.count() == 0:
            ann = Announcement(
                title='Bem-vindo ao Sistema de Gestão Escolar',
                content='Ambiente configurado com turmas, disciplinas, professores e alunos iniciais.',
                priority='normal',
                status='publicado',
                published_at=datetime.utcnow(),
                author_id=admin_user.id,
            )
            db.session.add(ann)
            db.session.flush()
            db.session.add(AnnouncementRecipient(announcement_id=ann.id, target_type='all'))

        db.session.commit()
