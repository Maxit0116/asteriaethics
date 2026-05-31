"""
拾遗补阙 · 用户认证与管理模块
基于 SQLite + bcrypt，轻量无外部依赖。
"""

import sqlite3
import hashlib
import hmac
import os
import time
import threading
from datetime import datetime

# ==================== 数据库 ====================

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "users.db")
_local = threading.local()


def _get_conn() -> sqlite3.Connection:
    """每线程独立连接（SQLite 线程安全）。"""
    if not hasattr(_local, "conn") or _local.conn is None:
        _local.conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _local.conn.row_factory = sqlite3.Row
    return _local.conn


def init_db():
    """初始化数据库表（幂等，可重复调用）。"""
    conn = _get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT    UNIQUE NOT NULL,
            password    TEXT    NOT NULL,
            role        TEXT    DEFAULT 'user',
            status      TEXT    DEFAULT 'active',
            created_at  TEXT    DEFAULT (datetime('now', 'localtime')),
            last_login  TEXT
        );
        CREATE TABLE IF NOT EXISTS usage_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT    NOT NULL,
            action      TEXT    NOT NULL,
            detail      TEXT,
            created_at  TEXT    DEFAULT (datetime('now', 'localtime'))
        );
    """)
    conn.commit()
    # 确保存在默认管理员（首次运行时创建）
    row = conn.execute("SELECT 1 FROM users WHERE role='admin' LIMIT 1").fetchone()
    if not row:
        _create_user("admin", "admin123", role="admin")


# ==================== 密码哈希 ====================

def _hash_password(password: str) -> str:
    """SHA-256 + salt 哈希密码。"""
    salt = os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
    return salt.hex() + ":" + h.hex()


def _verify_password(password: str, stored: str) -> bool:
    """验证密码。"""
    try:
        salt_hex, hash_hex = stored.split(":")
        salt = bytes.fromhex(salt_hex)
        h = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
        return hmac.compare_digest(h.hex(), hash_hex)
    except Exception:
        return False


# ==================== 用户操作 ====================

def _create_user(username: str, password: str, role: str = "user") -> bool:
    """创建用户，成功返回 True，用户名重复返回 False。"""
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            (username.strip(), _hash_password(password), role),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False


def register(username: str, password: str) -> tuple[bool, str]:
    """注册新用户。返回 (成功与否, 消息)。"""
    username = username.strip()
    if not username or not password:
        return False, "用户名和密码不能为空"
    if len(username) < 2 or len(username) > 20:
        return False, "用户名需 2-20 个字符"
    if len(password) < 6:
        return False, "密码至少 6 位"
    if _create_user(username, password):
        return True, "注册成功，请登录"
    return False, "用户名已存在"


def login(username: str, password: str) -> tuple[bool, str]:
    """登录验证。返回 (成功与否, 消息)。"""
    conn = _get_conn()
    row = conn.execute(
        "SELECT password, role, status FROM users WHERE username = ?",
        (username.strip(),),
    ).fetchone()
    if not row:
        return False, "用户名或密码错误"
    if row["status"] != "active":
        return False, "账号已被禁用，请联系管理员"
    if not _verify_password(password, row["password"]):
        return False, "用户名或密码错误"
    # 更新最后登录时间
    conn.execute(
        "UPDATE users SET last_login = datetime('now','localtime') WHERE username = ?",
        (username.strip(),),
    )
    conn.commit()
    return True, row["role"]


def log_usage(username: str, action: str, detail: str = ""):
    """记录用户操作日志。"""
    conn = _get_conn()
    conn.execute(
        "INSERT INTO usage_log (username, action, detail) VALUES (?, ?, ?)",
        (username, action, detail),
    )
    conn.commit()


# ==================== 管理员操作 ====================

def get_all_users() -> list[dict]:
    """获取所有用户列表。"""
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, username, role, status, created_at, last_login FROM users ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]


def toggle_user_status(user_id: int) -> str:
    """切换用户状态（启用/禁用）。"""
    conn = _get_conn()
    row = conn.execute("SELECT status FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        return "用户不存在"
    new_status = "disabled" if row["status"] == "active" else "active"
    conn.execute("UPDATE users SET status = ? WHERE id = ?", (new_status, user_id))
    conn.commit()
    return f"已{'禁用' if new_status == 'disabled' else '启用'}"


def delete_user(user_id: int) -> str:
    """删除用户。"""
    conn = _get_conn()
    row = conn.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        return "用户不存在"
    if row["role"] == "admin":
        return "不能删除管理员"
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    return "已删除"


def reset_password(user_id: int, new_password: str) -> str:
    """重置用户密码。"""
    if len(new_password) < 6:
        return "密码至少 6 位"
    conn = _get_conn()
    conn.execute(
        "UPDATE users SET password = ? WHERE id = ?",
        (_hash_password(new_password), user_id),
    )
    conn.commit()
    return "密码已重置"


def get_usage_stats() -> dict:
    """获取使用统计。"""
    conn = _get_conn()
    total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    active_users = conn.execute(
        "SELECT COUNT(*) FROM users WHERE status='active'"
    ).fetchone()[0]
    today = datetime.now().strftime("%Y-%m-%d")
    today_analyses = conn.execute(
        "SELECT COUNT(*) FROM usage_log WHERE action='analysis' AND created_at LIKE ?",
        (f"{today}%",),
    ).fetchone()[0]
    total_analyses = conn.execute(
        "SELECT COUNT(*) FROM usage_log WHERE action='analysis'"
    ).fetchone()[0]
    return {
        "total_users": total_users,
        "active_users": active_users,
        "today_analyses": today_analyses,
        "total_analyses": total_analyses,
    }


def get_recent_logs(limit: int = 50) -> list[dict]:
    """获取最近的使用日志。"""
    conn = _get_conn()
    rows = conn.execute(
        "SELECT username, action, detail, created_at FROM usage_log "
        "ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]
