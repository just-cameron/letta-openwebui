"""
title: Letta Agents
author: Letta
version: 0.1.0
description: Pipe function to integrate Letta agents as models in Open WebUI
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
            description="Base URL for the Letta server"
        )
        LETTA_API_KEY: str = Field(
            default="",
            description="API key for Letta Cloud"
        )

    def __init__(self):
        self.valves = self.Valves()
        self.name = ""

    def _get_client(self):
        """Get a Letta client instance."""
        from letta_client import Letta

        kwargs = {"base_url": self.valves.LETTA_BASE_URL}
        if self.valves.LETTA_API_KEY:
            kwargs["api_key"] = self.valves.LETTA_API_KEY

        return Letta(**kwargs)

    def pipes(self) -> list[dict]:
        """Return list of Letta agents as available models."""
        try:
            client = self._get_client()
            agents = []

            # Get first page of agents using .items property
            page = client.agents.list()
            for agent in page.items:
                agents.append({
                    "id": agent.id,
                    "name": agent.name or agent.id
                })

            log.info(f"Letta pipe: found {len(agents)} agents")
            return agents

        except Exception as e:
            log.error(f"Error fetching Letta agents: {e}")
            return []

    def pipe(self, body: dict) -> Union[str, Generator, Iterator]:
        """
        Process a chat completion request and forward to Letta agent.

        Args:
            body: Request body containing:
                - model: The agent ID (format: "letta_pipe.agent-xxx")
                - messages: List of chat messages
                - stream: Whether to stream the response

        Returns:
            String response or generator for streaming
        """
        # Extract agent ID from model name
        # Model format is "pipe_id.agent_id" - we need the agent_id part
        model = body.get("model", "")
        if "." in model:
            agent_id = model.split(".", 1)[1]
        else:
            agent_id = model

        # Get messages - convert from OpenAI format to Letta format
        messages = body.get("messages", [])

        # Convert messages to Letta format
        letta_messages = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")

            # Letta expects 'user' or 'assistant' roles
            if role == "system":
                # Prepend system message to first user message or skip
                continue
            elif role in ["user", "assistant"]:
                letta_messages.append({
                    "role": role,
                    "content": content
                })

        # If no messages, return error
        if not letta_messages:
            return "Error: No messages provided"

        # Only send the last user message (Letta maintains its own history)
        # Find the last user message
        last_user_msg = None
        for msg in reversed(letta_messages):
            if msg["role"] == "user":
                last_user_msg = msg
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

        # Extract content from response messages
        content_parts = []
        for msg in response.messages:
            if hasattr(msg, 'content') and msg.content:
                content_parts.append(msg.content)

        return "".join(content_parts) if content_parts else "No response"

    def _stream_response(self, client, agent_id: str, messages: list) -> Generator:
        """Stream response from Letta agent with tool call and reasoning support."""
        import html
        import time

        # Track tool calls: {tool_call_id: {"name": str, "arguments": str}}
        tool_calls = {}

        # Track reasoning: accumulate content and emit when complete
        reasoning_content = ""
        reasoning_start = None

        with client.agents.messages.stream(
            agent_id=agent_id,
            messages=messages,
            stream_tokens=True
        ) as stream:
            for chunk in stream:
                msg_type = getattr(chunk, 'message_type', None)

                # Emit final reasoning block when transitioning away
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
                            # Emit indicator so user knows something is happening
                            yield '<details type="reasoning">\n</details>\n\n'
                        reasoning_content += reasoning

                elif msg_type == 'tool_call_message':
                    # Handle tool call chunks - accumulate but don't emit yet
                    tool_call = getattr(chunk, 'tool_call', None)
                    if tool_call:
                        tool_call_id = getattr(tool_call, 'tool_call_id', None)
                        if tool_call_id:
                            # Initialize if new tool call
                            if tool_call_id not in tool_calls:
                                tool_calls[tool_call_id] = {
                                    "name": getattr(tool_call, 'name', None),
                                    "arguments": ""
                                }

                            # Update name if provided
                            if getattr(tool_call, 'name', None):
                                tool_calls[tool_call_id]["name"] = tool_call.name

                            # Accumulate arguments
                            if getattr(tool_call, 'arguments', None):
                                tool_calls[tool_call_id]["arguments"] += tool_call.arguments

                elif msg_type == 'tool_return_message':
                    # Tool execution complete - emit single complete details tag
                    tool_call_id = getattr(chunk, 'tool_call_id', None)
                    tool_return = getattr(chunk, 'tool_return', '')

                    if tool_call_id and tool_call_id in tool_calls:
                        tc = tool_calls[tool_call_id]
                        name = tc["name"] or "tool"
                        args = tc["arguments"]

                        # Emit complete details tag with newlines (required by marked.js tokenizer)
                        yield f'<details type="tool_calls" name="{html.escape(name)}" '
                        yield f'arguments="{html.escape(args)}" '
                        yield f'result="{html.escape(str(tool_return))}" '
                        yield f'id="{html.escape(tool_call_id)}" done="true">\n'
                        yield f'<summary>{html.escape(name)}</summary>\n'
                        yield '</details>\n\n'

                        del tool_calls[tool_call_id]

                elif msg_type == 'assistant_message':
                    # Stream assistant content
                    if hasattr(chunk, 'content') and chunk.content:
                        yield chunk.content

        # Handle case where reasoning was the last message
        if reasoning_content:
            duration = int(time.time() - reasoning_start) if reasoning_start else 0
            yield f'<details type="reasoning" done="true" duration="{duration}">\n{html.escape(reasoning_content)}\n</details>\n\n'
