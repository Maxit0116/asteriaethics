"""
拾遗补阙 · 分析页  /action
包含两个阶段：
  1. 输入阶段：粘贴文本 / 上传文件 → 开始分析
  2. 对话阶段：AI 分析 + 追问
"""

import streamlit as st
from auth import log_usage
from utils import (
    extract_text_from_upload,
    reset_analysis_state,
    find_gaps,
    process_gap,
    process_gaps_concurrent,
    format_result_as_markdown,
    generate_diagnosis_report,
    call_llm_stream_chat,
    scroll_hack,
    inject_chat_send_stop_merge,
    render_hidden_pause_trigger,
    AgentTimeoutError,
    AnalysisPausedError,
    check_pause,
    get_mode_config,
    client_pool,
    PROMPT_FOLLOWUP,
)

# ==================== 阶段一：输入表单 ====================

if not st.session_state.get("paper_text"):

    # 模式指示器
    mode_cfg = get_mode_config()
    mode = st.session_state.get("analysis_mode", "standard")
    if mode == "quick":
        mode_icon, mode_color = "⚡", "#f59e0b"
    elif mode == "fury":
        mode_icon, mode_color = "🔥", "#dc2626"
    else:
        mode_icon, mode_color = "🔬", "#1a73e8"
    st.markdown(
        f'<div style="text-align:center; margin-bottom: -8px;">'
        f'<span style="display:inline-block; font-size:0.82em; color:{mode_color}; '
        f'background:rgba(26,115,232,0.06); border:1px solid {mode_color}; '
        f'border-radius:20px; padding:4px 16px;">'
        f'{mode_icon} {mode_cfg["label"]}　·　'
        f'{len(mode_cfg["sources"])} 个数据源　·　'
        f'每处最多 {mode_cfg["max_candidates"]} 篇候选'
        f'</span></div>',
        unsafe_allow_html=True,
    )

    with st.container():

        # 小标题
        st.markdown("""
        <div class="action-header">
          <h2>上传你的论文草稿</h2>
          <p>支持粘贴文本或上传文件，AI 将自动识别缺少引用的论断并推荐真实学术文献</p>
        </div>
        """, unsafe_allow_html=True)

        _, col_mid, _ = st.columns([1, 3, 1])
        with col_mid:
            input_mode = st.radio(
                "选择输入方式",
                ["粘贴文本", "上传文件"],
                horizontal=True,
                label_visibility="collapsed",
                key=f"input_mode_{st.session_state.input_widget_gen}",
            )

            paper_text = ""

            if input_mode == "粘贴文本":
                paper_text = st.text_area(
                    "粘贴论文草稿",
                    height=320,
                    placeholder="将你的论文草稿粘贴到这里……\n\n支持中英文论文，建议粘贴正文部分（去掉参考文献列表）。",
                    key=f"paper_text_area_{st.session_state.input_widget_gen}",
                    label_visibility="collapsed",
                )
                st.session_state.parsed_paper_text = paper_text
            else:
                uploaded_file = st.file_uploader(
                    "上传论文文件",
                    type=["pdf", "docx", "txt", "md"],
                    help="支持 PDF、DOCX、TXT、MD 格式，单文件上限 200 MB",
                    key=f"paper_file_uploader_{st.session_state.input_widget_gen}",
                )
                if uploaded_file is not None:
                    try:
                        with st.spinner("正在解析文件…"):
                            paper_text = extract_text_from_upload(uploaded_file)
                        st.session_state.parsed_paper_text = paper_text
                        if paper_text.strip():
                            st.success(f"文件解析成功，共提取 {len(paper_text)} 字符")
                            with st.expander("预览提取的文本", expanded=False):
                                st.text(paper_text[:2000] + ("…" if len(paper_text) > 2000 else ""))
                        else:
                            st.warning("文件解析后未提取到有效文本，请检查文件内容或尝试粘贴文本。")
                    except ImportError as e:
                        st.error(str(e))
                    except Exception as e:
                        st.error(f"文件解析失败：{e}")

            submit = st.button(
                "开始分析",
                type="primary",
                use_container_width=True,
                key=f"submit_{st.session_state.input_widget_gen}",
            )

        if submit:
            final_text = (paper_text or st.session_state.get("parsed_paper_text", "")).strip()
            if not final_text:
                _, col_warn, _ = st.columns([1, 3, 1])
                with col_warn:
                    st.warning("请先粘贴论文内容或上传文件。")
            else:
                st.session_state.paper_text = final_text
                # 记录使用日志
                username = st.session_state.get("username", "anonymous")
                mode = st.session_state.get("analysis_mode", "standard")
                log_usage(username, "analysis", f"模式:{mode}, 字数:{len(final_text)}")
                st.session_state.messages = [
                    {"role": "user",
                     "content": f"请分析以下论文的引用缺口：\n\n{final_text[:200]}…"}
                ]
                st.session_state.input_widget_gen += 1
                reset_analysis_state()
                st.rerun()

# ==================== 阶段二：分析对话 ====================

else:

    st.title("分析对话")

    # -- 渲染历史消息 --
    for msg in st.session_state.messages:
        if msg["role"] == "user":
            st.markdown(
                f'<div class="msg-row-user"><div class="user-msg">{msg["content"]}</div></div>',
                unsafe_allow_html=True,
            )
        else:
            with st.chat_message("assistant"):
                st.markdown(msg["content"])

    # ==================== 追问输入框（始终在页面底部，分析过程中亦可见） ====================
    # 关键：st.chat_input 在此处注册，Streamlit 会将其渲染为 sticky-bottom 元素，
    # 在分析代码块阻塞主线程期间，前端仍会显示该输入框。
    followup = st.chat_input("继续追问...", key="chat_input")

    if (
        not st.session_state.analysis_done
        and not st.session_state.paused
    ):
        render_hidden_pause_trigger()

    inject_chat_send_stop_merge()

    # ==================== 追问中断分析 ====================
    # 若用户在分析尚未完成时提交了追问，立即中断分析并用已有部分结果回答
    if followup and not st.session_state.analysis_done:
        st.session_state.pause_requested = True   # 通知串行分析在下一个检查点停止
        st.session_state.analysis_done = True      # 跳过后续分析，直接进入追问处理

        # 将已完成的部分分析结果写入消息历史
        partial_results = st.session_state.analysis_results
        if partial_results:
            total = len(st.session_state.pending_gaps) or len(partial_results)
            parts = [
                f"**分析被追问中断，已完成 {len(partial_results)}/{total} 处引用缺口分析：**\n"
            ]
            for i, r in enumerate(partial_results):
                parts.append(format_result_as_markdown(r, i))
                parts.append("---")
            parts.append("\n*（以下基于已有的分析结果回答你的追问）*")
            st.session_state.messages.append(
                {"role": "assistant", "content": "\n\n".join(parts)}
            )

    # 合并 Stop 触发的暂停（无追问文本时）
    if (
        not st.session_state.analysis_done
        and st.session_state.pause_requested
        and not followup
    ):
        st.session_state.paused = True
        st.session_state.pause_requested = False
        st.rerun()

    # ==================== 分析流程 ====================

    if not st.session_state.analysis_done:

        # 暂停后：显示已有结果 + 继续按钮
        if st.session_state.paused:
            with st.chat_message("assistant"):
                done = len(st.session_state.analysis_results)
                total = len(st.session_state.pending_gaps)
                if done > 0:
                    parts = [f"**已完成 {done}/{total} 处缺口分析（已暂停）：**\n"]
                    for i, r in enumerate(st.session_state.analysis_results):
                        parts.append(format_result_as_markdown(r, i))
                        parts.append("---")
                    st.markdown("\n\n".join(parts))
                st.info(f"分析已暂停，还剩 {total - done} 处缺口待处理。")

            col_a, col_b = st.columns(2)
            with col_a:
                if st.button("继续分析", type="primary", use_container_width=True):
                    st.session_state.paused = False
                    st.session_state.pause_requested = False
                    st.rerun()
            with col_b:
                if st.button("结束并保留已有结果", use_container_width=True):
                    st.session_state.paused = False
                    st.session_state.pause_requested = False
                    st.session_state.analysis_done = True
                    results = st.session_state.analysis_results
                    if results:
                        sp = [f"**分析结束，共完成 {len(results)}/{len(st.session_state.pending_gaps)} 处：**\n"]
                        for i, r in enumerate(results):
                            sp.append(format_result_as_markdown(r, i))
                            sp.append("---")
                        sp.append(
                            "\n**你可以继续追问，例如：**\n"
                            "- 「缺口 1 还有其他候选文献吗？」\n"
                            "- 「帮我把推荐文献整理成参考文献格式」"
                        )
                        st.session_state.messages.append(
                            {"role": "assistant", "content": "\n\n".join(sp)}
                        )
                    else:
                        st.session_state.messages.append(
                            {"role": "assistant", "content": "分析已结束，暂无结果。"}
                        )
                    st.rerun()

        # 正常分析 / 继续分析
        else:
            with st.chat_message("assistant"):
                text_len = len(st.session_state.paper_text)
                is_resuming = (
                    st.session_state.completed_gap_index > 0
                    and len(st.session_state.pending_gaps) > 0
                )

                if is_resuming:
                    st.markdown(f"继续分析，从第 {st.session_state.completed_gap_index + 1} 处缺口开始...")
                else:
                    mode_label = get_mode_config()["label"]
                    st.markdown(f"收到论文草稿（{text_len} 字），正在以 **{mode_label}** 分析引用缺口...")

                if st.session_state.show_thinking:
                    thinking_exp = st.expander("AI 思考过程", expanded=True)
                    thinking_display = thinking_exp.empty()
                else:
                    thinking_display = None

                status_display = st.empty()

                try:
                    if not is_resuming:
                        status_display.markdown("*识别引用缺口中...*")
                        gaps = find_gaps(
                            st.session_state.paper_text,
                            thinking_container=thinking_display,
                            status_container=status_display,
                        )
                        st.session_state.pending_gaps = gaps
                        st.session_state.completed_gap_index = 0
                        st.session_state.analysis_results = []

                    gaps = st.session_state.pending_gaps

                    if not gaps:
                        result_text = "分析完成：未发现需要引用支撑的论断，论文引用已较完整。"
                        st.markdown(result_text)
                        st.session_state.messages.append({"role": "assistant", "content": result_text})
                        st.session_state.analysis_done = True
                    else:
                        status_display.markdown(f"*共 {len(gaps)} 处引用缺口，正在检索文献...*")

                        start_idx = st.session_state.completed_gap_index

                        # 多 Key 并发评估所有缺口（单 Key 时自动退化为串行）
                        status_display.markdown(
                            f"*{client_pool.size} 个 API Key 并发评估 "
                            f"{len(gaps) - start_idx} 处缺口...*"
                        )

                        def _on_result(idx, result):
                            st.session_state.analysis_results.append(result)
                            st.session_state.completed_gap_index = idx + 1

                        concurrent_results = process_gaps_concurrent(
                            gaps,
                            start_idx=start_idx,
                            status_container=status_display,
                            on_result=_on_result,
                        )

                        status_display.empty()
                        results = st.session_state.analysis_results
                        summary_parts = [f"**分析完成，共发现 {len(results)} 处引用缺口：**\n"]
                        for i, r in enumerate(results):
                            summary_parts.append(format_result_as_markdown(r, i))
                            summary_parts.append("---")

                        # --- 总结性诊断报告 ---
                        status_display.markdown("*正在生成整体诊断报告...*")
                        if st.session_state.show_thinking:
                            diag_exp = st.expander("诊断报告思考过程", expanded=False)
                            diag_display = diag_exp.empty()
                        else:
                            diag_display = None

                        diagnosis = generate_diagnosis_report(
                            st.session_state.paper_text,
                            results,
                            thinking_container=diag_display,
                            status_container=status_display,
                        )
                        status_display.empty()
                        summary_parts.append(f"\n## 整体诊断报告\n\n{diagnosis}")
                        summary_parts.append("---")

                        summary_parts.append(
                            "\n**你可以继续追问，例如：**\n"
                            "- 「缺口 1 还有其他候选文献吗？」\n"
                            "- 「帮我把推荐文献整理成参考文献格式」\n"
                            "- 「第 2 处引用是否真的必要？」\n"
                            "- 「能否推荐更多关于 XX 概念的文献？」"
                        )
                        full_summary = "\n\n".join(summary_parts)
                        st.markdown(full_summary)
                        st.session_state.messages.append({"role": "assistant", "content": full_summary})
                        st.session_state.analysis_done = True

                except AnalysisPausedError:
                    st.session_state.paused = True
                    st.session_state.pause_requested = False
                    status_display.empty()
                    st.rerun()

                except AgentTimeoutError as e:
                    error_text = (
                        f"超时错误：{e}\n\n"
                        "**建议：**\n"
                        "1. 点击侧边栏「新建分析」，缩短论文文本后重试\n"
                        "2. 只粘贴核心论述段落（去掉摘要/参考文献）\n"
                        "3. 稍等 30 秒后重试"
                    )
                    st.error(error_text)
                    st.session_state.messages.append({"role": "assistant", "content": error_text})
                    st.session_state.analysis_done = True

                except Exception as e:
                    error_text = f"发生错误：{e}"
                    st.error(error_text)
                    st.session_state.messages.append({"role": "assistant", "content": error_text})
                    st.session_state.analysis_done = True

                scroll_hack()

    # ==================== 追问处理 ====================

    if followup and st.session_state.analysis_done:
        st.session_state.messages.append({"role": "user", "content": followup})

        paper_summary = st.session_state.paper_text[:500]
        analysis_summary = ""
        if st.session_state.analysis_results:
            for i, r in enumerate(st.session_state.analysis_results):
                analysis_summary += f"缺口{i+1}: {r['sentence'][:60]}... (类型:{r['type']})\n"
                for rec in r.get("recommendations", [])[:2]:
                    analysis_summary += f"  - 推荐: {rec.get('title','')} ({rec.get('year','')})\n"

        chat_history = ""
        for msg in st.session_state.messages[-6:]:
            role = "用户" if msg["role"] == "user" else "助手"
            chat_history += f"{role}: {msg['content'][:200]}\n"

        prompt = PROMPT_FOLLOWUP.format(
            paper_summary=paper_summary,
            analysis_summary=analysis_summary[:1000],
            chat_history=chat_history,
            question=followup,
        )

        with st.chat_message("assistant"):
            if st.session_state.show_thinking:
                t_exp = st.expander("AI 思考过程", expanded=False)
                t_disp = t_exp.empty()
            else:
                t_disp = None

            response_placeholder = st.empty()

            try:
                reply = call_llm_stream_chat(
                    "你是学术论文审稿助手，专注人文社科领域。请用中文回答。",
                    prompt,
                    response_container=response_placeholder,
                    thinking_container=t_disp,
                )
                st.session_state.messages.append({"role": "assistant", "content": reply})
            except AgentTimeoutError as e:
                err = f"回复超时：{e}"
                response_placeholder.error(err)
                st.session_state.messages.append({"role": "assistant", "content": err})

        scroll_hack()
