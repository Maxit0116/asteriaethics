"""
拾遗补阙 · 后台管理面板  /admin
仅管理员可访问。
"""

import streamlit as st
from auth import (
    get_all_users, toggle_user_status, delete_user,
    reset_password, get_usage_stats, get_recent_logs,
)

# ---- 权限检查 ----
if not st.session_state.get("authenticated") or st.session_state.get("role") != "admin":
    st.error("无权限访问，仅管理员可用")
    st.stop()

st.title("后台管理")

# ---- 使用统计 ----
stats = get_usage_stats()
c1, c2, c3, c4 = st.columns(4)
c1.metric("总用户数", stats["total_users"])
c2.metric("活跃用户", stats["active_users"])
c3.metric("今日分析", stats["today_analyses"])
c4.metric("累计分析", stats["total_analyses"])

st.divider()

# ---- 用户管理 ----
st.subheader("用户管理")

users = get_all_users()
if users:
    for u in users:
        col_name, col_role, col_status, col_time, col_actions = st.columns([2, 1, 1, 2, 3])
        with col_name:
            st.write(f"**{u['username']}**")
        with col_role:
            st.write(u["role"])
        with col_status:
            color = "🟢" if u["status"] == "active" else "🔴"
            st.write(f"{color} {u['status']}")
        with col_time:
            st.caption(u.get("last_login") or "从未登录")
        with col_actions:
            if u["role"] != "admin":
                btn_cols = st.columns(3)
                with btn_cols[0]:
                    if st.button(
                        "禁用" if u["status"] == "active" else "启用",
                        key=f"toggle_{u['id']}",
                        use_container_width=True,
                    ):
                        msg = toggle_user_status(u["id"])
                        st.toast(msg)
                        st.rerun()
                with btn_cols[1]:
                    if st.button("重置密码", key=f"reset_{u['id']}", use_container_width=True):
                        st.session_state[f"resetting_{u['id']}"] = True
                        st.rerun()
                with btn_cols[2]:
                    if st.button("删除", key=f"del_{u['id']}", use_container_width=True):
                        msg = delete_user(u["id"])
                        st.toast(msg)
                        st.rerun()

                # 重置密码输入框
                if st.session_state.get(f"resetting_{u['id']}"):
                    new_pwd = st.text_input(
                        f"新密码 ({u['username']})",
                        type="password",
                        key=f"newpwd_{u['id']}",
                    )
                    if st.button("确认重置", key=f"confirm_reset_{u['id']}"):
                        if new_pwd:
                            msg = reset_password(u["id"], new_pwd)
                            st.toast(msg)
                            st.session_state[f"resetting_{u['id']}"] = False
                            st.rerun()
                        else:
                            st.warning("请输入新密码")
        st.divider()

# ---- 最近日志 ----
st.subheader("最近使用日志")
logs = get_recent_logs(30)
if logs:
    for log in logs:
        st.caption(
            f"**{log['username']}** · {log['action']} · "
            f"{log.get('detail', '')[:60]} · {log['created_at']}"
        )
else:
    st.info("暂无使用记录")
