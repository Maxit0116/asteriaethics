"""
拾遗补阙 · 应用入口
负责：页面配置、全局 CSS、侧边栏、多页面路由。
"""

import streamlit as st
from utils import init_session_state, start_new_analysis
from auth import init_db, login, register, log_usage

# ==================== 页面配置 ====================

st.set_page_config(
    page_title="拾遗补阙 · 学术引用缺口检测",
    page_icon=None,
    layout="wide",
)

# ==================== 全局 CSS ====================

st.markdown("""
<style>
    :root {
        --blue-primary: #1a73e8;
        --blue-hover: #1557b0;
        --blue-light: #e8f0fe;
        --blue-border: #4a90d9;
    }

    /* 主按钮 */
    .stButton > button[kind="primary"],
    .stButton > button[data-testid="stBaseButton-primary"] {
        background-color: var(--blue-primary) !important;
        border-color: var(--blue-primary) !important;
        color: white !important;
    }
    .stButton > button[kind="primary"]:hover,
    .stButton > button[data-testid="stBaseButton-primary"]:hover {
        background-color: var(--blue-hover) !important;
        border-color: var(--blue-hover) !important;
    }

    /* 次要按钮 */
    .stButton > button[kind="secondary"],
    .stButton > button[data-testid="stBaseButton-secondary"] {
        border-color: var(--blue-primary) !important;
        color: var(--blue-primary) !important;
    }
    .stButton > button[kind="secondary"]:hover,
    .stButton > button[data-testid="stBaseButton-secondary"]:hover {
        background-color: var(--blue-light) !important;
        border-color: var(--blue-hover) !important;
        color: var(--blue-hover) !important;
    }

    h1, h2, h3 { color: var(--blue-primary) !important; }

    section[data-testid="stSidebar"] > div:first-child {
        border-top: 3px solid var(--blue-primary);
    }

    a { color: var(--blue-primary) !important; }

    /* 对话气泡 */
    .user-msg {
        background-color: var(--blue-primary);
        color: white;
        padding: 12px 18px;
        border-radius: 18px 18px 4px 18px;
        margin: 8px 0;
        max-width: 75%;
        margin-left: auto;
        word-wrap: break-word; overflow-wrap: break-word;
        white-space: normal;
        font-size: 0.95em; line-height: 1.6;
    }
    .assistant-msg {
        background-color: rgba(128,128,128,0.08);
        color: inherit;
        padding: 14px 18px;
        border-radius: 18px 18px 18px 4px;
        margin: 8px 0;
        max-width: 85%;
        word-wrap: break-word; overflow-wrap: break-word;
        white-space: normal;
        font-size: 0.95em; line-height: 1.7;
    }
    .msg-row-user { display: flex; justify-content: flex-end; margin-bottom: 6px; }
    .msg-row-assistant { display: flex; justify-content: flex-start; margin-bottom: 6px; }

    .stToggle > label > div[data-testid="stToggleSwitch"] > div {
        background-color: var(--blue-primary) !important;
    }
    .stRadio > div[role="radiogroup"] > label > div:first-child {
        color: var(--blue-primary) !important;
    }
    .stFileUploader > div { border-color: var(--blue-border) !important; }
    .streamlit-expanderHeader { color: var(--blue-primary) !important; }
    .stAlert[data-baseweb="notification"] {
        border-left-color: var(--blue-primary) !important;
    }
    .stProgress > div > div > div {
        background-color: var(--blue-primary) !important;
    }
    .main .block-container { padding-bottom: 90px !important; }

    /* 隐藏 Streamlit 顶部工具栏（Deploy 等） */
    [data-testid="stToolbar"] {
        display: none !important;
    }

    /* 隐藏右上角原生 Stop，由底部追问栏停止按钮替代 */
    [data-testid="stStatusWidget"] {
        display: none !important;
    }

    /* 顶部右侧 Login 按钮固定定位 */
    .st-key-nav_login_btn {
        position: fixed !important;
        top: 12px !important;
        right: 24px !important;
        z-index: 999990 !important;
        width: auto !important;
        height: auto !important;
    }
    .st-key-nav_login_btn > div { width: auto !important; }
    .st-key-nav_login_btn button {
        padding: 4px 20px !important;
        font-size: 0.84em !important;
        font-weight: 600 !important;
        height: 36px !important;
        border-radius: 8px !important;
        min-width: 80px !important;
    }

    /* 侧边栏退出登录已移至右上角下拉菜单，隐藏原按钮 */
    .st-key-logout {
        display: none !important;
    }

    /* 隐藏切换用户触发按钮（JS 可以 .click()，用户看不见） */
    .st-key-nav_switch_user {
        position: absolute !important;
        left: -9999px !important;
        top: 0 !important;
        width: 1px !important;
        height: 1px !important;
        overflow: hidden !important;
        opacity: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
    }

    /* 隐藏暂停触发按钮（JS 可以 .click()，用户看不见） */
    .st-key-_pause_analysis {
        position: absolute !important;
        left: -9999px !important;
        top: 0 !important;
        width: 1px !important;
        height: 1px !important;
        overflow: hidden !important;
        opacity: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
    }
    /* 确保按钮本身可被 JS 点击 */
    .st-key-_pause_analysis button {
        pointer-events: auto !important;
    }

    /* ===== 欢迎页样式 ===== */
    .welcome-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        padding: 8vh 16px 0;
    }
    .welcome-hero {
        text-align: center;
        max-width: 700px;
        width: 100%;
        margin-bottom: 48px;
    }
    .welcome-logo { font-size: 4em; margin-bottom: 24px; display: block; }
    .welcome-title {
        font-size: 2.5em;
        font-weight: 700;
        line-height: 1.25;
        margin-bottom: 18px;
        color: inherit !important;
    }
    .welcome-title .brand { color: #1a73e8; }
    .welcome-sub {
        font-size: 1.08em;
        color: rgba(150,150,150,0.95);
        line-height: 1.9;
        margin: 0;
    }
    .feature-grid {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 14px;
        max-width: 680px;
        width: 100%;
        margin-bottom: 44px;
    }
    .fc {
        background: rgba(26,115,232,0.055);
        border: 1px solid rgba(26,115,232,0.18);
        border-radius: 14px;
        padding: 22px 24px;
        transition: background 0.18s, border-color 0.18s, transform 0.18s;
        cursor: default;
        text-align: left;
    }
    .fc:hover {
        background: rgba(26,115,232,0.12);
        border-color: rgba(26,115,232,0.42);
        transform: translateY(-2px);
    }
    .fc-icon { font-size: 1.5em; margin-bottom: 10px; }
    .fc-title { font-size: 0.92em; font-weight: 600; margin-bottom: 6px; }
    .fc-desc { font-size: 0.81em; color: rgba(140,140,140,0.9); line-height: 1.65; margin: 0; }

    /* ===== 输入方式 Pill Toggle（粘贴文本 / 上传文件） ===== */
    /* 外层容器居中 */
    [class*="st-key-input_mode"] {
        display: flex !important;
        justify-content: center !important;
        margin-bottom: 16px !important;
    }
    [class*="st-key-input_mode"] > div { width: 100% !important; }

    /* radiogroup 本身变成带边框的胶囊轨道 */
    [class*="st-key-input_mode"] [role="radiogroup"] {
        display: flex !important;
        width: 100% !important;
        background: rgba(100,100,100,0.05) !important;
        border: 1.5px solid rgba(100,100,100,0.22) !important;
        border-radius: 11px !important;
        padding: 4px !important;
        gap: 4px !important;
        box-sizing: border-box !important;
    }

    /* 每个选项 = 一个带边框的 flex pill */
    [class*="st-key-input_mode"] [role="radiogroup"] > label {
        flex: 1 !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        padding: 10px 24px !important;
        border-radius: 7px !important;
        border: 1.5px solid transparent !important;
        cursor: pointer !important;
        font-size: 0.9em !important;
        font-weight: 500 !important;
        color: rgba(130,130,130,0.9) !important;
        margin: 0 !important;
        transition: background 0.22s ease, color 0.22s ease, border-color 0.22s ease !important;
        user-select: none !important;
        letter-spacing: 0.03em !important;
    }

    /* 只隐藏第一个 div（原生圆点指示器），文字 div 保留 */
    [class*="st-key-input_mode"] [role="radiogroup"] > label > div:first-child {
        display: none !important;
    }

    /* 选中态：蓝色滑块 + 蓝色边框 */
    [class*="st-key-input_mode"] [role="radiogroup"] > label:has(input:checked) {
        background: var(--blue-primary) !important;
        border-color: var(--blue-primary) !important;
        color: white !important;
        font-weight: 600 !important;
        box-shadow: 0 2px 8px rgba(26,115,232,0.2) !important;
    }

    /* 悬停未选中项：显示淡边框 */
    [class*="st-key-input_mode"] [role="radiogroup"] > label:not(:has(input:checked)):hover {
        background: rgba(100,100,100,0.07) !important;
        border-color: rgba(100,100,100,0.3) !important;
        color: rgba(80,80,80,0.95) !important;
    }

    /* ===== 动作页输入区样式 ===== */
    .action-header {
        text-align: center;
        padding: 3vh 0 32px;
    }
    .action-header h2 {
        font-size: 1.6em;
        font-weight: 600;
        margin-bottom: 8px;
    }
    .action-header p {
        font-size: 0.95em;
        color: rgba(140,140,140,0.9);
        margin: 0;
    }

    /* ===== 登录页样式 ===== */
    .auth-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        padding: 12vh 16px 0;
    }
    .auth-box {
        max-width: 380px;
        width: 100%;
        text-align: center;
    }
    .auth-logo { font-size: 3em; margin-bottom: 16px; display: block; }
    .auth-title {
        font-size: 1.6em;
        font-weight: 700;
        margin-bottom: 8px;
        color: inherit !important;
    }
    .auth-title .brand { color: #1a73e8; }
    .auth-sub {
        font-size: 0.88em;
        color: rgba(150,150,150,0.95);
        margin-bottom: 28px;
    }
</style>
""", unsafe_allow_html=True)

# ==================== 数据库初始化 ====================

init_db()

# ==================== 游客默认状态 ====================

if not st.session_state.get("authenticated"):
    st.session_state.setdefault("username", "游客")
    st.session_state.setdefault("role", "guest")

# ==================== Session State ====================

init_session_state()

# ==================== 侧边栏 ====================

with st.sidebar:
    st.markdown(
        "<a href='/' target='_self' style='text-decoration:none; display:block;'>"
        "<div style='font-size:1.15em; font-weight:700; color:#1a73e8 !important; padding: 4px 0 2px; "
        "cursor:pointer; transition: opacity 0.15s;'>"
        "拾遗补阙</div></a>",
        unsafe_allow_html=True,
    )
    st.caption("学术引用缺口检测 Agent")
    st.markdown(
        "<div style='color:#999; font-size:0.78em; font-style:italic; "
        "letter-spacing:0.5px; padding:2px 0 0;'>非为天生才，后智补先阙</div>",
        unsafe_allow_html=True,
    )
    st.divider()

    # ---- 用户操作 ----
    _is_authenticated = st.session_state.get("authenticated", False)
    if st.session_state.get("role") == "admin":
        if st.button("后台管理", use_container_width=True, key="goto_admin"):
            st.switch_page("pages/admin.py")
    if _is_authenticated:
        if st.button("退出登录", use_container_width=True, key="logout"):
            for k in ["authenticated", "username", "role"]:
                st.session_state.pop(k, None)
            start_new_analysis()
            st.rerun()

    if st.session_state.get("paper_text"):
        # 三个模式各一个新建分析按钮
        st.markdown(
            """
            <style>
                .st-key-sidebar_new_quick button {
                    color: #f59e0b !important;
                    border-color: #f59e0b !important;
                    background: rgba(245,158,11,0.06) !important;
                }
                .st-key-sidebar_new_quick button:hover {
                    background: rgba(245,158,11,0.15) !important;
                    border-color: #d97706 !important;
                }
                .st-key-sidebar_new_standard button {
                    color: #1a73e8 !important;
                    border-color: #1a73e8 !important;
                    background: rgba(26,115,232,0.06) !important;
                }
                .st-key-sidebar_new_standard button:hover {
                    background: rgba(26,115,232,0.15) !important;
                    border-color: #1557b0 !important;
                }
                .st-key-sidebar_new_fury button {
                    color: #dc2626 !important;
                    border-color: #dc2626 !important;
                    background: rgba(220,38,38,0.06) !important;
                }
                .st-key-sidebar_new_fury button:hover {
                    background: rgba(220,38,38,0.15) !important;
                    border-color: #b91c1c !important;
                }
            </style>
            """,
            unsafe_allow_html=True,
        )
        if st.button("新建分析（快速）", use_container_width=True, key="sidebar_new_quick"):
            start_new_analysis()
            st.session_state.analysis_mode = "quick"
            st.switch_page("pages/action.py")
        if st.button("新建分析（标准）", use_container_width=True, key="sidebar_new_standard"):
            start_new_analysis()
            st.session_state.analysis_mode = "standard"
            st.switch_page("pages/action.py")
        if st.button("新建分析（狂暴）", use_container_width=True, key="sidebar_new_fury"):
            start_new_analysis()
            st.session_state.analysis_mode = "fury"
            st.switch_page("pages/action.py")

    st.session_state.show_thinking = st.toggle(
        "显示 AI 思考过程",
        value=st.session_state.show_thinking,
        help="开启后可实时查看 AI 的分析推理过程",
    )

    # ---- 四大优势 ----
    st.divider()
    st.markdown(
        """
        <div style="padding: 2px 0;">
            <div style="margin-bottom: 14px;">
                <div style="font-size: 0.82em; font-weight: 600; margin-bottom: 3px;">精准识别引用缺口</div>
                <div style="font-size: 0.73em; color: #999; line-height: 1.6;">逐句扫描论文，定位缺少引用支撑的关键论断</div>
            </div>
            <div style="margin-bottom: 14px;">
                <div style="font-size: 0.82em; font-weight: 600; margin-bottom: 3px;">推荐真实学术文献</div>
                <div style="font-size: 0.73em; color: #999; line-height: 1.6;">基于 9 大学术数据库实时检索，返回可验证文献</div>
            </div>
            <div style="margin-bottom: 14px;">
                <div style="font-size: 0.82em; font-weight: 600; margin-bottom: 3px;">人文社科概念锚定</div>
                <div style="font-size: 0.73em; color: #999; line-height: 1.6;">结合百科知识辅助理解核心概念，提升匹配精度</div>
            </div>
            <div style="margin-bottom: 14px;">
                <div style="font-size: 0.82em; font-weight: 600; margin-bottom: 3px;">对话式深度追问</div>
                <div style="font-size: 0.73em; color: #999; line-height: 1.6;">分析完成后可继续追问，探讨引用细节或格式化文献</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.divider()
    st.markdown("**数据来源**")
    st.caption("OpenAlex · CrossRef · Semantic Scholar · CORE · AMiner · Europe PMC · DOAJ · Fatcat · PubMed · 快懂百科")
    st.divider()
    st.markdown(
        """
        <div style="color:#888; font-size:0.75em; line-height:1.9;
                    word-break:break-all; white-space:normal;">
            <strong>拾遗补阙工作组</strong><br>
            "繁星"哲学伦理学工坊&nbsp;子项目<br>
            大连逍遥游咨询服务有限公司&nbsp;旗下产品
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.divider()
    st.markdown(
        """
        <div style="color:#888; font-size:0.75em; line-height:1.6;">
            <strong>联系我们</strong><br>
            <a href="mailto:xiaoyao_TX@126.com"
               style="color:#1a73e8 !important; text-decoration:none;">
               xiaoyao_TX@126.com</a>
        </div>
        """,
        unsafe_allow_html=True,
    )

# ==================== 工具函数 ====================

def _generate_identicon_svg(username: str, size: int = 32) -> str:
    """Generate a GitHub-style 5×5 pixel identicon SVG (circular crop)."""
    import hashlib
    hb = hashlib.md5(username.lower().encode()).digest()
    hue = int.from_bytes(hb[:2], 'big') % 360
    sat = 45 + hb[2] % 30
    lit = 38 + hb[3] % 16
    clip_id = 'ic' + hb.hex()[:8]
    cell = size // 5
    rects = []
    for row in range(5):
        for col in range(5):
            mirror_col = col if col <= 2 else 4 - col
            bit_pos = row * 3 + mirror_col
            byte_i = 4 + bit_pos // 8
            bit_i = bit_pos % 8
            if (hb[byte_i] >> bit_i) & 1:
                rects.append(
                    '<rect x="{}" y="{}" width="{}" height="{}" fill="hsl({},{},{}%)"/>'.format(
                        col * cell, row * cell, cell, cell, hue, str(sat) + '%', lit
                    )
                )
    cx = size // 2
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {} {}" width="{}" height="{}">'.format(size, size, size, size)
        + '<defs><clipPath id="{}"><circle cx="{}" cy="{}" r="{}"/></clipPath></defs>'.format(clip_id, cx, cx, cx)
        + '<circle cx="{}" cy="{}" r="{}" fill="#e0e4ec"/>'.format(cx, cx, cx)
        + '<g clip-path="url(#{})">{}</g>'.format(clip_id, ''.join(rects))
        + '</svg>'
    )


# ==================== 顶部右侧登录/用户入口（全局） ====================

@st.dialog("登录 / 注册", width="small")
def _auth_dialog():
    st.markdown(
        "<div style='text-align:center; margin-bottom:16px;'>"
        "<span style='font-size:1.1em; font-weight:700; color:#1a73e8;'>拾遗补阙</span><br>"
        "<span style='font-size:0.82em; color:#999;'>学术引用缺口检测 Agent</span>"
        "</div>",
        unsafe_allow_html=True,
    )
    auth_tab = st.radio("操作", ["登录", "注册"], horizontal=True, label_visibility="collapsed")
    username = st.text_input("用户名", key="dlg_username")
    password = st.text_input("密码", type="password", key="dlg_password")
    if auth_tab == "登录":
        if st.button("登录", type="primary", use_container_width=True, key="dlg_login_btn"):
            if username and password:
                ok, result = login(username, password)
                if ok:
                    st.session_state.authenticated = True
                    st.session_state.username = username
                    st.session_state.role = result
                    st.rerun()
                else:
                    st.error(result)
            else:
                st.warning("请输入用户名和密码")
    else:
        if st.button("注册", type="primary", use_container_width=True, key="dlg_reg_btn"):
            if username and password:
                ok, msg = register(username, password)
                if ok:
                    st.success(msg + "，请切换到「登录」标签登录")
                else:
                    st.error(msg)
            else:
                st.warning("请输入用户名和密码")
    st.markdown(
        "<p style='text-align:center; margin-top:18px; font-size:0.73em; color:#aaa;'>"
        "首次使用请先注册 · 默认管理员 admin / admin123</p>",
        unsafe_allow_html=True,
    )

# 切换用户：清除登录态后自动弹出登录框
if st.button("切换用户", key="nav_switch_user"):
    for k in ["authenticated", "username", "role"]:
        st.session_state.pop(k, None)
    st.session_state["_open_auth_after_switch"] = True
    st.rerun()

if st.session_state.pop("_open_auth_after_switch", False):
    _auth_dialog()

if st.session_state.get("authenticated"):
    import base64 as _b64
    import streamlit.components.v1 as _cv1
    _uname = st.session_state.get("username", "")
    _svg = _generate_identicon_svg(_uname, size=32)
    _svg_b64 = _b64.b64encode(_svg.encode()).decode()
    _cv1.html(
        "<script>(function(){"
        "var doc=window.parent.document;"
        "var uname=" + repr(_uname) + ";"
        "var avatar='data:image/svg+xml;base64," + _svg_b64 + "';"
        """
function buildMenu(){
    var old=doc.getElementById('shiyi-user-menu');
    if(old) old.remove();
    var wrap=doc.createElement('div');
    wrap.id='shiyi-user-menu';
    wrap.style.cssText='position:fixed;top:10px;right:24px;z-index:999990;font-family:inherit;';
    wrap.innerHTML=
        '<div id="shiyi-umtrigger" style="display:flex;align-items:center;gap:10px;cursor:pointer;user-select:none;padding:5px 12px 5px 14px;border-radius:24px;border:1.5px solid rgba(26,115,232,0.35);background:rgba(26,115,232,0.04);transition:background 0.18s,border-color 0.18s;">'
        +'<span style="font-size:1.0em;font-weight:700;color:#1a73e8;white-space:nowrap;letter-spacing:0.02em;">'+uname+'</span>'
        +'<img src="'+avatar+'" style="width:34px;height:34px;border-radius:50%;display:block;border:2px solid #1a73e8;box-shadow:0 1px 6px rgba(26,115,232,0.25);"/>'
        +'</div>'
        +'<div id="shiyi-umdropdown" style="display:none;position:absolute;top:48px;right:0;'
        +'background:#fff;border-radius:10px;border:1px solid rgba(0,0,0,0.09);'
        +'box-shadow:0 6px 20px rgba(0,0,0,0.13);min-width:130px;overflow:hidden;">'
        +'<div id="shiyi-switch" style="padding:11px 18px;cursor:pointer;font-size:0.88em;font-weight:500;color:#333;">切换用户</div>'
        +'<div style="height:1px;background:rgba(0,0,0,0.07);margin:0 12px;"></div>'
        +'<div id="shiyi-logout" style="padding:11px 18px;cursor:pointer;font-size:0.88em;font-weight:500;color:#dc2626;">退出登录</div>'
        +'</div>';
    doc.body.appendChild(wrap);

    var trig=doc.getElementById('shiyi-umtrigger');
    var dd=doc.getElementById('shiyi-umdropdown');

    trig.addEventListener('mouseenter',function(){
        trig.style.background='rgba(26,115,232,0.09)';
        trig.style.borderColor='rgba(26,115,232,0.65)';
    });
    trig.addEventListener('mouseleave',function(){
        trig.style.background='rgba(26,115,232,0.04)';
        trig.style.borderColor='rgba(26,115,232,0.35)';
    });
    trig.addEventListener('click',function(e){
        e.stopPropagation();
        dd.style.display=dd.style.display==='none'?'block':'none';
    });
    doc.addEventListener('click',function(){
        var d=doc.getElementById('shiyi-umdropdown');
        if(d) d.style.display='none';
    });

    var sw=doc.getElementById('shiyi-switch');
    sw.addEventListener('mouseenter',function(){this.style.background='rgba(26,115,232,0.07)';});
    sw.addEventListener('mouseleave',function(){this.style.background='transparent';});
    sw.addEventListener('click',function(e){
        e.stopPropagation();
        dd.style.display='none';
        var btn=doc.querySelector('.st-key-nav_switch_user button');
        if(btn) btn.click();
    });

    var lo=doc.getElementById('shiyi-logout');
    lo.addEventListener('mouseenter',function(){this.style.background='rgba(220,38,38,0.07)';});
    lo.addEventListener('mouseleave',function(){this.style.background='transparent';});
    lo.addEventListener('click',function(e){
        e.stopPropagation();
        dd.style.display='none';
        var btn=doc.querySelector('.st-key-logout button');
        if(btn) btn.click();
    });

    setInterval(function(){
        if(!doc.getElementById('shiyi-user-menu')) buildMenu();
    },1500);
}

if(doc.readyState==='loading'){
    doc.addEventListener('DOMContentLoaded',buildMenu);
}else{
    buildMenu();
}
})();</script>""",
        height=0,
    )
else:
    import streamlit.components.v1 as _cv1_clean
    _cv1_clean.html(
        "<script>(function(){"
        "var m=window.parent.document.getElementById('shiyi-user-menu');"
        "if(m) m.remove();"
        "})();</script>",
        height=0,
    )
    if st.button("Login", key="nav_login_btn", type="secondary"):
        _auth_dialog()

# ==================== 路由 ====================

pg = st.navigation(
    [
        st.Page("pages/home.py", title="首页", default=True),
        st.Page("pages/action.py", title="引用缺口检测", url_path="action"),
        st.Page("pages/admin.py", title="后台管理", url_path="admin"),
    ],
    position="hidden",
)
pg.run()
