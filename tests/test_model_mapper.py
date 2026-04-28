from src.config import RoutingConfig
from src.model_mapper import ModelMapper


class TestModelMapper:
    def test_resolve_opus_to_big(self):
        mapper = ModelMapper(RoutingConfig(
            categories={"big": "deepseek-v4-pro", "fast": "deepseek-v4-flash"},
        ))
        assert mapper.resolve("claude-opus-4-7") == "deepseek-v4-pro"

    def test_resolve_sonnet_to_big(self):
        mapper = ModelMapper(RoutingConfig(
            categories={"big": "deepseek-v4-pro", "fast": "deepseek-v4-flash"},
        ))
        assert mapper.resolve("claude-sonnet-4-6") == "deepseek-v4-pro"

    def test_resolve_haiku_to_fast(self):
        mapper = ModelMapper(RoutingConfig(
            categories={"big": "deepseek-v4-pro", "fast": "deepseek-v4-flash"},
        ))
        assert mapper.resolve("claude-haiku-4-5") == "deepseek-v4-flash"

    def test_resolve_unknown_to_big_fallback(self):
        mapper = ModelMapper(RoutingConfig(
            categories={"big": "deepseek-v4-pro", "fast": "deepseek-v4-flash"},
        ))
        assert mapper.resolve("claude-something-new") == "deepseek-v4-pro"

    def test_resolve_override(self):
        mapper = ModelMapper(RoutingConfig(
            categories={"big": "deepseek-v4-pro", "fast": "deepseek-v4-flash"},
            overrides={"claude-opus-4-7": "kimi-k2.6"},
        ))
        assert mapper.resolve("claude-opus-4-7") == "kimi-k2.6"
        assert mapper.resolve("claude-sonnet-4-6") == "deepseek-v4-pro"  # not overridden

    def test_resolve_all(self):
        mapper = ModelMapper(RoutingConfig(
            categories={"big": "deepseek-v4-pro", "fast": "deepseek-v4-flash"},
        ))
        all_models = mapper.resolve_all()
        assert len(all_models) >= 5
        assert "claude-opus-4-7" in all_models
        assert "claude-sonnet-4-6" in all_models
        assert "claude-haiku-4-5" in all_models
