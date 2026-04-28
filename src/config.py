import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

from .constants import (
    DEFAULT_HOST,
    DEFAULT_NUM_WORKERS,
    DEFAULT_PORT,
    DEFAULT_UPSTREAM_API_BASE,
    ENV_PREFIX,
)


@dataclass
class RoutingConfig:
    categories: dict = field(default_factory=lambda: {"big": "deepseek-v4-pro", "fast": "deepseek-v4-flash"})
    overrides: dict = field(default_factory=dict)
    model_discovery: bool = True


@dataclass
class AgentsConfig:
    rules_dir: str = "config/agents"


@dataclass
class IdentitiesConfig:
    templates_dir: str = "identities"


@dataclass
class LoggingConfig:
    enabled: bool = True
    traffic_log: str = "raw_proxy_traffic.jsonl"
    max_size_mb: int = 10
    backup_count: int = 3
    debug_dump_prompts: bool = False


@dataclass
class Config:
    port: int = DEFAULT_PORT
    host: str = DEFAULT_HOST
    num_workers: int = DEFAULT_NUM_WORKERS
    upstream_api_base: str = DEFAULT_UPSTREAM_API_BASE
    routing: RoutingConfig = field(default_factory=RoutingConfig)
    agents: AgentsConfig = field(default_factory=AgentsConfig)
    identities: IdentitiesConfig = field(default_factory=IdentitiesConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    project_root: Path = field(default_factory=Path.cwd)

    @classmethod
    def load(cls, path: str) -> "Config":
        """Load config from YAML file, with env var overrides."""
        config_path = Path(path)
        if not config_path.is_absolute():
            config_path = Path.cwd() / config_path

        data = {}
        if config_path.exists():
            with open(config_path) as f:
                data = yaml.safe_load(f) or {}

        project_root = config_path.parent

        proxy_data = data.get("proxy", {})
        upstream_data = data.get("upstream", {})
        routing_data = data.get("routing", {})
        agents_data = data.get("agents", {})
        identities_data = data.get("identities", {})
        logging_data = data.get("logging", {})

        routing = RoutingConfig(
            categories=routing_data.get("categories", {"big": "deepseek-v4-pro", "fast": "deepseek-v4-flash"}),
            overrides=routing_data.get("overrides", {}),
            model_discovery=routing_data.get("model_discovery", True),
        )
        agents = AgentsConfig(rules_dir=agents_data.get("rules_dir", "config/agents"))
        identities = IdentitiesConfig(templates_dir=identities_data.get("templates_dir", "identities"))
        logging_cfg = LoggingConfig(
            enabled=logging_data.get("enabled", True),
            traffic_log=logging_data.get("traffic_log", "raw_proxy_traffic.jsonl"),
            max_size_mb=logging_data.get("max_size_mb", 10),
            backup_count=logging_data.get("backup_count", 3),
            debug_dump_prompts=logging_data.get("debug_dump_prompts", False),
        )

        config = cls(
            port=int(_env_or("OCGO_PORT", proxy_data.get("port", DEFAULT_PORT))),
            host=_env_or("OCGO_HOST", proxy_data.get("host", DEFAULT_HOST)),
            num_workers=int(_env_or("OCGO_NUM_WORKERS", proxy_data.get("num_workers", DEFAULT_NUM_WORKERS))),
            upstream_api_base=_env_or("OCGO_UPSTREAM_API_BASE", upstream_data.get("api_base", DEFAULT_UPSTREAM_API_BASE)),
            routing=routing,
            agents=agents,
            identities=identities,
            logging=logging_cfg,
            project_root=project_root,
        )
        config._apply_env_overrides()
        return config

    def _apply_env_overrides(self) -> None:
        """Apply category-level env var overrides to routing."""
        big_model = os.environ.get("OCGO_BIG_MODEL")
        fast_model = os.environ.get("OCGO_FAST_MODEL")
        if big_model:
            self.routing.categories["big"] = big_model
        if fast_model:
            self.routing.categories["fast"] = fast_model

        logging_enabled = os.environ.get("OCGO_LOGGING_ENABLED")
        if logging_enabled is not None:
            self.logging.enabled = logging_enabled.lower() in ("1", "true", "yes")

        debug_dump = os.environ.get("OCGO_DEBUG_DUMP_PROMPTS")
        if debug_dump is not None:
            self.logging.debug_dump_prompts = debug_dump.lower() in ("1", "true", "yes")


def _env_or(env_var: str, default: str) -> str:
    return os.environ.get(env_var, str(default))
