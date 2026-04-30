"""ocgo-proxy CLI — Opencode Go reverse proxy management."""

import os
import subprocess
import sys
from pathlib import Path

import click
import yaml

from .config import Config
from .constants import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_UPSTREAM_API_BASE,
    PROXY_CONFIG_PATH_STATE_FILE,
    PROXY_CONFIG_PATH_ENV_VAR,
)


def _resolve_config_path(config_path: str) -> Path:
    path = Path(config_path)
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def _litellm_model_name(upstream_model: str) -> str:
    """Return the provider-qualified LiteLLM model name for an upstream model."""
    if "/" in upstream_model:
        return upstream_model

    if upstream_model.lower().startswith("deepseek-"):
        return f"deepseek/{upstream_model}"

    return f"openai/{upstream_model}"


@click.group()
def cli() -> None:
    """ocgo-proxy: Opencode Go reverse proxy for Claude Code and other AI agents."""


@cli.command()
@click.option("--config", "config_path", default=DEFAULT_CONFIG_PATH, help="Path to config YAML file")
@click.option("--port", default=None, type=int, help="Override proxy port")
def start(config_path: str, port: int | None) -> None:
    """Start the LiteLLM proxy with Opencode Go backend."""
    resolved_config_path = _resolve_config_path(config_path)

    # Load config.
    cfg = Config.load(str(resolved_config_path))

    if port:
        cfg.port = port

    # Check for upstream API key.
    api_key = os.environ.get("UPSTREAM_API_KEY")
    if not api_key:
        click.secho(
            "ERROR: UPSTREAM_API_KEY environment variable not set.\n"
            "  Create a .env file:  cp .env.example .env\n"
            "  Then set your Opencode Go API key in .env and source it:\n"
            "    export UPSTREAM_API_KEY=sk-your-key-here",
            fg="red",
        )
        sys.exit(1)

    # Discover models (if enabled).
    if cfg.routing.model_discovery:
        click.echo("Discovering available models from Opencode...")
        from .model_discovery import discover_models

        models = discover_models(api_base=cfg.upstream_api_base, api_key=api_key)
        if models:
            model_ids = [m.id for m in models]
            click.echo(f"  Found {len(models)} models: {', '.join(model_ids[:10])}" + (
                "..." if len(models) > 10 else ""
            ))
        else:
            click.secho("  Warning: could not discover models (network issue?)", fg="yellow")

    # Initialize the proxy callback.
    from .proxy_hooks import init_callback

    init_callback(cfg)
    os.environ[PROXY_CONFIG_PATH_ENV_VAR] = str(resolved_config_path)
    (cfg.project_root / PROXY_CONFIG_PATH_STATE_FILE).write_text(str(resolved_config_path))

    # Generate litellm model_list from ModelMapper.
    from .model_mapper import ModelMapper

    mapper = ModelMapper(cfg.routing)
    resolved = mapper.resolve_all()

    model_list = []
    for claude_model, upstream_model in resolved.items():
        model_list.append({
            "model_name": claude_model,
            "litellm_params": {
                "model": _litellm_model_name(upstream_model),
                "api_base": cfg.upstream_api_base,
                "api_key": "os.environ/UPSTREAM_API_KEY",
            },
        })

    # Write a temporary litellm config with the generated model_list.
    tmp_config = cfg.project_root / "litellm_config.generated.yaml"

    # Load the base litellm config (litellm_settings, etc.).
    base_config = cfg.project_root / "litellm_config.yaml"
    if base_config.exists():
        with open(base_config) as f:
            generated = yaml.safe_load(f) or {}
    else:
        generated = {}

    generated["model_list"] = model_list

    with open(tmp_config, "w") as f:
        yaml.dump(generated, f, default_flow_style=False)

    click.echo(
        f"\nStarting proxy on http://{cfg.host}:{cfg.port}..."
    )
    click.echo(f"  Big  models → {cfg.routing.categories.get('big', 'deepseek-v4-pro')}")
    click.echo(f"  Fast models → {cfg.routing.categories.get('fast', 'deepseek-v4-flash')}")
    if cfg.routing.overrides:
        for k, v in cfg.routing.overrides.items():
            click.echo(f"  Override: {k} → {v}")
    from .agent_detector import AgentDetector
    agent_detector = AgentDetector(cfg.agents.rules_dir)
    click.echo(f"  Agents detected: {', '.join(agent_detector.list_agents())}")
    click.echo(f"  Logging: {'enabled' if cfg.logging.enabled else 'disabled'}")
    click.echo()

    # Launch LiteLLM.
    cmd = [
        "litellm",
        "--config", str(tmp_config),
        "--port", str(cfg.port),
        "--num_workers", str(cfg.num_workers),
    ]
    subprocess.run(cmd, env=os.environ.copy())


@cli.command()
@click.option("--live/--no-live", default=False, help="Include live upstream tests")
def test(live: bool) -> None:
    """Run unit and integration tests."""
    import pytest

    if live and not os.environ.get("UPSTREAM_API_KEY"):
        click.secho(
            "ERROR: UPSTREAM_API_KEY environment variable not set. "
            "Live tests require a real upstream API key.",
            fg="red",
        )
        sys.exit(1)

    test_dir = Path(__file__).resolve().parent.parent / "tests"
    args = [str(test_dir), "-v"]
    if not live:
        args.extend(["-m", "not live"])
    sys.exit(pytest.main(args))


@cli.command()
@click.option("--api-base", default=DEFAULT_UPSTREAM_API_BASE, help="Opencode API base URL")
def discover_models(api_base: str) -> None:
    """Discover available upstream models from Opencode Go."""
    from .model_discovery import discover_models, invalidate_cache

    invalidate_cache()
    api_key = os.environ.get("UPSTREAM_API_KEY", "")
    models = discover_models(api_base=api_base, api_key=api_key)

    if not models:
        click.secho("No models found. Check UPSTREAM_API_KEY and network.", fg="yellow")
        return

    click.echo(f"Available models on {api_base}:")
    click.echo()
    for m in models:
        click.echo(f"  {m.id:30s}  ({m.owned_by})")


@cli.command()
@click.option("--config", "config_path", default=DEFAULT_CONFIG_PATH, help="Path to config YAML file")
@click.option("--agent", default="claude-code", help="Agent ID to simulate (claude-code, pi-agent, cline)")
@click.option("--model", default="deepseek-v4-pro", help="Upstream Opencode model")
@click.option("--input-file", default=None, help="File containing a system prompt (or stdin)")
def show_diff(config_path: str, agent: str, model: str, input_file: str | None) -> None:
    """Show before/after of system prompt rewriting."""
    cfg = Config.load(config_path)

    from .agent_detector import AgentDetector
    from .identity_loader import IdentityLoader
    from .prompt_rewriter import PromptRewriter

    detector = AgentDetector(cfg.agents.rules_dir)
    loader = IdentityLoader(cfg.identities.templates_dir)
    rewriter = PromptRewriter(loader)

    rules = detector.get_rules(agent)

    # Read input.
    if input_file:
        text = Path(input_file).read_text()
    elif not sys.stdin.isatty():
        text = sys.stdin.read()
    else:
        click.secho("No input provided. Pipe a system prompt or use --input-file.", fg="yellow")
        sys.exit(1)

    rewritten = rewriter.rewrite(text, rules, model)

    click.echo("=" * 60)
    click.echo(f"  Agent: {agent}  →  Model: {model}")
    click.echo(f"  Original: {len(text)} chars  →  Rewritten: {len(rewritten)} chars")
    click.echo("=" * 60)
    click.echo()
    click.echo(rewritten)
