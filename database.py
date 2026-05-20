import sqlite3
import os
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), 'exam_tracker.db')

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

# ============ 初始化 ============

def init_db():
    conn = get_db()
    c = conn.cursor()

    c.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin', 'manager')),
            display_name TEXT NOT NULL,
            feishu_open_id TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            project TEXT DEFAULT '',
            manager_id INTEGER NOT NULL,
            channel TEXT DEFAULT '',
            source TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now', '+8 hours')),
            FOREIGN KEY (manager_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS courses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            course_type TEXT DEFAULT '1v1' CHECK(course_type IN ('1v1', 'class', 'team')),
            manager_id INTEGER NOT NULL,
            teacher TEXT DEFAULT '',
            start_date TEXT DEFAULT '',
            total_hours INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now', '+8 hours')),
            FOREIGN KEY (manager_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS course_students (
            course_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            PRIMARY KEY (course_id, student_id),
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS class_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_id INTEGER NOT NULL,
            student_id INTEGER,
            schedule_id INTEGER,
            class_date TEXT NOT NULL,
            class_time TEXT DEFAULT '',
            teacher_attendance TEXT DEFAULT '',
            student_attendance TEXT DEFAULT '',
            homework_assigned TEXT DEFAULT '',
            homework_status TEXT DEFAULT '',
            homework_accuracy TEXT DEFAULT '',
            assessment_type TEXT DEFAULT '',
            assessment_score TEXT DEFAULT '',
            assessment_note TEXT DEFAULT '',
            teacher_feedback TEXT DEFAULT '',
            special_note TEXT DEFAULT '',
            follow_up TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now', '+8 hours')),
            updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE SET NULL,
            FOREIGN KEY (schedule_id) REFERENCES course_schedules(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS course_schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_id INTEGER NOT NULL,
            session_no INTEGER NOT NULL,
            class_date TEXT NOT NULL,
            class_time TEXT DEFAULT '',
            status TEXT DEFAULT 'pending' CHECK(status IN ('pending', 'completed', 'skipped')),
            created_at TEXT DEFAULT (datetime('now', '+8 hours')),
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_id INTEGER,
            mistake_id INTEGER,
            filename TEXT NOT NULL,
            original_name TEXT NOT NULL,
            file_size INTEGER DEFAULT 0,
            file_type TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now', '+8 hours')),
            FOREIGN KEY (record_id) REFERENCES class_records(id) ON DELETE CASCADE,
            FOREIGN KEY (mistake_id) REFERENCES mistakes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS mistakes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            course_id INTEGER,
            record_id INTEGER,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            wrong_reason TEXT DEFAULT '',
            correction_status TEXT DEFAULT 'pending' CHECK(correction_status IN ('pending', 'corrected')),
            created_at TEXT DEFAULT (datetime('now', '+8 hours')),
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE SET NULL,
            FOREIGN KEY (record_id) REFERENCES class_records(id) ON DELETE SET NULL
        );
    ''')

    conn.commit()
    # 兼容：给旧库补新字段
    try: c.execute('ALTER TABLE class_records ADD COLUMN schedule_id INTEGER')
    except: pass
    try: c.execute('ALTER TABLE class_records ADD COLUMN assessment_type TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE class_records ADD COLUMN assessment_score TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE class_records ADD COLUMN assessment_note TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE course_schedules ADD COLUMN status TEXT DEFAULT "pending"')
    except: pass
    try: c.execute('ALTER TABLE users ADD COLUMN feishu_open_id TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE class_records ADD COLUMN reschedule_reason TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE students ADD COLUMN channel TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE students ADD COLUMN source TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE class_records ADD COLUMN mistake_note TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE users ADD COLUMN group_name TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE users ADD COLUMN supervisor_id INTEGER DEFAULT NULL')
    except: pass
    try: c.execute('ALTER TABLE students ADD COLUMN service_status TEXT DEFAULT "服务中"')
    except: pass
    try: c.execute('ALTER TABLE students ADD COLUMN service_reason TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE students ADD COLUMN entry_date TEXT DEFAULT ""')
    except: pass
    try: c.execute('ALTER TABLE students ADD COLUMN entry_year TEXT DEFAULT ""')
    except: pass
    conn.commit()
    conn.close()

# ============ 用户 ============

def get_user_by_username(username):
    conn = get_db()
    row = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
    conn.close()
    return dict(row) if row else None

def add_user(username, password, role, display_name, group_name='', supervisor_id=None):
    conn = get_db()
    conn.execute('INSERT INTO users (username, password, role, display_name, group_name, supervisor_id) VALUES (?, ?, ?, ?, ?, ?)',
                 (username, password, role, display_name, group_name, supervisor_id))
    conn.commit()
    conn.close()

def get_all_managers():
    """获取所有用户（学管+主管），用于负责学管选择"""
    conn = get_db()
    rows = conn.execute('SELECT id, username, display_name, role, feishu_open_id FROM users ORDER BY role, id').fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_all_users():
    conn = get_db()
    rows = conn.execute('''
        SELECT u1.id, u1.username, u1.role, u1.display_name, u1.feishu_open_id,
               u1.group_name, u1.supervisor_id,
               u2.display_name as supervisor_name
        FROM users u1
        LEFT JOIN users u2 ON u1.supervisor_id = u2.id
        ORDER BY u1.role, u1.id
    ''').fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_supervisors():
    """获取所有主管，用于学管设置所属主管"""
    conn = get_db()
    rows = conn.execute('SELECT id, display_name FROM users WHERE role = "admin" ORDER BY id').fetchall()
    conn.close()
    return [dict(r) for r in rows]

def update_user(user_id, display_name=None, password=None, role=None, group_name=None, supervisor_id=None):
    conn = get_db()
    if display_name is not None:
        conn.execute('UPDATE users SET display_name = ? WHERE id = ?', (display_name, user_id))
    if password:
        conn.execute('UPDATE users SET password = ? WHERE id = ?', (password, user_id))
    if role:
        conn.execute('UPDATE users SET role = ? WHERE id = ?', (role, user_id))
    if group_name is not None:
        conn.execute('UPDATE users SET group_name = ? WHERE id = ?', (group_name, user_id))
    if supervisor_id is not None:
        conn.execute('UPDATE users SET supervisor_id = ? WHERE id = ?', (supervisor_id if supervisor_id else None, user_id))
    conn.commit()
    conn.close()

def delete_user(user_id):
    conn = get_db()
    # 不允许删admin
    row = conn.execute('SELECT role FROM users WHERE id = ?', (user_id,)).fetchone()
    if row and row['role'] != 'admin':
        conn.execute('DELETE FROM users WHERE id = ?', (user_id,))
        conn.commit()
    conn.close()

def get_user_by_feishu_id(open_id):
    conn = get_db()
    row = conn.execute('SELECT * FROM users WHERE feishu_open_id = ?', (open_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def get_user_by_username(username):
    conn = get_db()
    row = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
    conn.close()
    return dict(row) if row else None

def bind_feishu_open_id(user_id, open_id):
    conn = get_db()
    conn.execute('UPDATE users SET feishu_open_id = ? WHERE id = ?', (open_id, user_id))
    conn.commit()
    conn.close()

# ============ 通用 ============

def count(table, where='1=1', params=None):
    conn = get_db()
    sql = f'SELECT COUNT(*) as cnt FROM {table} WHERE {where}'
    row = conn.execute(sql, params or []).fetchone()
    conn.close()
    return row['cnt']

# ============ 学生 ============

def get_all_students():
    conn = get_db()
    rows = conn.execute('''
        SELECT s.*, u.display_name as manager_name
        FROM students s LEFT JOIN users u ON s.manager_id = u.id
        ORDER BY s.created_at DESC
    ''').fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_students_by_manager(manager_id):
    conn = get_db()
    rows = conn.execute('''
        SELECT s.*, u.display_name as manager_name
        FROM students s LEFT JOIN users u ON s.manager_id = u.id
        WHERE s.manager_id = ?
        ORDER BY s.created_at DESC
    ''', (manager_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_student_courses_info(student_ids):
    """批量获取学生的关联课程信息，返回 {student_id: [course_name, ...]}"""
    if not student_ids:
        return {}
    conn = get_db()
    placeholders = ','.join(['?'] * len(student_ids))
    rows = conn.execute(f'''
        SELECT cs.student_id, c.name as course_name
        FROM course_students cs
        JOIN courses c ON cs.course_id = c.id
        WHERE cs.student_id IN ({placeholders})
    ''', student_ids).fetchall()
    conn.close()
    result = {}
    for r in rows:
        sid = r['student_id']
        if sid not in result:
            result[sid] = []
        result[sid].append(r['course_name'])
    return result

def add_student(name, project, manager_id, channel='', source=''):
    conn = get_db()
    today = (datetime.now() + timedelta(hours=8)).strftime('%Y-%m-%d')
    year = today[:4]
    conn.execute('INSERT INTO students (name, project, manager_id, channel, source, entry_date, entry_year) VALUES (?, ?, ?, ?, ?, ?, ?)',
                 (name, project, manager_id, channel, source, today, year))
    conn.commit()
    sid = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
    conn.close()
    return sid

def find_or_create_student(name, project, manager_id, channel='', source=''):
    """按姓名查找学生，不存在则自动创建，返回student_id"""
    conn = get_db()
    row = conn.execute('SELECT id FROM students WHERE name = ? AND manager_id = ?', (name, manager_id)).fetchone()
    if row:
        sid = row['id']
        # 如果项目字段为空但传了新项目，更新一下
        if project:
            conn.execute('UPDATE students SET project = ? WHERE id = ? AND (project IS NULL OR project = "")', (project, sid))
        if channel:
            conn.execute('UPDATE students SET channel = ? WHERE id = ? AND (channel IS NULL OR channel = "")', (channel, sid))
        if source:
            conn.execute('UPDATE students SET source = ? WHERE id = ? AND (source IS NULL OR source = "")', (source, sid))
        conn.commit()
        conn.close()
        return sid
    cursor = conn.execute('INSERT INTO students (name, project, manager_id, channel, source) VALUES (?, ?, ?, ?, ?)',
                          (name, project, manager_id, channel, source))
    conn.commit()
    sid = cursor.lastrowid
    conn.close()
    return sid

def update_student(student_id, name, project, manager_id, channel='', source='', service_status=None, service_reason='', entry_date=None):
    conn = get_db()
    sets = "name=?, project=?, manager_id=?, channel=?, source=?"
    params = [name, project, manager_id, channel, source]
    if service_status is not None:
        sets += ", service_status=?, service_reason=?"
        params.extend([service_status, service_reason])
    if entry_date is not None:
        sets += ", entry_date=?, entry_year=?"
        params.extend([entry_date, entry_date[:4] if entry_date else ''])
    params.append(student_id)
    conn.execute(f'UPDATE students SET {sets} WHERE id=?', params)
    conn.commit()
    conn.close()

def delete_student(student_id):
    conn = get_db()
    conn.execute('DELETE FROM students WHERE id=?', (student_id,))
    conn.commit()
    conn.close()

def get_student_hours(student_ids):
    """批量获取学生的已上课时数，返回 {student_id: hours}"""
    if not student_ids:
        return {}
    conn = get_db()
    placeholders = ','.join(['?'] * len(student_ids))
    rows = conn.execute(f'''
        SELECT cr.student_id,
               SUM(CASE WHEN cr.class_time LIKE '%-%' THEN
                   CAST(
                     (CAST(substr(cr.class_time, instr(cr.class_time, '-')+1, 2) AS INTEGER) * 60
                      + CAST(substr(cr.class_time, instr(cr.class_time, '-')+4, 2) AS INTEGER)
                      - CAST(substr(cr.class_time, 1, 2) AS INTEGER) * 60
                      - CAST(substr(cr.class_time, 4, 2) AS INTEGER))
                   AS REAL) / 60.0
               ELSE 1.0 END) as hours
        FROM class_records cr
        WHERE cr.student_id IN ({placeholders})
          AND cr.teacher_attendance != '临时调课'
          AND cr.teacher_attendance IS NOT NULL AND cr.teacher_attendance != ''
        GROUP BY cr.student_id
    ''', student_ids).fetchall()
    conn.close()
    return {r['student_id']: round(r['hours'], 1) for r in rows}

def get_unbound_students(manager_id=None):
    """获取没有关联任何课程的学生，用于课程添加时筛选"""
    conn = get_db()
    if manager_id:
        rows = conn.execute('''
            SELECT s.id, s.name, s.project
            FROM students s
            WHERE s.manager_id = ? AND s.id NOT IN (SELECT student_id FROM course_students)
            ORDER BY s.name
        ''', (manager_id,)).fetchall()
    else:
        rows = conn.execute('''
            SELECT s.id, s.name, s.project
            FROM students s
            WHERE s.id NOT IN (SELECT student_id FROM course_students)
            ORDER BY s.name
        ''').fetchall()
    conn.close()
    return [dict(r) for r in rows]

# ============ 课程 ============

def get_all_courses():
    conn = get_db()
    rows = conn.execute('''
        SELECT c.*, u.display_name as manager_name,
               (SELECT COUNT(*) FROM course_students WHERE course_id = c.id) as student_count,
               (SELECT COUNT(*) FROM class_records WHERE course_id = c.id) as record_count,
               (SELECT MAX(class_date) FROM class_records WHERE course_id = c.id) as last_class_date
        FROM courses c LEFT JOIN users u ON c.manager_id = u.id
        ORDER BY c.created_at DESC
    ''').fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_courses_by_manager(manager_id):
    conn = get_db()
    rows = conn.execute('''
        SELECT c.*, u.display_name as manager_name,
               (SELECT COUNT(*) FROM course_students WHERE course_id = c.id) as student_count,
               (SELECT COUNT(*) FROM class_records WHERE course_id = c.id) as record_count,
               (SELECT MAX(class_date) FROM class_records WHERE course_id = c.id) as last_class_date
        FROM courses c LEFT JOIN users u ON c.manager_id = u.id
        WHERE c.manager_id = ?
        ORDER BY c.created_at DESC
    ''', (manager_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_course(name, course_type, manager_id, teacher, start_date, total_hours, student_ids, new_students=None):
    conn = get_db()
    cursor = conn.execute(
        'INSERT INTO courses (name, course_type, manager_id, teacher, start_date, total_hours) VALUES (?, ?, ?, ?, ?, ?)',
        (name, course_type, manager_id, teacher, start_date, int(total_hours) if total_hours else 0)
    )
    course_id = cursor.lastrowid
    # 关联已有学生
    for sid in student_ids:
        conn.execute('INSERT OR IGNORE INTO course_students (course_id, student_id) VALUES (?, ?)', (course_id, int(sid)))
    # 自动创建新学生并关联
    if new_students:
        for item in new_students:
            sname = item.get('name', '').strip()
            sproject = item.get('project', '').strip()
            if not sname:
                continue
            # 同一学管下按姓名去重
            existing = conn.execute('SELECT id FROM students WHERE name = ? AND manager_id = ?', (sname, manager_id)).fetchone()
            if existing:
                sid = existing['id']
                if sproject:
                    conn.execute('UPDATE students SET project = ? WHERE id = ? AND (project IS NULL OR project = "")', (sproject, sid))
            else:
                cursor2 = conn.execute('INSERT INTO students (name, project, manager_id) VALUES (?, ?, ?)',
                                       (sname, sproject, manager_id))
                sid = cursor2.lastrowid
            conn.execute('INSERT OR IGNORE INTO course_students (course_id, student_id) VALUES (?, ?)', (course_id, sid))
    conn.commit()
    conn.close()

def delete_course(course_id):
    conn = get_db()
    conn.execute('DELETE FROM courses WHERE id=?', (course_id,))
    conn.commit()
    conn.close()

def get_students_by_course(course_id):
    conn = get_db()
    rows = conn.execute('''
        SELECT s.id, s.name, s.project FROM students s
        JOIN course_students cs ON s.id = cs.student_id
        WHERE cs.course_id = ?
    ''', (course_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# ============ 课堂记录 ============

def add_class_record(course_id, student_id, class_date, class_time,
                     teacher_attendance, student_attendance,
                     homework_assigned, homework_status, homework_accuracy,
                     assessment_type, assessment_score, assessment_note,
                     teacher_feedback, special_note, follow_up,
                     schedule_id=None, reschedule_reason='', mistake_note=''):
    conn = get_db()
    conn.execute('''
        INSERT INTO class_records (course_id, student_id, schedule_id, class_date, class_time,
            teacher_attendance, student_attendance, homework_assigned, homework_status,
            homework_accuracy, assessment_type, assessment_score, assessment_note,
            teacher_feedback, special_note, follow_up, reschedule_reason, mistake_note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (course_id, student_id if student_id else None, schedule_id if schedule_id else None,
          class_date, class_time,
          teacher_attendance, student_attendance, homework_assigned, homework_status,
          homework_accuracy, assessment_type, assessment_score, assessment_note,
          teacher_feedback, special_note, follow_up, reschedule_reason, mistake_note))
    # 自动更新课表状态为已完成
    if schedule_id:
        conn.execute('UPDATE course_schedules SET status = ? WHERE id = ?', ('completed', schedule_id))
    conn.commit()
    rid = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
    conn.close()
    return rid

def get_all_records(course_id=None, student_id=None):
    conn = get_db()
    sql = '''
        SELECT cr.*, c.name as course_name, c.course_type, s.name as student_name,
               u.display_name as manager_name
        FROM class_records cr
        LEFT JOIN courses c ON cr.course_id = c.id
        LEFT JOIN students s ON cr.student_id = s.id
        LEFT JOIN users u ON c.manager_id = u.id
        WHERE 1=1
    '''
    params = []
    if course_id:
        sql += ' AND cr.course_id = ?'
        params.append(course_id)
    if student_id:
        sql += ' AND cr.student_id = ?'
        params.append(student_id)
    sql += ' ORDER BY cr.class_date DESC, cr.created_at DESC'
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_records_by_manager(manager_id, course_id=None, student_id=None):
    conn = get_db()
    sql = '''
        SELECT cr.*, c.name as course_name, c.course_type, s.name as student_name,
               u.display_name as manager_name
        FROM class_records cr
        LEFT JOIN courses c ON cr.course_id = c.id
        LEFT JOIN students s ON cr.student_id = s.id
        LEFT JOIN users u ON c.manager_id = u.id
        WHERE c.manager_id = ?
    '''
    params = [manager_id]
    if course_id:
        sql += ' AND cr.course_id = ?'
        params.append(course_id)
    if student_id:
        sql += ' AND cr.student_id = ?'
        params.append(student_id)
    sql += ' ORDER BY cr.class_date DESC, cr.created_at DESC'
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_record_by_id(record_id):
    conn = get_db()
    row = conn.execute('''
        SELECT cr.*, c.name as course_name, c.course_type, s.name as student_name
        FROM class_records cr
        LEFT JOIN courses c ON cr.course_id = c.id
        LEFT JOIN students s ON cr.student_id = s.id
        WHERE cr.id = ?
    ''', (record_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def update_class_record(record_id, class_date, class_time, teacher_attendance,
                        student_attendance, homework_assigned, homework_status,
                        homework_accuracy, assessment_type, assessment_score,
                        assessment_note,
                        teacher_feedback, special_note, follow_up,
                        student_id, mistake_note=''):
    conn = get_db()
    conn.execute('''
        UPDATE class_records SET class_date=?, class_time=?, teacher_attendance=?,
            student_attendance=?, homework_assigned=?, homework_status=?,
            homework_accuracy=?, assessment_type=?, assessment_score=?,
            assessment_note=?, teacher_feedback=?, special_note=?,
            follow_up=?, student_id=?, mistake_note=?, updated_at=datetime('now', '+8 hours')
        WHERE id=?
    ''', (class_date, class_time, teacher_attendance, student_attendance,
          homework_assigned, homework_status, homework_accuracy,
          assessment_type, assessment_score, assessment_note,
          teacher_feedback, special_note, follow_up,
          student_id if student_id else None, mistake_note, record_id))
    conn.commit()
    conn.close()

def delete_class_record(record_id):
    conn = get_db()
    conn.execute('DELETE FROM class_records WHERE id=?', (record_id,))
    conn.commit()
    conn.close()

def count_class_records_by_manager(manager_id):
    conn = get_db()
    row = conn.execute('''
        SELECT COUNT(*) as cnt FROM class_records cr
        JOIN courses c ON cr.course_id = c.id
        WHERE c.manager_id = ?
    ''', (manager_id,)).fetchone()
    conn.close()
    return row['cnt']

def get_recent_records(manager_id=None, days=7, start_date=None, end_date=None):
    """过去N天的课堂情况 + 未来已调课的记录，支持自定义时间范围
    班课按(课程+日期+时间)合并为一条，避免重复"""
    conn = get_db()
    since = (datetime.now() + timedelta(hours=8) - timedelta(days=days)).strftime('%Y-%m-%d')
    today = (datetime.now() + timedelta(hours=8)).strftime('%Y-%m-%d')

    if start_date:
        since = start_date
    if end_date:
        today = end_date

    # 1. 已填的课堂记录 - 按(course_id, class_date, class_time)去重合并
    # 班课只显示一条，学生姓名用逗号拼接
    if manager_id:
        rows1 = conn.execute('''
            SELECT cr.course_id, cr.class_date, cr.class_time, c.name as course_name, c.course_type,
                   cr.teacher_attendance, cr.reschedule_reason,
                   GROUP_CONCAT(s.name, '、') as student_names,
                   MIN(cr.id) as record_id,
                   CASE WHEN MIN(cr.student_attendance) = '正常出勤' AND MAX(cr.student_attendance) = '正常出勤' THEN '正常出勤'
                        WHEN MAX(CASE WHEN cr.student_attendance = '缺勤' THEN 1 ELSE 0 END) = 1 THEN '有缺勤'
                        ELSE MIN(cr.student_attendance) END as student_attendance
            FROM class_records cr
            LEFT JOIN courses c ON cr.course_id = c.id
            LEFT JOIN students s ON cr.student_id = s.id
            WHERE c.manager_id = ? AND (
                (cr.class_date >= ? AND cr.class_date <= ?)
                OR (cr.teacher_attendance = '临时调课' AND cr.class_date > ?)
            )
            GROUP BY cr.course_id, cr.class_date, cr.class_time
            ORDER BY cr.class_date DESC, cr.class_time DESC
        ''', (manager_id, since, today, today)).fetchall()
    else:
        rows1 = conn.execute('''
            SELECT cr.course_id, cr.class_date, cr.class_time, c.name as course_name, c.course_type,
                   cr.teacher_attendance, cr.reschedule_reason,
                   GROUP_CONCAT(s.name, '、') as student_names,
                   MIN(cr.id) as record_id,
                   CASE WHEN MIN(cr.student_attendance) = '正常出勤' AND MAX(cr.student_attendance) = '正常出勤' THEN '正常出勤'
                        WHEN MAX(CASE WHEN cr.student_attendance = '缺勤' THEN 1 ELSE 0 END) = 1 THEN '有缺勤'
                        ELSE MIN(cr.student_attendance) END as student_attendance
            FROM class_records cr
            LEFT JOIN courses c ON cr.course_id = c.id
            LEFT JOIN students s ON cr.student_id = s.id
            WHERE (cr.class_date >= ? AND cr.class_date <= ?)
                OR (cr.teacher_attendance = '临时调课' AND cr.class_date > ?)
            GROUP BY cr.course_id, cr.class_date, cr.class_time
            ORDER BY cr.class_date DESC, cr.class_time DESC
        ''', (since, today, today)).fetchall()

    # 收集已填记录的(course_id, class_date)，用于排除待填
    filled_keys = set()
    for r in rows1:
        filled_keys.add((r['course_id'], r['class_date'], r['class_time']))

    # 2. 课表里还没填记录的（status=pending且日期已过去）
    # 按(course_id, class_date, class_time)合并，一条课表一条记录
    if manager_id:
        rows2 = conn.execute('''
            SELECT cs.course_id, cs.class_date, cs.class_time, c.name as course_name, c.course_type,
                   cs.id as schedule_id,
                   GROUP_CONCAT(s.name, '、') as student_names
            FROM course_schedules cs
            JOIN courses c ON cs.course_id = c.id
            LEFT JOIN course_students cst ON cst.course_id = c.id
            LEFT JOIN students s ON cst.student_id = s.id
            WHERE c.manager_id = ? AND cs.class_date >= ? AND cs.class_date < ? AND cs.status = 'pending'
            GROUP BY cs.course_id, cs.class_date, cs.class_time
            ORDER BY cs.class_date DESC, cs.class_time DESC
        ''', (manager_id, since, today)).fetchall()
    else:
        rows2 = conn.execute('''
            SELECT cs.course_id, cs.class_date, cs.class_time, c.name as course_name, c.course_type,
                   cs.id as schedule_id,
                   GROUP_CONCAT(s.name, '、') as student_names
            FROM course_schedules cs
            JOIN courses c ON cs.course_id = c.id
            LEFT JOIN course_students cst ON cst.course_id = c.id
            LEFT JOIN students s ON cst.student_id = s.id
            WHERE cs.class_date >= ? AND cs.class_date < ? AND cs.status = 'pending'
            GROUP BY cs.course_id, cs.class_date, cs.class_time
            ORDER BY cs.class_date DESC, cs.class_time DESC
        ''', (since, today)).fetchall()

    conn.close()

    # 组装已填记录
    result = []
    for r in rows1:
        result.append({
            'class_date': r['class_date'],
            'class_time': r['class_time'] or '—',
            'course_name': r['course_name'],
            'course_id': r['course_id'],
            'student_name': r['student_names'] or '—',
            'student_attendance': r['student_attendance'] or '',
            'teacher_attendance': r['teacher_attendance'] or '',
            'reschedule_reason': r['reschedule_reason'] or '',
            'source': 'record',
            'record_id': r['record_id'],
            'schedule_id': None,
        })

    # 过滤掉已有记录的待填课表，并组装
    for r in rows2:
        key = (r['course_id'], r['class_date'], r['class_time'])
        if key not in filled_keys:
            result.append({
                'class_date': r['class_date'],
                'class_time': r['class_time'] or '—',
                'course_name': r['course_name'],
                'course_id': r['course_id'],
                'student_name': r['student_names'] or '—',
                'student_attendance': '',
                'teacher_attendance': '',
                'reschedule_reason': '',
                'source': 'schedule',
                'record_id': None,
                'schedule_id': r['schedule_id'],
            })

    result.sort(key=lambda x: (x['class_date'], x['class_time'] or ''), reverse=True)
    return result

# ============ 统计 ============

def get_teacher_hours(manager_id=None, keyword=None, start_date=None, end_date=None, service_status=None):
    """导师课时统计：1小时=1课时，从上课时间段计算，含导师出勤分项
    注意：班课同一节课多个学生只算一次课时，按(课程+日期+时间)去重"""
    conn = get_db()
    where_parts = ["cr.teacher_attendance IS NOT NULL", "cr.teacher_attendance != ''"]
    params = []

    if manager_id:
        where_parts.append("c.manager_id = ?")
        params.append(manager_id)
    if keyword:
        where_parts.append("c.teacher LIKE ?")
        params.append(f"%{keyword}%")
    if start_date:
        where_parts.append("cr.class_date >= ?")
        params.append(start_date)
    if end_date:
        where_parts.append("cr.class_date <= ?")
        params.append(end_date)
    if service_status:
        where_parts.append("cr.student_id IN (SELECT id FROM students WHERE service_status = ?)")
        params.append(service_status)

    where_sql = " AND ".join(where_parts)

    # 用子查询先按(导师+课程+日期+时间)去重，取每节课的第一条记录
    # 然后在外层聚合，班课3个学生同一节课只算1次
    rows = conn.execute(f'''
        SELECT sub.teacher,
               SUM(CASE WHEN sub.teacher_attend != '临时调课' THEN 1 ELSE 0 END) as class_count,
               COUNT(DISTINCT sub.course_id) as course_count,
               SUM(CASE WHEN sub.teacher_attend != '临时调课' THEN sub.single_hours ELSE 0 END) as total_hours,
               SUM(CASE WHEN sub.teacher_attend = '准时上课' THEN 1 ELSE 0 END) as teacher_normal,
               SUM(CASE WHEN sub.teacher_attend = '迟到' THEN 1 ELSE 0 END) as teacher_late,
               SUM(CASE WHEN sub.teacher_attend = '临时调课' AND sub.reason = '导师原因' THEN 1 ELSE 0 END) as teacher_reschedule
        FROM (
            SELECT c.teacher as teacher, c.id as course_id,
                   cr.class_date, cr.class_time,
                   cr.teacher_attendance as teacher_attend,
                   cr.reschedule_reason as reason,
                   CASE WHEN cr.class_time LIKE '%-%' THEN
                       CAST(
                         (CAST(substr(cr.class_time, instr(cr.class_time, '-')+1, 2) AS INTEGER) * 60
                          + CAST(substr(cr.class_time, instr(cr.class_time, '-')+4, 2) AS INTEGER)
                          - CAST(substr(cr.class_time, 1, 2) AS INTEGER) * 60
                          - CAST(substr(cr.class_time, 4, 2) AS INTEGER))
                       AS REAL) / 60.0
                   ELSE 1.0 END as single_hours,
                   ROW_NUMBER() OVER(PARTITION BY c.id, cr.class_date, cr.class_time ORDER BY cr.id) as rn
            FROM class_records cr
            JOIN courses c ON cr.course_id = c.id
            WHERE {where_sql}
        ) sub
        WHERE sub.rn = 1
        GROUP BY sub.teacher
        ORDER BY total_hours DESC
    ''', params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_student_attendance_stats(manager_id=None, keyword=None, start_date=None, end_date=None, service_status=None):
    """每位学生的总出勤率统计，支持时间范围和服务状态筛选"""
    conn = get_db()
    where_parts = ["1=1"]
    params = []

    if manager_id:
        where_parts.append("s.manager_id = ?")
        params.append(manager_id)
    if keyword:
        where_parts.append("(s.name LIKE ? OR s.project LIKE ?)")
        params.append(f"%{keyword}%")
        params.append(f"%{keyword}%")
    if start_date:
        where_parts.append("cr.class_date >= ?")
        params.append(start_date)
    if end_date:
        where_parts.append("cr.class_date <= ?")
        params.append(end_date)
    if service_status:
        where_parts.append("s.service_status = ?")
        params.append(service_status)

    where_sql = " AND ".join(where_parts)

    rows = conn.execute(f'''
        SELECT s.id, s.name, s.project, u.display_name as manager_name,
               GROUP_CONCAT(DISTINCT c.name) as course_names,
               COUNT(cr.id) as total_classes,
               SUM(CASE WHEN cr.student_attendance IN ('正常出勤', '调课') THEN 1 ELSE 0 END) as normal_count,
               SUM(CASE WHEN cr.student_attendance = '迟到' THEN 1 ELSE 0 END) as late_count,
               SUM(CASE WHEN cr.student_attendance = '缺勤' THEN 1 ELSE 0 END) as absent_count,
               SUM(CASE WHEN cr.homework_status = '完成' THEN 1 ELSE 0 END) as homework_done,
               SUM(CASE WHEN cr.assessment_type != '' AND cr.assessment_type IS NOT NULL THEN 1 ELSE 0 END) as assessment_count,
               SUM(CASE WHEN cr.homework_accuracy != '' AND cr.homework_accuracy IS NOT NULL THEN 1 ELSE 0 END) as hw_accuracy_count
        FROM students s
        LEFT JOIN class_records cr ON cr.student_id = s.id
        LEFT JOIN courses c ON cr.course_id = c.id
        LEFT JOIN users u ON s.manager_id = u.id
        WHERE {where_sql}
        GROUP BY s.id
        ORDER BY course_names, s.project, normal_count * 1.0 / NULLIF(COUNT(cr.id), 0) DESC
    ''', params).fetchall()
    conn.close()

    stats = []
    for r in rows:
        total = r['total_classes']
        normal = r['normal_count'] or 0
        late = r['late_count'] or 0
        absent = r['absent_count'] or 0
        hw_done = r['homework_done'] or 0
        assess = r['assessment_count'] or 0
        hw_acc_count = r['hw_accuracy_count'] or 0
        attend_rate = round((normal + late) / total * 100, 1) if total > 0 else 0
        hw_rate = round(hw_done / total * 100, 1) if total > 0 else 0
        # 计算总作业正确率：从homework_accuracy文本提取分数
        stats.append({
            'id': r['id'],
            'name': r['name'],
            'project': r['project'],
            'manager_name': r['manager_name'],
            'total_classes': total,
            'normal_count': normal,
            'late_count': late,
            'absent_count': absent,
            'attendance_rate': attend_rate,
            'homework_done': hw_done,
            'homework_rate': hw_rate,
            'assessment_count': assess,
            'hw_accuracy_count': hw_acc_count
        })
    return stats

def get_attendance_rate(manager_id=None, service_status=None):
    """全局出勤率：正常出勤=1，迟到=1，调课=1，缺勤=0"""
    conn = get_db()
    ss_join = ""
    ss_where = ""
    params = []
    if service_status:
        ss_join = " JOIN students s ON cr.student_id = s.id "
        ss_where = " AND s.service_status = ? "
        params.append(service_status)
    if manager_id:
        row = conn.execute(f'''
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN cr.student_attendance = '正常出勤' THEN 1
                         WHEN cr.student_attendance = '迟到' THEN 1
                         WHEN cr.student_attendance = '调课' THEN 1
                         ELSE 0 END) as attended
            FROM class_records cr
            JOIN courses c ON cr.course_id = c.id
            {ss_join}
            WHERE c.manager_id = ? AND cr.student_attendance != '' {ss_where}
        ''', [manager_id] + params).fetchone()
    else:
        row = conn.execute(f'''
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN cr.student_attendance = '正常出勤' THEN 1
                         WHEN cr.student_attendance = '迟到' THEN 1
                         WHEN cr.student_attendance = '调课' THEN 1
                         ELSE 0 END) as attended
            FROM class_records cr
            {ss_join}
            WHERE cr.student_attendance != '' {ss_where}
        ''', params).fetchone()
    conn.close()
    if row and row['total'] > 0:
        return round(row['attended'] / row['total'] * 100, 1)
    return 0

def get_homework_rate(manager_id=None, service_status=None):
    conn = get_db()
    ss_join = ""
    ss_where = ""
    params = []
    if service_status:
        ss_join = " JOIN students s ON cr.student_id = s.id "
        ss_where = " AND s.service_status = ? "
        params.append(service_status)
    if manager_id:
        row = conn.execute(f'''
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN cr.homework_status = '完成' THEN 1 ELSE 0 END) as done
            FROM class_records cr
            JOIN courses c ON cr.course_id = c.id
            {ss_join}
            WHERE c.manager_id = ? AND cr.homework_status != '' {ss_where}
        ''', [manager_id] + params).fetchone()
    else:
        row = conn.execute(f'''
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN cr.homework_status = '完成' THEN 1 ELSE 0 END) as done
            FROM class_records cr
            {ss_join}
            WHERE cr.homework_status != '' {ss_where}
        ''', params).fetchone()
    conn.close()
    if row and row['total'] > 0:
        return round(row['done'] / row['total'] * 100, 1)
    return 0

# ============ 巡检 ============

def get_inspection_alerts(manager_id=None):
    """返回巡检告警列表"""
    conn = get_db()
    alerts = []

    # 1. 课程无任何记录（漏建表）
    if manager_id:
        no_records = conn.execute('''
            SELECT c.*, u.display_name as manager_name
            FROM courses c LEFT JOIN users u ON c.manager_id = u.id
            LEFT JOIN class_records cr ON c.id = cr.course_id
            WHERE c.manager_id = ? AND cr.id IS NULL
        ''', (manager_id,)).fetchall()
    else:
        no_records = conn.execute('''
            SELECT c.*, u.display_name as manager_name
            FROM courses c LEFT JOIN users u ON c.manager_id = u.id
            LEFT JOIN class_records cr ON c.id = cr.course_id
            WHERE cr.id IS NULL
        ''').fetchall()

    for r in no_records:
        alerts.append({
            'type': 'no_record',
            'level': 'error',
            'message': f"课程「{r['name']}」没有任何记录，请建课表",
            'manager': r['manager_name'],
            'course': r['name'],
            'course_id': r['id']
        })

    # 2. 超过7天未更新
    seven_days_ago = (datetime.now() + timedelta(hours=8)).strftime('%Y-%m-%d')
    if manager_id:
        stale = conn.execute('''
            SELECT c.name as course_name, u.display_name as manager_name,
                   MAX(cr.class_date) as last_date, c.id as course_id
            FROM courses c
            JOIN class_records cr ON c.id = cr.course_id
            LEFT JOIN users u ON c.manager_id = u.id
            WHERE c.manager_id = ?
            GROUP BY c.id
            HAVING date(MAX(cr.class_date)) < date(?, '-7 days')
        ''', (manager_id, seven_days_ago)).fetchall()
    else:
        stale = conn.execute('''
            SELECT c.name as course_name, u.display_name as manager_name,
                   MAX(cr.class_date) as last_date, c.id as course_id
            FROM courses c
            JOIN class_records cr ON c.id = cr.course_id
            LEFT JOIN users u ON c.manager_id = u.id
            GROUP BY c.id
            HAVING date(Max(cr.class_date)) < date(?, '-7 days')
        ''', (seven_days_ago,)).fetchall()

    for r in stale:
        alerts.append({
            'type': 'stale',
            'level': 'warning',
            'message': f"课程「{r['course_name']}」已超过7天未更新（上次: {r['last_date']}）",
            'manager': r['manager_name'],
            'course': r['course_name'],
            'course_id': r['course_id']
        })

    # 3. 记录缺填关键字段（出勤为空）
    if manager_id:
        missing_attendance = conn.execute('''
            SELECT cr.id as record_id, cr.class_date, c.name as course_name,
                   s.name as student_name, u.display_name as manager_name
            FROM class_records cr
            JOIN courses c ON cr.course_id = c.id
            LEFT JOIN students s ON cr.student_id = s.id
            LEFT JOIN users u ON c.manager_id = u.id
            WHERE c.manager_id = ? AND (cr.student_attendance IS NULL OR cr.student_attendance = '')
        ''', (manager_id,)).fetchall()
    else:
        missing_attendance = conn.execute('''
            SELECT cr.id as record_id, cr.class_date, c.name as course_name,
                   s.name as student_name, u.display_name as manager_name
            FROM class_records cr
            JOIN courses c ON cr.course_id = c.id
            LEFT JOIN students s ON cr.student_id = s.id
            LEFT JOIN users u ON c.manager_id = u.id
            WHERE cr.student_attendance IS NULL OR cr.student_attendance = ''
        ''').fetchall()

    for r in missing_attendance:
        alerts.append({
            'type': 'missing_field',
            'level': 'warning',
            'message': f"{r['course_name']} {r['class_date']} 的记录缺少出勤信息",
            'manager': r['manager_name'],
            'course': r['course_name'],
            'record_id': r['record_id']
        })

    conn.close()
    # 按级别排序：error在前
    alerts.sort(key=lambda x: 0 if x['level'] == 'error' else 1)
    return alerts

def get_manager_fill_stats():
    """各学管填写率统计"""
    conn = get_db()
    rows = conn.execute('''
        SELECT u.display_name as manager_name, u.id as manager_id,
               COUNT(DISTINCT c.id) as total_courses,
               COUNT(DISTINCT CASE WHEN cr.id IS NOT NULL THEN c.id END) as filled_courses,
               COUNT(cr.id) as total_records,
               SUM(CASE WHEN cr.student_attendance != '' AND cr.student_attendance IS NOT NULL THEN 1 ELSE 0 END) as attendance_filled,
               SUM(CASE WHEN cr.homework_status != '' AND cr.homework_status IS NOT NULL THEN 1 ELSE 0 END) as homework_filled
        FROM users u
        LEFT JOIN courses c ON c.manager_id = u.id
        LEFT JOIN class_records cr ON cr.course_id = c.id
        WHERE u.role = 'manager'
        GROUP BY u.id
    ''').fetchall()
    conn.close()

    stats = []
    for r in rows:
        total_courses = r['total_courses']
        filled_courses = r['filled_courses']
        total_records = r['total_records']
        course_fill_rate = round(filled_courses / total_courses * 100, 1) if total_courses > 0 else 0
        attendance_fill_rate = round(r['attendance_filled'] / total_records * 100, 1) if total_records > 0 else 0
        homework_fill_rate = round(r['homework_filled'] / total_records * 100, 1) if total_records > 0 else 0

        stats.append({
            'manager_name': r['manager_name'],
            'total_courses': total_courses,
            'filled_courses': filled_courses,
            'total_records': total_records,
            'course_fill_rate': course_fill_rate,
            'attendance_fill_rate': attendance_fill_rate,
            'homework_fill_rate': homework_fill_rate
        })
    return stats

def get_course_update_status(manager_id=None):
    """课程更新状态"""
    conn = get_db()
    if manager_id:
        rows = conn.execute('''
            SELECT c.name as course_name, c.course_type, u.display_name as manager_name,
                   COUNT(cr.id) as record_count,
                   MAX(cr.class_date) as last_class_date,
                   MAX(cr.updated_at) as last_updated
            FROM courses c
            LEFT JOIN class_records cr ON c.id = cr.course_id
            LEFT JOIN users u ON c.manager_id = u.id
            WHERE c.manager_id = ?
            GROUP BY c.id
            ORDER BY last_updated DESC
        ''', (manager_id,)).fetchall()
    else:
        rows = conn.execute('''
            SELECT c.name as course_name, c.course_type, u.display_name as manager_name,
                   COUNT(cr.id) as record_count,
                   MAX(cr.class_date) as last_class_date,
                   MAX(cr.updated_at) as last_updated
            FROM courses c
            LEFT JOIN class_records cr ON c.id = cr.course_id
            LEFT JOIN users u ON c.manager_id = u.id
            GROUP BY c.id
            ORDER BY last_updated DESC
        ''').fetchall()
    conn.close()

    now = datetime.now() + timedelta(hours=8)
    result = []
    for r in rows:
        status = 'normal'
        if r['record_count'] == 0:
            status = 'no_record'
        elif r['last_updated']:
            last = datetime.strptime(r['last_updated'], '%Y-%m-%d %H:%M:%S')
            if (now - last).days > 7:
                status = 'stale'
            elif (now - last).days > 3:
                status = 'warning'

        result.append({
            'course_name': r['course_name'],
            'course_type': r['course_type'],
            'manager_name': r['manager_name'],
            'record_count': r['record_count'],
            'last_class_date': r['last_class_date'] or '—',
            'last_updated': r['last_updated'] or '—',
            'status': status
        })
    return result

# ============ 课表 ============

def batch_generate_schedule(course_id, start_date, class_time, weekdays, num_sessions):
    """批量生成课表：选起始日期+每周几+总课次"""
    conn = get_db()
    from datetime import date as dt_date

    start = dt_date.fromisoformat(start_date)
    # weekday映射：0=周一...6=周日
    wd_map = {'1': 0, '2': 1, '3': 2, '4': 3, '5': 4, '6': 5, '7': 6}
    target_wds = sorted([wd_map[w] for w in weekdays if w in wd_map])

    if not target_wds:
        conn.close()
        return 0

    current = start
    generated = 0
    session_no = get_next_session_no(course_id)

    while generated < num_sessions:
        if current.weekday() in target_wds:
            conn.execute('''
                INSERT INTO course_schedules (course_id, session_no, class_date, class_time, status)
                VALUES (?, ?, ?, ?, 'pending')
            ''', (course_id, session_no, current.isoformat(), class_time))
            session_no += 1
            generated += 1
        current += timedelta(days=1)

    conn.commit()
    conn.close()
    return generated

def add_single_schedule(course_id, class_date, class_time):
    """手动添加单条课表"""
    conn = get_db()
    session_no = get_next_session_no(course_id)
    conn.execute('''
        INSERT INTO course_schedules (course_id, session_no, class_date, class_time, status)
        VALUES (?, ?, ?, ?, 'pending')
    ''', (course_id, session_no, class_date, class_time))
    conn.commit()
    conn.close()

def get_next_session_no(course_id):
    conn = get_db()
    row = conn.execute('SELECT MAX(session_no) as max_no FROM course_schedules WHERE course_id = ?', (course_id,)).fetchone()
    conn.close()
    return (row['max_no'] or 0) + 1

def get_schedules_by_course(course_id):
    """获取某课程的全部课表，附带学生信息和已填记录数"""
    conn = get_db()
    rows = conn.execute('''
        SELECT cs.*,
               (SELECT COUNT(*) FROM class_records cr
                WHERE cr.course_id = cs.course_id AND cr.class_date = cs.class_date
                  AND (cr.class_time = cs.class_time OR (cr.class_time = '' AND cs.class_time = ''))
               ) as filled_count
        FROM course_schedules cs
        WHERE cs.course_id = ?
        ORDER BY cs.session_no ASC
    ''', (course_id,)).fetchall()

    # 查该课程的学生
    students = conn.execute('''
        SELECT s.id, s.name FROM students s
        JOIN course_students cs ON s.id = cs.student_id
        WHERE cs.course_id = ?
    ''', (course_id,)).fetchall()

    conn.close()
    wd_names = ['周一','周二','周三','周四','周五','周六','周日']
    result = []
    for r in rows:
        d = dict(r)
        try:
            from datetime import date as dt_date
            dt = dt_date.fromisoformat(d['class_date'])
            d['weekday'] = wd_names[dt.weekday()]
        except:
            d['weekday'] = ''
        d['students'] = [dict(s) for s in students]
        d['first_student_id'] = students[0]['id'] if len(students) == 1 else ''
        d['is_filled'] = (d.get('filled_count', 0) > 0)
        result.append(d)
    return result

def get_pending_schedules(course_id):
    """获取待上课的课表"""
    conn = get_db()
    rows = conn.execute('''
        SELECT * FROM course_schedules
        WHERE course_id = ? AND status = 'pending'
        ORDER BY session_no ASC
    ''', (course_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_schedule_by_id(schedule_id):
    conn = get_db()
    row = conn.execute('SELECT * FROM course_schedules WHERE id = ?', (schedule_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def update_schedule_status(schedule_id, status):
    conn = get_db()
    conn.execute('UPDATE course_schedules SET status = ? WHERE id = ?', (status, schedule_id))
    conn.commit()
    conn.close()

def delete_schedule(schedule_id):
    conn = get_db()
    conn.execute('DELETE FROM course_schedules WHERE id = ?', (schedule_id,))
    conn.commit()
    conn.close()

def import_schedules_from_csv(course_id, rows_data):
    """从CSV/文本导入课表，rows_data = [(date, time), ...]"""
    conn = get_db()
    session_no = get_next_session_no(course_id)
    for class_date, class_time in rows_data:
        conn.execute('''
            INSERT INTO course_schedules (course_id, session_no, class_date, class_time, status)
            VALUES (?, ?, ?, ?, 'pending')
        ''', (course_id, session_no, class_date, class_time or ''))
        session_no += 1
    conn.commit()
    conn.close()
    return len(rows_data)

# ============ 演示数据 ============

def seed_demo_data():
    conn = get_db()

    # 学管ID: lulu=2, xiaohao=3
    lulu_id = 2
    xiaohao_id = 3

    # 学生
    students_data = [
        ('程笑笑', 'AMC8', lulu_id),
        ('张小明', 'HOSA', lulu_id),
        ('李思远', 'Brainbee', lulu_id),
        ('王子涵', 'NEC', xiaohao_id),
        ('赵雨萱', 'AMC10', xiaohao_id),
        ('刘浩然', 'Physics Bowl', xiaohao_id),
        ('陈思琪', 'UKCHO', xiaohao_id),
        ('周子墨', 'BIO-USACN', lulu_id),
    ]
    student_ids = []
    for name, project, mid in students_data:
        cursor = conn.execute('INSERT INTO students (name, project, manager_id) VALUES (?, ?, ?)', (name, project, mid))
        student_ids.append(cursor.lastrowid)

    # 课程
    courses_data = [
        ('程笑笑-AMC8', '1v1', lulu_id, '沈佳妮', '2026-01-01', 20, [0]),
        ('张小明-HOSA', '1v1', lulu_id, '李老师', '2026-02-01', 15, [1]),
        ('NEC-DR-1队', 'team', xiaohao_id, '朱琦', '2026-01-15', 20, [3]),
        ('赵雨萱-AMC10', '1v1', xiaohao_id, '王老师', '2026-03-01', 30, [4]),
        ('Pre-AMC8 1期', 'class', xiaohao_id, '沈佳妮', '2026-01-10', 60, [3, 4, 5, 6]),
        ('周子墨-BIO', '1v1', lulu_id, '陈老师', '2026-04-01', 10, [7]),
    ]
    course_ids = []
    for name, ctype, mid, teacher, start, hours, sidx_list in courses_data:
        cursor = conn.execute(
            'INSERT INTO courses (name, course_type, manager_id, teacher, start_date, total_hours) VALUES (?, ?, ?, ?, ?, ?)',
            (name, ctype, mid, teacher, start, hours)
        )
        cid = cursor.lastrowid
        course_ids.append(cid)
        for sidx in sidx_list:
            conn.execute('INSERT OR IGNORE INTO course_students (course_id, student_id) VALUES (?, ?)', (cid, student_ids[sidx]))

    # 课堂记录 - 程笑笑AMC8（有填充的）
    records_data = [
        # course_id, student_id, date, time, teacher_att, student_att, hw_assigned, hw_status, hw_accuracy, feedback, note, follow_up
        (course_ids[0], student_ids[0], '2026-01-01', '08:00-10:00', '准时上课', '正常出勤', '2024年真题1-10题', '完成', '8/10=80%', '课堂进度正常，学生表现积极', '', ''),
        (course_ids[0], student_ids[0], '2026-01-08', '08:00-10:00', '准时上课', '迟到', '自己出题3道', '未做/未提交', '', '', '学生迟到15分钟', '已联系家长'),
        (course_ids[0], student_ids[0], '2026-01-15', '08:00-10:00', '临时调课', '缺勤', '网上题库5道', '做了但没做完', '', '', '', ''),
        (course_ids[0], student_ids[0], '2026-01-22', '08:00-10:00', '准时上课', '正常出勤', '5道真题', '完成', '4/5=80%', '作业正确率有进步', '', ''),
        (course_ids[0], student_ids[0], '2026-02-05', '08:00-10:00', '准时上课', '正常出勤', '2024年真题11-20题', '完成', '7/10=70%', '', '', ''),

        # NEC队（部分填写）
        (course_ids[2], student_ids[3], '2026-01-15', '14:00-16:00', '准时上课', '正常出勤', 'NEC练习题', '完成', '', '', '', ''),
        (course_ids[2], student_ids[3], '2026-01-22', '14:00-16:00', '准时上课', '正常出勤', '', '未做/未提交', '', '', '', ''),

        # Pre-AMC8 班课
        (course_ids[4], student_ids[3], '2026-01-10', '09:00-11:00', '准时上课', '正常出勤', 'AMC8基础题10道', '完成', '9/10=90%', '', '', ''),
        (course_ids[4], student_ids[4], '2026-01-10', '09:00-11:00', '', '迟到', 'AMC8基础题10道', '做了但没做完', '', '', '', ''),
        (course_ids[4], student_ids[5], '2026-01-10', '09:00-11:00', '', '正常出勤', 'AMC8基础题10道', '完成', '7/10=70%', '', '', ''),

        # 赵雨萱AMC10（只建了1条，模拟"不更新"场景）
        (course_ids[3], student_ids[4], '2026-03-01', '10:00-12:00', '准时上课', '正常出勤', 'AMC10真题5道', '完成', '3/5=60%', '', '', ''),

        # 周子墨BIO - 模拟"漏建表"场景：课程存在但没有任何记录
        # (不添加记录)
    ]

    for data in records_data:
        conn.execute('''
            INSERT INTO class_records (course_id, student_id, class_date, class_time,
                teacher_attendance, student_attendance, homework_assigned, homework_status,
                homework_accuracy, teacher_feedback, special_note, follow_up)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', data)

    conn.commit()
    conn.close()
    print("演示数据已插入")

def get_tomorrow_classes(manager_id=None):
    """获取明天要上的课（课表+学生信息），用于上课提醒"""
    conn = get_db()
    tomorrow = (datetime.now() + timedelta(hours=8) + timedelta(days=1)).strftime('%Y-%m-%d')
    if manager_id:
        rows = conn.execute('''
            SELECT cs.class_date, cs.class_time, cs.session_no,
                   c.name as course_name, c.course_type, c.teacher,
                   s.name as student_name, s.project as student_project,
                   u.display_name as manager_name
            FROM course_schedules cs
            JOIN courses c ON cs.course_id = c.id
            LEFT JOIN course_students cst ON cst.course_id = c.id
            LEFT JOIN students s ON cst.student_id = s.id
            LEFT JOIN users u ON c.manager_id = u.id
            WHERE c.manager_id = ? AND cs.class_date = ? AND cs.status = 'pending'
            ORDER BY cs.class_time ASC, c.name ASC
        ''', (manager_id, tomorrow)).fetchall()
    else:
        rows = conn.execute('''
            SELECT cs.class_date, cs.class_time, cs.session_no,
                   c.name as course_name, c.course_type, c.teacher,
                   s.name as student_name, s.project as student_project,
                   u.display_name as manager_name
            FROM course_schedules cs
            JOIN courses c ON cs.course_id = c.id
            LEFT JOIN course_students cst ON cst.course_id = c.id
            LEFT JOIN students s ON cst.student_id = s.id
            LEFT JOIN users u ON c.manager_id = u.id
            WHERE cs.class_date = ? AND cs.status = 'pending'
            ORDER BY cs.class_time ASC, c.name ASC
        ''', (tomorrow,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_class_detail_list(manager_id=None, keyword=None, start_date=None, end_date=None):
    """每节课一行明细，用于导出：项目、课程名称、上课时间、班级人数、消耗课时、导师、学管"""
    conn = get_db()
    where_parts = ["cr.teacher_attendance IS NOT NULL", "cr.teacher_attendance != ''"]
    params = []
    if manager_id:
        where_parts.append("c.manager_id = ?")
        params.append(manager_id)
    if keyword:
        where_parts.append("(c.teacher LIKE ? OR c.name LIKE ?)")
        params.append(f"%{keyword}%")
        params.append(f"%{keyword}%")
    if start_date:
        where_parts.append("cr.class_date >= ?")
        params.append(start_date)
    if end_date:
        where_parts.append("cr.class_date <= ?")
        params.append(end_date)
    where_sql = " AND ".join(where_parts)

    rows = conn.execute(f'''
        SELECT sub.course_name, sub.class_date, sub.class_time,
               sub.course_type, sub.teacher, sub.manager_name,
               sub.project, sub.single_hours,
               sub.student_count
        FROM (
            SELECT c.name as course_name, cr.class_date, cr.class_time,
                   c.course_type, c.teacher, u.display_name as manager_name,
                   COALESCE(st.project, '') as project,
                   CASE WHEN cr.class_time LIKE '%-%' THEN
                       CAST(
                         (CAST(substr(cr.class_time, instr(cr.class_time, '-')+1, 2) AS INTEGER) * 60
                          + CAST(substr(cr.class_time, instr(cr.class_time, '-')+4, 2) AS INTEGER)
                          - CAST(substr(cr.class_time, 1, 2) AS INTEGER) * 60
                          - CAST(substr(cr.class_time, 4, 2) AS INTEGER))
                       AS REAL) / 60.0
                   ELSE 1.0 END as single_hours,
                   ROW_NUMBER() OVER(PARTITION BY c.id, cr.class_date, cr.class_time ORDER BY cr.id) as rn,
                   cnt.stu_count as student_count
            FROM class_records cr
            JOIN courses c ON cr.course_id = c.id
            LEFT JOIN students st ON cr.student_id = st.id
            LEFT JOIN users u ON c.manager_id = u.id
            JOIN (
                SELECT course_id, class_date, class_time, COUNT(DISTINCT student_id) as stu_count
                FROM class_records
                WHERE student_id IS NOT NULL
                GROUP BY course_id, class_date, class_time
            ) cnt ON cnt.course_id = c.id AND cnt.class_date = cr.class_date AND cnt.class_time = cr.class_time
            WHERE {where_sql}
        ) sub
        WHERE sub.rn = 1
        ORDER BY sub.class_date DESC, sub.class_time DESC
    ''', params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# ============ 附件 ============

def add_attachment(filename, original_name, file_size, file_type, record_id=None, mistake_id=None):
    conn = get_db()
    conn.execute('''
        INSERT INTO attachments (filename, original_name, file_size, file_type, record_id, mistake_id)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (filename, original_name, file_size, file_type, record_id, mistake_id))
    conn.commit()
    att_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
    conn.close()
    return att_id

def get_attachments_by_record(record_id):
    conn = get_db()
    rows = conn.execute('SELECT * FROM attachments WHERE record_id = ? ORDER BY created_at', (record_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_attachments_by_mistake(mistake_id):
    conn = get_db()
    rows = conn.execute('SELECT * FROM attachments WHERE mistake_id = ? ORDER BY created_at', (mistake_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_attachment(id):
    conn = get_db()
    row = conn.execute('SELECT * FROM attachments WHERE id = ?', (id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def delete_attachment(id):
    conn = get_db()
    att = get_attachment(id)
    conn.execute('DELETE FROM attachments WHERE id = ?', (id,))
    conn.commit()
    conn.close()
    return att

# ============ 错题本 ============

def add_mistake(student_id, course_id, record_id, title, description, wrong_reason, correction_status='pending'):
    conn = get_db()
    cursor = conn.execute('''
        INSERT INTO mistakes (student_id, course_id, record_id, title, description, wrong_reason, correction_status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (student_id, course_id, record_id, title, description, wrong_reason, correction_status))
    conn.commit()
    mid = cursor.lastrowid
    conn.close()
    return mid

def get_mistakes(manager_id=None, student_id=None, course_id=None):
    """错题本：以课堂记录的mistake_note为主体，合并mistakes表的独立记录
    每条记录按上课日期展示，确保日期来自class_records.class_date"""
    conn = get_db()
    where_parts = ["1=1"]
    params = []
    if manager_id:
        where_parts.append("c.manager_id = ?")
        params.append(manager_id)
    if student_id:
        where_parts.append("cr2.student_id = ?")
        params.append(student_id)
    if course_id:
        where_parts.append("cr2.course_id = ?")
        params.append(course_id)
    where_sql = " AND ".join(where_parts)

    # 从课堂记录中提取所有有mistake_note的记录
    rows = conn.execute(f'''
        SELECT cr2.id as record_id, cr2.student_id, cr2.course_id,
               cr2.class_date, cr2.class_time, cr2.mistake_note as record_mistake_note,
               cr2.homework_accuracy, cr2.homework_status,
               s.name as student_name, s.project as student_project,
               c.name as course_name, u.display_name as manager_name
        FROM class_records cr2
        LEFT JOIN students s ON cr2.student_id = s.id
        LEFT JOIN courses c ON cr2.course_id = c.id
        LEFT JOIN users u ON c.manager_id = u.id
        WHERE cr2.mistake_note IS NOT NULL AND cr2.mistake_note != '' AND {where_sql}
        ORDER BY s.name, cr2.class_date DESC
    ''', params).fetchall()

    result = []
    seen_keys = set()
    for r in rows:
        r = dict(r)
        key = (r['student_id'], r['class_date'], r['record_mistake_note'])
        if key in seen_keys:
            continue
        seen_keys.add(key)
        # 加上该课堂记录的附件
        r['attachments'] = []
        r['record_attachments'] = [dict(a) for a in conn.execute(
            'SELECT * FROM attachments WHERE record_id = ? ORDER BY created_at', (r['record_id'],)
        ).fetchall()]
        # 加上该课堂记录关联的mistakes的附件
        mistake_rows = conn.execute(
            'SELECT id FROM mistakes WHERE record_id = ?', (r['record_id'],)
        ).fetchall()
        for m in mistake_rows:
            m_atts = conn.execute('SELECT * FROM attachments WHERE mistake_id = ? ORDER BY created_at', (m[0],)).fetchall()
            r['attachments'].extend([dict(a) for a in m_atts])
        result.append(r)

    # 再加上mistakes表中没有对应课堂记录mistake_note的独立条目（手动添加的）
    where_parts2 = ["1=1"]
    params2 = []
    if manager_id:
        where_parts2.append("c.manager_id = ?")
        params2.append(manager_id)
    if student_id:
        where_parts2.append("m.student_id = ?")
        params2.append(student_id)
    if course_id:
        where_parts2.append("m.course_id = ?")
        params2.append(course_id)
    where_sql2 = " AND ".join(where_parts2)

    standalone = conn.execute(f'''
        SELECT m.*, s.name as student_name, s.project as student_project,
               c.name as course_name, u.display_name as manager_name,
               cr.class_date, cr.class_time, cr.mistake_note as record_mistake_note,
               cr.homework_accuracy, cr.homework_status
        FROM mistakes m
        LEFT JOIN students s ON m.student_id = s.id
        LEFT JOIN courses c ON m.course_id = c.id
        LEFT JOIN users u ON c.manager_id = u.id
        LEFT JOIN class_records cr ON m.record_id = cr.id
        WHERE (cr.mistake_note IS NULL OR cr.mistake_note = '') AND {where_sql2}
        ORDER BY s.name, COALESCE(cr.class_date, m.created_at) DESC
    ''', params2).fetchall()

    for r in standalone:
        r = dict(r)
        r['record_id'] = r.get('record_id') or r.get('id')
        r['attachments'] = [dict(a) for a in conn.execute(
            'SELECT * FROM attachments WHERE mistake_id = ? ORDER BY created_at', (r['id'],)
        ).fetchall()]
        r['record_attachments'] = []
        if r.get('record_id'):
            r['record_attachments'] = [dict(a) for a in conn.execute(
                'SELECT * FROM attachments WHERE record_id = ? ORDER BY created_at', (r['record_id'],)
            ).fetchall()]
        result.append(r)

    # 按学生名+日期排序
    result.sort(key=lambda x: (x.get('student_name', ''), x.get('class_date', '') or ''), reverse=False)
    # 学生名正序，日期倒序
    from itertools import groupby
    final = []
    for name, group in groupby(result, key=lambda x: x.get('student_name', '')):
        items = list(group)
        items.sort(key=lambda x: x.get('class_date', '') or '', reverse=True)
        final.extend(items)

    conn.close()
    return final

def get_mistake(id):
    conn = get_db()
    row = conn.execute('''
        SELECT m.*, s.name as student_name, c.name as course_name
        FROM mistakes m
        LEFT JOIN students s ON m.student_id = s.id
        LEFT JOIN courses c ON m.course_id = c.id
        WHERE m.id = ?
    ''', (id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def update_mistake(id, title=None, description=None, wrong_reason=None, correction_status=None):
    conn = get_db()
    if title is not None:
        conn.execute('UPDATE mistakes SET title = ? WHERE id = ?', (title, id))
    if description is not None:
        conn.execute('UPDATE mistakes SET description = ? WHERE id = ?', (description, id))
    if wrong_reason is not None:
        conn.execute('UPDATE mistakes SET wrong_reason = ? WHERE id = ?', (wrong_reason, id))
    if correction_status:
        conn.execute('UPDATE mistakes SET correction_status = ? WHERE id = ?', (correction_status, id))
    conn.commit()
    conn.close()

def delete_mistake(id):
    conn = get_db()
    atts = conn.execute('SELECT * FROM attachments WHERE mistake_id = ?', (id,)).fetchall()
    conn.execute('DELETE FROM mistakes WHERE id = ?', (id,))
    conn.commit()
    conn.close()
    return [dict(a) for a in atts]
