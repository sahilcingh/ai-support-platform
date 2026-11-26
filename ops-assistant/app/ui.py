"""Streamlit demo page. Talks to the FastAPI service over HTTP.

Run: streamlit run app/ui.py   (the API must be running on API_URL)
"""

from __future__ import annotations

import os

import httpx
import streamlit as st

# 127.0.0.1, not localhost: on Windows "localhost" can try IPv6 first, and uvicorn listens on IPv4.
API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")
EXAMPLES = [
    "Which consumer groups are lagging and why?",
    "Why are uploaded documents stuck in PENDING?",
    "Are any partitions under-replicated?",
    "Give me a health summary of the cluster.",
]

st.set_page_config(page_title="Kafka Ops Assistant", layout="wide")
st.title("Kafka Ops Assistant")
st.caption(
    "Read-only AI agent for the ai-support-platform Kafka cluster. "
    "LangGraph + Gemini, grounded in live metrics and runbooks."
)

# --- Sidebar: health -------------------------------------------------------
with st.sidebar:
    st.subheader("Status")
    try:
        health = httpx.get(f"{API_URL}/health", timeout=15).json()
        st.write(("✅" if health["kafka"]["ok"] else "❌") + f" Kafka `{health['kafka']['bootstrap']}`")
        st.write(("✅" if health["llm"]["ok"] else "❌") + f" LLM `{health['llm']['model']}`")
        for part in ("kafka", "llm"):
            if health[part].get("error"):
                st.caption(f"{part}: {health[part]['error']}")
    except httpx.HTTPError:
        st.error(f"API not reachable at {API_URL}")
    st.divider()
    st.caption("Read-only: the agent can inspect topics, groups and offsets, but never changes the cluster.")

# --- Question ----------------------------------------------------------------
st.write("**Try an example:**")
cols = st.columns(len(EXAMPLES))
for col, example in zip(cols, EXAMPLES):
    if col.button(example, use_container_width=True):
        st.session_state["question"] = example
        st.session_state["submit"] = True

with st.form("ask"):
    question = st.text_input("Ask about the cluster", key="question")
    submitted = st.form_submit_button("Ask")

if submitted or st.session_state.pop("submit", False):
    if not question.strip():
        st.warning("Type a question first.")
        st.stop()
    with st.spinner("Checking the cluster and runbooks..."):
        try:
            response = httpx.post(f"{API_URL}/ask", json={"question": question}, timeout=180)
            response.raise_for_status()
            result = response.json()
        except httpx.HTTPError as exc:
            st.error(f"Request failed: {exc}")
            st.stop()

    # --- Answer ----------------------------------------------------------------
    st.markdown(result["answer"])

    tools = ", ".join(
        f"`{t['tool']}({', '.join(t['args'].values())})`" for t in result["tools_used"]
    )
    guard = "passed" if not result["unsupported_numbers"] else f"flagged {result['unsupported_numbers']}"
    st.caption(f"Tools: {tools}  ·  Runbooks: {', '.join(result['sources']) or 'none'}  ·  "
               f"Number guard: {guard}  ·  {result['latency_ms'] / 1000:.1f}s")

    with st.expander("Tool calls and raw results"):
        for r in result["tool_results"]:
            st.markdown(f"**{r['tool']}** {r['args'] or ''}")
            st.json(r["result"], expanded=False)

    with st.expander("Agent steps (LangGraph trace)"):
        st.table(result["trace"])
        if result["errors"]:
            st.write("Notes:", result["errors"])
