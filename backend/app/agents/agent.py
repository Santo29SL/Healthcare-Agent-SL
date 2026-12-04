import asyncio
import operator
import os
import sys
from pathlib import Path
from typing_extensions import Annotated, TypedDict

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, StateGraph
from mcp_use import MCPAgent, MCPClient

_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(_BACKEND_ENV if _BACKEND_ENV.exists() else None)

_model: ChatGroq | None = None


def _get_model() -> ChatGroq:
    """Lazily initialize the Groq LLM so API startup does not crash if env is missing."""
    global _model
    if _model is None:
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY environment variable is not set")
        _model = ChatGroq(
            model_name=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            groq_api_key=api_key,
        )
    return _model


def _resolve_pubmed_server_path() -> Path:
    """Locate PubMed-MCP-Server/pubmed_server.py across local, Render, and Docker layouts."""
    current_dir = Path(__file__).resolve().parent
    candidates = [
        current_dir.parents[2] / "PubMed-MCP-Server" / "pubmed_server.py",
        current_dir.parents[1] / "PubMed-MCP-Server" / "pubmed_server.py",
        Path.cwd() / "PubMed-MCP-Server" / "pubmed_server.py",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        f"PubMed MCP server not found in any expected location: {[str(c) for c in candidates]}"
    )


class GraphState(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]


async def mcp_call(state: GraphState) -> GraphState:
    """Call the PubMed MCP server with the current graph state and synthesize a clinical summary."""
    llm = _get_model()
    pubmed_server_path = _resolve_pubmed_server_path()

    mcp_env = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "HOME", "TMPDIR", "TEMP", "TMP", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"}
    }
    mcp_env["PYTHONUNBUFFERED"] = "1"

    config = {
        "mcpServers": {
            "pubmed": {
                "command": sys.executable,
                "args": [str(pubmed_server_path)],
                "cwd": str(pubmed_server_path.parent),
                "env": mcp_env,
                "disabled": False,
                "autoApprove": [],
            }
        }
    }

    messages = state["messages"]
    if len(messages) > 1:
        conversation_history = "\n".join(
            f"{'User' if isinstance(msg, HumanMessage) else 'Assistant'}: {msg.content}"
            for msg in messages
        )
        query = (
            "Here is our conversation so far:\n"
            f"{conversation_history}\n\n"
            "Please respond to the latest User message above, considering the full conversation context."
        )
    else:
        query = messages[-1].content

    client = MCPClient.from_dict(config)
    try:
        mcp_agent = MCPAgent(llm, client=client, max_steps=50)
        response_content = await mcp_agent.run(query)
    finally:
        await client.close_all_sessions()

    summary_prompt = [
        SystemMessage(
            content="""
    You are a clinical decision support assistant.

    Based on the retrieved medical literature below:

    1. Provide a concise summary.
    2. Offer clinical interpretation.
    3. Mention possible causes.
    4. Suggest next steps (non-diagnostic).
    5. Include a disclaimer that this is not medical advice.
    """
        ),
        HumanMessage(
            content=f"""
            User Query:
            {query}
            Retrieved Medical Literature:
            {response_content}
            Now provide your structured clinical perspective.
    """
        ),
    ]

    llm_response = await llm.ainvoke(summary_prompt)
    final_output = f"{response_content}\n\n{llm_response.content}"
    return {"messages": [AIMessage(content=str(final_output))]}


graph = StateGraph(GraphState)
graph.add_node("mcp_call", mcp_call)
checkpointer = InMemorySaver()

graph.set_entry_point("mcp_call")
graph.set_finish_point("mcp_call")

app = graph.compile(checkpointer=checkpointer)

# Persistent event loop for synchronous CLI callers so checkpointer state survives
_loop = asyncio.new_event_loop()


async def get_response_async(query: str, user_id: str = "1") -> str:
    """Async interface for FastAPI endpoints to query the medical agent."""
    config = {"configurable": {"thread_id": str(user_id)}, "recursion_limit": 50}
    input_state = {"messages": [HumanMessage(content=query)]}
    try:
        result = await app.ainvoke(input_state, config)
        return result["messages"][-1].content
    except Exception as e:
        return f"Error in agent: {e}"


def get_response(query: str, user_id: str = "1") -> str:
    """Synchronous interface for CLI callers to query the medical agent."""
    config = {"configurable": {"thread_id": str(user_id)}, "recursion_limit": 50}
    input_state = {"messages": [HumanMessage(content=query)]}
    try:
        result = _loop.run_until_complete(app.ainvoke(input_state, config))
        return result["messages"][-1].content
    except Exception as e:
        return f"Error in agent: {e}"


if __name__ == "__main__":
    while True:
        print("\n--- AI Medical Agent ---")
        user_input = input("You: ")
        if user_input.lower() in ["exit", "quit"]:
            break

        print("Agent:", get_response(user_input))