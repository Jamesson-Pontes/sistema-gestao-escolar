"""Comandos CLI do Flask para administracao do sistema."""
import click
from flask.cli import with_appcontext
from app.extensions import db


def register_commands(app):
    """Registra todos os comandos CLI."""
    app.cli.add_command(create_admin_cmd)
    app.cli.add_command(seed_permissions_cmd)
    app.cli.add_command(bootstrap_prod_cmd)


@click.command('create-admin')
@click.option('--username', prompt='Username', help='Nome de usuario do admin')
@click.option('--email', prompt='E-mail', help='E-mail do admin')
@click.option('--password', prompt=True, hide_input=True,
              confirmation_prompt=True, help='Senha do admin')
@with_appcontext
def create_admin_cmd(username, email, password):
    """Cria o usuario administrador."""
    from app.models.user import User
    from app.models.role import Role

    if len(password) < 10:
        click.echo('Erro: A senha deve ter no minimo 10 caracteres.')
        return

    admin_role = Role.query.filter_by(name='admin').first()
    if admin_role is None:
        click.echo('Erro: Role "admin" nao encontrada. Execute seed de permissoes primeiro.')
        click.echo('  flask seed-permissions')
        return

    if User.query.filter_by(username=username).first():
        click.echo(f'Erro: Username "{username}" ja existe.')
        return

    if User.query.filter_by(email=email).first():
        click.echo(f'Erro: E-mail "{email}" ja cadastrado.')
        return

    user = User(
        username=username,
        email=email,
        role_id=admin_role.id,
        active=True,
        must_change_password=False
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    click.echo(f'Admin "{username}" criado com sucesso!')


@click.command('seed-permissions')
@with_appcontext
def seed_permissions_cmd():
    """Popula roles e permissoes do sistema (idempotente)."""
    from app.services.seed_service import seed_all_permissions
    seed_all_permissions()
    click.echo('Seed de permissoes concluida!')


@click.command('bootstrap-prod')
@with_appcontext
def bootstrap_prod_cmd():
    """Inicializa dados estruturais obrigatórios em produção (idempotente)."""
    import os
    from datetime import date
    from app.models import Role, User, SystemConfig, SchoolYear, Period
    from app.services.seed_service import seed_all_permissions

    seed_all_permissions()

    default_configs = [
        ('media_minima', '6.0', 'Média mínima para aprovação'),
        ('frequencia_minima', '75', 'Frequência mínima (%) para aprovação'),
        ('qtd_periodos', '4', 'Quantidade de períodos (bimestres) no ano'),
        ('sistema_recuperacao', 'sim', 'Sistema de recuperação habilitado'),
        ('nota_maxima', '10.0', 'Nota máxima das avaliações'),
    ]
    for key, value, desc in default_configs:
        if not SystemConfig.query.filter_by(key=key).first():
            db.session.add(SystemConfig(key=key, value=value, description=desc))
    db.session.commit()

    current_year = date.today().year
    if not SchoolYear.query.filter_by(active=True).first():
        sy = SchoolYear.query.filter_by(year=current_year).first()
        if not sy:
            sy = SchoolYear(
                year=current_year,
                name=f'Ano Letivo {current_year}',
                start_date=date(current_year, 2, 1),
                end_date=date(current_year, 12, 20),
                active=True,
            )
            db.session.add(sy)
            db.session.flush()
            for seq, pname, s_date, e_date in [
                (1, '1º Bimestre', date(current_year, 2, 1), date(current_year, 4, 30)),
                (2, '2º Bimestre', date(current_year, 5, 1), date(current_year, 7, 15)),
                (3, '3º Bimestre', date(current_year, 8, 1), date(current_year, 9, 30)),
                (4, '4º Bimestre', date(current_year, 10, 1), date(current_year, 12, 20)),
            ]:
                db.session.add(Period(
                    school_year_id=sy.id,
                    name=pname,
                    sequence=seq,
                    start_date=s_date,
                    end_date=e_date,
                ))
        else:
            sy.active = True
        db.session.commit()

    admin_role = Role.query.filter_by(name='admin').first()
    if admin_role and not User.query.filter_by(role_id=admin_role.id).first():
        initial_pw = os.environ.get('INITIAL_ADMIN_PASSWORD', '').strip()
        initial_email = os.environ.get('INITIAL_ADMIN_EMAIL', 'admin@escola.com').strip()
        if len(initial_pw) >= 10:
            admin = User(
                username='admin',
                email=initial_email,
                role_id=admin_role.id,
                active=True,
                must_change_password=True,
            )
            admin.set_password(initial_pw)
            db.session.add(admin)
            db.session.commit()
            click.echo('Usuario administrador inicial criado (sem exibicao de senha nos logs).')
        else:
            click.echo('Aviso: INITIAL_ADMIN_PASSWORD ausente ou < 10 caracteres; crie o admin via "flask create-admin".')

    seed_flag = os.environ.get('SEED_DEMO_DATA', '').strip().lower()
    if seed_flag not in ('0', 'false', 'no'):
        from app.models import Subject, SchoolClass, Teacher
        from app.services.demo_seed_service import seed_demo_data
        is_empty_school = (
            Subject.query.count() == 0
            and SchoolClass.query.count() == 0
            and Teacher.query.count() == 0
        )
        if seed_flag in ('1', 'true', 'yes') or is_empty_school:
            seed_demo_data()
            click.echo('Dados iniciais de demonstracao populados.')

    click.echo('Bootstrap de producao concluido!')
