"""
title: Letta Agents
author: Letta
author_url: https://letta.com
version: 0.3.0
license: Apache 2.0
description: Connect your Letta agents to Open WebUI. Each agent appears as a model you can chat with.
requirements: letta-client
"""

from pydantic import BaseModel, Field
from typing import Generator, Iterator, Union, Optional, List
import logging
import requests

log = logging.getLogger(__name__)


class Pipe:
    class Valves(BaseModel):
        LETTA_BASE_URL: str = Field(
            default="https://api.letta.com",
            description="Base URL for the Letta server (use http://localhost:8283 for local)"
        )
        LETTA_API_KEY: str = Field(
            default="",
            description="Your Letta API key (fallback if not using OAuth login)"
        )
        LETTA_PROJECT_ID: str = Field(
            default="",
            description="Filter agents to a specific project ID (optional - leave empty to show agents from all projects)"
        )
        LETTA_AGENT_ID: str = Field(
            default="",
            description="Specific agent ID to use (optional - if set, only this agent will be shown)"
        )
        LETTA_AGENT_NAME: str = Field(
            default="Letta Agent",
            description="Display name for the agent (used when LETTA_AGENT_ID is set)"
        )

    class UserValves(BaseModel):
        SELECTED_PROJECT: str = Field(
            default="",
            description="Filter agents to a specific project (enter project name or ID, leave empty to show all projects)"
        )

    def __init__(self):
        self.valves = self.Valves()
        self.name = ""

    def _get_client(self, oauth_token: Optional[dict] = None):
        """Get a Letta client instance.

        Args:
            oauth_token: OAuth token dict with 'access_token' key (from Letta OAuth login)
        """
        from letta_client import Letta

        # Prefer OAuth token if available
        if oauth_token and oauth_token.get("access_token"):
            log.debug("Using OAuth token for Letta client")
            return Letta(
                base_url=self.valves.LETTA_BASE_URL,
                api_key=oauth_token["access_token"],  # OAuth access token works as API key
                default_headers={"X-Letta-Source": "chat-letta-com"},
            )

        # Fallback to API key from valves
        if self.valves.LETTA_API_KEY:
            log.debug("Using API key for Letta client")
            return Letta(
                base_url=self.valves.LETTA_BASE_URL,
                api_key=self.valves.LETTA_API_KEY,
                default_headers={"X-Letta-Source": "chat-letta-com"},
            )

        raise ValueError("No authentication available. Login with Letta or configure API key.")

    def _has_auth(self, oauth_token: Optional[dict] = None) -> bool:
        """Check if we have authentication (OAuth token or API key)."""
        if oauth_token and oauth_token.get("access_token"):
            return True
        if self.valves.LETTA_API_KEY:
            return True
        return False

    def _get_api_key(self, oauth_token: Optional[dict] = None) -> str:
        """Get the API key/token for direct HTTP calls."""
        if oauth_token and oauth_token.get("access_token"):
            return oauth_token["access_token"]
        return self.valves.LETTA_API_KEY

    def _list_projects(self, oauth_token: Optional[dict] = None) -> List[dict]:
        """List all projects via direct HTTP call with pagination."""
        api_key = self._get_api_key(oauth_token)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "X-Letta-Source": "chat-letta-com"
        }
        base_url = f"{self.valves.LETTA_BASE_URL}/v1/projects"
        all_projects = []
        offset = 0
        limit = 20  # Max allowed by API

        try:
            while True:
                url = f"{base_url}?limit={limit}&offset={offset}"
                log.info(f"Letta: fetching projects from {url}")
                resp = requests.get(url, headers=headers, timeout=30)

                if resp.status_code != 200:
                    log.info(f"Letta: projects API failed with {resp.status_code}: {resp.text[:200]}")
                    break

                data = resp.json()
                if isinstance(data, dict) and "projects" in data:
                    projects = data["projects"]
                    all_projects.extend(projects)
                    log.info(f"Letta: fetched {len(projects)} projects (total: {len(all_projects)})")

                    # Check if there are more pages
                    if not data.get("hasNextPage", False):
                        break
                    offset += limit
                elif isinstance(data, list):
                    all_projects.extend(data)
                    break
                else:
                    break

            log.info(f"Letta: found {len(all_projects)} total projects")
            return all_projects
        except Exception as e:
            log.info(f"Letta: error listing projects: {e}")
            return all_projects if all_projects else []

    def pipes(self, __oauth_token__: Optional[dict] = None, __user__: Optional[dict] = None) -> list[dict]:
        """Return list of Letta agents as available models.

        Only loads agents from ONE project at a time. User must select a project first,
        or the default (first) project is used.

        Args:
            __oauth_token__: OAuth token passed by Open WebUI if user logged in via OAuth
            __user__: User info dict with 'valves' key containing UserValves instance
        """
        if not self._has_auth(__oauth_token__):
            return [{
                "id": "setup",
                "name": "Letta (login with Letta or configure API key)"
            }]

        # If a specific agent ID is configured, just return that one
        if self.valves.LETTA_AGENT_ID:
            return [{
                "id": self.valves.LETTA_AGENT_ID,
                "name": self.valves.LETTA_AGENT_NAME or self.valves.LETTA_AGENT_ID
            }]

        # Get user's selected project from UserValves
        selected_project_id = ""
        if __user__ and __user__.get("valves"):
            user_valves = __user__["valves"]
            if hasattr(user_valves, "SELECTED_PROJECT"):
                selected_project_id = user_valves.SELECTED_PROJECT or ""
            elif isinstance(user_valves, dict):
                selected_project_id = user_valves.get("SELECTED_PROJECT", "")

        try:
            client = self._get_client(__oauth_token__)

            # Admin override: if LETTA_PROJECT_ID is set, use only that project
            if self.valves.LETTA_PROJECT_ID:
                project_id = self.valves.LETTA_PROJECT_ID
                project_name = project_id
                all_projects = [{"id": project_id, "name": project_name}]
            else:
                # List all available projects
                all_projects = self._list_projects(__oauth_token__)

                if not all_projects:
                    return [{
                        "id": "no-projects",
                        "name": "No projects found"
                    }]

                # Find the selected project or use the first one as default
                project_id = None
                project_name = None

                if selected_project_id:
                    # Try to find the selected project by ID or name
                    for p in all_projects:
                        if (p.get("id", "") == selected_project_id or
                            p.get("name", "").lower() == selected_project_id.lower()):
                            project_id = p.get("id")
                            project_name = p.get("name")
                            break

                # Use first project as default if no selection or not found
                if not project_id:
                    project_id = all_projects[0].get("id")
                    project_name = all_projects[0].get("name")

                log.info(f"Letta: using project '{project_name}' ({project_id})")

            # Build projects list for frontend dropdown
            projects_for_frontend = [
                {"id": p.get("id"), "name": p.get("name", p.get("id"))}
                for p in all_projects
            ]

            # Fetch agents only from the selected project
            agents = []
            list_params = {"limit": 100, "project_id": project_id}

            try:
                page = client.agents.list(**list_params)
                # Handle both list and page object responses
                agent_list = page.items if hasattr(page, 'items') else page
                for agent in agent_list:
                    agents.append({
                        "id": agent.id,
                        "name": agent.name or agent.id,
                        "letta_projects": projects_for_frontend,
                        "letta_current_project": {"id": project_id, "name": project_name},
                    })
            except Exception as e:
                log.warning(f"Error fetching agents for project {project_id}: {e}")

            if not agents:
                return [{
                    "id": "no-agents",
                    "name": f"No agents in project '{project_name}'",
                    "letta_projects": projects_for_frontend,
                    "letta_current_project": {"id": project_id, "name": project_name},
                }]

            log.info(f"Letta: found {len(agents)} agents in project '{project_name}'")
            return agents

        except Exception as e:
            log.error(f"Error fetching Letta agents: {e}")
            return [{
                "id": "error",
                "name": f"Letta error: {str(e)[:50]}"
            }]

    def pipe(self, body: dict, __oauth_token__: Optional[dict] = None) -> Union[str, Generator, Iterator]:
        """Process a chat request and forward to Letta agent.

        Args:
            body: Request body with messages and model info
            __oauth_token__: OAuth token passed by Open WebUI if user logged in via OAuth
        """
        model = body.get("model", "")
        if "." in model:
            agent_id = model.split(".", 1)[1]
        else:
            agent_id = model

        # Handle placeholder states
        if agent_id in ["setup", "no-agents", "no-projects", "error"]:
            return "Please login with Letta or configure an API key in Admin > Functions > letta_agents > Valves"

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
            client = self._get_client(__oauth_token__)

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
