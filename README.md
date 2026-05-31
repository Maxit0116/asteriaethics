# 拾遗补阙 · 学术引用缺口检测 Agent

> 专注人文社科领域的学术引用缺口检测工具。粘贴或上传论文草稿，AI 自动识别缺少引用支撑的关键论断，并从 10 大学术数据库中推荐真实可验证的文献。

---

## 功能概览

- **自动识别引用缺口** — 逐句扫描论文，定位未引用的论断
- **真实文献推荐** — 跨 10 大学术数据库实时检索，返回可验证文献
- **三档分析模式** — 根据需求自由选择检索深度与速度
- **对话式追问** — 分析完成后可继续提问，深入探讨引用细节或格式化文献
- **用户账户系统** — 注册/登录，管理员后台，操作日志
- **多格式输入** — 支持直接粘贴文本或上传 PDF、DOCX、TXT、MD 文件

---

## 分析模式

| 模式 | 数据源 | 每处缺口检索量 | 特点 |
|------|--------|--------------|------|
| **快速模式** | 3 个（OpenAlex · CrossRef · Semantic Scholar） | 10 篇 | 速度快，适合初稿自查 |
| **标准模式** | 9 个（全库） | 25 篇 | 全面覆盖，适合投稿前精修 |
| **狂暴模式** | 10 个（全库 + arXiv） | 50 篇 | 多线程并发，极致覆盖 |

**数据源：** OpenAlex · CrossRef · Semantic Scholar · CORE · AMiner · Europe PMC · DOAJ · Fatcat · PubMed · arXiv · 快懂百科

---

## 快速开始

### 环境要求

- Python 3.9+
- 网络连接（用于调用 LLM API 和学术数据库）

### 安装依赖

```bash
pip install streamlit openai requests PyMuPDF python-docx
```

### 配置 API Key

在 `utils.py` 中填入你的 API Key：

```python
# DeepSeek API Keys（必填，支持多 Key 轮询）
DEEPSEEK_API_KEYS = [
    "sk-your-key-here",
]

# 可选：提升数据源覆盖率
CORE_API_KEY = ""      # https://core.ac.uk/services/api
PUBMED_API_KEY = ""    # https://www.ncbi.nlm.nih.gov/account/
```

### 启动应用

```bash
streamlit run app.py
```

打开浏览器访问 `http://localhost:8501`

---

## 使用流程

1. **选择模式** — 在首页根据需求选择快速、标准或狂暴模式
2. **上传内容** — 粘贴论文文本，或上传 PDF / DOCX / TXT / MD 文件
3. **等待分析** — AI 自动识别引用缺口并检索推荐文献（可随时暂停）
4. **继续追问** — 分析完成后在底部输入框追问，深入探讨任意引用细节

---

## 项目结构

```
拾遗补阙/
├── app.py              # 应用入口：全局配置、CSS、侧边栏、多页路由
├── auth.py             # 用户认证：SQLite + PBKDF2 密码哈希
├── utils.py            # 核心逻辑：LLM 调用、学术 API、分析流程
├── pages/
│   ├── home.py         # 首页：欢迎页 + 模式选择卡片
│   ├── action.py       # 分析页：文件上传、流式输出、追问对话
│   └── admin.py        # 后台管理：用户管理、使用统计、操作日志
└── .gitignore
```

---

## 账户系统

- 支持注册 / 登录，密码使用 PBKDF2-SHA256 + 随机盐哈希存储
- 默认管理员账号：`admin` / `admin123`（首次运行自动创建，**请及时修改密码**）
- 管理员可在后台管理用户状态（启用/禁用）、重置密码、查看使用日志
- 未登录用户默认以游客身份使用全部功能

---

## 技术栈

| 类别 | 技术 |
|------|------|
| 前端框架 | [Streamlit](https://streamlit.io/) |
| LLM | [DeepSeek](https://www.deepseek.com/)（`deepseek-reasoner`） |
| 数据库 | SQLite（用户数据） |
| 学术 API | OpenAlex、CrossRef、Semantic Scholar、CORE、AMiner、Europe PMC、DOAJ、Fatcat、PubMed、arXiv |
| 文件解析 | PyMuPDF（PDF）、python-docx（DOCX） |

---

## 注意事项

- `users.db` 包含用户数据，已加入 `.gitignore`，请勿上传至公开仓库
- DeepSeek API Key 硬编码在 `utils.py` 中，生产环境建议改用环境变量或 `st.secrets`
- 狂暴模式并发请求量较大，注意 API 速率限制

---

## 关于

**拾遗补阙工作组**  
"繁星"哲学伦理学工坊 · 子项目  
大连逍遥游咨询服务有限公司 · 旗下产品

联系我们：[xiaoyao_TX@126.com](mailto:xiaoyao_TX@126.com)
