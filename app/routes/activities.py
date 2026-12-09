from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from flask_login import current_user
from app.extensions import db
from app.models import Activity, SchoolClass, Subject, Teacher
from app.forms.activity_forms import ActivityForm, ActivityCancelForm
from app.services.activity_service import create_activity, update_activity, change_activity_status, delete_activity
from app.utils.decorators import permission_required
from datetime import datetime

bp = Blueprint('activities', __name__, url_prefix='/atividades')

def _fill_activity_choices(form, user, current_teacher_id=None):
    """Preenche opções do form baseado no usuário logado."""
    if user.role.name == 'professor':
        teacher = Teacher.query.filter_by(user_id=user.id).first()
        if not teacher:
            return False
            
        classes = [link.school_class for link in teacher.class_links if link.school_class.status == 'ativa']
        if not classes:
            from app.models import Schedule
            classes = [s.school_class for s in teacher.schedules if s.school_class and s.school_class.status == 'ativa']
        if not classes:
            classes = SchoolClass.query.filter_by(status='ativa').all()
            
        subjects = teacher.subjects.all()
        if not subjects:
            subjects = Subject.query.all()
        
        form.school_class_id.choices = [(c.id, c.name) for c in classes]
        form.subject_id.choices = [(s.id, s.name) for s in subjects]
        form.teacher_id.choices = [(teacher.id, teacher.name)]
        form.teacher_id.data = teacher.id
        return True
    else:
        # Admin ou secretaria vêm todas
        form.school_class_id.choices = [(c.id, c.name) for c in SchoolClass.query.filter_by(status='ativa').all()]
        form.subject_id.choices = [(s.id, s.name) for s in Subject.query.all()]
        form.teacher_id.choices = [(t.id, t.name) for t in Teacher.query.filter_by(status='ativo').all()]
        if current_teacher_id:
            form.teacher_id.data = current_teacher_id
        return True

def _can_view_activity(user, activity):
    if user.role.name in ['admin', 'secretaria']:
        return True
    if not user.profile:
        return False
    if user.role.name == 'professor':
        if activity.teacher_id == user.profile.id:
            return True
        from app.services.class_service import can_view_class
        return can_view_class(user, activity.school_class)
    if user.role.name == 'aluno':
        if activity.status in ['rascunho', 'cancelada']:
            return False
        class_ids = {e.school_class_id for e in user.profile.enrollments.filter_by(status='ativa').all()}
        return activity.school_class_id in class_ids
    if user.role.name == 'responsavel':
        if activity.status in ['rascunho', 'cancelada']:
            return False
        class_ids = set()
        for s in user.profile.students:
            for e in s.enrollments.filter_by(status='ativa').all():
                class_ids.add(e.school_class_id)
        return activity.school_class_id in class_ids
    return False


def _can_manage_activity(user, activity):
    if user.role.name in ['admin', 'secretaria']:
        return True
    if user.role.name == 'professor':
        teacher = Teacher.query.filter_by(user_id=user.id).first()
        return teacher is not None and activity.teacher_id == teacher.id
    return False


@bp.route('/')
@permission_required('activities.view')
def index():
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '')

    query = Activity.query

    if current_user.role.name == 'professor':
        teacher = Teacher.query.filter_by(user_id=current_user.id).first()
        if teacher:
            query = query.filter_by(teacher_id=teacher.id)
        else:
            query = query.filter(Activity.id == -1)
    elif current_user.role.name == 'aluno':
        if not current_user.profile:
            query = query.filter(Activity.id == -1)
        else:
            class_ids = [e.school_class_id for e in current_user.profile.enrollments.filter_by(status='ativa').all()]
            if class_ids:
                query = query.filter(Activity.school_class_id.in_(class_ids), Activity.status.in_(['publicada', 'encerrada']))
            else:
                query = query.filter(Activity.id == -1)
    elif current_user.role.name == 'responsavel':
        if not current_user.profile:
            query = query.filter(Activity.id == -1)
        else:
            class_ids = []
            for s in current_user.profile.students:
                class_ids.extend([e.school_class_id for e in s.enrollments.filter_by(status='ativa').all()])
            if class_ids:
                query = query.filter(Activity.school_class_id.in_(class_ids), Activity.status.in_(['publicada', 'encerrada']))
            else:
                query = query.filter(Activity.id == -1)

    if status_filter:
        query = query.filter_by(status=status_filter)

    activities = query.order_by(Activity.created_at.desc()).paginate(page=page, per_page=15)
    return render_template('activities/index.html', activities=activities, status_filter=status_filter)

@bp.route('/nova', methods=['GET', 'POST'])
@permission_required('activities.create')
def create():
    form = ActivityForm()
    if not _fill_activity_choices(form, current_user):
        abort(403)
        
    if form.validate_on_submit():
        data = form.data
        if not data.get('teacher_id') and current_user.role.name == 'professor':
            teacher = Teacher.query.filter_by(user_id=current_user.id).first()
            data['teacher_id'] = teacher.id
            
        try:
            create_activity(data, current_user.id)
            flash('Atividade criada com sucesso.', 'success')
            return redirect(url_for('activities.index'))
        except ValueError as e:
            flash(str(e), 'danger')
            
    return render_template('activities/form.html', form=form, title='Nova Atividade')

@bp.route('/<int:id>')
@permission_required('activities.view')
def detail(id):
    activity = Activity.query.get_or_404(id)
    if not _can_view_activity(current_user, activity):
        abort(403)
    return render_template('activities/detail.html', activity=activity)

@bp.route('/<int:id>/editar', methods=['GET', 'POST'])
@permission_required('activities.edit')
def edit(id):
    activity = Activity.query.get_or_404(id)
    if not _can_manage_activity(current_user, activity):
        abort(403)

    form = ActivityForm(obj=activity)
    _fill_activity_choices(form, current_user, activity.teacher_id)

    if form.validate_on_submit():
        try:
            update_activity(activity.id, form.data, current_user.id)
            flash('Atividade atualizada.', 'success')
            return redirect(url_for('activities.detail', id=activity.id))
        except ValueError as e:
            flash(str(e), 'danger')

    return render_template('activities/form.html', form=form, title='Editar Atividade')

@bp.route('/<int:id>/cancelar', methods=['GET', 'POST'])
@permission_required('activities.edit')
def cancel(id):
    activity = Activity.query.get_or_404(id)
    if not _can_manage_activity(current_user, activity):
        abort(403)
    if activity.status == 'cancelada':
        flash('Atividade já cancelada.', 'info')
        return redirect(url_for('activities.detail', id=id))

    form = ActivityCancelForm()
    if form.validate_on_submit():
        change_activity_status(activity.id, 'cancelada', current_user.id, reason=form.reason.data)
        flash('Atividade cancelada com sucesso.', 'warning')
        return redirect(url_for('activities.detail', id=activity.id))

    return render_template('activities/cancel.html', form=form, activity=activity)

@bp.route('/<int:id>/excluir', methods=['POST'])
@permission_required('activities.delete')
def delete(id):
    activity = Activity.query.get_or_404(id)
    if not _can_manage_activity(current_user, activity):
        abort(403)
    delete_activity(id, current_user.id)
    flash('Atividade excluída permanentemente.', 'success')
    return redirect(url_for('activities.index'))
