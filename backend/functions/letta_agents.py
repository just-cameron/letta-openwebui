"""
title: Letta Agents
author: Letta
author_url: https://letta.com
version: 0.1.0
license: Apache 2.0
description: Connect your Letta agents to Open WebUI. Each agent appears as a model you can chat with.
requirements: letta-client
"""

from pydantic import BaseModel, Field
from typing import Generator, Iterator, Union
import logging

log = logging.getLogger(__name__)


class Pipe:
    class Valves(BaseModel):
        LETTA_BASE_URL: str = Field(
            default="https://app.letta.com",
            description="Base URL for the Letta server (use http://localhost:8283 for local)"
        )
        LETTA_API_KEY: str = Field(
            default="",
            description="Your Letta API key (get one at app.letta.com)"
        )
        LETTA_AGENT_ID: str = Field(
            default="",
            description="Specific agent ID to use (optional - if set, only this agent will be shown)"
        )
        LETTA_AGENT_NAME: str = Field(
            default="Letta Agent",
            description="Display name for the agent (used when LETTA_AGENT_ID is set)"
        )

    def __init__(self):
        self.valves = self.Valves()
        self.name = ""

    def _get_client(self):
        """Get a Letta client instance."""
        from letta_client import Letta

        if not self.valves.LETTA_API_KEY:
            raise ValueError("LETTA_API_KEY is required. Get one at app.letta.com")

        return Letta(
            base_url=self.valves.LETTA_BASE_URL,
            api_key=self.valves.LETTA_API_KEY,
            default_headers={"X-Letta-Source": "chat-letta-com"},
        )

    def pipes(self) -> list[dict]:
        """Return list of Letta agents as available models."""
        if not self.valves.LETTA_API_KEY:
            return [{
                "id": "setup",
                "name": "Letta (configure API key in Valves)"
            }]

        # If a specific agent ID is configured, just return that one
        if self.valves.LETTA_AGENT_ID:
            return [{
                "id": self.valves.LETTA_AGENT_ID,
                "name": self.valves.LETTA_AGENT_NAME or self.valves.LETTA_AGENT_ID
            }]

        try:
            client = self._get_client()
            agents = []

            page = client.agents.list()
            for agent in page.items:
                agents.append({
                    "id": agent.id,
                    "name": agent.name or agent.id
                })

            if not agents:
                return [{
                    "id": "no-agents",
                    "name": "No agents found - create one at app.letta.com"
                }]

            log.info(f"Letta: found {len(agents)} agents")
            return agents

        except Exception as e:
            log.error(f"Error fetching Letta agents: {e}")
            return [{
                "id": "error",
                "name": f"Letta error: {str(e)[:50]}"
            }]

    def pipe(self, body: dict) -> Union[str, Generator, Iterator]:
        """Process a chat request and forward to Letta agent."""
        model = body.get("model", "")
        if "." in model:
            agent_id = model.split(".", 1)[1]
        else:
            agent_id = model

        # Handle placeholder states
        if agent_id in ["setup", "no-agents", "error"]:
            return "Please configure your Letta API key in the function settings (Admin > Functions > letta_agents > Valves)"

        messages = body.get("messages", [])

        # Get the last user message (Letta maintains its own history)
        last_user_msg = None
        for msg in reversed(messages):
            if msg.get("role") == "user":
                content = msg.get("content", "")
                if isinstance(content, list):
                    # Handle multimodal content
                    text_parts = [p.get("text", "") for p in content if p.get("type") == "text"]
                    content = " ".join(text_parts)
                last_user_msg = {"role": "user", "content": content}
                break

        if not last_user_msg:
            return "Error: No user message found"

        try:
            client = self._get_client()

            if body.get("stream", False):
                return self._stream_response(client, agent_id, [last_user_msg])
            else:
                return self._get_response(client, agent_id, [last_user_msg])

        except Exception as e:
            log.error(f"Error calling Letta agent: {e}")
            return f"Error: {str(e)}"

    def _get_response(self, client, agent_id: str, messages: list) -> str:
        """Get non-streaming response from Letta agent."""
        response = client.agents.messages.create(
            agent_id=agent_id,
            messages=messages
        )

        content_parts = []
        for msg in response.messages:
            if hasattr(msg, 'content') and msg.content:
                content_parts.append(msg.content)

        return "".join(content_parts) if content_parts else "No response"

    def _stream_response(self, client, agent_id: str, messages: list) -> Generator:
        """Stream response from Letta agent with tool call and reasoning support."""
        import html
        import time

        tool_calls = {}
        reasoning_content = ""
        reasoning_start = None

        with client.agents.messages.stream(
            agent_id=agent_id,
            messages=messages,
            stream_tokens=True
        ) as stream:
            for chunk in stream:
                msg_type = getattr(chunk, 'message_type', None)

                # Emit reasoning block when transitioning away
                if reasoning_content and msg_type != 'reasoning_message':
                    duration = int(time.time() - reasoning_start) if reasoning_start else 0
                    yield f'<details type="reasoning" done="true" duration="{duration}">\n{html.escape(reasoning_content)}\n</details>\n\n'
                    reasoning_content = ""
                    reasoning_start = None

                if msg_type == 'reasoning_message':
                    reasoning = getattr(chunk, 'reasoning', '')
                    if reasoning:
                        if reasoning_start is None:
                            reasoning_start = time.time()
                            yield '<details type="reasoning">\n</details>\n\n'
                        reasoning_content += reasoning

                elif msg_type == 'tool_call_message':
                    tool_call = getattr(chunk, 'tool_call', None)
                    if tool_call:
                        tool_call_id = getattr(tool_call, 'tool_call_id', None)
                        if tool_call_id:
                            if tool_call_id not in tool_calls:
                                tool_calls[tool_call_id] = {
                                    "name": getattr(tool_call, 'name', None),
                                    "arguments": ""
                                }
                            if getattr(tool_call, 'name', None):
                                tool_calls[tool_call_id]["name"] = tool_call.name
                            if getattr(tool_call, 'arguments', None):
                                tool_calls[tool_call_id]["arguments"] += tool_call.arguments

                elif msg_type == 'tool_return_message':
                    tool_call_id = getattr(chunk, 'tool_call_id', None)
                    tool_return = getattr(chunk, 'tool_return', '')

                    if tool_call_id and tool_call_id in tool_calls:
                        tc = tool_calls[tool_call_id]
                        name = tc["name"] or "tool"
                        args = tc["arguments"]

                        yield f'<details type="tool_calls" name="{html.escape(name)}" '
                        yield f'arguments="{html.escape(args)}" '
                        yield f'result="{html.escape(str(tool_return))}" '
                        yield f'id="{html.escape(tool_call_id)}" done="true">\n'
                        yield f'<summary>{html.escape(name)}</summary>\n'
                        yield '</details>\n\n'

                        del tool_calls[tool_call_id]

                elif msg_type == 'assistant_message':
                    if hasattr(chunk, 'content') and chunk.content:
                        yield chunk.content

        if reasoning_content:
            duration = int(time.time() - reasoning_start) if reasoning_start else 0
            yield f'<details type="reasoning" done="true" duration="{duration}">\n{html.escape(reasoning_content)}\n</details>\n\n'
