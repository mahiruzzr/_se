"""國立金門大學校務系統（示範專案）— Flask + SQLite

功能：三角色登入（管理員／教師／學生）、學生與教師管理、課程管理、
網路選課（學分上限與時間衝突檢查）、成績登錄與 GPA 成績單、課表、請假審核、
公告發布、校務統計與 CSV 匯出。

啟動：python app.py  →  http://127.0.0.1:5000
示範帳號見 README.md（不用於正式系統）。
"""
from __future__ import annotations

import csv
import io
from functools import wraps
from pathlib import Path

from flask import (
    Flask, Response, flash, g, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from db import DEPT_NAMES, DEPARTMENTS, get_conn, init_db

BASE_DIR = Path(__file__).resolve().parent
app = Flask(__name__)
app.secret_key = "nqu-demo-secret-change-in-production"
app.config["JSON_AS_ASCII"] = False

CURRENT_SEMESTER = "114-1"
MAX_CREDITS = 25
WEEKDAYS = {1: "星期一", 2: "星期二", 3: "星期三", 4: "星期四", 5: "星期五"}
DEPT_TO_COLLEGE = {d: c for c, d in DEPARTMENTS}


# ---------------------------------------------------------------- helpers
def db():
    if "db" not in g:
        g.db = get_conn()
    return g.db


@app.teardown_appcontext
def close_db(exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("請先登入系統。", "warning")
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper


def role_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                flash("請先登入系統。", "warning")
                return redirect(url_for("login"))
            if user["role"] not in roles:
                flash("權限不足：此頁面僅限指定角色使用。", "danger")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)
        return wrapper
    return deco


def grade_point(score):
    if score is None:
        return None
    for bound, gp, letter in [(90, 4.3, "A+"), (85, 4.0, "A"), (80, 3.7, "A-"),
                              (77, 3.3, "B+"), (73, 3.0, "B"), (70, 2.7, "B-"),
                              (67, 2.3, "C+"), (63, 2.0, "C"), (60, 1.7, "C-")]:
        if score >= bound:
            return gp, letter
    return 0.0, "F"


def transcript_data(student_id):
    rows = db().execute(
        """SELECT e.id AS eid, e.score, c.* , t.name AS teacher_name
           FROM enrollments e JOIN courses c ON c.id=e.course_id
           LEFT JOIN teachers t ON t.id=c.teacher_id
           WHERE e.student_id=? ORDER BY c.semester, c.weekday, c.period""",
        (student_id,),
    ).fetchall()
    total_credits = sum(r["credits"] for r in rows)
    earned = sum(r["credits"] for r in rows if r["score"] is not None and r["score"] >= 60)
    scored = [(r["credits"], grade_point(r["score"])[0]) for r in rows if r["score"] is not None]
    gpa = round(sum(c * p for c, p in scored) / sum(c for c, _ in scored), 2) if scored else None
    avg = round(sum(r["score"] for r in rows if r["score"] is not None) /
                max(1, sum(1 for r in rows if r["score"] is not None)), 1) if scored else None
    return rows, {"credits": total_credits, "earned": earned, "gpa": gpa, "avg": avg}


def enrolled_count(course_id):
    return db().execute("SELECT COUNT(*) c FROM enrollments WHERE course_id=?",
                        (course_id,)).fetchone()["c"]


def csv_response(filename, headers, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    w.writerows(rows)
    return Response("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


# ---------------------------------------------------------------- auth
@app.route("/")
def index():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            session["display_name"] = user["display_name"]
            flash(f"歡迎回來，{user['display_name']}！", "success")
            nxt = request.args.get("next") or request.form.get("next") or ""
            if nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(url_for("dashboard"))
        flash("帳號或密碼錯誤，請重新輸入。", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("已登出系統。", "success")
    return redirect(url_for("login"))


@app.route("/health")
def health():
    return {"status": "ok", "service": "nqu-school-system"}


# ---------------------------------------------------------------- dashboard
@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    conn = db()
    stats = {
        "students": conn.execute("SELECT COUNT(*) c FROM students").fetchone()["c"],
        "teachers": conn.execute("SELECT COUNT(*) c FROM teachers").fetchone()["c"],
        "courses": conn.execute("SELECT COUNT(*) c FROM courses WHERE semester=?", (CURRENT_SEMESTER,)).fetchone()["c"],
        "enrollments": conn.execute("SELECT COUNT(*) c FROM enrollments").fetchone()["c"],
        "pending_leaves": conn.execute("SELECT COUNT(*) c FROM leave_requests WHERE status='待審核'").fetchone()["c"],
        "announcements": conn.execute("SELECT COUNT(*) c FROM announcements").fetchone()["c"],
    }
    announcements = conn.execute(
        "SELECT * FROM announcements ORDER BY pinned DESC, id DESC LIMIT 5").fetchall()
    extra = {}
    if user["role"] == "student":
        rows, summary = transcript_data(user["ref_id"])
        extra = {"my_rows": rows[:6], "summary": summary}
    elif user["role"] == "teacher":
        extra["my_courses"] = conn.execute(
            """SELECT c.*, (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS ec
               FROM courses c WHERE c.teacher_id=? ORDER BY c.weekday, c.period""",
            (user["ref_id"],)).fetchall()
    return render_template("dashboard.html", user=user, stats=stats,
                           announcements=announcements, **extra)


# ---------------------------------------------------------------- students (admin)
@app.route("/students")
@role_required("admin", "teacher")
def students_list():
    q = request.args.get("q", "").strip()
    dept = request.args.get("dept", "").strip()
    sql = "SELECT * FROM students WHERE 1=1"
    params = []
    if q:
        sql += " AND (name LIKE ? OR student_no LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if dept:
        sql += " AND dept=?"
        params.append(dept)
    sql += " ORDER BY student_no"
    rows = db().execute(sql, params).fetchall()
    return render_template("students.html", rows=rows, q=q, dept=dept, depts=DEPT_NAMES)


@app.route("/students/new", methods=["GET", "POST"])
@role_required("admin")
def student_create():
    if request.method == "POST":
        f = request.form
        dept = f.get("dept", "")
        try:
            cur = db().execute(
                "INSERT INTO students(student_no,name,dept,college,grade,class_name,advisor,email,phone,enrollment_year)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f.get("student_no", "").strip(), f.get("name", "").strip(), dept,
                 DEPT_TO_COLLEGE.get(dept, ""), int(f.get("grade") or 1), f.get("class_name", ""),
                 f.get("advisor", ""), f.get("email", ""), f.get("phone", ""),
                 int(f.get("enrollment_year") or 114)))
            sid = cur.lastrowid
            db().execute(
                "INSERT INTO users(username,password_hash,role,ref_id,display_name) VALUES (?,?,?,?,?)",
                (f.get("student_no", "").strip(), generate_password_hash("student123"),
                 "student", sid, f.get("name", "").strip()))
            db().commit()
            flash(f"已新增學生 {f.get('name')}（預設密碼 student123）。", "success")
            return redirect(url_for("students_list"))
        except Exception as e:
            db().rollback()
            flash(f"新增失敗：{e}", "danger")
    return render_template("student_form.html", student=None, depts=DEPT_NAMES)


@app.route("/students/<int:sid>/edit", methods=["GET", "POST"])
@role_required("admin")
def student_edit(sid):
    conn = db()
    student = conn.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
    if not student:
        flash("找不到該學生。", "danger")
        return redirect(url_for("students_list"))
    if request.method == "POST":
        f = request.form
        dept = f.get("dept", "")
        try:
            conn.execute(
                "UPDATE students SET student_no=?,name=?,dept=?,college=?,grade=?,class_name=?,advisor=?,email=?,phone=?,status=?,enrollment_year=? WHERE id=?",
                (f.get("student_no", "").strip(), f.get("name", "").strip(), dept,
                 DEPT_TO_COLLEGE.get(dept, ""), int(f.get("grade") or 1), f.get("class_name", ""),
                 f.get("advisor", ""), f.get("email", ""), f.get("phone", ""),
                 f.get("status", "在學"), int(f.get("enrollment_year") or 114), sid))
            conn.execute("UPDATE users SET username=?, display_name=? WHERE role='student' AND ref_id=?",
                         (f.get("student_no", "").strip(), f.get("name", "").strip(), sid))
            conn.commit()
            flash("學生資料已更新。", "success")
            return redirect(url_for("students_list"))
        except Exception as e:
            conn.rollback()
            flash(f"更新失敗：{e}", "danger")
    return render_template("student_form.html", student=student, depts=DEPT_NAMES)


@app.route("/students/<int:sid>/delete", methods=["POST"])
@role_required("admin")
def student_delete(sid):
    conn = db()
    conn.execute("DELETE FROM users WHERE role='student' AND ref_id=?", (sid,))
    conn.execute("DELETE FROM students WHERE id=?", (sid,))
    conn.commit()
    flash("學生資料已刪除。", "success")
    return redirect(url_for("students_list"))


# ---------------------------------------------------------------- teachers (admin)
@app.route("/teachers")
@role_required("admin")
def teachers_list():
    rows = db().execute("SELECT * FROM teachers ORDER BY teacher_no").fetchall()
    return render_template("teachers.html", rows=rows)


@app.route("/teachers/new", methods=["GET", "POST"])
@role_required("admin")
def teacher_create():
    if request.method == "POST":
        f = request.form
        dept = f.get("dept", "")
        try:
            cur = db().execute(
                "INSERT INTO teachers(teacher_no,name,dept,college,title,email,phone) VALUES (?,?,?,?,?,?,?)",
                (f.get("teacher_no", "").strip(), f.get("name", "").strip(), dept,
                 DEPT_TO_COLLEGE.get(dept, ""), f.get("title", "講師"), f.get("email", ""), f.get("phone", "")))
            db().execute(
                "INSERT INTO users(username,password_hash,role,ref_id,display_name) VALUES (?,?,?,?,?)",
                (f.get("teacher_no", "").strip().lower(), generate_password_hash("teacher123"),
                 "teacher", cur.lastrowid, f.get("name", "").strip()))
            db().commit()
            flash("教師已新增（預設密碼 teacher123，登入帳號為教師編號小寫）。", "success")
            return redirect(url_for("teachers_list"))
        except Exception as e:
            db().rollback()
            flash(f"新增失敗：{e}", "danger")
    return render_template("teacher_form.html", teacher=None, depts=DEPT_NAMES)


@app.route("/teachers/<int:tid>/delete", methods=["POST"])
@role_required("admin")
def teacher_delete(tid):
    conn = db()
    conn.execute("UPDATE courses SET teacher_id=NULL WHERE teacher_id=?", (tid,))
    conn.execute("DELETE FROM users WHERE role='teacher' AND ref_id=?", (tid,))
    conn.execute("DELETE FROM teachers WHERE id=?", (tid,))
    conn.commit()
    flash("教師資料已刪除，其課程將顯示為未指派教師。", "success")
    return redirect(url_for("teachers_list"))


# ---------------------------------------------------------------- courses
@app.route("/courses")
@login_required
def courses_list():
    q = request.args.get("q", "").strip()
    dept = request.args.get("dept", "").strip()
    sem = request.args.get("semester", CURRENT_SEMESTER).strip()
    sql = """SELECT c.*, t.name AS teacher_name,
             (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS ec
             FROM courses c LEFT JOIN teachers t ON t.id=c.teacher_id WHERE 1=1"""
    params = []
    if q:
        sql += " AND (c.name LIKE ? OR c.code LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if dept:
        sql += " AND c.dept=?"
        params.append(dept)
    if sem:
        sql += " AND c.semester=?"
        params.append(sem)
    sql += " ORDER BY c.weekday, c.period, c.code"
    rows = db().execute(sql, params).fetchall()
    user = current_user()
    my_ids = set()
    if user["role"] == "student":
        my_ids = {r["course_id"] for r in db().execute(
            "SELECT course_id FROM enrollments WHERE student_id=?", (user["ref_id"],)).fetchall()}
    return render_template("courses.html", rows=rows, q=q, dept=dept, semester=sem,
                           depts=DEPT_NAMES, my_ids=my_ids, weekdays=WEEKDAYS)


@app.route("/courses/<int:cid>")
@login_required
def course_detail(cid):
    conn = db()
    course = conn.execute(
        "SELECT c.*, t.name AS teacher_name FROM courses c LEFT JOIN teachers t ON t.id=c.teacher_id WHERE c.id=?",
        (cid,)).fetchone()
    if not course:
        flash("找不到該課程。", "danger")
        return redirect(url_for("courses_list"))
    roster = conn.execute(
        """SELECT s.*, e.score FROM enrollments e JOIN students s ON s.id=e.student_id
           WHERE e.course_id=? ORDER BY s.student_no""", (cid,)).fetchall()
    return render_template("course_detail.html", course=course, roster=roster,
                           weekdays=WEEKDAYS, grade_point=grade_point)


@app.route("/courses/new", methods=["GET", "POST"])
@role_required("admin")
def course_create():
    teachers = db().execute("SELECT * FROM teachers ORDER BY name").fetchall()
    if request.method == "POST":
        f = request.form
        dept = f.get("dept", "")
        try:
            db().execute(
                "INSERT INTO courses(code,name,dept,college,teacher_id,credits,hours,weekday,period,period_end,semester,capacity,classroom,course_type,description)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f.get("code", "").strip(), f.get("name", "").strip(), dept, DEPT_TO_COLLEGE.get(dept, ""),
                 int(f["teacher_id"]) if f.get("teacher_id") else None,
                 int(f.get("credits") or 2), int(f.get("hours") or 2),
                 int(f.get("weekday") or 1), int(f.get("period") or 1), int(f.get("period_end") or 2),
                 f.get("semester", CURRENT_SEMESTER), int(f.get("capacity") or 50),
                 f.get("classroom", ""), f.get("course_type", "必修"), f.get("description", "")))
            db().commit()
            flash("課程已新增。", "success")
            return redirect(url_for("courses_list"))
        except Exception as e:
            db().rollback()
            flash(f"新增失敗：{e}", "danger")
    return render_template("course_form.html", course=None, teachers=teachers, depts=DEPT_NAMES)


@app.route("/courses/<int:cid>/edit", methods=["GET", "POST"])
@role_required("admin")
def course_edit(cid):
    conn = db()
    course = conn.execute("SELECT * FROM courses WHERE id=?", (cid,)).fetchone()
    teachers = conn.execute("SELECT * FROM teachers ORDER BY name").fetchall()
    if not course:
        flash("找不到該課程。", "danger")
        return redirect(url_for("courses_list"))
    if request.method == "POST":
        f = request.form
        dept = f.get("dept", "")
        conn.execute(
            "UPDATE courses SET code=?,name=?,dept=?,college=?,teacher_id=?,credits=?,hours=?,weekday=?,period=?,period_end=?,semester=?,capacity=?,classroom=?,course_type=?,description=? WHERE id=?",
            (f.get("code", "").strip(), f.get("name", "").strip(), dept, DEPT_TO_COLLEGE.get(dept, ""),
             int(f["teacher_id"]) if f.get("teacher_id") else None,
             int(f.get("credits") or 2), int(f.get("hours") or 2),
             int(f.get("weekday") or 1), int(f.get("period") or 1), int(f.get("period_end") or 2),
             f.get("semester", CURRENT_SEMESTER), int(f.get("capacity") or 50),
             f.get("classroom", ""), f.get("course_type", "必修"), f.get("description", ""), cid))
        conn.commit()
        flash("課程已更新。", "success")
        return redirect(url_for("course_detail", cid=cid))
    return render_template("course_form.html", course=course, teachers=teachers, depts=DEPT_NAMES)


@app.route("/courses/<int:cid>/delete", methods=["POST"])
@role_required("admin")
def course_delete(cid):
    db().execute("DELETE FROM courses WHERE id=?", (cid,))
    db().commit()
    flash("課程已刪除，相關選課紀錄一併移除。", "success")
    return redirect(url_for("courses_list"))


# ---------------------------------------------------------------- enrollment (student)
@app.route("/enroll", methods=["GET", "POST"])
@role_required("student")
def enroll():
    user = current_user()
    sid = user["ref_id"]
    conn = db()
    if request.method == "POST":
        cid = request.form.get("course_id", type=int)
        course = conn.execute("SELECT * FROM courses WHERE id=?", (cid,)).fetchone()
        if not course:
            flash("找不到該課程。", "danger")
            return redirect(url_for("enroll"))
        if conn.execute("SELECT 1 FROM enrollments WHERE student_id=? AND course_id=?",
                        (sid, cid)).fetchone():
            flash("您已選修此課程。", "warning")
            return redirect(url_for("enroll"))
        # 學分上限
        cur_credits = conn.execute(
            """SELECT COALESCE(SUM(c.credits),0) s FROM enrollments e JOIN courses c ON c.id=e.course_id
               WHERE e.student_id=? AND c.semester=?""", (sid, course["semester"])).fetchone()["s"]
        if cur_credits + course["credits"] > MAX_CREDITS:
            flash(f"超過學分上限（{MAX_CREDITS} 學分）：目前 {cur_credits} 學分，加選後將達 {cur_credits + course['credits']} 學分。", "danger")
            return redirect(url_for("enroll"))
        # 人數上限
        if enrolled_count(cid) >= course["capacity"]:
            flash("此課程已額滿。", "danger")
            return redirect(url_for("enroll"))
        # 時間衝突
        clash = conn.execute(
            """SELECT c.* FROM enrollments e JOIN courses c ON c.id=e.course_id
               WHERE e.student_id=? AND c.weekday=? AND NOT (c.period_end < ? OR c.period > ?)""",
            (sid, course["weekday"], course["period"], course["period_end"])).fetchone()
        if clash:
            flash(f"時間衝突：與「{clash['name']}」({WEEKDAYS.get(clash['weekday'])} 第{clash['period']}–{clash['period_end']}節) 重疊。", "danger")
            return redirect(url_for("enroll"))
        conn.execute("INSERT INTO enrollments(student_id,course_id) VALUES (?,?)", (sid, cid))
        conn.commit()
        flash(f"已成功選修「{course['name']}」。", "success")
        return redirect(url_for("enroll"))
    q = request.args.get("q", "").strip()
    dept = request.args.get("dept", "").strip()
    sql = """SELECT c.*, t.name AS teacher_name,
             (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS ec
             FROM courses c LEFT JOIN teachers t ON t.id=c.teacher_id WHERE c.semester=?"""
    params = [CURRENT_SEMESTER]
    if q:
        sql += " AND (c.name LIKE ? OR c.code LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if dept:
        sql += " AND c.dept=?"
        params.append(dept)
    sql += " ORDER BY c.weekday, c.period"
    rows = db().execute(sql, params).fetchall()
    my = db().execute(
        """SELECT e.course_id, c.credits FROM enrollments e JOIN courses c ON c.id=e.course_id
           WHERE e.student_id=? AND c.semester=?""", (sid, CURRENT_SEMESTER)).fetchall()
    my_ids = {r["course_id"] for r in my}
    return render_template("enroll.html", rows=rows, q=q, dept=dept, depts=DEPT_NAMES,
                           my_ids=my_ids, my_credits=sum(r["credits"] for r in my),
                           max_credits=MAX_CREDITS, weekdays=WEEKDAYS)


@app.route("/enroll/drop", methods=["POST"])
@role_required("student")
def enroll_drop():
    user = current_user()
    cid = request.form.get("course_id", type=int)
    row = db().execute("SELECT * FROM enrollments WHERE student_id=? AND course_id=?",
                       (user["ref_id"], cid)).fetchone()
    if row:
        if row["score"] is not None:
            flash("此課程已有成績，無法自行退選，請洽教務處。", "danger")
        else:
            db().execute("DELETE FROM enrollments WHERE student_id=? AND course_id=?",
                         (user["ref_id"], cid))
            db().commit()
            flash("已退選該課程。", "success")
    return redirect(request.form.get("next") or url_for("enroll"))


# ---------------------------------------------------------------- timetable + transcript
@app.route("/timetable")
@role_required("student")
def timetable():
    user = current_user()
    rows = db().execute(
        """SELECT c.* FROM enrollments e JOIN courses c ON c.id=e.course_id
           WHERE e.student_id=? AND c.semester=? ORDER BY c.weekday, c.period""",
        (user["ref_id"], CURRENT_SEMESTER)).fetchall()
    grid = {(r["weekday"], p): r for r in rows for p in range(r["period"], r["period_end"] + 1)}
    return render_template("timetable.html", grid=grid, weekdays=WEEKDAYS)


@app.route("/transcript")
@login_required
def transcript():
    user = current_user()
    sid_param = request.args.get("student_id", type=int)
    conn = db()
    if user["role"] == "student":
        sid = user["ref_id"]
    elif sid_param:
        sid = sid_param
    else:
        flash("請由學生清單或成績頁面選擇學生查看成績單。", "warning")
        return redirect(url_for("students_list") if user["role"] == "admin" else url_for("dashboard"))
    student = conn.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
    if not student:
        flash("找不到該學生。", "danger")
        return redirect(url_for("dashboard"))
    rows, summary = transcript_data(sid)
    return render_template("transcript.html", student=student, rows=rows, summary=summary,
                           grade_point=grade_point, weekdays=WEEKDAYS)


# ---------------------------------------------------------------- grades (teacher)
@app.route("/grades")
@role_required("teacher", "admin")
def grades_input():
    user = current_user()
    conn = db()
    if user["role"] == "teacher":
        courses = conn.execute(
            """SELECT c.*, (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS ec
               FROM courses c WHERE c.teacher_id=? ORDER BY c.weekday, c.period""",
            (user["ref_id"],)).fetchall()
    else:
        courses = conn.execute(
            """SELECT c.*, (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS ec
               FROM courses c ORDER BY c.weekday, c.period""").fetchall()
    cid = request.args.get("course_id", type=int)
    selected = None
    roster = []
    if cid:
        selected = next((c for c in courses if c["id"] == cid), None)
        if selected:
            roster = conn.execute(
                """SELECT s.*, e.id AS eid, e.score FROM enrollments e JOIN students s ON s.id=e.student_id
                   WHERE e.course_id=? ORDER BY s.student_no""", (cid,)).fetchall()
    return render_template("grades_input.html", courses=courses, selected=selected, roster=roster)


@app.route("/grades/update/<int:eid>", methods=["POST"])
@role_required("teacher", "admin")
def grades_update(eid):
    user = current_user()
    conn = db()
    enr = conn.execute(
        """SELECT e.*, c.teacher_id AS tid, c.name AS cname FROM enrollments e
           JOIN courses c ON c.id=e.course_id WHERE e.id=?""", (eid,)).fetchone()
    if not enr:
        flash("找不到選課紀錄。", "danger")
        return redirect(url_for("grades_input"))
    if user["role"] == "teacher" and enr["tid"] != user["ref_id"]:
        flash("權限不足：只能登錄自己課程的成績。", "danger")
        return redirect(url_for("grades_input"))
    raw = request.form.get("score", "").strip()
    try:
        score = float(raw) if raw != "" else None
        if score is not None and not (0 <= score <= 100):
            raise ValueError("成績需介於 0–100 之間")
    except ValueError as e:
        flash(f"成績輸入錯誤：{e}", "danger")
        return redirect(url_for("grades_input", course_id=enr["course_id"]))
    conn.execute("UPDATE enrollments SET score=? WHERE id=?", (score, eid))
    conn.commit()
    flash(f"「{enr['cname']}」成績已更新為 {score if score is not None else '未登錄'}。", "success")
    return redirect(url_for("grades_input", course_id=enr["course_id"]))


# ---------------------------------------------------------------- leave
@app.route("/leave", methods=["GET", "POST"])
@login_required
def leave():
    user = current_user()
    conn = db()
    if request.method == "POST":
        if user["role"] != "student":
            flash("僅學生可申請請假。", "danger")
            return redirect(url_for("leave"))
        f = request.form
        if not f.get("start_date") or not f.get("end_date"):
            flash("請填寫請假起訖日期。", "danger")
            return redirect(url_for("leave"))
        conn.execute(
            "INSERT INTO leave_requests(student_id,leave_type,start_date,end_date,reason) VALUES (?,?,?,?,?)",
            (user["ref_id"], f.get("leave_type", "事假"), f.get("start_date"), f.get("end_date"), f.get("reason", "")))
        conn.commit()
        flash("請假申請已送出，等待審核。", "success")
        return redirect(url_for("leave"))
    if user["role"] == "student":
        rows = conn.execute(
            "SELECT * FROM leave_requests WHERE student_id=? ORDER BY created_at DESC",
            (user["ref_id"],)).fetchall()
    else:
        rows = conn.execute(
            """SELECT l.*, s.name AS student_name, s.student_no, s.dept
               FROM leave_requests l JOIN students s ON s.id=l.student_id ORDER BY l.created_at DESC""").fetchall()
    return render_template("leave.html", rows=rows, user=user)


@app.route("/leave/<int:lid>/review", methods=["POST"])
@role_required("teacher", "admin")
def leave_review(lid):
    user = current_user()
    action = request.form.get("action")
    status = "已准假" if action == "approve" else "已駁回" if action == "reject" else None
    if not status:
        return redirect(url_for("leave"))
    db().execute("UPDATE leave_requests SET status=?, reviewed_by=? WHERE id=?",
                 (status, user["display_name"], lid))
    db().commit()
    flash(f"請假申請已{status}。", "success")
    return redirect(url_for("leave"))


# ---------------------------------------------------------------- announcements
@app.route("/announcements", methods=["GET", "POST"])
@login_required
def announcements():
    user = current_user()
    conn = db()
    if request.method == "POST":
        if user["role"] != "admin":
            flash("僅管理員可發布公告。", "danger")
            return redirect(url_for("announcements"))
        f = request.form
        conn.execute(
            "INSERT INTO announcements(title,content,author,pinned) VALUES (?,?,?,?)",
            (f.get("title", "").strip(), f.get("content", "").strip(),
             f.get("author", "教務處") or "教務處", 1 if f.get("pinned") else 0))
        conn.commit()
        flash("公告已發布。", "success")
        return redirect(url_for("announcements"))
    rows = conn.execute("SELECT * FROM announcements ORDER BY pinned DESC, id DESC").fetchall()
    return render_template("announcements.html", rows=rows, user=user)


@app.route("/announcements/<int:aid>/delete", methods=["POST"])
@role_required("admin")
def announcement_delete(aid):
    db().execute("DELETE FROM announcements WHERE id=?", (aid,))
    db().commit()
    flash("公告已刪除。", "success")
    return redirect(url_for("announcements"))


# ---------------------------------------------------------------- statistics + export
@app.route("/statistics")
@role_required("admin", "teacher")
def statistics():
    conn = db()
    dept_rows = conn.execute(
        """SELECT c.dept, COUNT(DISTINCT c.id) AS course_n, COUNT(e.id) AS enroll_n
           FROM courses c LEFT JOIN enrollments e ON e.course_id=c.id GROUP BY c.dept ORDER BY enroll_n DESC""").fetchall()
    score_rows = conn.execute(
        "SELECT score FROM enrollments WHERE score IS NOT NULL").fetchall()
    buckets = {"A (90+)": 0, "B (80-89)": 0, "C (70-79)": 0, "D (60-69)": 0, "F (<60)": 0}
    for r in score_rows:
        s = r["score"]
        if s >= 90: buckets["A (90+)"] += 1
        elif s >= 80: buckets["B (80-89)"] += 1
        elif s >= 70: buckets["C (70-79)"] += 1
        elif s >= 60: buckets["D (60-69)"] += 1
        else: buckets["F (<60)"] += 1
    max_enroll = max([r["enroll_n"] for r in dept_rows], default=1) or 1
    max_bucket = max(buckets.values(), default=1) or 1
    college_rows = conn.execute(
        "SELECT college, COUNT(*) c FROM students GROUP BY college ORDER BY c DESC").fetchall()
    return render_template("statistics.html", dept_rows=dept_rows, buckets=buckets,
                           college_rows=college_rows, max_enroll=max_enroll, max_bucket=max_bucket)


@app.route("/export/students.csv")
@role_required("admin")
def export_students():
    rows = db().execute("SELECT student_no,name,dept,college,grade,class_name,email,phone,status FROM students ORDER BY student_no").fetchall()
    return csv_response("students.csv", ["學號", "姓名", "學系", "學院", "年級", "班級", "Email", "電話", "狀態"],
                        [[r[k] for k in r.keys()] for r in rows])


@app.route("/export/courses.csv")
@role_required("admin")
def export_courses():
    rows = db().execute(
        """SELECT c.code,c.name,c.dept,c.college,t.name,c.credits,c.weekday,c.period,c.period_end,c.semester,c.capacity,c.classroom,c.course_type
           FROM courses c LEFT JOIN teachers t ON t.id=c.teacher_id ORDER BY c.code""").fetchall()
    return csv_response("courses.csv", ["課號", "課程名稱", "開課學系", "學院", "教師", "學分", "星期", "節次起", "節次迄", "學期", "容量", "教室", "性質"],
                        [[r[k] for k in r.keys()] for r in rows])


@app.route("/export/grades.csv")
@role_required("admin", "teacher")
def export_grades():
    user = current_user()
    if user["role"] == "teacher":
        rows = db().execute(
            """SELECT s.student_no,s.name,c.code,c.name AS course_name,e.score
               FROM enrollments e JOIN students s ON s.id=e.student_id JOIN courses c ON c.id=e.course_id
               WHERE c.teacher_id=? ORDER BY c.code,s.student_no""", (user["ref_id"],)).fetchall()
    else:
        rows = db().execute(
            """SELECT s.student_no,s.name,c.code,c.name AS course_name,e.score
               FROM enrollments e JOIN students s ON s.id=e.student_id JOIN courses c ON c.id=e.course_id
               ORDER BY c.code,s.student_no""").fetchall()
    return csv_response("grades.csv", ["學號", "學生姓名", "課號", "課程名稱", "成績"],
                        [[r[k] for k in r.keys()] for r in rows])


# ---------------------------------------------------------------- errors
@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404


if __name__ == "__main__":
    init_db()
    print("=" * 60)
    print(" 國立金門大學校務系統（示範）啟動中 → http://127.0.0.1:5000")
    print(" 管理員 admin / admin123 ｜ 教師 t001 / teacher123 ｜ 學生 1120001 / student123")
    print("=" * 60)
    app.run(host="127.0.0.1", port=5000, debug=True)
