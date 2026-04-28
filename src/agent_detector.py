import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar, List, Optional

import yaml


@dataclass
class AgentRules:
    """Stripping rules for a specific agent."""

    agent_id: str
    display_name: str = ""
    description: str = ""
    strip_patterns: List[str] = field(default_factory=list)
    named_sections: List[dict] = field(default_factory=list)
    line_markers: List[str] = field(default_factory=list)
    inline_refs: List[str] = field(default_factory=list)

    # Compiled regexes at load time for performance.
    _compiled_strip: ClassVar[Optional[List[re.Pattern]]] = None
    _compiled_refs: ClassVar[Optional[List[re.Pattern]]] = None

    def compile(self) -> "AgentRules":
        """Pre-compile regex patterns."""
        obj = AgentRules(
            agent_id=self.agent_id,
            display_name=self.display_name,
            description=self.description,
            strip_patterns=self.strip_patterns,
            named_sections=self.named_sections,
            line_markers=self.line_markers,
            inline_refs=self.inline_refs,
        )
        object.__setattr__(obj, "_compiled_strip", [re.compile(p) for p in self.strip_patterns])
        object.__setattr__(obj, "_compiled_refs", [re.compile(p) for p in self.inline_refs])
        return obj

    @property
    def compiled_strip(self) -> List[re.Pattern]:
        return self._compiled_strip or []

    @property
    def compiled_refs(self) -> List[re.Pattern]:
        return self._compiled_refs or []


class AgentDetector:
    """Detect which AI agent sent a request and load its stripping rules."""

    def __init__(self, rules_dir: str) -> None:
        self.rules_dir = Path(rules_dir)
        self._rules: dict[str, AgentRules] = {}
        self._load_all()

    def _load_all(self) -> None:
        if not self.rules_dir.is_dir():
            return
        for entry in sorted(self.rules_dir.iterdir()):
            if entry.suffix in (".yaml", ".yml"):
                try:
                    rules = self._load_file(entry)
                    if rules:
                        self._rules[rules.agent_id] = rules.compile()
                except Exception:
                    pass

    def _load_file(self, path: Path) -> Optional[AgentRules]:
        with open(path) as f:
            data = yaml.safe_load(f) or {}

        agent_id = data.get("agent_id", path.stem)
        return AgentRules(
            agent_id=agent_id,
            display_name=data.get("display_name", ""),
            description=data.get("description", ""),
            strip_patterns=data.get("strip_patterns", []),
            named_sections=data.get("named_sections", []),
            line_markers=data.get("line_markers", []),
            inline_refs=data.get("inline_refs", []),
        )

    def detect(self, headers: Optional[dict]) -> str:
        """Detect agent ID from HTTP headers. Returns 'unknown' if no match."""
        if not headers:
            return "unknown"

        user_agent = headers.get("user-agent", headers.get("User-Agent", ""))

        for agent_id, rules in self._rules.items():
            if agent_id == "unknown":
                continue

            # Load raw YAML for detection patterns (not stored on compiled rules).
            detection = self._load_detection_patterns(agent_id)

            # Check user-agent patterns.
            for pattern in detection.get("user_agent_patterns", []):
                if pattern in user_agent:
                    return agent_id

            # Check header patterns (regex match).
            for header_name, header_pattern in detection.get("header_patterns", {}).items():
                value = headers.get(header_name, "")
                if isinstance(value, str) and re.search(header_pattern, value):
                    return agent_id

        # Parse system prompt as last resort.
        # (Not implemented — headers should suffice for known agents.)

        return "unknown"

    def detect_from_content(self, system_prompt: str) -> str:
        """Detect agent from system prompt content (fallback when headers unavailable)."""
        if "You are Claude Code" in system_prompt or "Claude Code, Anthropic" in system_prompt:
            return "claude-code"
        if "You are Cline" in system_prompt:
            return "cline"
        if "You are Pi, an AI coding assistant" in system_prompt:
            return "pi-agent"
        # Claude model catalog is a strong signal of Claude Code.
        if "# Claude Model Catalog" in system_prompt:
            return "claude-code"
        return "unknown"

    def _load_detection_patterns(self, agent_id: str) -> dict:
        path = self.rules_dir / f"{agent_id}.yaml"
        if not path.exists():
            return {}
        try:
            with open(path) as f:
                return yaml.safe_load(f).get("detection", {})
        except Exception:
            return {}

    def get_rules(self, agent_id: str) -> AgentRules:
        """Return stripping rules for an agent. Falls back to 'unknown' if not found."""
        if agent_id in self._rules:
            return self._rules[agent_id]
        return self._rules.get("unknown", AgentRules(agent_id="unknown"))

    def list_agents(self) -> List[str]:
        """List all known agent IDs."""
        return [aid for aid in self._rules if aid != "unknown"]
