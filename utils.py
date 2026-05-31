"""
拾遗补阙 · 共享业务逻辑
所有页面共用的常量、API 客户端、Prompt、工具函数。
"""

import io
import json
import re
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from openai import OpenAI

# ==================== 配置 ====================

DEEPSEEK_API_KEYS = [
    "sk-48d8f9ab0b5be55014d35c14962cba1bec41ceea33e4246c",
    "sk-3bb15ba29dad86fef5d9d38049a7d97057962f16cdf620fe",
    "sk-5a7c9dc5ba240276569661a0a790d2d1e69eadc797e8668c",
    "sk-e6bc6c7136c31a1091e87630e60e29a59637c64dd64187ed",
    "sk-a1391f2b79b7dc5c83dbcf252600c6b47946a94e207bc024",
    "sk-7ef7ca2ead323b41e872671b2b16bef1e4e410c8195da3c1",
    "sk-d643ed076ddded130f58f6120c1b3fe7662010421fd14d4a",
]
# 兼容旧代码：保留单 Key 变量（指向第一个）
DEEPSEEK_API_KEY = DEEPSEEK_API_KEYS[0]

# CORE API 免费密钥（https://core.ac.uk/services/api 注册获取）
CORE_API_KEY = ""  # TODO: 填入你的 CORE API Key

# AMiner 开放平台 Token（https://open.aminer.cn/open/board?tab=control 免费注册获取）
AMINER_TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJleHAiOjE3ODI3MjMyNjUsInRpbWVzdGFtcCI6MTc4MDEzMTI2NiwidXNlcl9pZCI6IjZhMWFhNTRjZDk5YzE0Yjc3YWRiZTJkOCJ9.YBetAeJIEvPx5tA4Tp03qkm6VpR2skyZESXZoC4ukN0"

# PubMed / NCBI E-utilities API Key（https://www.ncbi.nlm.nih.gov/account/ 免费注册获取）
PUBMED_API_KEY = ""  # TODO: 填入你的 PubMed API Key（可选，不填则限速 3req/s）

LLM_TIMEOUT = 90
API_TIMEOUT = 15
WIKI_TIMEOUT = 10
CHUNK_MAX_CHARS = 2000
MAX_RETRIES = 2
RETRY_DELAY = 3
# 并发 LLM 评估的最大线程数（自动适配 Key 数量，不再硬限制）
LLM_MAX_WORKERS = max(len(DEEPSEEK_API_KEYS), 4)

# ==================== 分析模式配置 ====================

MODE_CONFIG = {
    "quick": {
        "label": "快速模式",
        "max_candidates": 10,       # 每处缺口最多送评 10 篇
        "per_source_results": 3,    # 每个数据源每次查询取 3 篇
        "sources": ["openalex", "crossref", "semantic_scholar"],
        "concurrent": True,         # 所有模式都启用并发搜索
        "query_expand": False,      # 不扩展关键词
    },
    "standard": {
        "label": "标准模式",
        "max_candidates": 25,       # 每处缺口最多送评 25 篇
        "per_source_results": 5,    # 每个数据源每次查询取 5 篇
        "sources": [
            "openalex", "crossref", "semantic_scholar",
            "core", "aminer", "europe_pmc", "doaj", "fatcat", "pubmed",
        ],
        "concurrent": True,         # 所有模式都启用并发搜索
        "query_expand": False,
    },
    "fury": {
        "label": "狂暴模式",
        "max_candidates": 50,       # 每处缺口最多送评 50 篇
        "per_source_results": 8,    # 每个数据源每次查询取 8 篇
        "sources": [
            "openalex", "crossref", "semantic_scholar",
            "core", "aminer", "europe_pmc", "doaj", "fatcat", "pubmed",
            "arxiv",
        ],
        "concurrent": True,         # 启用多线程并发
        "max_workers": 12,          # 最大并发线程数
        "query_expand": True,       # 扩展关键词：中英文各取 4 组
    },
}


def get_mode_config() -> dict:
    """获取当前分析模式的配置。"""
    import streamlit as st
    mode = st.session_state.get("analysis_mode", "standard")
    return MODE_CONFIG.get(mode, MODE_CONFIG["standard"])


# ==================== 多 Key 客户端池 ====================


class ClientPool:
    """线程安全的 OpenAI 客户端轮询池。
    每个 API Key 创建独立的 OpenAI client，通过 round-robin 分配，
    避免单 Key 并发限制和单 client 连接争用。
    """

    def __init__(self, api_keys: list, base_url: str, timeout: int):
        self._clients = []
        for key in api_keys:
            c = OpenAI(api_key=key, base_url=base_url, timeout=timeout)
            self._clients.append(c)
        self._index = 0
        self._lock = threading.Lock()

    def get(self) -> OpenAI:
        """获取下一个可用的 client（round-robin）。"""
        with self._lock:
            c = self._clients[self._index % len(self._clients)]
            self._index += 1
            return c

    @property
    def size(self) -> int:
        return len(self._clients)


client_pool = ClientPool(
    api_keys=DEEPSEEK_API_KEYS,
    base_url="https://tokendance.space/gateway/v1",
    timeout=LLM_TIMEOUT,
)

# 兼容旧代码：保留单 client 变量（指向池中第一个）
client = client_pool.get()


# ==================== Streamlit 线程上下文修复 ====================


def _get_script_run_ctx():
    """获取当前线程的 Streamlit ScriptRunContext（兼容不同版本）。"""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        return get_script_run_ctx()
    except ImportError:
        try:
            from streamlit.script_run_context import get_script_run_ctx
            return get_script_run_ctx()
        except ImportError:
            return None


def _add_script_run_ctx(thread, ctx):
    """将主线程的 ScriptRunContext 附加到工作线程（消除 missing ScriptRunContext 警告）。"""
    if ctx is None:
        return
    try:
        from streamlit.runtime.scriptrunner import add_script_run_ctx
        add_script_run_ctx(thread, ctx)
    except ImportError:
        try:
            from streamlit.script_run_context import add_script_run_ctx
            add_script_run_ctx(thread, ctx)
        except ImportError:
            pass


class StContextThreadPoolExecutor(ThreadPoolExecutor):
    """自动将 Streamlit ScriptRunContext 传播到工作线程的 ThreadPoolExecutor。
    解决 'missing ScriptRunContext' 警告。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._st_ctx = _get_script_run_ctx()

    def submit(self, fn, /, *args, **kwargs):
        future = super().submit(self._wrap(fn), *args, **kwargs)
        return future

    def _wrap(self, fn):
        ctx = self._st_ctx

        def wrapper(*args, **kwargs):
            # 在工作线程启动后，将上下文绑定到当前线程
            _add_script_run_ctx(threading.current_thread(), ctx)
            return fn(*args, **kwargs)

        return wrapper

# ==================== Prompt ====================

PROMPT_FIND_GAPS = """你是一个学术论文审稿助手，专注于人文社科领域。

任务：阅读以下论文草稿，找出所有「提出了事实性主张、引用了他人观点、或依赖了特定理论框架，但缺少引用来源」的句子。

宁缺毋滥：只输出你高度确信需要引用支撑的句子，不确定的不要输出。

对每个识别出的句子，输出以下 JSON 数组（不要输出任何其他文字）：
[
  {
    "sentence": "原文句子",
    "location": "第X段",
    "type": "事实性主张 / 他人观点 / 理论框架引用 / 数据引用",
    "severity": "必须引用 / 建议引用 / 可选引用",
    "severity_reason": "一句话说明为什么是这个严重程度",
    "concept": "涉及的核心概念或人物名（用于百科查询，留空则为null）",
    "search_queries_zh": ["中文关键词组合1", "中文关键词组合2"],
    "search_queries_en": ["English keyword combo 1", "English keyword combo 2"]
  }
]

severity 判断标准：
- "必须引用"：核心论点、关键数据断言、直接转述他人观点，缺少引用会构成学术规范问题
- "建议引用"：重要的背景性论述，引用能显著增强论证说服力
- "可选引用"：偏常识但仍有学术讨论空间的表述，引用可锦上添花"""

PROMPT_EVALUATE = """你是人文社科领域的文献匹配专家。

以下是论文中一个需要引用支撑的句子，以及通过学术检索（OpenAlex、CrossRef、Semantic Scholar、CORE、AMiner、Europe PMC、DOAJ、Fatcat、PubMed）找到的候选文献列表和百科背景信息。
候选文献可能附带摘要（abstract），请充分利用摘要内容来判断文献与待支撑句子的相关性和匹配度。
请对每篇候选文献评分（1-5）并说明推荐理由。只保留评分 >= 3 的文献，按评分降序排列。

需要支撑的句子：{sentence}
句子类型：{gap_type}

百科背景信息：
{wiki_context}

候选文献（含摘要和来源）：
{candidates_json}

输出 JSON 数组（不要输出任何其他文字）：
[
  {{
    "title": "论文标题",
    "authors": "作者",
    "year": "年份",
    "doi": "DOI",
    "source": "数据来源（OpenAlex/CrossRef/Semantic Scholar/CORE/AMiner/Europe PMC/DOAJ/Fatcat/PubMed）",
    "score": 5,
    "reason": "一句话推荐理由（如参考了摘要内容请说明）",
    "cite_as": "直接引用 / 背景引用 / 对比引用",
    "rewrite_suggestion": "将原文句子改写为嵌入该引用的版本，使用（作者, 年份）格式标注",
    "cite_gbt7714": "按 GB/T 7714 格式生成的参考文献条目",
    "cite_apa": "按 APA 第7版格式生成的参考文献条目",
    "cite_mla": "按 MLA 第9版格式生成的参考文献条目"
  }}
]
如果没有评分>=3的文献，返回空数组 []"""

PROMPT_FOLLOWUP = """你是一个学术论文审稿助手，专注于人文社科领域。

以下是之前对论文的分析结果和对话历史。用户现在有一个追问，请基于已有上下文回答。
回答要求：简洁、专业、直接可用。如果用户要求查找更多文献或修改建议，请给出具体内容。

之前的论文草稿（摘要）：
{paper_summary}

之前的分析结果：
{analysis_summary}

对话历史：
{chat_history}

用户追问：{question}"""

PROMPT_DIAGNOSIS = """你是人文社科领域的学术论文审稿专家。

以下是对一篇论文草稿的引用缺口分析结果。请基于这些结果，撰写一份 200 字以内的整体诊断报告。

要求：
1. 概括论文引用体系的主要薄弱环节（如集中在哪些段落、哪类论述）
2. 统计缺口类型分布（事实性主张/他人观点/理论框架/数据引用各占多少）
3. 统计严重程度分布（必须引用/建议引用/可选引用各占多少）
4. 给出 2-3 条针对性的改进建议（如"引言部分理论框架缺口较多，建议补充文献综述"）
5. 用简洁专业的中文撰写，直接给出报告正文，不要输出 JSON

论文草稿摘要（前500字）：
{paper_summary}

缺口分析汇总：
{gaps_summary}"""

# ==================== 自定义异常 ====================


class AgentTimeoutError(Exception):
    pass


class AnalysisPausedError(Exception):
    """用户点击暂停时抛出，中断当前分析流程"""
    pass


# ==================== Session State ====================


def init_session_state():
    """在每个页面的最顶部调用，确保所有 key 都被初始化。"""
    import streamlit as st
    defaults = {
        "messages": [],
        "paper_text": "",
        "analysis_results": [],
        "show_thinking": True,
        "analysis_done": False,
        "paused": False,
        "pause_requested": False,
        "pending_gaps": [],
        "completed_gap_index": 0,
        "input_widget_gen": 0,
        "parsed_paper_text": "",
        "analysis_mode": "standard",
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def reset_analysis_state():
    import streamlit as st
    st.session_state.analysis_results = []
    st.session_state.analysis_done = False
    st.session_state.paused = False
    st.session_state.pause_requested = False
    st.session_state.pending_gaps = []
    st.session_state.completed_gap_index = 0


def start_new_analysis():
    import streamlit as st
    st.session_state.messages = []
    st.session_state.paper_text = ""
    st.session_state.parsed_paper_text = ""
    st.session_state.input_widget_gen += 1
    reset_analysis_state()


# ==================== 暂停控制 ====================


def is_paused() -> bool:
    import streamlit as st
    return st.session_state.get("pause_requested", False)


def check_pause():
    if is_paused():
        raise AnalysisPausedError()


# ==================== LLM 调用 ====================


def call_llm_stream(system_prompt: str, user_content: str,
                    thinking_container=None, status_container=None,
                    _client=None) -> str:
    """调用 LLM（流式）。_client 可指定使用的 OpenAI 客户端，为 None 时从池中自动获取。"""
    llm_client = _client or client_pool.get()
    last_error = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            if attempt > 0:
                msg = f"第 {attempt + 1} 次尝试（共 {MAX_RETRIES + 1} 次）..."
                if status_container:
                    status_container.write(msg)
                if thinking_container:
                    thinking_container.markdown(f"*{msg}*")
                time.sleep(RETRY_DELAY)

            stream = llm_client.chat.completions.create(
                model="deepseek-v4-pro",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                temperature=0.2,
                stream=True,
            )

            full_response = ""
            thinking_text = ""

            for chunk in stream:
                delta = chunk.choices[0].delta if chunk.choices else None
                if delta is None:
                    continue

                reasoning = getattr(delta, "reasoning_content", None)
                if reasoning and thinking_container is not None:
                    thinking_text += reasoning
                    display_text = thinking_text[-2000:]
                    display_html = (
                        display_text
                        .replace("&", "&amp;")
                        .replace("<", "&lt;")
                        .replace(">", "&gt;")
                        .replace("\n", "<br>")
                    )
                    thinking_container.markdown(
                        f"""<div style="
                            padding: 8px 0; font-size: 0.85em; line-height: 1.8;
                            color: #aaa; word-wrap: break-word; overflow-wrap: break-word;
                            white-space: normal; max-width: 100%;
                            max-height: 400px; overflow-y: auto;
                        ">{display_html}</div>""",
                        unsafe_allow_html=True
                    )

                content = delta.content
                if content:
                    full_response += content

            return full_response

        except Exception as e:
            last_error = e
            error_msg = str(e)
            is_524 = "524" in error_msg
            is_timeout = "timeout" in error_msg.lower() or "timed out" in error_msg.lower()
            if is_524 or is_timeout:
                if attempt < MAX_RETRIES:
                    # 重试时切换到另一个 client，分散压力
                    llm_client = client_pool.get()
                    continue
                raise AgentTimeoutError(
                    f"LLM 调用超时（已重试 {MAX_RETRIES} 次）。"
                    f"错误码：{'524 代理网关超时' if is_524 else '连接超时'}。"
                    f"输入文本约 {len(user_content)} 字符，建议缩短后重试。"
                )
            raise AgentTimeoutError(f"LLM 调用失败：{e}")
    raise AgentTimeoutError(f"LLM 调用失败：{last_error}")


def call_llm_stream_chat(system_prompt: str, user_content: str,
                         response_container=None, thinking_container=None,
                         _client=None) -> str:
    """对话式 LLM 调用（流式）。_client 可指定使用的 OpenAI 客户端。"""
    llm_client = _client or client_pool.get()
    last_error = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            if attempt > 0:
                time.sleep(RETRY_DELAY)

            stream = llm_client.chat.completions.create(
                model="deepseek-v4-pro",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                temperature=0.4,
                stream=True,
            )

            full_response = ""
            thinking_text = ""

            for chunk in stream:
                delta = chunk.choices[0].delta if chunk.choices else None
                if delta is None:
                    continue

                reasoning = getattr(delta, "reasoning_content", None)
                if reasoning and thinking_container is not None:
                    thinking_text += reasoning
                    display_text = thinking_text[-2000:]
                    display_html = (
                        display_text
                        .replace("&", "&amp;")
                        .replace("<", "&lt;")
                        .replace(">", "&gt;")
                        .replace("\n", "<br>")
                    )
                    thinking_container.markdown(
                        f"""<div style="
                            padding: 8px 0; font-size: 0.85em; line-height: 1.8;
                            color: #aaa; word-wrap: break-word; overflow-wrap: break-word;
                            white-space: normal; max-width: 100%;
                            max-height: 300px; overflow-y: auto;
                        ">{display_html}</div>""",
                        unsafe_allow_html=True
                    )

                content = delta.content
                if content:
                    full_response += content
                    if response_container:
                        response_container.markdown(full_response + "|")

            if response_container:
                response_container.markdown(full_response)

            return full_response

        except Exception as e:
            last_error = e
            error_msg = str(e)
            is_524 = "524" in error_msg
            is_timeout = "timeout" in error_msg.lower() or "timed out" in error_msg.lower()
            if is_524 or is_timeout:
                if attempt < MAX_RETRIES:
                    llm_client = client_pool.get()
                    continue
                raise AgentTimeoutError(
                    f"LLM 调用超时（已重试 {MAX_RETRIES} 次）。建议缩短输入后重试。"
                )
            raise AgentTimeoutError(f"LLM 调用失败：{e}")
    raise AgentTimeoutError(f"LLM 调用失败：{last_error}")


# ==================== 外部数据源 ====================


def _reconstruct_abstract(inverted_index: dict) -> str:
    """从 OpenAlex 的 abstract_inverted_index 还原摘要文本。"""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    word_positions = []
    for word, positions in inverted_index.items():
        for pos in positions:
            word_positions.append((pos, word))
    word_positions.sort(key=lambda x: x[0])
    return " ".join(w for _, w in word_positions)


def search_openalex(query: str, max_results: int = 5) -> list:
    url = "https://api.openalex.org/works"
    params = {"search": query, "per_page": max_results, "mailto": "hackathon@example.com"}
    try:
        resp = requests.get(url, params=params, timeout=API_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        results = []
        for work in data.get("results", []):
            authors = ", ".join(
                a.get("author", {}).get("display_name", "Unknown")
                for a in work.get("authorships", [])[:3]
            )
            if len(work.get("authorships", [])) > 3:
                authors += " et al."
            abstract_text = _reconstruct_abstract(work.get("abstract_inverted_index"))
            results.append({
                "title": work.get("title", "无标题"),
                "authors": authors,
                "year": work.get("publication_year", "未知"),
                "doi": work.get("doi", "无DOI"),
                "abstract": abstract_text or "",
                "cited_by_count": work.get("cited_by_count", 0),
                "source": "OpenAlex",
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"OpenAlex 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 OpenAlex 服务"}]
    except Exception as e:
        return [{"error": str(e)}]


def search_crossref(query: str, max_results: int = 5) -> list:
    """通过 CrossRef 开放 API 检索学术文献（支持中英文，含摘要和 DOI）。"""
    url = "https://api.crossref.org/works"
    params = {
        "query": query,
        "rows": max_results,
        "mailto": "hackathon@example.com",
        "select": "DOI,title,author,published-print,published-online,abstract,is-referenced-by-count",
    }
    try:
        resp = requests.get(url, params=params, timeout=API_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        results = []
        for item in data.get("message", {}).get("items", []):
            title = (item.get("title") or ["无标题"])[0]
            raw_authors = item.get("author", [])
            authors = ", ".join(
                f"{a.get('family', '')} {a.get('given', '')}".strip()
                for a in raw_authors[:3]
            )
            if len(raw_authors) > 3:
                authors += " et al."
            # 提取年份：优先 published-print，其次 published-online，再次 created
            date_parts = (
                item.get("published-print", {}).get("date-parts")
                or item.get("published-online", {}).get("date-parts")
                or item.get("created", {}).get("date-parts")
                or [[None]]
            )
            year = date_parts[0][0] if date_parts and date_parts[0] else "未知"
            # 摘要：CrossRef 返回的可能带 JATS XML 标签，做简单清理
            raw_abstract = item.get("abstract", "") or ""
            abstract = re.sub(r"<[^>]+>", "", raw_abstract).strip()
            results.append({
                "title": title,
                "authors": authors,
                "year": str(year),
                "doi": item.get("DOI", "无DOI"),
                "abstract": abstract,
                "cited_by_count": item.get("is-referenced-by-count", 0),
                "source": "CrossRef",
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"CrossRef 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 CrossRef 服务"}]
    except Exception as e:
        return [{"error": f"CrossRef 搜索异常：{e}"}]


def search_semantic_scholar(query: str, max_results: int = 5) -> list:
    """通过 Semantic Scholar 开放 API 检索学术文献（支持中英文，含摘要）。"""
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": query,
        "limit": max_results,
        "fields": "title,authors,year,abstract,externalIds,citationCount",
    }
    headers = {"User-Agent": "AcademicBot/1.0 (research@example.com)"}
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=API_TIMEOUT)
        if resp.status_code == 429:
            # 触发限流，等待后重试一次
            time.sleep(5)
            resp = requests.get(url, params=params, headers=headers, timeout=API_TIMEOUT)
        if resp.status_code == 429:
            return [{"error": "Semantic Scholar 限流，暂时跳过"}]
        resp.raise_for_status()
        data = resp.json()
        results = []
        for paper in data.get("data", []):
            raw_authors = paper.get("authors", [])
            authors = ", ".join(a.get("name", "") for a in raw_authors[:3])
            if len(raw_authors) > 3:
                authors += " et al."
            ext_ids = paper.get("externalIds", {}) or {}
            doi = ext_ids.get("DOI", "无DOI")
            results.append({
                "title": paper.get("title", "无标题"),
                "authors": authors,
                "year": str(paper.get("year", "未知")),
                "doi": doi,
                "abstract": paper.get("abstract", "") or "",
                "cited_by_count": paper.get("citationCount", 0),
                "source": "Semantic Scholar",
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"Semantic Scholar 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 Semantic Scholar 服务"}]
    except Exception as e:
        return [{"error": f"Semantic Scholar 搜索异常：{e}"}]


def search_core(query: str, max_results: int = 5) -> list:
    """通过 CORE API v3 检索开放获取学术文献（覆盖全球 OA 仓库，含部分中文资源）。
    需要免费 API Key，注册地址：https://core.ac.uk/services/api
    """
    if not CORE_API_KEY:
        return [{"error": "CORE API Key 未配置，跳过 CORE 检索"}]
    url = "https://api.core.ac.uk/v3/search/works"
    params = {"q": query, "limit": max_results}
    headers = {"Authorization": f"Bearer {CORE_API_KEY}"}
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=API_TIMEOUT)
        if resp.status_code == 401:
            return [{"error": "CORE API Key 无效，请检查配置"}]
        if resp.status_code == 429:
            return [{"error": "CORE API 限流，暂时跳过"}]
        resp.raise_for_status()
        data = resp.json()
        results = []
        for work in data.get("results", []):
            # 提取作者列表
            raw_authors = work.get("authors", [])
            if raw_authors and isinstance(raw_authors[0], dict):
                authors = ", ".join(
                    a.get("name", "") for a in raw_authors[:3]
                )
            else:
                authors = ", ".join(str(a) for a in raw_authors[:3])
            if len(raw_authors) > 3:
                authors += " et al."
            # 提取年份
            year = work.get("yearPublished") or work.get("publishedDate", "")[:4] or "未知"
            # 提取 DOI
            doi = "无DOI"
            for eid in work.get("identifiers", []):
                if isinstance(eid, str) and "doi.org" in eid:
                    doi = eid.replace("https://doi.org/", "")
                    break
            if doi == "无DOI":
                doi = work.get("doi") or "无DOI"
            results.append({
                "title": work.get("title", "无标题"),
                "authors": authors,
                "year": str(year),
                "doi": doi,
                "abstract": (work.get("abstract") or "")[:500],
                "cited_by_count": work.get("citationCount", 0),
                "source": "CORE",
                "download_url": work.get("downloadUrl", ""),
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"CORE 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 CORE 服务"}]
    except Exception as e:
        return [{"error": f"CORE 搜索异常：{e}"}]


def search_aminer(query: str, max_results: int = 5) -> list:
    """通过 AMiner 开放平台检索学术文献（清华大学，中英文学术论文覆盖极佳）。
    免费注册获取 Token：https://open.aminer.cn/open/board?tab=control
    """
    if not AMINER_TOKEN:
        return [{"error": "AMiner Token 未配置，跳过 AMiner 检索"}]
    url = "https://datacenter.aminer.cn/gateway/open_platform/api/paper/search"
    params = {"title": query, "size": max_results}
    headers = {"Authorization": f"Bearer {AMINER_TOKEN}"}
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=API_TIMEOUT)
        if resp.status_code == 401:
            return [{"error": "AMiner Token 无效，请检查配置"}]
        if resp.status_code == 429:
            return [{"error": "AMiner 限流，暂时跳过"}]
        resp.raise_for_status()
        data = resp.json()
        items = data.get("data", data.get("result", []))
        if isinstance(items, dict):
            items = items.get("papers", items.get("items", []))
        if not isinstance(items, list):
            return []
        results = []
        for paper in items[:max_results]:
            raw_authors = paper.get("authors", [])
            if raw_authors and isinstance(raw_authors[0], dict):
                authors = ", ".join(a.get("name", "") for a in raw_authors[:3])
            else:
                authors = ", ".join(str(a) for a in raw_authors[:3])
            if len(raw_authors) > 3:
                authors += " et al."
            doi = paper.get("doi") or "无DOI"
            year = paper.get("year") or paper.get("pub_year") or "未知"
            results.append({
                "title": paper.get("title", "无标题"),
                "authors": authors,
                "year": str(year),
                "doi": doi,
                "abstract": (paper.get("abstract") or "")[:500],
                "cited_by_count": paper.get("n_citation", 0),
                "source": "AMiner",
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"AMiner 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 AMiner 服务"}]
    except Exception as e:
        return [{"error": f"AMiner 搜索异常：{e}"}]


def search_europe_pmc(query: str, max_results: int = 5) -> list:
    """通过 Europe PMC 开放 API 检索学术文献（无需 Key，覆盖生物医学及更广领域）。"""
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
    params = {
        "query": query,
        "format": "json",
        "pageSize": max_results,
        "resultType": "core",  # 返回完整元数据含摘要
    }
    try:
        resp = requests.get(url, params=params, timeout=API_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        results = []
        for item in data.get("resultList", {}).get("result", []):
            authors = item.get("authorString", "未知作者")
            # 截断过长的作者列表
            if len(authors) > 100:
                authors = authors[:100] + " et al."
            doi = item.get("doi") or "无DOI"
            year = item.get("pubYear") or "未知"
            results.append({
                "title": item.get("title", "无标题"),
                "authors": authors,
                "year": str(year),
                "doi": doi,
                "abstract": (item.get("abstractText") or "")[:500],
                "cited_by_count": item.get("citedByCount", 0),
                "source": "Europe PMC",
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"Europe PMC 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 Europe PMC 服务"}]
    except Exception as e:
        return [{"error": f"Europe PMC 搜索异常：{e}"}]


def search_doaj(query: str, max_results: int = 5) -> list:
    """通过 DOAJ 开放 API 检索开放获取期刊文献（无需 Key，含部分中文 OA 期刊）。"""
    url = f"https://doaj.org/api/search/articles/{requests.utils.quote(query)}"
    params = {"pageSize": max_results}
    try:
        resp = requests.get(url, params=params, timeout=API_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        results = []
        for item in data.get("results", []):
            bibjson = item.get("bibjson", {})
            title = bibjson.get("title", "无标题")
            raw_authors = bibjson.get("author", [])
            authors = ", ".join(
                a.get("name", "") for a in raw_authors[:3]
            )
            if len(raw_authors) > 3:
                authors += " et al."
            # 提取 DOI
            doi = "无DOI"
            for ident in bibjson.get("identifier", []):
                if ident.get("type") == "doi":
                    doi = ident.get("id", "无DOI")
                    break
            year = bibjson.get("year") or "未知"
            abstract = bibjson.get("abstract") or ""
            journal_title = bibjson.get("journal", {}).get("title", "")
            results.append({
                "title": title,
                "authors": authors,
                "year": str(year),
                "doi": doi,
                "abstract": abstract[:500],
                "cited_by_count": 0,  # DOAJ 不提供引用数
                "source": "DOAJ",
                "journal": journal_title,
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"DOAJ 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 DOAJ 服务"}]
    except Exception as e:
        return [{"error": f"DOAJ 搜索异常：{e}"}]


def search_fatcat(query: str, max_results: int = 5) -> list:
    """通过 Fatcat（Internet Archive）开放 API 检索学术文献（无需 Key，含全文链接）。"""
    url = "https://api.fatcat.wiki/v0/release/search"
    params = {"q": query, "limit": max_results}
    try:
        resp = requests.get(url, params=params, timeout=API_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        results = []
        for hit in data.get("results", []):
            raw_authors = hit.get("contribs", [])
            authors = ", ".join(
                c.get("raw_name", "") for c in raw_authors[:3]
            )
            if len(raw_authors) > 3:
                authors += " et al."
            # 提取 DOI 和其他外部 ID
            ext_ids = hit.get("ext_ids", {}) or {}
            doi = ext_ids.get("doi") or "无DOI"
            year = str(hit.get("release_year", "未知"))
            # 提取全文 URL
            best_url = ""
            for url_obj in hit.get("urls", []):
                if isinstance(url_obj, dict):
                    best_url = url_obj.get("url", "")
                    break
            results.append({
                "title": hit.get("title", "无标题"),
                "authors": authors,
                "year": year,
                "doi": doi,
                "abstract": "",  # Fatcat 搜索结果不含摘要
                "cited_by_count": 0,
                "source": "Fatcat",
                "download_url": best_url,
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"Fatcat 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 Fatcat 服务"}]
    except Exception as e:
        return [{"error": f"Fatcat 搜索异常：{e}"}]


def search_pubmed(query: str, max_results: int = 5) -> list:
    """通过 PubMed / NCBI E-utilities 检索生物医学文献（免费，可选 API Key 提速）。"""
    # 第一步：ESearch 获取 PMID 列表
    esearch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    params = {
        "db": "pubmed",
        "term": query,
        "retmax": max_results,
        "retmode": "json",
    }
    if PUBMED_API_KEY:
        params["api_key"] = PUBMED_API_KEY
    try:
        resp = requests.get(esearch_url, params=params, timeout=API_TIMEOUT)
        resp.raise_for_status()
        search_data = resp.json()
        id_list = search_data.get("esearchresult", {}).get("idlist", [])
        if not id_list:
            return []
        # 第二步：ESummary 获取文献元数据
        esummary_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
        params2 = {
            "db": "pubmed",
            "id": ",".join(id_list),
            "retmode": "json",
        }
        if PUBMED_API_KEY:
            params2["api_key"] = PUBMED_API_KEY
        resp2 = requests.get(esummary_url, params=params2, timeout=API_TIMEOUT)
        resp2.raise_for_status()
        summary_data = resp2.json()
        results = []
        for pmid in id_list:
            doc = summary_data.get("result", {}).get(pmid, {})
            if not doc or isinstance(doc, str):
                continue
            raw_authors = doc.get("authors", [])
            authors = ", ".join(a.get("name", "") for a in raw_authors[:3])
            if len(raw_authors) > 3:
                authors += " et al."
            # 提取年份和 DOI
            pub_date = doc.get("pubdate", "")
            year = pub_date[:4] if pub_date else "未知"
            doi = "无DOI"
            for aid in doc.get("articleids", []):
                if aid.get("idtype") == "doi":
                    doi = aid.get("value", "无DOI")
                    break
            results.append({
                "title": doc.get("title", "无标题"),
                "authors": authors,
                "year": year,
                "doi": doi,
                "abstract": "",  # ESummary 不返回摘要，需 EFetch 获取
                "cited_by_count": 0,
                "source": "PubMed",
                "journal": doc.get("fulljournalname", ""),
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"PubMed 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 PubMed 服务"}]
    except Exception as e:
        return [{"error": f"PubMed 搜索异常：{e}"}]


def search_arxiv(query: str, max_results: int = 5) -> list:
    """通过 arXiv API 检索学术预印本（免费，无需 Key，覆盖自然科学及部分社科领域）。"""
    import xml.etree.ElementTree as ET
    url = "http://export.arxiv.org/api/query"
    params = {
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    try:
        resp = requests.get(url, params=params, timeout=API_TIMEOUT)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        results = []
        for entry in root.findall("atom:entry", ns):
            title = entry.find("atom:title", ns)
            title_text = title.text.strip().replace("\n", " ") if title is not None and title.text else "无标题"
            # 作者
            authors_els = entry.findall("atom:author/atom:name", ns)
            author_names = [a.text for a in authors_els[:3] if a.text]
            if len(authors_els) > 3:
                author_names.append("et al.")
            authors = ", ".join(author_names) or "未知作者"
            # 年份
            published = entry.find("atom:published", ns)
            year = published.text[:4] if published is not None and published.text else "未知"
            # 摘要
            summary = entry.find("atom:summary", ns)
            abstract = summary.text.strip().replace("\n", " ")[:500] if summary is not None and summary.text else ""
            # DOI：arXiv 条目通常无 DOI，用 arXiv ID 替代
            arxiv_id = ""
            id_el = entry.find("atom:id", ns)
            if id_el is not None and id_el.text:
                arxiv_id = id_el.text.split("/abs/")[-1]
            # 尝试从 link 中找 DOI
            doi = "无DOI"
            for link in entry.findall("atom:link", ns):
                href = link.get("href", "")
                if "doi.org" in href:
                    doi = href.replace("https://doi.org/", "").replace("http://doi.org/", "")
                    break
            if doi == "无DOI" and arxiv_id:
                doi = f"arXiv:{arxiv_id}"
            results.append({
                "title": title_text,
                "authors": authors,
                "year": year,
                "doi": doi,
                "abstract": abstract,
                "cited_by_count": 0,
                "source": "arXiv",
            })
        return results
    except requests.exceptions.Timeout:
        return [{"error": f"arXiv 搜索超时（{API_TIMEOUT}秒）"}]
    except requests.exceptions.ConnectionError:
        return [{"error": "无法连接 arXiv 服务"}]
    except Exception as e:
        return [{"error": f"arXiv 搜索异常：{e}"}]


def search_baike(concept: str) -> str:
    """通过快懂百科（baike.com）查询概念背景信息，国内可直接访问。"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    }
    url = f"https://www.baike.com/wiki/{requests.utils.quote(concept)}"
    try:
        resp = requests.get(url, headers=headers, timeout=WIKI_TIMEOUT, allow_redirects=True)
        if resp.status_code == 200:
            desc_match = re.search(
                r'<meta\s+name="description"\s+content="([^"]+)"', resp.text
            )
            if desc_match:
                desc = desc_match.group(1).strip()
                if desc and len(desc) > 10:
                    return f"[快懂百科 · {concept}] {desc[:500]}"
    except requests.exceptions.Timeout:
        return f"[快懂百科] 查询超时"
    except Exception:
        pass
    return "未找到相关百科条目"


# ==================== 分析流程 ====================


def split_text_into_chunks(text: str, max_chars: int = CHUNK_MAX_CHARS) -> list:
    paragraphs = re.split(r'\n\s*\n', text.strip())
    chunks = []
    current_chunk = ""
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        if len(current_chunk) + len(para) + 2 <= max_chars:
            current_chunk = current_chunk + "\n\n" + para if current_chunk else para
        else:
            if current_chunk:
                chunks.append(current_chunk)
            if len(para) > max_chars:
                sentences = re.split(r'(?<=[。！？.!?])', para)
                sub_chunk = ""
                for sent in sentences:
                    if len(sub_chunk) + len(sent) <= max_chars:
                        sub_chunk += sent
                    else:
                        if sub_chunk:
                            chunks.append(sub_chunk)
                        sub_chunk = sent
                current_chunk = sub_chunk
            else:
                current_chunk = para
    if current_chunk:
        chunks.append(current_chunk)
    return chunks if chunks else [text]


def find_gaps(paper_text: str, thinking_container=None, status_container=None) -> list:
    text_len = len(paper_text)
    if text_len <= CHUNK_MAX_CHARS:
        raw = call_llm_stream(PROMPT_FIND_GAPS, paper_text,
                              thinking_container=thinking_container,
                              status_container=status_container)
        return _parse_gaps_response(raw)

    chunks = split_text_into_chunks(paper_text)
    total = len(chunks)
    if status_container:
        status_container.write(f"论文较长（{text_len} 字），已拆分为 {total} 段分析...")

    # 多 Key 时并发分析各段，充分利用 Key 池
    if client_pool.size > 1 and total > 1:
        max_workers = min(client_pool.size, total, LLM_MAX_WORKERS)
        if status_container:
            status_container.write(
                f"使用 {max_workers} 路并发识别缺口（共 {total} 段）..."
            )

        all_gaps = []
        chunk_results = {}  # {idx: gaps_list}

        def _analyze_chunk(idx, chunk):
            chunk_prompt = f"[这是论文的第 {idx + 1}/{total} 部分]\n\n{chunk}"
            raw = call_llm_stream(PROMPT_FIND_GAPS, chunk_prompt,
                                  thinking_container=None,
                                  status_container=None)
            return idx, _parse_gaps_response(raw)

        with StContextThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(_analyze_chunk, idx, chunk): idx
                for idx, chunk in enumerate(chunks)
            }
            for future in as_completed(futures):
                try:
                    idx, gaps = future.result(timeout=LLM_TIMEOUT + 10)
                    chunk_results[idx] = gaps
                    if status_container:
                        status_container.write(
                            f"已完成 {len(chunk_results)}/{total} 段缺口识别..."
                        )
                except Exception:
                    chunk_results[futures[future]] = []

        # 按原始段落顺序合并结果
        for idx in range(total):
            for gap in chunk_results.get(idx, []):
                gap["location"] = f"第{idx + 1}段 - {gap.get('location', '未知')}"
                all_gaps.append(gap)
        return all_gaps

    # 单 Key 时串行分析（原逻辑）
    all_gaps = []
    for idx, chunk in enumerate(chunks):
        check_pause()
        if status_container:
            status_container.write(f"分析第 {idx + 1}/{total} 段...")
        chunk_prompt = f"[这是论文的第 {idx + 1}/{total} 部分]\n\n{chunk}"
        if thinking_container is not None:
            thinking_container.markdown(f"*正在分析第 {idx + 1} 段...*")
        raw = call_llm_stream(PROMPT_FIND_GAPS, chunk_prompt,
                              thinking_container=thinking_container,
                              status_container=status_container)
        gaps = _parse_gaps_response(raw)
        for gap in gaps:
            gap["location"] = f"第{idx + 1}段 - {gap.get('location', '未知')}"
        all_gaps.extend(gaps)
    return all_gaps


def _parse_gaps_response(raw: str) -> list:
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            for v in parsed.values():
                if isinstance(v, list):
                    return v
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _get_search_func(source_name: str):
    """根据数据源名称返回对应的搜索函数。"""
    return {
        "openalex": search_openalex,
        "crossref": search_crossref,
        "semantic_scholar": search_semantic_scholar,
        "core": search_core,
        "aminer": search_aminer,
        "europe_pmc": search_europe_pmc,
        "doaj": search_doaj,
        "fatcat": search_fatcat,
        "pubmed": search_pubmed,
        "arxiv": search_arxiv,
    }.get(source_name)


def _build_search_tasks(gap: dict, cfg: dict) -> list:
    """根据模式配置，构建 (search_func, query, max_results) 任务列表。"""
    enabled_sources = cfg["sources"]
    per_src = cfg["per_source_results"]
    expand = cfg.get("query_expand", False)

    en_queries = gap.get("search_queries_en", [])
    zh_queries = gap.get("search_queries_zh", [])

    # 狂暴模式扩展：中英文各取前 4 组；标准/快速取前 2 组
    if expand:
        en_q = en_queries[:4]
        zh_q = zh_queries[:4]
    else:
        en_q = en_queries[:2]
        zh_q = zh_queries[:2]

    # 每个源对应要查询哪些关键词
    source_query_map = {
        "openalex":          en_q + zh_q,
        "crossref":          zh_q + en_q,
        "semantic_scholar":  en_q[:2],
        "core":              (zh_q + en_q)[:3],
        "aminer":            (zh_q + en_q)[:3],
        "europe_pmc":        en_q[:2],
        "doaj":              (zh_q + en_q)[:2],
        "fatcat":            en_q[:2],
        "pubmed":            en_q[:1],
        "arxiv":             en_q[:3],
    }

    tasks = []
    for source in enabled_sources:
        func = _get_search_func(source)
        if func is None:
            continue
        queries = source_query_map.get(source, en_q[:1])
        for q in queries:
            tasks.append((func, q, per_src))
    return tasks


def process_gap(gap: dict, thinking_container=None, status_container=None) -> dict:
    cfg = get_mode_config()
    max_cand = cfg["max_candidates"]

    all_candidates = []
    seen_titles = set()

    def _collect(results):
        for r in results:
            if "error" not in r and r["title"] not in seen_titles:
                seen_titles.add(r["title"])
                all_candidates.append(r)

    tasks = _build_search_tasks(gap, cfg)

    # 百科查询与文献检索并发执行
    wiki_context = "无"
    concept = gap.get("concept")
    max_workers = cfg.get("max_workers", 12)

    with StContextThreadPoolExecutor(max_workers=max(max_workers, 2)) as executor:
        # 提交百科查询
        wiki_future = None
        if concept:
            wiki_future = executor.submit(search_baike, concept)

        # 提交所有文献检索任务
        search_futures = {}
        for func, query, per_src in tasks:
            future = executor.submit(func, query, per_src)
            search_futures[future] = func.__name__

        # 收集文献结果
        for future in as_completed(search_futures):
            try:
                results = future.result(timeout=API_TIMEOUT + 5)
                _collect(results)
            except Exception:
                pass

        # 收集百科结果
        if wiki_future:
            try:
                wiki_context = wiki_future.result(timeout=WIKI_TIMEOUT + 3)
            except Exception:
                wiki_context = "百科查询失败"

    if not all_candidates:
        return {**gap, "wiki_context": wiki_context, "recommendations": [], "raw_candidates": 0}

    # 构建候选文献列表（按 max_candidates 截断）
    candidates_for_eval = []
    for c in all_candidates[:max_cand]:
        entry = {
            "title": c["title"],
            "authors": c["authors"],
            "year": c["year"],
            "doi": c["doi"],
            "source": c.get("source", "未知"),
        }
        abstract = c.get("abstract", "")
        if abstract:
            entry["abstract"] = abstract[:300]
        candidates_for_eval.append(entry)

    # ========== 分批并发 LLM 评估 ==========
    # 候选文献数量足够多且有多个 Key 时，拆分成多批并发评估
    num_keys = client_pool.size
    num_candidates = len(candidates_for_eval)
    # 每批至少 3 篇才值得拆分，否则单批完成
    min_batch_size = 3
    num_batches = min(num_keys, max(1, num_candidates // min_batch_size))

    if num_batches > 1:
        # 均匀分批
        batches = []
        batch_size = (num_candidates + num_batches - 1) // num_batches
        for i in range(0, num_candidates, batch_size):
            batches.append(candidates_for_eval[i:i + batch_size])

        def _eval_batch(batch):
            prompt = PROMPT_EVALUATE.format(
                sentence=gap["sentence"], gap_type=gap["type"],
                wiki_context=wiki_context[:800],
                candidates_json=json.dumps(batch, ensure_ascii=False, indent=2)
            )
            raw = call_llm_stream("你是学术文献评估专家。", prompt,
                                  thinking_container=None,
                                  status_container=None)
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    for v in parsed.values():
                        if isinstance(v, list):
                            return v
                    return []
                return parsed if isinstance(parsed, list) else []
            except json.JSONDecodeError:
                return []

        all_recommendations = []
        with StContextThreadPoolExecutor(max_workers=len(batches)) as executor:
            futures = [executor.submit(_eval_batch, batch) for batch in batches]
            for future in as_completed(futures):
                try:
                    recs = future.result(timeout=LLM_TIMEOUT + 10)
                    all_recommendations.extend(recs)
                except Exception:
                    pass

        # 按评分降序排列，合并去重
        seen = set()
        recommendations = []
        for rec in sorted(all_recommendations,
                          key=lambda x: int(x.get("score", 0)), reverse=True):
            title = rec.get("title", "")
            if title not in seen:
                seen.add(title)
                recommendations.append(rec)
    else:
        # 候选太少或单 Key，走原始单次评估
        eval_prompt = PROMPT_EVALUATE.format(
            sentence=gap["sentence"], gap_type=gap["type"],
            wiki_context=wiki_context[:800],
            candidates_json=json.dumps(candidates_for_eval, ensure_ascii=False, indent=2)
        )
        raw = call_llm_stream("你是学术文献评估专家。", eval_prompt,
                              thinking_container=thinking_container,
                              status_container=status_container)
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                for v in parsed.values():
                    if isinstance(v, list):
                        recommendations = v
                        break
                else:
                    recommendations = []
            else:
                recommendations = parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            recommendations = []

    # 根据 title 回填 source，防止 LLM 漏掉或篡改来源字段
    source_map = {c["title"]: c.get("source", "未知") for c in all_candidates}
    for rec in recommendations:
        title = rec.get("title", "")
        if title in source_map:
            rec["source"] = source_map[title]
        elif not rec.get("source"):
            rec["source"] = "未知"

    return {
        **gap, "wiki_context": wiki_context,
        "recommendations": recommendations,
        "raw_candidates": len(all_candidates)
    }


def process_gaps_concurrent(gaps: list, start_idx: int = 0,
                            status_container=None,
                            thinking_factory=None,
                            on_result=None) -> list:
    """并发处理多个缺口的 LLM 评估（利用多 Key 池加速）。

    Args:
        gaps: 全部缺口列表
        start_idx: 从第几个缺口开始处理
        status_container: Streamlit 状态显示容器
        thinking_factory: 可调用对象 (gap_index) -> (thinking_container, status_container)，
                         用于为每个缺口创建独立的思考过程显示区。若为 None 则不显示。
        on_result: 可调用对象 (gap_index, result)，每完成一个缺口时回调，
                  用于实时更新 session_state。

    Returns:
        按原始顺序排列的结果列表
    """
    pending = gaps[start_idx:]
    if not pending:
        return []

    # 并发数 = min(Key 池大小, 待处理缺口数, 配置上限)
    max_workers = min(client_pool.size, len(pending), LLM_MAX_WORKERS)

    if status_container:
        status_container.markdown(
            f"*{max_workers} 路并发评估 {len(pending)} 处缺口...*"
        )

    # 用 StContextThreadPoolExecutor 解决 Streamlit 线程上下文问题
    results_map = {}  # {real_idx: result}

    with StContextThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_idx = {}
        for i, gap in enumerate(pending):
            real_idx = start_idx + i
            # 并发场景下不传 thinking_container（多线程同时写 Streamlit 组件不安全）
            future = executor.submit(process_gap, gap, None, None)
            future_to_idx[future] = real_idx

        for future in as_completed(future_to_idx):
            real_idx = future_to_idx[future]
            try:
                result = future.result(timeout=LLM_TIMEOUT + 30)
            except Exception as e:
                # 单个缺口失败不阻塞其他
                result = {
                    **gaps[real_idx],
                    "wiki_context": "无",
                    "recommendations": [],
                    "raw_candidates": 0,
                    "error": str(e),
                }
            results_map[real_idx] = result
            if on_result:
                on_result(real_idx, result)
            if status_container:
                done = len(results_map)
                status_container.markdown(
                    f"*已完成 {done}/{len(pending)} 处缺口评估...*"
                )
            # 每完成一个缺口检查一次暂停/中断信号
            check_pause()

    # 按原始顺序返回
    return [results_map[start_idx + i] for i in range(len(pending))]


def format_result_as_markdown(result: dict, index: int) -> str:
    lines = []

    # --- 标题行：缺口编号 + 类型 ---
    lines.append(f"### 缺口 {index + 1}  |  {result['type']}")

    lines.append(f"**原文：** {result['sentence']}")

    lines.append(f"**位置：** {result['location']}")

    # 严重程度
    severity = result.get("severity", "")
    severity_reason = result.get("severity_reason", "")
    if severity:
        severity_line = f"**优先级：** {severity}"
        if severity_reason:
            severity_line += f"（{severity_reason}）"
        lines.append(severity_line)

    if result.get("wiki_context") and result["wiki_context"] != "无":
        lines.append(f"\n**百科背景：** {result['wiki_context'][:300]}...")

    recs = result.get("recommendations", [])
    if recs:
        lines.append(f"\n**推荐文献（{len(recs)} 篇）：**")
        for j, rec in enumerate(recs):
            doi_link = rec.get('doi', '')
            if doi_link and not doi_link.startswith("http"):
                doi_link = f"https://doi.org/{doi_link}"
            score_val = int(rec.get("score", 3))
            score_display = f"[{score_val}/5]"
            source_tag = rec.get('source', '')
            source_badge = f"[{source_tag}]" if source_tag else ""

            # 引用类型指导说明
            cite_as = rec.get('cite_as', '')
            cite_guide = ""
            if "直接引用" in cite_as:
                cite_guide = "建议在论述该观点时直接引用此文献作为核心支撑"
            elif "背景引用" in cite_as:
                cite_guide = "适合放在文献综述或引言部分，交代研究背景"
            elif "对比引用" in cite_as:
                cite_guide = "适合在讨论部分与本文观点进行对比分析"

            entry_lines = (
                f"{j+1}. {source_badge} **{rec.get('title', '未知')}**\n"
                f"   - 作者：{rec.get('authors', '未知')} ({rec.get('year', '?')})\n"
                f"   - 相关性：{score_display} | {cite_as}\n"
                f"   - 理由：{rec.get('reason', '')}\n"
                f"   - DOI：[{rec.get('doi', '无')}]({doi_link})"
            )
            if cite_guide:
                entry_lines += f"\n   - 引用建议：{cite_guide}"

            # 引用改写建议
            rewrite = rec.get("rewrite_suggestion", "")
            if rewrite:
                entry_lines += f"\n   - **改写建议：** {rewrite}"

            # 参考文献格式卡片（紧跟每条文献下方）
            gbt = rec.get("cite_gbt7714", "")
            apa = rec.get("cite_apa", "")
            mla = rec.get("cite_mla", "")
            if gbt or apa or mla:
                entry_lines += "\n\n   > **参考文献格式（可直接复制）：**"
                if gbt:
                    entry_lines += f"\n   >\n   > `GB/T 7714` {gbt}"
                if apa:
                    entry_lines += f"\n   >\n   > `APA 7th` {apa}"
                if mla:
                    entry_lines += f"\n   >\n   > `MLA 9th` {mla}"

            lines.append(entry_lines)
    else:
        lines.append("\n未找到高相关性的文献推荐。")
    return "\n".join(lines)


def generate_diagnosis_report(paper_text: str, results: list,
                              thinking_container=None, status_container=None) -> str:
    """基于所有缺口分析结果生成整体诊断报告。"""
    # 构建缺口汇总
    gaps_lines = []
    for i, r in enumerate(results):
        severity = r.get("severity", "未知")
        gap_type = r.get("type", "未知")
        location = r.get("location", "未知")
        rec_count = len(r.get("recommendations", []))
        gaps_lines.append(
            f"缺口{i+1}: [{severity}] {gap_type} | 位置: {location} | "
            f"句子: {r['sentence'][:50]}... | 推荐文献: {rec_count}篇"
        )
    gaps_summary = "\n".join(gaps_lines)

    prompt = PROMPT_DIAGNOSIS.format(
        paper_summary=paper_text[:500],
        gaps_summary=gaps_summary,
    )

    try:
        report = call_llm_stream(
            "你是学术论文审稿专家，请撰写诊断报告。",
            prompt,
            thinking_container=thinking_container,
            status_container=status_container,
        )
        return report.strip()
    except Exception as e:
        return f"诊断报告生成失败：{e}"


# ==================== 文件解析 ====================


def extract_text_from_pdf(uploaded_file) -> str:
    try:
        import PyPDF2
        reader = PyPDF2.PdfReader(io.BytesIO(uploaded_file.read()))
        text_parts = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
        return "\n\n".join(text_parts)
    except ImportError:
        try:
            import pdfplumber
            text_parts = []
            with pdfplumber.open(io.BytesIO(uploaded_file.read())) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text_parts.append(page_text)
            return "\n\n".join(text_parts)
        except ImportError:
            raise ImportError("需要安装 PDF 解析库。请运行：pip install PyPDF2 或 pip install pdfplumber")


def extract_text_from_docx(uploaded_file) -> str:
    try:
        import docx
        doc = docx.Document(io.BytesIO(uploaded_file.read()))
        text_parts = []
        for para in doc.paragraphs:
            if para.text.strip():
                text_parts.append(para.text)
        return "\n\n".join(text_parts)
    except ImportError:
        raise ImportError("需要安装 DOCX 解析库。请运行：pip install python-docx")


def extract_text_from_txt(uploaded_file) -> str:
    raw = uploaded_file.read()
    for encoding in ["utf-8", "gbk", "gb2312", "latin-1"]:
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def extract_text_from_upload(uploaded_file) -> str:
    name = uploaded_file.name.lower()
    if name.endswith(".pdf"):
        return extract_text_from_pdf(uploaded_file)
    elif name.endswith(".docx"):
        return extract_text_from_docx(uploaded_file)
    else:
        return extract_text_from_txt(uploaded_file)


# ==================== 其他 ====================


def scroll_hack():
    import streamlit as st
    st.markdown(
        '<div id="scroll-anchor" style="height:1px;"></div>'
        '<script>document.getElementById("scroll-anchor")'
        '.scrollIntoView({behavior:"smooth"});</script>',
        unsafe_allow_html=True
    )


def inject_chat_send_stop_merge():
    """AI 生成时在 chat_input 发送键正上方叠加一个圆形停止按钮。

    关键：st.markdown 注入的 <script> 不会被浏览器执行，因此这里改用
    components.html（iframe 内可执行 JS），并把真正的逻辑以 <script> 元素
    形式注入到父文档（window.parent.document），使其在父页面持久运行，
    且在 Streamlit 重跑、iframe 被销毁后依然存活。
    通过 Streamlit 状态组件（运行时含 Stop 按钮）判断 AI 是否正在生成。
    """
    import streamlit.components.v1 as components
    components.html(
        """<script>
(function () {
  var pwin = window.parent, pdoc = pwin.document;
  if (pwin.__shiyiStopOverlay) return;
  pwin.__shiyiStopOverlay = true;

  var code = function () {
    var overlay = null;

    function isRunning() {
      // Streamlit 脚本运行时，状态组件内含一个 Stop 按钮；空闲时该组件被移除。
      // 该信号能精确反映“AI 正在生成”，且分析结束后自动复位。
      var w = document.querySelector('[data-testid="stStatusWidget"]');
      return !!(w && w.querySelector('button'));
    }
    function getSubmitBtn() {
      return (
        document.querySelector('[data-testid="stChatInputSubmitButton"]') ||
        document.querySelector('[data-testid="stChatInput"] button')
      );
    }
    function triggerPause() {
      var btn = document.querySelector('.st-key-_pause_analysis button');
      if (btn) btn.click();
    }
    function createOverlay() {
      var el = document.createElement('button');
      el.id = 'shiyi-stop-overlay';
      el.title = '停止生成';
      el.innerHTML =
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16">' +
        '<rect x="6" y="6" width="12" height="12" rx="2" fill="white"/></svg>';
      el.style.cssText =
        'position:fixed;background:#1a73e8;border:none;border-radius:50%;' +
        'cursor:pointer;z-index:2147483647;display:flex;align-items:center;' +
        'justify-content:center;padding:0;box-shadow:0 1px 4px rgba(0,0,0,0.18);' +
        'transition:background 0.15s;';
      el.addEventListener('mouseenter', function () { el.style.background = '#1557b0'; });
      el.addEventListener('mouseleave', function () { el.style.background = '#1a73e8'; });
      el.addEventListener('mousedown', function (e) { e.preventDefault(); e.stopPropagation(); });
      el.addEventListener('click', function (e) {
        e.preventDefault(); e.stopPropagation(); triggerPause();
      });
      document.body.appendChild(el);
      return el;
    }
    function update() {
      var submit = getSubmitBtn();
      if (isRunning() && submit) {
        if (!overlay || !document.body.contains(overlay)) overlay = createOverlay();
        var r = submit.getBoundingClientRect();
        if (r.width === 0) return;
        overlay.style.left = r.left + 'px';
        overlay.style.top = r.top + 'px';
        overlay.style.width = r.width + 'px';
        overlay.style.height = r.height + 'px';
        overlay.style.display = 'flex';
      } else if (overlay) {
        overlay.style.display = 'none';
      }
    }
    new MutationObserver(update).observe(document.body,
      { childList: true, subtree: true, attributes: true });
    setInterval(update, 200);
    update();
  };

  var s = pdoc.createElement('script');
  s.textContent = '(' + code.toString() + ')();';
  pdoc.body.appendChild(s);
})();
</script>""",
        height=0,
    )


def render_hidden_pause_trigger():
    """隐藏的暂停按钮，供叠加的停止按钮通过 JS .click() 触发优雅中断。"""
    import streamlit as st
    if st.button("暂停分析", key="_pause_analysis", type="secondary"):
        st.session_state.pause_requested = True
        st.rerun()
