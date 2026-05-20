import os
import io
import json
import uuid
import requests as http_requests
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash, make_response, send_from_directory
from werkzeug.utils import secure_filename
from functools import wraps
from datetime import datetime, timedelta
import database

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'exam-tracker-2026-secret')

# ============ 上传配置 ============
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'pdf', 'ppt', 'pptx', 'xls', 'xlsx', 'doc', 'docx', 'zip', 'rar'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 20 * 1024 * 1024  # 20MB

# ============ 飞书配置 ============
FEISHU_APP_ID = os.environ.get('FEISHU_APP_ID', '')
FEISHU_APP_SECRET = os.environ.get('FEISHU_APP_SECRET', '')
FEISHU_VERIFICATION_TOKEN = os.environ.get('FEISHU_VERIFICATION_TOKEN', '')
FEISHU_ENCRYPT_KEY = os.environ.get('FEISHU_ENCRYPT_KEY', '')
# 飞书租户token缓存
_feishu_token_cache = {'token': '', 'expire': 0}

def get_feishu_tenant_token():
    """获取飞书tenant_access_token"""
    import time
    now = time.time()
    if _feishu_token_cache['token'] and now < _feishu_token_cache['expire']:
        return _feishu_token_cache['token']

    if not FEISHU_APP_ID or not FEISHU_APP_SECRET:
        return None

    resp = http_requests.post('https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal', json={
        'app_id': FEISHU_APP_ID,
        'app_secret': FEISHU_APP_SECRET
    }, timeout=10)

    if resp.status_code == 200:
        data = resp.json()
        if data.get('code') == 0:
            _feishu_token_cache['token'] = data['tenant_access_token']
            _feishu_token_cache['expire'] = now + data.get('expire', 7200) - 300
            return _feishu_token_cache['token']
    return None

def get_feishu_user_info(code):
    """通过免登code获取飞书用户信息"""
    token = get_feishu_tenant_token()
    if not token:
        return None

    # 用code换user_access_token
    resp = http_requests.post('https://open.feishu.cn/open-apis/authen/v1/oidc/access_token', 
        headers={'Authorization': f'Bearer {token}'},
        json={
            'grant_type': 'authorization_code',
            'code': code
        }, timeout=10)

    if resp.status_code != 200:
        return None
    data = resp.json()
    if data.get('code') != 0:
        return None

    user_access_token = data['data']['access_token']
    open_id = data['data']['open_id']

    # 获取用户信息
    resp2 = http_requests.get('https://open.feishu.cn/open-apis/authen/v1/user_info',
        headers={'Authorization': f'Bearer {user_access_token}'},
        timeout=10)

    if resp2.status_code != 200:
        return None
    data2 = resp2.json()
    if data2.get('code') != 0:
        return None

    return data2['data']

# 启动时初始化数据库
with app.app_context():
    database.init_db()
    if not database.get_user_by_username('admin'):
        database.add_user('admin', 'admin123', 'admin', '程笑希(主管)')
        database.add_user('lulu', 'lulu123', 'manager', 'lulu')
        database.add_user('xiaohao', 'xiaohao123', 'manager', '小豪')
        database.seed_demo_data()

# ============ 权限装饰器 ============

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') != 'admin':
            flash('需要主管权限', 'error')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated

def _scope_manager_id():
    """主管视图：'mine'模式只看自己的数据，'all'看全部。普通学管始终只看自己。"""
    is_admin = session.get('role') == 'admin'
    user_id = session.get('user_id')
    if not is_admin:
        return user_id
    scope = request.args.get('scope', '').strip()
    # 默认'mine'
    if scope != 'all':
        return user_id
    return None  # None = 全部

# ============ 路由 ============

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    # 飞书免登：URL带code参数时自动登录
    feishu_code = request.args.get('code', '')
    if feishu_code and FEISHU_APP_ID:
        user_info = get_feishu_user_info(feishu_code)
        if user_info:
            open_id = user_info.get('open_id', '')
            name = user_info.get('name', '')
            # 用open_id匹配系统用户（需要预先在users表加feishu_open_id字段）
            user = database.get_user_by_feishu_id(open_id)
            if user:
                session['user_id'] = user['id']
                session['username'] = user['username']
                session['role'] = user['role']
                session['display_name'] = user['display_name']
                session['feishu_login'] = True
                return redirect(url_for('dashboard'))
            else:
                flash(f'飞书账号「{name}」未关联系统用户，请联系主管添加', 'error')
        else:
            flash('飞书登录失败，请重试或使用账号密码登录', 'error')

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        user = database.get_user_by_username(username)
        if user and user['password'] == password:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            session['display_name'] = user['display_name']
            return redirect(url_for('dashboard'))
        flash('用户名或密码错误', 'error')

    # 生成飞书登录URL
    feishu_login_url = ''
    if FEISHU_APP_ID:
        import urllib.parse
        redirect_uri = request.host_url.rstrip('/') + '/login'
        feishu_login_url = f"https://open.feishu.cn/open-apis/authen/v1/authorize?app_id={FEISHU_APP_ID}&redirect_uri={urllib.parse.quote(redirect_uri)}&state=feishu"

    return render_template('login.html', feishu_login_url=feishu_login_url)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ---- Dashboard ----

@app.route('/dashboard')
@login_required
def dashboard():
    is_admin = session.get('role') == 'admin'
    user_id = session.get('user_id')
    scope_mid = _scope_manager_id()  # mine模式=自己的id，all模式=None(全部)

    # 搜索关键词
    keyword = request.args.get('keyword', '').strip()

    # 服务状态筛选
    service_status = request.args.get('service_status', '').strip()

    # 时间线筛选
    time_range = request.args.get('time_range', 'all').strip()
    start_date = request.args.get('start_date', '').strip()
    end_date = request.args.get('end_date', '').strip()

    # 根据时间范围计算日期
    today = (datetime.now() + timedelta(hours=8)).strftime('%Y-%m-%d')
    filter_start = None
    filter_end = None
    if time_range == 'month':
        filter_start = today[:7] + '-01'
        filter_end = today
    elif time_range == 'year':
        filter_start = today[:4] + '-01-01'
        filter_end = today
    elif time_range == 'custom' and start_date and end_date:
        filter_start = start_date
        filter_end = end_date
    # 'all' -> None, None (不筛选)

    total_students = database.count('students', ('manager_id = ?' if scope_mid else '1=1') + (' AND service_status = ?' if service_status else ''), ([scope_mid] + ([service_status] if service_status else [])) if scope_mid else ([service_status] if service_status else []))
    total_courses = database.count('courses', 'manager_id = ?' if scope_mid else '1=1', [scope_mid] if scope_mid else [])
    total_records = database.count_class_records_by_manager(scope_mid) if scope_mid else database.count('class_records')
    recent_records = database.get_recent_records(manager_id=scope_mid, start_date=filter_start, end_date=filter_end)
    alerts = database.get_inspection_alerts(manager_id=scope_mid)
    manager_stats = database.get_manager_fill_stats() if is_admin and not scope_mid else None

    attendance_rate = database.get_attendance_rate(manager_id=scope_mid, service_status=service_status or None)
    homework_rate = database.get_homework_rate(manager_id=scope_mid, service_status=service_status or None)

    # 导师课时统计
    teacher_hours = database.get_teacher_hours(
        manager_id=scope_mid,
        keyword=keyword if keyword else None,
        start_date=filter_start,
        end_date=filter_end,
        service_status=service_status or None
    )

    # 学生出勤率统计
    student_stats = database.get_student_attendance_stats(
        manager_id=scope_mid,
        keyword=keyword if keyword else None,
        start_date=filter_start,
        end_date=filter_end,
        service_status=service_status or None
    )

    # 明日上课提醒
    tomorrow_classes = database.get_tomorrow_classes(
        manager_id=scope_mid
    )

    return render_template('dashboard.html',
        total_students=total_students,
        total_courses=total_courses,
        total_records=total_records,
        recent_records=recent_records,
        alerts=alerts,
        manager_stats=manager_stats,
        attendance_rate=attendance_rate,
        homework_rate=homework_rate,
        teacher_hours=teacher_hours,
        student_stats=student_stats,
        tomorrow_classes=tomorrow_classes,
        keyword=keyword,
        is_admin=is_admin,
        time_range=time_range,
        start_date=start_date,
        end_date=end_date,
        filter_start=filter_start,
        filter_end=filter_end,
        service_status=service_status
    )

# ---- 学生管理 ----

@app.route('/students')
@login_required
def students():
    is_admin = session.get('role') == 'admin'
    scope_mid = _scope_manager_id()
    keyword = request.args.get('keyword', '').strip()
    if scope_mid:
        student_list = database.get_students_by_manager(scope_mid)
    else:
        student_list = database.get_all_students()
    # 搜索过滤
    if keyword:
        kw = keyword.lower()
        student_list = [s for s in student_list if kw in s['name'].lower() or kw in (s.get('project') or '').lower() or kw in (s.get('channel') or '').lower() or kw in (s.get('source') or '').lower()]
    # 批量查关联课程
    sids = [s['id'] for s in student_list]
    courses_map = database.get_student_courses_info(sids) if sids else {}
    hours_map = database.get_student_hours(sids) if sids else {}
    for s in student_list:
        s['linked_courses'] = courses_map.get(s['id'], [])
        s['total_hours'] = hours_map.get(s['id'], 0)
    managers = database.get_all_managers() if is_admin else None
    return render_template('students.html', students=student_list, managers=managers, is_admin=is_admin, keyword=keyword)

@app.route('/students/add', methods=['POST'])
@login_required
def add_student():
    is_batch = request.form.get('is_batch') == '1'
    manager_id = request.form.get('manager_id', session.get('user_id'))

    if is_batch:
        default_project = request.form.get('default_project', '').strip()
        count = 0
        # 收集所有 batch_name_X / batch_channel_X / batch_source_X
        batch_names = {}
        for key, val in request.form.items():
            if key.startswith('batch_name_'):
                idx = key[11:]  # batch_name_ 后面的索引
                batch_names[idx] = val.strip()
        for idx, name in batch_names.items():
            if not name:
                continue
            channel = request.form.get(f'batch_channel_{idx}', '').strip()
            source = request.form.get(f'batch_source_{idx}', '').strip()
            database.add_student(name, default_project, manager_id, channel, source)
            count += 1
        if count == 0:
            flash('请填写至少一名学生信息', 'error')
        else:
            flash(f'已批量添加 {count} 名学生', 'success')
    else:
        name = request.form.get('name', '').strip()
        project = request.form.get('project', '').strip()
        channel = request.form.get('channel', '').strip()
        source = request.form.get('source', '').strip()
        if not name:
            flash('学生姓名不能为空', 'error')
            return redirect(url_for('students'))
        database.add_student(name, project, manager_id, channel, source)
        flash(f'已添加学生: {name}', 'success')
    return redirect(url_for('students'))

@app.route('/students/<int:student_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_student(student_id):
    is_admin = session.get('role') == 'admin'
    student = database.get_db().execute('SELECT * FROM students WHERE id = ?', (student_id,)).fetchone()
    if not student:
        flash('学生不存在', 'error')
        return redirect(url_for('students'))
    student = dict(student)

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        project = request.form.get('project', '').strip()
        manager_id = request.form.get('manager_id', '')
        channel = request.form.get('channel', '').strip()
        source = request.form.get('source', '').strip()
        service_status = request.form.get('service_status', '').strip()
        service_reason = request.form.get('service_reason', '').strip()
        entry_date = request.form.get('entry_date', '').strip()
        database.update_student(student_id, name, project, manager_id, channel, source,
                                service_status=service_status, service_reason=service_reason,
                                entry_date=entry_date if entry_date else None)
        flash('学生信息已更新', 'success')
        return redirect(url_for('students'))

    managers = database.get_all_managers() if is_admin else None
    return render_template('edit_student.html', student=student, managers=managers, is_admin=is_admin)

@app.route('/students/<int:student_id>/delete', methods=['POST'])
@login_required
def delete_student(student_id):
    database.delete_student(student_id)
    flash('学生已删除', 'success')
    return redirect(url_for('students'))

# ---- 课程管理 ----

@app.route('/courses')
@login_required
def courses():
    is_admin = session.get('role') == 'admin'
    scope_mid = _scope_manager_id()
    if scope_mid:
        course_list = database.get_courses_by_manager(scope_mid)
    else:
        course_list = database.get_all_courses()
    managers = database.get_all_managers() if is_admin else None
    # 关联已有学生只显示未绑定课程的学生
    if scope_mid:
        unbound_students = database.get_unbound_students(scope_mid)
    else:
        unbound_students = database.get_unbound_students()
    return render_template('courses.html', courses=course_list, managers=managers, unbound_students=unbound_students, is_admin=is_admin)

@app.route('/courses/add', methods=['POST'])
@login_required
def add_course():
    name = request.form.get('name', '').strip()
    course_type = request.form.get('course_type', '1v1')
    manager_id = request.form.get('manager_id', session.get('user_id'))
    teacher = request.form.get('teacher', '').strip()
    start_date = request.form.get('start_date', '')
    total_hours = request.form.get('total_hours', '')
    student_ids = request.form.getlist('student_ids')

    # 解析新学生：格式 "姓名/项目" 或 "姓名"，逗号或换行分隔
    new_students_raw = request.form.get('new_students', '').strip()
    new_students = []
    if new_students_raw:
        for part in new_students_raw.replace('\n', ',').split(','):
            part = part.strip()
            if not part:
                continue
            if '/' in part:
                sname, sproject = part.split('/', 1)
                new_students.append({'name': sname.strip(), 'project': sproject.strip()})
            else:
                new_students.append({'name': part, 'project': ''})

    if not name:
        flash('课程名称不能为空', 'error')
        return redirect(url_for('courses'))

    database.add_course(name, course_type, manager_id, teacher, start_date, total_hours, student_ids, new_students)
    new_count = len(new_students)
    msg = f'已添加课程: {name}'
    if new_count:
        msg += f'（同时新建 {new_count} 名学生）'
    flash(msg, 'success')
    return redirect(url_for('courses'))

@app.route('/courses/<int:course_id>/delete', methods=['POST'])
@login_required
def delete_course(course_id):
    database.delete_course(course_id)
    flash('课程已删除', 'success')
    return redirect(url_for('courses'))

# ---- 课堂记录 ----

@app.route('/records')
@login_required
def records():
    scope_mid = _scope_manager_id()

    course_id = request.args.get('course_id', type=int)
    student_id = request.args.get('student_id', type=int)

    record_list = database.get_all_records(course_id=course_id, student_id=student_id) if not scope_mid else database.get_records_by_manager(scope_mid, course_id=course_id, student_id=student_id)

    course_list = database.get_all_courses() if not scope_mid else database.get_courses_by_manager(scope_mid)
    student_list = database.get_all_students() if not scope_mid else database.get_students_by_manager(scope_mid)

    return render_template('records.html',
        records=record_list, courses=course_list, students=student_list,
        selected_course=course_id, selected_student=student_id, is_admin=session.get('role')=='admin')

@app.route('/records/add', methods=['GET', 'POST'])
@login_required
def add_record():
    is_admin = session.get('role') == 'admin'
    user_id = session.get('user_id')

    if request.method == 'POST':
        is_batch = request.form.get('is_batch') == '1'
        is_reschedule = request.form.get('class_status') == 'reschedule'
        course_id = request.form.get('course_id', type=int)
        schedule_id = request.form.get('schedule_id', type=int)
        class_date = request.form.get('class_date', '')
        class_time = request.form.get('class_time', '')
        teacher_feedback = request.form.get('teacher_feedback', '')
        special_note = request.form.get('special_note', '')
        follow_up = request.form.get('follow_up', '')
        reschedule_reason = request.form.get('reschedule_reason', '') if is_reschedule else ''

        if not course_id or not class_date:
            flash('课程和上课日期必填', 'error')
            return redirect(url_for('add_record'))

        if is_reschedule:
            # 调课模式：简化填写，只记原因和备注
            teacher_attendance = '临时调课'
            assessment_type = ''
            assessment_score = ''
            assessment_note = ''

            if is_batch:
                batch_checks = request.form.getlist('batch_check')
                count = 0
                for sid_str in batch_checks:
                    sid = int(sid_str)
                    database.add_class_record(
                        course_id, sid, class_date, class_time,
                        teacher_attendance, '调课', '', '', '',
                        '', '', '', teacher_feedback, special_note, follow_up,
                        schedule_id=schedule_id if schedule_id else None,
                        reschedule_reason=reschedule_reason
                    )
                    count += 1
                flash(f'已记录 {count} 名学生调课（{reschedule_reason}）', 'success')
            else:
                student_id = request.form.get('student_id', type=int)
                database.add_class_record(
                    course_id, student_id, class_date, class_time,
                    teacher_attendance, '调课', '', '', '',
                    '', '', '', teacher_feedback, special_note, follow_up,
                    schedule_id=schedule_id if schedule_id else None,
                    reschedule_reason=reschedule_reason
                )
                flash(f'已记录调课（{reschedule_reason}）', 'success')
            return redirect(url_for('records'))

        # 正常上课模式
        teacher_attendance = request.form.get('teacher_attendance', '')
        assessment_type = request.form.get('assessment_type', '')
        assessment_score = request.form.get('assessment_score', '')
        assessment_note = request.form.get('assessment_note', '')

        if is_batch:
            # 班课批量模式：遍历勾选的学生
            batch_checks = request.form.getlist('batch_check')
            homework_assigned = request.form.get('homework_assigned', '')
            count = 0
            for sid_str in batch_checks:
                sid = int(sid_str)
                student_attendance = request.form.get(f'batch_attend_{sid}', '')
                homework_status = request.form.get(f'batch_hw_{sid}', '')
                homework_accuracy = request.form.get(f'batch_hw_acc_{sid}', '')
                mistake_note = request.form.get(f'batch_mistake_{sid}', '')
                # 测评：每个学生单独的数据
                per_assessment_score = request.form.get(f'batch_assess_score_{sid}', assessment_score)
                per_assessment_note = request.form.get(f'batch_assess_note_{sid}', assessment_note)
                record_id = database.add_class_record(
                    course_id, sid, class_date, class_time,
                    teacher_attendance, student_attendance,
                    homework_assigned, homework_status, homework_accuracy,
                    assessment_type, per_assessment_score, per_assessment_note,
                    teacher_feedback, special_note, follow_up,
                    schedule_id=schedule_id if schedule_id else None,
                    mistake_note=mistake_note
                )
                # 如果有错题记录，同时创建错题本条目
                if mistake_note:
                    database.add_mistake(sid, course_id, record_id,
                                         mistake_note[:100], mistake_note, '', 'pending')
                count += 1
            flash(f'已批量添加 {count} 条课堂记录', 'success')
        else:
            # 1v1/组队单条模式
            student_attendance = request.form.get('student_attendance', '')
            homework_assigned = request.form.get('homework_assigned', '')
            homework_status = request.form.get('homework_status', '')
            homework_accuracy = request.form.get('homework_accuracy', '')
            student_id = request.form.get('student_id', type=int)
            mistake_note = request.form.get('mistake_note', '')

            record_id = database.add_class_record(
                course_id, student_id, class_date, class_time,
                teacher_attendance, student_attendance,
                homework_assigned, homework_status, homework_accuracy,
                assessment_type, assessment_score, assessment_note,
                teacher_feedback, special_note, follow_up,
                schedule_id=schedule_id if schedule_id else None,
                mistake_note=mistake_note
            )
            # 如果有错题记录，同时创建错题本条目
            if mistake_note:
                database.add_mistake(student_id, course_id, record_id,
                                     mistake_note[:100], mistake_note, '', 'pending')
            flash('课堂记录已添加', 'success')
        return redirect(url_for('records'))

    scope_mid = _scope_manager_id()
    if not scope_mid:
        course_list = database.get_all_courses()
        student_list = database.get_all_students()
    else:
        course_list = database.get_courses_by_manager(scope_mid)
        student_list = database.get_students_by_manager(scope_mid)

    # 把课程类型信息注入到course option的data-type中（模板已使用）
    return render_template('add_record.html', courses=course_list, students=student_list, is_admin=session.get('role')=='admin')

@app.route('/records/<int:record_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_record(record_id):
    record = database.get_record_by_id(record_id)
    if not record:
        flash('记录不存在', 'error')
        return redirect(url_for('records'))

    is_admin = session.get('role') == 'admin'
    user_id = session.get('user_id')

    if request.method == 'POST':
        class_date = request.form.get('class_date', '')
        class_time = request.form.get('class_time', '')
        teacher_attendance = request.form.get('teacher_attendance', '')
        student_attendance = request.form.get('student_attendance', '')
        homework_assigned = request.form.get('homework_assigned', '')
        homework_status = request.form.get('homework_status', '')
        homework_accuracy = request.form.get('homework_accuracy', '')
        assessment_type = request.form.get('assessment_type', '')
        assessment_score = request.form.get('assessment_score', '')
        assessment_note = request.form.get('assessment_note', '')
        teacher_feedback = request.form.get('teacher_feedback', '')
        special_note = request.form.get('special_note', '')
        follow_up = request.form.get('follow_up', '')
        student_id = request.form.get('student_id', type=int)
        mistake_note = request.form.get('mistake_note', '')

        database.update_class_record(record_id,
            class_date, class_time, teacher_attendance, student_attendance,
            homework_assigned, homework_status, homework_accuracy,
            assessment_type, assessment_score, assessment_note,
            teacher_feedback, special_note, follow_up, student_id,
            mistake_note=mistake_note
        )
        flash('记录已更新', 'success')
        return redirect(url_for('records'))

    scope_mid = _scope_manager_id()
    if not scope_mid:
        course_list = database.get_all_courses()
        student_list = database.get_all_students()
    else:
        course_list = database.get_courses_by_manager(scope_mid)
        student_list = database.get_students_by_manager(scope_mid)

    attachments = database.get_attachments_by_record(record_id)
    return render_template('edit_record.html', record=record, courses=course_list, students=student_list, attachments=attachments, is_admin=session.get('role')=='admin')

@app.route('/records/<int:record_id>/delete', methods=['POST'])
@login_required
def delete_record(record_id):
    database.delete_class_record(record_id)
    flash('记录已删除', 'success')
    return redirect(url_for('records'))

@app.route('/export/records')
@login_required
def export_records():
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

    scope_mid = _scope_manager_id()
    course_id = request.args.get('course_id', type=int)
    student_id = request.args.get('student_id', type=int)

    if scope_mid:
        record_list = database.get_records_by_manager(scope_mid, course_id=course_id, student_id=student_id)
    else:
        record_list = database.get_all_records(course_id=course_id, student_id=student_id)

    wb = Workbook()
    ws = wb.active
    ws.title = '课堂记录'

    header_font = Font(bold=True, color='FFFFFF', size=11)
    header_fill = PatternFill(start_color='4F46E5', end_color='4F46E5', fill_type='solid')
    thin_border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    headers = ['日期', '时间', '课程', '学生', '导师出勤', '学生出勤', '作业完成', '正确率', '测评类型', '测评分数', '错题记录', '导师反馈']
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center')
        cell.border = thin_border

    for i, r in enumerate(record_list, 2):
        ws.cell(row=i, column=1, value=r['class_date']).border = thin_border
        ws.cell(row=i, column=2, value=r['class_time'] or '').border = thin_border
        ws.cell(row=i, column=3, value=r['course_name'] or '').border = thin_border
        ws.cell(row=i, column=4, value=r['student_name'] or '').border = thin_border
        ws.cell(row=i, column=5, value=r['teacher_attendance'] or '').border = thin_border
        ws.cell(row=i, column=6, value=r['student_attendance'] or '').border = thin_border
        ws.cell(row=i, column=7, value=r['homework_status'] or '').border = thin_border
        ws.cell(row=i, column=8, value=r['homework_accuracy'] or '').border = thin_border
        ws.cell(row=i, column=9, value=r['assessment_type'] or '').border = thin_border
        ws.cell(row=i, column=10, value=r['assessment_score'] or '').border = thin_border
        ws.cell(row=i, column=11, value=r.get('mistake_note', '') or '').border = thin_border
        ws.cell(row=i, column=12, value=r.get('teacher_feedback', '') or '').border = thin_border

    widths = [12, 14, 18, 10, 10, 10, 10, 10, 10, 10, 20, 30]
    for idx, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64+idx)].width = w

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    today = datetime.now().strftime('%Y%m%d')
    resp = make_response(output.read())
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f"attachment; filename=records_{today}.xlsx; filename*=UTF-8''%E8%AF%BE%E5%A0%82%E8%AE%B0%E5%BD%95_{today}.xlsx"
    return resp

# ---- 巡检报告 ----

@app.route('/inspection')
@login_required
def inspection():
    is_admin = session.get('role') == 'admin'
    scope_mid = _scope_manager_id()

    alerts = database.get_inspection_alerts(manager_id=scope_mid)
    manager_stats = database.get_manager_fill_stats() if is_admin and not scope_mid else None
    course_status = database.get_course_update_status(manager_id=scope_mid)

    return render_template('inspection.html',
        alerts=alerts, manager_stats=manager_stats,
        course_status=course_status, is_admin=is_admin)

# ---- 课表管理 ----

@app.route('/schedules')
@login_required
def schedules():
    is_admin = session.get('role') == 'admin'
    scope_mid = _scope_manager_id()

    course_id = request.args.get('course_id', type=int)

    course_list = database.get_all_courses() if not scope_mid else database.get_courses_by_manager(scope_mid)

    schedule_list = []
    selected_course = None
    if course_id:
        schedule_list = database.get_schedules_by_course(course_id)
        for c in course_list:
            if c['id'] == course_id:
                selected_course = c
                break

    today = (datetime.now() + timedelta(hours=8)).strftime('%Y-%m-%d')

    return render_template('schedules.html',
        courses=course_list, schedules=schedule_list,
        selected_course=selected_course, course_id=course_id, is_admin=is_admin,
        today=today)

@app.route('/schedules/generate', methods=['POST'])
@login_required
def generate_schedule():
    course_id = request.form.get('course_id', type=int)
    start_date = request.form.get('start_date', '')
    class_time = request.form.get('class_time', '')
    weekdays = request.form.getlist('weekdays')
    num_sessions = request.form.get('num_sessions', type=int)

    if not course_id or not start_date or not weekdays or not num_sessions:
        flash('请填写完整的生成参数', 'error')
        return redirect(url_for('schedules', course_id=course_id))

    count = database.batch_generate_schedule(course_id, start_date, class_time, weekdays, num_sessions)
    flash(f'已生成 {count} 条课表', 'success')
    return redirect(url_for('schedules', course_id=course_id))

@app.route('/schedules/add_single', methods=['POST'])
@login_required
def add_single_schedule():
    course_id = request.form.get('course_id', type=int)
    class_date = request.form.get('class_date', '')
    class_time = request.form.get('class_time', '')

    if not course_id or not class_date:
        flash('课程和日期必填', 'error')
        return redirect(url_for('schedules', course_id=course_id))

    database.add_single_schedule(course_id, class_date, class_time)
    flash('已添加课表', 'success')
    return redirect(url_for('schedules', course_id=course_id))

@app.route('/schedules/<int:schedule_id>/delete', methods=['POST'])
@login_required
def delete_schedule(schedule_id):
    schedule = database.get_schedule_by_id(schedule_id)
    course_id = schedule['course_id'] if schedule else None
    database.delete_schedule(schedule_id)
    flash('课表已删除', 'success')
    return redirect(url_for('schedules', course_id=course_id))

@app.route('/schedules/<int:schedule_id>/skip', methods=['POST'])
@login_required
def skip_schedule(schedule_id):
    schedule = database.get_schedule_by_id(schedule_id)
    course_id = schedule['course_id'] if schedule else None
    database.update_schedule_status(schedule_id, 'skipped')
    flash('已标记为跳过', 'success')
    return redirect(url_for('schedules', course_id=course_id))

@app.route('/schedules/import', methods=['POST'])
@login_required
def import_schedule():
    import re
    course_id = request.form.get('course_id', type=int)
    csv_text = request.form.get('csv_text', '').strip()

    if not course_id or not csv_text:
        flash('请选择课程并粘贴课表数据', 'error')
        return redirect(url_for('schedules', course_id=course_id))

    rows_data = []
    for line in csv_text.split('\n'):
        line = line.strip()
        if not line:
            continue

        class_date = ''
        class_time = ''

        # 格式1: 2026年06月06日（周六）21：00-23：00
        m = re.match(r'(\d{4})\D*(\d{1,2})\D*(\d{1,2})\D*[\(（].*?[\)）]\s*(\d{1,2})[\:：](\d{2})\s*[-~—]\s*(\d{1,2})[\:：](\d{2})', line)
        if m:
            class_date = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            class_time = f"{int(m.group(4)):02d}:{m.group(5)}-{int(m.group(6)):02d}:{m.group(7)}"
            rows_data.append((class_date, class_time))
            continue

        m = re.match(r'(\d{4})\D*(\d{1,2})\D*(\d{1,2})\D*[\(（].*?[\)）]', line)
        if m:
            class_date = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            rows_data.append((class_date, ''))
            continue

        m = re.match(r'(\d{4})\D*(\d{1,2})\D*(\d{1,2})\D*(\d{1,2})[\:：](\d{2})\s*[-~—]\s*(\d{1,2})[\:：](\d{2})', line)
        if m:
            class_date = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            class_time = f"{int(m.group(4)):02d}:{m.group(5)}-{int(m.group(6)):02d}:{m.group(7)}"
            rows_data.append((class_date, class_time))
            continue

        m = re.match(r'(\d{4})\D*(\d{1,2})\D*(\d{1,2})', line)
        if m:
            class_date = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            rows_data.append((class_date, ''))
            continue

        parts = [p.strip() for p in line.split(',')]
        if len(parts) >= 1 and re.match(r'\d{4}-\d{2}-\d{2}', parts[0]):
            class_date = parts[0]
            class_time = parts[1] if len(parts) > 1 else ''
            rows_data.append((class_date, class_time))
            continue

    if not rows_data:
        flash('未识别到有效数据，支持的格式见提示', 'error')
        return redirect(url_for('schedules', course_id=course_id))

    count = database.import_schedules_from_csv(course_id, rows_data)
    flash(f'已导入 {count} 条课表', 'success')
    return redirect(url_for('schedules', course_id=course_id))

# ---- 飞书事件回调 ----

@app.route('/feishu/event', methods=['POST'])
def feishu_event():
    """飞书事件回调（验证URL + 接收事件）"""
    data = request.json

    # URL验证（飞书配置时首次验证）
    if data.get('challenge'):
        return jsonify({'challenge': data['challenge']})

    # 事件处理可扩展
    return jsonify({'code': 0})

# ---- API ----

@app.route('/api/courses/<int:course_id>/students')
@login_required
def api_course_students(course_id):
    students = database.get_students_by_course(course_id)
    return jsonify(students)

@app.route('/api/courses/<int:course_id>/schedules/pending')
@login_required
def api_pending_schedules(course_id):
    schedules = database.get_pending_schedules(course_id)
    return jsonify(schedules)

# ---- 学管管理 ----

@app.route('/managers')
@login_required
def managers():
    if session.get('role') != 'admin':
        flash('需要主管权限', 'error')
        return redirect(url_for('dashboard'))
    users = database.get_all_users()
    supervisors = database.get_supervisors()
    return render_template('managers.html', users=users, supervisors=supervisors)

@app.route('/managers/add', methods=['POST'])
@login_required
def add_manager():
    if session.get('role') != 'admin':
        return redirect(url_for('dashboard'))
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '').strip()
    display_name = request.form.get('display_name', '').strip()
    role = request.form.get('role', 'manager')
    group_name = request.form.get('group_name', '').strip()
    supervisor_id = request.form.get('supervisor_id', type=int) or None
    if not username or not password or not display_name:
        flash('用户名、密码、显示名都不能为空', 'error')
        return redirect(url_for('managers'))
    existing = database.get_user_by_username(username)
    if existing:
        flash(f'用户名 "{username}" 已存在', 'error')
        return redirect(url_for('managers'))
    database.add_user(username, password, role, display_name, group_name, supervisor_id)
    flash(f'已添加: {display_name}（{username}）', 'success')
    return redirect(url_for('managers'))

@app.route('/managers/<int:user_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_manager(user_id):
    if session.get('role') != 'admin':
        return redirect(url_for('dashboard'))
    user = database.get_db().execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    if not user:
        flash('用户不存在', 'error')
        return redirect(url_for('managers'))
    user = dict(user)

    if request.method == 'POST':
        display_name = request.form.get('display_name', '').strip()
        password = request.form.get('password', '').strip()
        role = request.form.get('role', user['role'])
        group_name = request.form.get('group_name', '').strip()
        supervisor_id = request.form.get('supervisor_id', type=int) or None
        database.update_user(user_id, display_name=display_name, password=password if password else None, role=role,
                           group_name=group_name, supervisor_id=supervisor_id)
        flash('已更新', 'success')
        return redirect(url_for('managers'))

    supervisors = database.get_supervisors()
    return render_template('edit_manager.html', user=user, supervisors=supervisors)

@app.route('/managers/<int:user_id>/delete', methods=['POST'])
@login_required
def delete_manager(user_id):
    if session.get('role') != 'admin':
        return redirect(url_for('dashboard'))
    database.delete_user(user_id)
    flash('已删除', 'success')
    return redirect(url_for('managers'))

# ---- 导出 ----

@app.route('/export/dashboard')
@login_required
def export_dashboard():
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

    is_admin = session.get('role') == 'admin'
    user_id = session.get('user_id')
    keyword = request.args.get('keyword', '').strip()
    service_status = request.args.get('service_status', '').strip()
    scope_mid = _scope_manager_id()

    # 时间线筛选
    time_range = request.args.get('time_range', 'all').strip()
    start_date = request.args.get('start_date', '').strip()
    end_date = request.args.get('end_date', '').strip()
    today = (datetime.now() + timedelta(hours=8)).strftime('%Y-%m-%d')
    filter_start = None
    filter_end = None
    if time_range == 'month':
        filter_start = today[:7] + '-01'
        filter_end = today
    elif time_range == 'year':
        filter_start = today[:4] + '-01-01'
        filter_end = today
    elif time_range == 'custom' and start_date and end_date:
        filter_start = start_date
        filter_end = end_date

    class_details = database.get_class_detail_list(
        manager_id=scope_mid,
        keyword=keyword if keyword else None,
        start_date=filter_start,
        end_date=filter_end
    )
    student_stats = database.get_student_attendance_stats(
        manager_id=scope_mid,
        keyword=keyword if keyword else None,
        start_date=filter_start,
        end_date=filter_end,
        service_status=service_status or None
    )

    wb = Workbook()

    header_font = Font(bold=True, color='FFFFFF', size=12)
    header_fill = PatternFill(start_color='4F46E5', end_color='4F46E5', fill_type='solid')
    header_align = Alignment(horizontal='center', vertical='center')
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )

    # ---- Sheet1: 导师课时明细（每节课一行）----
    ws1 = wb.active
    ws1.title = '导师课时明细'

    headers1 = ['项目', '课程名称', '上课时间', '班级人数', '消耗课时', '导师', '学管']
    for col, h in enumerate(headers1, 1):
        cell = ws1.cell(row=1, column=col, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = thin_border

    for i, d in enumerate(class_details, 2):
        # 日期+时间合并为"上课时间"
        time_str = f"{d['class_date']} {d['class_time']}" if d['class_time'] else d['class_date']
        # 项目：取课程关联学生的项目，多个用逗号分隔（或从课程名提取）
        ws1.cell(row=i, column=1, value=d['project'] or '').border = thin_border
        ws1.cell(row=i, column=2, value=d['course_name']).border = thin_border
        ws1.cell(row=i, column=3, value=time_str).border = thin_border
        ws1.cell(row=i, column=4, value=d['student_count']).border = thin_border
        ws1.cell(row=i, column=5, value=round(d['single_hours'], 1)).border = thin_border
        ws1.cell(row=i, column=6, value=d['teacher'] or '').border = thin_border
        ws1.cell(row=i, column=7, value=d['manager_name']).border = thin_border

    # 合计行
    total_row = len(class_details) + 2
    ws1.cell(row=total_row, column=1, value='合计').font = Font(bold=True)
    ws1.cell(row=total_row, column=4, value=sum(d['student_count'] for d in class_details))
    ws1.cell(row=total_row, column=5, value=round(sum(d['single_hours'] for d in class_details), 1))
    for col in range(1, 8):
        ws1.cell(row=total_row, column=col).border = thin_border

    ws1.column_dimensions['A'].width = 14
    ws1.column_dimensions['B'].width = 18
    ws1.column_dimensions['C'].width = 22
    ws1.column_dimensions['D'].width = 10
    ws1.column_dimensions['E'].width = 10
    ws1.column_dimensions['F'].width = 14
    ws1.column_dimensions['G'].width = 10

    # ---- Sheet2: 学情报告 ----
    ws2 = wb.create_sheet('学情报告')

    headers2 = ['学生', '竞赛项目', '总课次', '正常', '迟到', '缺勤', '出勤率(%)', '作业完成率(%)', '作业正确率(%)']
    for col, h in enumerate(headers2, 1):
        cell = ws2.cell(row=1, column=col, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = thin_border

    for i, s in enumerate(student_stats, 2):
        ws2.cell(row=i, column=1, value=s['name']).border = thin_border
        ws2.cell(row=i, column=2, value=s['project'] or '').border = thin_border
        ws2.cell(row=i, column=3, value=s['total_classes']).border = thin_border
        ws2.cell(row=i, column=4, value=s['normal_count']).border = thin_border
        ws2.cell(row=i, column=5, value=s['late_count']).border = thin_border
        ws2.cell(row=i, column=6, value=s['absent_count']).border = thin_border
        ws2.cell(row=i, column=7, value=s['attendance_rate']).border = thin_border
        ws2.cell(row=i, column=8, value=s['homework_rate']).border = thin_border
        # 作业正确率：从hw_accuracy_count和total_classes估算
        acc_rate = round((s.get('hw_accuracy_count', 0) / s['total_classes'] * 100), 1) if s['total_classes'] > 0 and s.get('hw_accuracy_count', 0) > 0 else 0
        ws2.cell(row=i, column=9, value=acc_rate).border = thin_border

    ws2.column_dimensions['A'].width = 12
    ws2.column_dimensions['B'].width = 12
    for c in 'CDEFGHI':
        ws2.column_dimensions[c].width = 14

    # 输出
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    today = datetime.now().strftime('%Y%m%d')
    resp = make_response(output.read())
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f"attachment; filename=exam_stats_{today}.xlsx; filename*=UTF-8''%E8%80%83%E5%8A%A1%E7%BB%9F%E8%AE%A1_{today}.xlsx"
    return resp

# ---- 附件上传 ----

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/uploads/<filename>')
@login_required
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/records/<int:record_id>/upload', methods=['POST'])
@login_required
def upload_record_attachment(record_id):
    if 'file' not in request.files:
        flash('未选择文件', 'error')
        return redirect(url_for('edit_record', record_id=record_id))
    file = request.files['file']
    if file.filename == '':
        flash('未选择文件', 'error')
        return redirect(url_for('edit_record', record_id=record_id))
    if not allowed_file(file.filename):
        flash('不支持该文件类型', 'error')
        return redirect(url_for('edit_record', record_id=record_id))

    ext = file.filename.rsplit('.', 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)
    file_size = os.path.getsize(filepath)

    database.add_attachment(filename, secure_filename(file.filename), file_size, ext, record_id=record_id)
    flash('附件已上传', 'success')
    return redirect(url_for('edit_record', record_id=record_id))

@app.route('/attachments/<int:att_id>/delete', methods=['POST'])
@login_required
def delete_attachment_route(att_id):
    att = database.delete_attachment(att_id)
    if att:
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], att['filename'])
        if os.path.exists(filepath):
            os.remove(filepath)
    return redirect(request.referrer or url_for('records'))

# ---- 错题本导出 ----

@app.route('/export/mistakes')
@login_required
def export_mistakes():
    import zipfile
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

    scope_mid = _scope_manager_id()
    student_id = request.args.get('student_id', type=int)
    course_id = request.args.get('course_id', type=int)

    mistake_list = database.get_mistakes(manager_id=scope_mid, student_id=student_id, course_id=course_id)

    wb = Workbook()
    ws = wb.active
    ws.title = '错题记录'

    header_font = Font(bold=True, color='FFFFFF', size=11)
    header_fill = PatternFill(start_color='4F46E5', end_color='4F46E5', fill_type='solid')
    thin_border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    headers = ['学生', '竞赛项目', '上课日期', '课程', '作业正确率', '错题号', '错题详情', '作业附件']
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center')
        cell.border = thin_border

    # 收集所有附件文件路径
    att_files = []  # (filename_on_disk, display_path)

    for i, m in enumerate(mistake_list, 2):
        # 错题本自带附件
        m_attachments = database.get_attachments_by_mistake(m['id'])
        # 对应课节记录的附件
        r_attachments = []
        if m.get('record_id'):
            r_attachments = database.get_attachments_by_record(m['record_id'])

        all_att_names = []
        for att in m_attachments + r_attachments:
            all_att_names.append(att['original_name'])
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], att['filename'])
            if os.path.exists(filepath):
                # 用 学生/日期/原文件名 组织路径
                date_str = (m.get('class_date', '') or '')[:10] or '未知日期'
                display_path = f"{m['student_name']}/{date_str}/{att['original_name']}"
                att_files.append((filepath, display_path))

        ws.cell(row=i, column=1, value=m['student_name']).border = thin_border
        ws.cell(row=i, column=2, value=m['student_project'] or '').border = thin_border
        ws.cell(row=i, column=3, value=(m.get('class_date', '') or '')[:10]).border = thin_border
        ws.cell(row=i, column=4, value=m['course_name'] or '').border = thin_border
        ws.cell(row=i, column=5, value=m.get('homework_accuracy', '') or '').border = thin_border
        ws.cell(row=i, column=6, value=m.get('record_mistake_note', '') or m.get('title', '') or '').border = thin_border
        ws.cell(row=i, column=7, value=m.get('description', '') or '').border = thin_border
        ws.cell(row=i, column=8, value=', '.join(all_att_names) if all_att_names else '').border = thin_border

    ws.column_dimensions['A'].width = 10
    ws.column_dimensions['B'].width = 10
    ws.column_dimensions['C'].width = 12
    ws.column_dimensions['D'].width = 18
    ws.column_dimensions['E'].width = 12
    ws.column_dimensions['F'].width = 25
    ws.column_dimensions['G'].width = 30
    ws.column_dimensions['H'].width = 25

    # 打包成zip：Excel + 作业资料
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        # 写入Excel
        excel_buffer = io.BytesIO()
        wb.save(excel_buffer)
        excel_buffer.seek(0)
        zf.writestr('错题记录.xlsx', excel_buffer.read())
        # 写入作业附件
        for filepath, display_path in att_files:
            try:
                zf.write(filepath, f'作业资料/{display_path}')
            except:
                pass

    zip_buffer.seek(0)
    today = datetime.now().strftime('%Y%m%d')
    resp = make_response(zip_buffer.read())
    resp.headers['Content-Type'] = 'application/zip'
    resp.headers['Content-Disposition'] = f"attachment; filename=mistakes_{today}.zip; filename*=UTF-8''%E9%94%99%E9%A2%98%E6%9C%AC_{today}.zip"
    return resp

# ---- 错题本 ----

@app.route('/mistakes')
@login_required
def mistakes():
    scope_mid = _scope_manager_id()
    student_id = request.args.get('student_id', type=int)
    course_id = request.args.get('course_id', type=int)

    mistake_list = database.get_mistakes(manager_id=scope_mid, student_id=student_id, course_id=course_id)

    course_list = database.get_all_courses() if not scope_mid else database.get_courses_by_manager(scope_mid)
    student_list = database.get_all_students() if not scope_mid else database.get_students_by_manager(scope_mid)
    return render_template('mistakes.html', mistakes=mistake_list, courses=course_list, students=student_list,
        selected_student=student_id, selected_course=course_id)

@app.route('/mistakes/add', methods=['GET', 'POST'])
@login_required
def add_mistake():
    scope_mid = _scope_manager_id()
    if request.method == 'POST':
        student_id = request.form.get('student_id', type=int)
        course_id = request.form.get('course_id', type=int) or None
        record_id = request.form.get('record_id', type=int) or None
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        wrong_reason = request.form.get('wrong_reason', '').strip()
        correction_status = request.form.get('correction_status', 'pending')

        if not student_id or not title:
            flash('学生和错题标题必填', 'error')
            return redirect(url_for('add_mistake'))

        mid = database.add_mistake(student_id, course_id, record_id, title, description, wrong_reason, correction_status)

        # 处理附件上传
        files = request.files.getlist('files')
        for f in files:
            if f and f.filename and allowed_file(f.filename):
                ext = f.filename.rsplit('.', 1)[1].lower()
                filename = f"{uuid.uuid4().hex}.{ext}"
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                f.save(filepath)
                file_size = os.path.getsize(filepath)
                database.add_attachment(filename, secure_filename(f.filename), file_size, ext, mistake_id=mid)

        flash('错题已添加', 'success')
        return redirect(url_for('mistakes'))

    course_list = database.get_all_courses() if not scope_mid else database.get_courses_by_manager(scope_mid)
    student_list = database.get_all_students() if not scope_mid else database.get_students_by_manager(scope_mid)
    return render_template('add_mistake.html', courses=course_list, students=student_list,
        pre_student=request.args.get('student_id', ''),
        pre_course=request.args.get('course_id', ''))

@app.route('/mistakes/<int:mistake_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_mistake(mistake_id):
    mistake = database.get_mistake(mistake_id)
    if not mistake:
        flash('错题不存在', 'error')
        return redirect(url_for('mistakes'))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        wrong_reason = request.form.get('wrong_reason', '').strip()
        correction_status = request.form.get('correction_status', 'pending')
        database.update_mistake(mistake_id, title=title, description=description,
                                wrong_reason=wrong_reason, correction_status=correction_status)

        # 处理附件上传
        files = request.files.getlist('files')
        for f in files:
            if f and f.filename and allowed_file(f.filename):
                ext = f.filename.rsplit('.', 1)[1].lower()
                filename = f"{uuid.uuid4().hex}.{ext}"
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                f.save(filepath)
                file_size = os.path.getsize(filepath)
                database.add_attachment(filename, secure_filename(f.filename), file_size, ext, mistake_id=mistake_id)

        flash('错题已更新', 'success')
        return redirect(url_for('mistakes'))

    attachments = database.get_attachments_by_mistake(mistake_id)
    return render_template('edit_mistake.html', mistake=mistake, attachments=attachments)

@app.route('/mistakes/<int:mistake_id>/delete', methods=['POST'])
@login_required
def delete_mistake_route(mistake_id):
    atts = database.delete_mistake(mistake_id)
    for att in atts:
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], att['filename'])
        if os.path.exists(filepath):
            os.remove(filepath)
    flash('错题已删除', 'success')
    return redirect(url_for('mistakes'))

# ============ 启动 ============

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8000))
    app.run(host='0.0.0.0', port=port, debug=False)
