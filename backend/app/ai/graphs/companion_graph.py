from __future__ import annotations

import json
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from app.ai.prompts import build_companion_prompts
from app.ai.router import ModelRouterProtocol
from app.ai.schemas import AssistRequest
from app.ai.tools.cache_tools import compute_prompt_hash
from app.ai.tools.registry import ToolRegistry
from app.core.errors import NotFoundError

# Keywords where a learner explicitly asks to connect/compare with other cards in the folder,
# triggering the bounded LangGraph ToolNode loop (fetch_related_folder_cards) for 1 tool roundtrip.
_RELATED_CARDS_KEYWORDS = (
    "compare",
    "other card",
    "related card",
    "similar card",
    "same folder",
    "difference between",
    "connect this",
    "contrast with",
)


_IMAGE_REQUEST_KEYWORDS = (
    "image",
    "picture",
    "photo",
    "diagram",
    "illustration",
    "visual",
    "show me",
    "look like",
    "map of",
    "flag of",
    "chart of",
    "anatomy",
)


def _should_offer_agent_tools(req: AssistRequest, *, has_image_tool: bool) -> bool:
    if req.mode != "custom" or not req.user_prompt:
        return False
    lower = req.user_prompt.lower()
    if any(k in lower for k in _RELATED_CARDS_KEYWORDS):
        return True
    return bool(has_image_tool and any(k in lower for k in _IMAGE_REQUEST_KEYWORDS))


class CompanionState(TypedDict, total=False):
    question_id: str
    request: AssistRequest
    prompt_hash: str
    ttl_days: int
    cache_hit: bool
    cached_note: dict[str, Any] | None
    question_context: dict[str, Any]
    system_instruction: str
    prompt: str
    related_cards_summary: str | None
    messages: Annotated[list[BaseMessage], add_messages]
    tool_steps: int
    generated_content: str
    model_used: str
    saved_note: dict[str, Any] | None


def _summarize_tool_messages(tool_messages: list[BaseMessage]) -> tuple[str | None, str | None]:
    parts: list[str] = []
    image_snippets: list[str] = []
    for msg in tool_messages:
        if isinstance(msg, ToolMessage):
            try:
                payload = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
                if isinstance(payload, dict) and payload.get("cards"):
                    for c in payload["cards"]:
                        parts.append(f"- [{c.get('type','').upper()}] {c.get('prompt','')} -> {c.get('answer','')}")
                elif isinstance(payload, dict) and payload.get("found") and payload.get("markdown"):
                    attr = f" (Source: {payload['attribution']})" if payload.get("attribution") else ""
                    image_snippets.append(f"{payload['markdown']}{attr}")
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
    return ("\n".join(parts) if parts else None), ("\n".join(image_snippets) if image_snippets else None)


def build_companion_prepare_graph(
    *,
    tools: ToolRegistry,
    router: ModelRouterProtocol | None = None,
    assist_thinking_level: str = "LOW",
) -> Any:
    """LangGraph StateGraph handling CacheLookup -> ContextAssembly -> optional ToolNode lookup.

    Leaves the final token generation to SSE streaming in service.py on a cache miss so users
    receive instant first-token latency while keeping graph routing, caching, and tool calling
    cleanly orchestrated in LangGraph.
    """
    lookup_tool = tools.get("lookup_cached_ai_response")
    question_tool = tools.get("fetch_question_context")
    agent_tools = tools.companion_agent_tools()
    tool_node = ToolNode(agent_tools)

    async def lookup_cache(state: CompanionState) -> dict[str, Any]:
        req = state["request"]
        p_hash = compute_prompt_hash(req.user_prompt)
        if req.force_regenerate:
            return {"prompt_hash": p_hash, "cache_hit": False, "cached_note": None}

        res = await lookup_tool.ainvoke(
            {
                "question_id": state["question_id"],
                "mode": req.mode,
                "selected_option_id": req.selected_option_id,
                "prompt_hash": p_hash,
            }
        )
        return {
            "prompt_hash": p_hash,
            "cache_hit": bool(res.get("hit")),
            "cached_note": res.get("note"),
        }

    def route_after_cache(
        state: CompanionState,
    ) -> Literal["assemble_context", "__end__"]:
        if state.get("cache_hit"):
            return "__end__"
        return "assemble_context"

    async def assemble_context(state: CompanionState) -> dict[str, Any]:
        ctx = await question_tool.ainvoke({"question_id": state["question_id"]})
        if not ctx.get("found"):
            raise NotFoundError("Question not found")
        req = state["request"]
        sys_inst, prompt = build_companion_prompts(
            mode=req.mode,
            question_context=ctx,
            selected_option_id=req.selected_option_id,
            user_prompt=req.user_prompt,
        )
        return {
            "question_context": ctx,
            "system_instruction": sys_inst,
            "prompt": prompt,
            "tool_steps": 0,
            "related_cards_summary": None,
        }

    def route_after_context(
        state: CompanionState,
    ) -> Literal["agent_tool_step", "__end__"]:
        if router is not None and _should_offer_agent_tools(
            state["request"],
            has_image_tool=tools.has_tool("search_and_embed_image"),
        ):
            return "agent_tool_step"
        return "__end__"

    async def agent_tool_step(state: CompanionState) -> dict[str, Any]:
        assert router is not None
        ctx = state["question_context"]
        tool_guidance = (
            "You may call `fetch_related_folder_cards` once if comparing with sibling cards "
            "in the folder helps answer the user's question."
        )
        if tools.has_tool("search_and_embed_image"):
            tool_guidance += (
                " You may call `search_and_embed_image` once to search Wikimedia Commons for a real existing "
                "diagram/photo when the user asks for a visual. NEVER generate images or fabricate URLs."
            )
        tool_guidance += " Otherwise reply directly."
        step = await router.generate_with_tools(
            system_instruction=tool_guidance,
            contents=[
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                f"folder_id={ctx['folder_id']}, "
                                f"exclude_question_id={ctx['id']}.\n"
                                f"{state['prompt']}"
                            )
                        }
                    ],
                }
            ],
            tools=agent_tools,
            thinking_level=assist_thinking_level,
            max_output_tokens=256,
        )
        if step.tool_calls:
            ai_msg = AIMessage(
                content=step.text,
                tool_calls=[
                    {"id": tc.id, "name": tc.name, "args": tc.args}
                    for tc in step.tool_calls
                ],
            )
            return {
                "messages": [ai_msg],
                "tool_steps": int(state.get("tool_steps", 0)) + 1,
                "model_used": step.model_used,
            }
        # Model answered directly without needing a tool
        return {
            "generated_content": step.text,
            "model_used": step.model_used,
            "tool_steps": int(state.get("tool_steps", 0)) + 1,
        }

    def route_after_agent(
        state: CompanionState,
    ) -> Literal["execute_tools", "__end__"]:
        msgs = state.get("messages", [])
        if msgs and isinstance(msgs[-1], AIMessage) and msgs[-1].tool_calls:
            return "execute_tools"
        return "__end__"

    async def rebuild_prompt_with_tools(state: CompanionState) -> dict[str, Any]:
        summary, image_context = _summarize_tool_messages(state.get("messages", []))
        req = state["request"]
        sys_inst, prompt = build_companion_prompts(
            mode=req.mode,
            question_context=state["question_context"],
            selected_option_id=req.selected_option_id,
            user_prompt=req.user_prompt,
            related_cards_summary=summary,
        )
        if image_context:
            prompt += (
                "\n\nFOUND IMAGE TO EMBED (include this exact Markdown snippet in your reply if helpful; "
                "do not invent other image URLs):\n"
                f"{image_context}"
            )
        return {
            "related_cards_summary": summary,
            "system_instruction": sys_inst,
            "prompt": prompt,
        }

    graph = StateGraph(CompanionState)
    graph.add_node("lookup_cache", lookup_cache)
    graph.add_node("assemble_context", assemble_context)
    graph.add_node("agent_tool_step", agent_tool_step)
    graph.add_node("execute_tools", tool_node)
    graph.add_node("rebuild_prompt_with_tools", rebuild_prompt_with_tools)

    graph.add_edge(START, "lookup_cache")
    graph.add_conditional_edges(
        "lookup_cache",
        route_after_cache,
        {"assemble_context": "assemble_context", "__end__": END},
    )
    graph.add_conditional_edges(
        "assemble_context",
        route_after_context,
        {"agent_tool_step": "agent_tool_step", "__end__": END},
    )
    graph.add_conditional_edges(
        "agent_tool_step",
        route_after_agent,
        {"execute_tools": "execute_tools", "__end__": END},
    )
    graph.add_edge("execute_tools", "rebuild_prompt_with_tools")
    graph.add_edge("rebuild_prompt_with_tools", END)

    return graph.compile()
