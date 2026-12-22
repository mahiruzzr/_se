"""資料庫初始化與示範資料種子（SQLite）。

設計原則：
- 首次啟動自動建表並灌入接近真實規模的示範資料（金門大學各學院學系）。
- 所有帳號密碼經 werkzeug 雜湊後存入 users 表，含管理員／教師／學生三種角色。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from werkzeug.security import generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "school.db"

DEPARTMENTS = [
    ("工程學院", "資訊工程學系"),
    ("工程學院", "電機工程學系"),
    ("工程學院", "機械與航太工程學系"),
    ("工程學院", "土木與礦冶工程學系"),
    ("管理學院", "企業管理學系"),
    ("管理學院", "國際暨大陸事務學系"),
    ("管理學院", "觀光管理學系"),
    ("人文社會學院", "中國文學系"),
    ("人文社會學院", "英文學系"),
    ("人文社會學院", "歷史與博物館學系"),
    ("人文社會學院", "華語文學系"),
    ("自然科學院", "應用數學系"),
    ("自然科學院", "自然科學系"),
    ("健康護理學院", "護理學系"),
    ("健康護理學院", "長期照護與管理學系"),
    ("教育學院", "教育學系"),
    ("教育學院", "幼兒教育學系"),
]
DEPT_NAMES = sorted({d for _, d in DEPARTMENTS})


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin','teacher','student')),
    ref_id INTEGER,
    display_name TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_no TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    dept TEXT NOT NULL,
    college TEXT NOT NULL DEFAULT '',
    grade INTEGER NOT NULL DEFAULT 1,
    class_name TEXT NOT NULL DEFAULT '',
    advisor TEXT DEFAULT '',
    email TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT '在學',
    enrollment_year INTEGER NOT NULL DEFAULT 114
);
CREATE TABLE IF NOT EXISTS teachers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_no TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    dept TEXT NOT NULL,
    college TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '講師',
    email TEXT DEFAULT '',
    phone TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    dept TEXT NOT NULL,
    college TEXT NOT NULL DEFAULT '',
    teacher_id INTEGER REFERENCES teachers(id),
    credits INTEGER NOT NULL DEFAULT 2,
    hours INTEGER NOT NULL DEFAULT 2,
    weekday INTEGER NOT NULL DEFAULT 1,
    period INTEGER NOT NULL DEFAULT 1,
    period_end INTEGER NOT NULL DEFAULT 2,
    semester TEXT NOT NULL DEFAULT '114-1',
    capacity INTEGER NOT NULL DEFAULT 50,
    classroom TEXT DEFAULT '',
    course_type TEXT NOT NULL DEFAULT '必修',
    description TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS enrollments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    score REAL,
    enrolled_at TEXT DEFAULT (datetime('now','localtime')),
    UNIQUE(student_id, course_id)
);
CREATE TABLE IF NOT EXISTS announcements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    author TEXT DEFAULT '教務處',
    pinned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS leave_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    leave_type TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    reason TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT '待審核',
    reviewed_by TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
"""


def _seed(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] > 0:
        return

    dept_to_college = {d: c for c, d in DEPARTMENTS}

    conn.execute(
        "INSERT INTO users(username,password_hash,role,ref_id,display_name) VALUES (?,?,?,?,?)",
        ("admin", generate_password_hash("admin123"), "admin", None, "系統管理員"),
    )

    teachers = [
        ("T001", "陳志明", "資訊工程學系", "教授"),
        ("T002", "林淑芬", "資訊工程學系", "副教授"),
        ("T003", "王家豪", "電機工程學系", "教授"),
        ("T004", "張怡君", "企業管理學系", "副教授"),
        ("T005", "李明哲", "英文學系", "講師"),
        ("T006", "黃秀英", "護理學系", "副教授"),
        ("T007", "蔡文雄", "應用數學系", "教授"),
        ("T008", "周雅婷", "中國文學系", "副教授"),
        ("T009", "許建國", "土木與礦冶工程學系", "講師"),
        ("T010", "鄭慧玲", "幼兒教育學系", "講師"),
    ]
    teacher_ids = {}
    for no, name, dept, title in teachers:
        cur = conn.execute(
            "INSERT INTO teachers(teacher_no,name,dept,college,title,email,phone) VALUES (?,?,?,?,?,?,?)",
            (no, name, dept, dept_to_college.get(dept, ""), title,
             f"{no.lower()}@nqu.edu.tw", f"082-3127{no[-2:]}"),
        )
        teacher_ids[no] = cur.lastrowid
        conn.execute(
            "INSERT INTO users(username,password_hash,role,ref_id,display_name) VALUES (?,?,?,?,?)",
            (no.lower(), generate_password_hash("teacher123"), "teacher", cur.lastrowid, name),
        )

    surnames = ["陳", "林", "黃", "張", "李", "王", "吳", "劉", "蔡", "楊", "許", "鄭", "謝", "郭", "洪", "邱", "曾", "廖", "賴", "周"]
    given = ["子涵", "宇軒", "欣怡", "柏翰", "佳穎", "宗翰", "思妤", "彥廷", "郁婷", "承恩",
             "若曦", "哲瑋", "心怡", "建宏", "詩涵", "柏均", "家寧", "俊傑", "依婷", "冠宇",
             "語桐", "宥廷", "品妤", "碩恩", "筠婷", "秉軒", "子晴", "睿哲", "嘉欣", "翔宇",
             "念慈", "昱辰", "承翰", "妍希", "廷偉", "雅筑", "皓軒", "語嫣", "承澤", "芷嫻"]
    student_ids = []
    dept_cycle = [d for _, d in DEPARTMENTS]
    for i in range(40):
        dept = dept_cycle[i % len(dept_cycle)]
        sno = f"112{i + 1:04d}" if i < 20 else f"113{i - 19:04d}"
        # 確保學號唯一：前 20 人 1120001..、後 20 人 1130001..
        sno = f"112{i + 1:04d}" if i < 20 else f"113{i - 19:04d}"
        name = surnames[i % len(surnames)] + given[i]
        grade = (i % 4) + 1
        cur = conn.execute(
            "INSERT INTO students(student_no,name,dept,college,grade,class_name,advisor,email,phone,enrollment_year)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (sno, name, dept, dept_to_college.get(dept, ""), grade,
             f"{dept[:2]}{grade}甲", "陳志明" if dept == "資訊工程學系" else "",
             f"s{sno}@nqu.edu.tw", f"09{i % 10:02d}-xxx-xxx", 115 - grade),
        )
        sid = cur.lastrowid
        student_ids.append(sid)
        conn.execute(
            "INSERT INTO users(username,password_hash,role,ref_id,display_name) VALUES (?,?,?,?,?)",
            (sno, generate_password_hash("student123"), "student", sid, name),
        )

    courses = [
        # code, name, dept, teacher_no, credits, weekday, period, period_end, semester, capacity, room, type, desc
        ("CS2031", "程式設計（一）", "資訊工程學系", "T001", 3, 1, 2, 3, "114-1", 45, "資訊館 B304", "必修", "Python 程式設計入門、流程控制與函式。"),
        ("CS3032", "資料結構", "資訊工程學系", "T001", 3, 2, 2, 4, "114-1", 45, "資訊館 B304", "必修", "陣列、鏈結串列、樹與圖形結構。"),
        ("CS4033", "資料庫系統", "資訊工程學系", "T002", 3, 3, 2, 4, "114-1", 40, "資訊館 B206", "必修", "關聯式資料庫、SQL 與正規化。"),
        ("CS3041", "作業系統", "資訊工程學系", "T002", 3, 4, 1, 3, "114-1", 40, "資訊館 B206", "選修", "行程管理、記憶體與檔案系統。"),
        ("CS2051", "網頁程式設計", "資訊工程學系", "T002", 2, 5, 2, 4, "114-1", 50, "資訊館 A101", "選修", "HTML/CSS/JavaScript 與 Flask 後端實作。"),
        ("EE2011", "電路學（一）", "電機工程學系", "T003", 3, 1, 3, 5, "114-1", 40, "工程館 E202", "必修", "直流與交流電路分析基礎。"),
        ("EE3012", "電子學（一）", "電機工程學系", "T003", 3, 2, 3, 5, "114-1", 38, "工程館 E202", "必修", "二極體、電晶體與放大器。"),
        ("BA2011", "管理學", "企業管理學系", "T004", 3, 1, 1, 3, "114-1", 55, "管理學院 M301", "必修", "管理理論與組織行為。"),
        ("BA3021", "行銷管理", "企業管理學系", "T004", 3, 3, 3, 5, "114-1", 50, "管理學院 M301", "選修", "市場區隔、品牌與數位行銷。"),
        ("EN2011", "英文寫作", "英文學系", "T005", 2, 2, 6, 7, "114-1", 35, "人文館 H102", "必修", "學術英文寫作與段落組織。"),
        ("EN3011", "英美文學概論", "英文學系", "T005", 3, 4, 6, 8, "114-1", 35, "人文館 H102", "選修", "英美文學作品賞析。"),
        ("NS2011", "護理學原理", "護理學系", "T006", 3, 1, 2, 4, "114-1", 40, "護理館 N201", "必修", "護理專業倫理與照護技術。"),
        ("NS3011", "社區衛生護理", "護理學系", "T006", 2, 3, 6, 7, "114-1", 40, "護理館 N201", "必修", "社區健康評估與衛生教育。"),
        ("MA2011", "線性代數", "應用數學系", "T007", 3, 2, 1, 3, "114-1", 45, "自然館 S103", "必修", "向量空間、矩陣與線性轉換。"),
        ("MA3011", "機率論", "應用數學系", "T007", 3, 4, 2, 4, "114-1", 42, "自然館 S103", "必修", "機率模型與隨機變數。"),
        ("CH2011", "中國文學史", "中國文學系", "T008", 3, 2, 3, 5, "114-1", 45, "人文館 H203", "必修", "先秦至唐宋文學發展脈絡。"),
        ("CH3011", "現代散文選讀", "中國文學系", "T008", 2, 5, 6, 7, "114-1", 40, "人文館 H203", "選修", "現代散文文本細讀。"),
        ("CE2011", "工程力學", "土木與礦冶工程學系", "T009", 3, 1, 6, 8, "114-1", 40, "工程館 E301", "必修", "靜力學與結構力學基礎。"),
        ("ED2011", "幼兒發展心理學", "幼兒教育學系", "T010", 3, 3, 1, 3, "114-1", 45, "教育館 ED201", "必修", "幼兒認知與社會情緒發展。"),
        ("ED3011", "幼兒園課程設計", "幼兒教育學系", "T010", 2, 4, 5, 6, "114-1", 40, "教育館 ED201", "必修", "課程統整與學習活動設計。"),
        ("GE1011", "大一英文", "英文學系", "T005", 2, 1, 8, 9, "114-1", 60, "人文館 H101", "必修", "基礎英語聽說讀寫通識課程。"),
        ("GE1021", "金門在地文化", "歷史與博物館學系", "T008", 2, 5, 8, 9, "114-1", 60, "人文館 H205", "通識", "金門歷史、聚落與戰地文化導覽實作。"),
    ]
    course_ids = {}
    for code, name, dept, tno, credits, wd, p1, p2, sem, cap, room, ctype, desc in courses:
        cur = conn.execute(
            "INSERT INTO courses(code,name,dept,college,teacher_id,credits,hours,weekday,period,period_end,semester,capacity,classroom,course_type,description)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (code, name, dept, dept_to_college.get(dept, ""), teacher_ids.get(tno), credits, credits,
             wd, p1, p2, sem, cap, room, ctype, desc),
        )
        course_ids[code] = cur.lastrowid

    # 示範選課：前 12 名學生各修 4-5 門並給成績，方便成績單與統計展示
    import random
    rng = random.Random(42)
    all_course_ids = list(course_ids.values())
    sample_scores = [88, 92, 76, 84, 95, 71, 90, 65, 82, 78, 99, 58, 86, 73, 91, 80]
    for idx, sid in enumerate(student_ids[:12]):
        chosen = rng.sample(all_course_ids, 4 + (idx % 2))
        for j, cid in enumerate(chosen):
            score = sample_scores[(idx * 3 + j) % len(sample_scores)]
            conn.execute(
                "INSERT OR IGNORE INTO enrollments(student_id,course_id,score) VALUES (?,?,?)",
                (sid, cid, score),
            )

    announcements = [
        ("114-1 學期選課期間公告", "第一階段網路選課自 9/1 至 9/10 開放，請同學於選課期限內完成加退選，逾時不予受理。", "教務處", 1),
        ("校園資訊系統維護通知", "本週六凌晨 2:00–5:00 校務系統例行維護，期間暫停服務，造成不便敬請見諒。", "電算中心", 0),
        ("金門在地文化通識課程招生", "GE1021 金門在地文化課程開放跨系選修，名額有限，歡迎踴躍報名。", "人文社會學院", 0),
        ("獎助學金申請提醒", "114-1 學期清寒優秀獎助學金即日起受理申請，請備齊證明文件洽生輔組。", "學務處", 0),
    ]
    for t, c, a, p in announcements:
        conn.execute("INSERT INTO announcements(title,content,author,pinned) VALUES (?,?,?,?)", (t, c, a, p))

    conn.execute(
        "INSERT INTO leave_requests(student_id,leave_type,start_date,end_date,reason) VALUES (?,?,?,?,?)",
        (student_ids[0], "病假", "114-10-13", "114-10-14", "感冒發燒需就醫休息"),
    )
    conn.commit()


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(SCHEMA)
        _seed(conn)
    finally:
        conn.close()
