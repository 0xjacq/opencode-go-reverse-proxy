import textwrap
from pathlib import Path

import pytest

from src.agent_detector import AgentDetector, AgentRules
from src.config import Config
from src.identity_loader import IdentityLoader
from src.prompt_rewriter import PromptRewriter

# Representative Claude Code system prompt (from old test suite).
CLAUDE_CODE_SYSTEM_PROMPT = textwrap.dedent("""\
    You are powered by the model named Opus 4.7 (1M context). The exact model ID is claude-opus-4-7.

    # Claude Model Catalog

    ## Available Models

    | Model Name | Model ID | Context Window | Max Output |
    |---|---|---|---|
    | Claude Opus 4.5 | claude-opus-4-5 | 200K | 32K |
    | Claude Sonnet 4.5 | claude-sonnet-4-5 | 200K | 16K |
    | Claude Haiku 3.5 | claude-haiku-3-5 | 200K | 8K |

    # Harness Overview

    You are a coding agent. You have access to the following tools.

    # Anthropic CLI (`ant`)

    The `ant` command lets you manage your Anthropic account from the terminal.

    ## Usage

    ```bash
    ANTHROPIC_API_KEY=sk-ant-... ant chat
    ```

    # Tool Use Concepts

    Tools allow you to interact with external systems.
    Tools are defined in JSON schema format.

    # Live Documentation Sources

    - https://platform.claude.com/docs/api-reference
    - https://github.com/anthropics/anthropic-sdk-python

    # Executing Commands

    Use the Bash tool to run commands.
""")

# Small Pi Agent-like prompt.
PI_AGENT_SYSTEM_PROMPT = textwrap.dedent("""\
    You are Pi, an AI coding assistant. You have access to read, write, edit, and bash tools.
    Keep responses concise.
""")


@pytest.fixture
def project_root():
    return Path(__file__).resolve().parent.parent


@pytest.fixture
def config(project_root):
    return Config(
        project_root=project_root,
    )


@pytest.fixture
def agent_detector(project_root):
    return AgentDetector(str(project_root / "config" / "agents"))


@pytest.fixture
def identity_loader(project_root):
    return IdentityLoader(str(project_root / "identities"))


@pytest.fixture
def prompt_rewriter(identity_loader):
    return PromptRewriter(identity_loader)


@pytest.fixture
def claude_code_rules(agent_detector):
    return agent_detector.get_rules("claude-code")
