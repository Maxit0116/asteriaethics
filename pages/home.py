"""
拾遗补阙 · 欢迎页  /
居中 Hero + 三模式选择入口 + 弹窗登录/注册 + 游客入口。

修复：将纯 HTML 卡片 + components.html JS 注入方案
替换为 Streamlit 原生 st.button，通过 CSS 样式化为卡片外观。
"""

import streamlit as st

# ---- Hero 区域（纯展示，无交互） ----
st.markdown("""
<div class="welcome-wrap">
  <div class="welcome-hero">
    <div class="welcome-title">
      你好，我是<span class="brand">拾遗补阙</span>
    </div>
    <p class="welcome-sub">
      专注人文社科领域的学术引用缺口检测 Agent<br>
      粘贴或上传你的论文草稿，AI 自动识别缺少引用的论断并推荐真实学术文献
    </p>
  </div>
</div>
""", unsafe_allow_html=True)

# ---- 模式选择标题 ----
st.markdown(
    "<div style='text-align:center; margin-bottom:18px;'>"
    "<span style='font-size:0.92em; font-weight:600; color:inherit;'>选择分析模式</span>"
    "</div>",
    unsafe_allow_html=True,
)

# ---- 模式卡片按钮样式（将原生 button 样式化为卡片） ----
st.markdown("""
<style>
    /* 三张模式卡片公共样式 */
    .st-key-mode_quick > div > button,
    .st-key-mode_standard > div > button,
    .st-key-mode_fury > div > button {
        height: auto !important;
        min-height: 240px !important;
        white-space: pre-wrap !important;
        padding: 28px 16px 22px !important;
        border-radius: 18px !important;
        transition: all 0.22s !important;
        font-size: 0.85em !important;
        line-height: 1.7 !important;
        text-align: center !important;
        cursor: pointer !important;
    }

    /* 模式名（粗体）比描述文字大 */
    .st-key-mode_quick > div > button strong,
    .st-key-mode_standard > div > button strong,
    .st-key-mode_fury > div > button strong {
        font-size: 1.35em !important;
        font-weight: 700 !important;
        letter-spacing: 0.02em !important;
        display: block !important;
        margin-bottom: 4px !important;
    }

    /* 快速模式 - 琥珀色（选择器加 .stButton 提升优先级，覆盖 app.py 全局蓝色） */
    .st-key-mode_quick .stButton > button,
    .st-key-mode_quick > div > button {
        background: rgba(245,158,11,0.05) !important;
        border: 2px solid #f59e0b !important;
        color: #f59e0b !important;
    }
    .st-key-mode_quick .stButton > button:hover,
    .st-key-mode_quick > div > button:hover {
        background: rgba(245,158,11,0.12) !important;
        border-color: #d97706 !important;
        color: #d97706 !important;
        box-shadow: 0 8px 24px rgba(245,158,11,0.10) !important;
        transform: translateY(-4px) !important;
    }
    .st-key-mode_quick .stButton > button:active,
    .st-key-mode_quick > div > button:active {
        transform: translateY(0px) !important;
    }

    /* 标准模式 - 蓝色 */
    .st-key-mode_standard .stButton > button,
    .st-key-mode_standard > div > button {
        background: rgba(26,115,232,0.05) !important;
        border: 2px solid #1a73e8 !important;
        color: #1a73e8 !important;
    }
    .st-key-mode_standard .stButton > button:hover,
    .st-key-mode_standard > div > button:hover {
        background: rgba(26,115,232,0.12) !important;
        border-color: #1557b0 !important;
        color: #1557b0 !important;
        box-shadow: 0 8px 24px rgba(26,115,232,0.10) !important;
        transform: translateY(-4px) !important;
    }
    .st-key-mode_standard .stButton > button:active,
    .st-key-mode_standard > div > button:active {
        transform: translateY(0px) !important;
    }

    /* 狂暴模式 - 红色 */
    .st-key-mode_fury .stButton > button,
    .st-key-mode_fury > div > button {
        background: rgba(220,38,38,0.05) !important;
        border: 2px solid #dc2626 !important;
        color: #dc2626 !important;
    }
    .st-key-mode_fury .stButton > button:hover,
    .st-key-mode_fury > div > button:hover {
        background: rgba(220,38,38,0.12) !important;
        border-color: #b91c1c !important;
        color: #b91c1c !important;
        box-shadow: 0 8px 24px rgba(220,38,38,0.10) !important;
        transform: translateY(-4px) !important;
    }
    .st-key-mode_fury .stButton > button:active,
    .st-key-mode_fury > div > button:active {
        transform: translateY(0px) !important;
    }
</style>
""", unsafe_allow_html=True)

# ---- 三列模式卡片（原生 Streamlit 按钮，点击即跳转） ----
col1, col2, col3 = st.columns(3)

with col1:
    if st.button(
        "**快速模式**\n\n每处缺口检索 5–10 篇文献\n速度快，适合初稿快速自查\n\n3 个数据源 · 串行",
        use_container_width=True,
        key="mode_quick",
    ):
        st.session_state.analysis_mode = "quick"
        st.switch_page("pages/action.py")

with col2:
    if st.button(
        "**标准模式**\n\n每处缺口检索 25 篇文献\n覆盖全面，适合投稿前精修\n\n9 个数据源 · 串行",
        use_container_width=True,
        key="mode_standard",
    ):
        st.session_state.analysis_mode = "standard"
        st.switch_page("pages/action.py")

with col3:
    if st.button(
        "**狂暴模式**\n\n每处缺口检索 50 篇文献\n10 源并发，极致覆盖\n\n10 个数据源 · 多线程并发",
        use_container_width=True,
        key="mode_fury",
    ):
        st.session_state.analysis_mode = "fury"
        st.switch_page("pages/action.py")


# ---- 底部说明 ----
st.markdown(
    "<p style='text-align:center; margin-top:36px; font-size:0.8em;"
    " color:rgba(140,140,140,0.7);'>"
    "支持 PDF · DOCX · TXT · MD"
    "</p>",
    unsafe_allow_html=True,
)
