from src.identity_loader import IdentityLoader


class TestIdentityLoader:
    def test_load_deepseek(self, identity_loader):
        identity = identity_loader.load("deepseek-v4-pro")
        assert "DeepSeek V4" in identity

    def test_load_deepseek_flash(self, identity_loader):
        identity = identity_loader.load("deepseek-v4-flash")
        assert "DeepSeek V4" in identity

    def test_load_kimi(self, identity_loader):
        identity = identity_loader.load("kimi-k2.6")
        assert "Kimi K2" in identity

    def test_load_kimi_variant(self, identity_loader):
        identity = identity_loader.load("kimi-k2.5")
        assert "Kimi K2" in identity

    def test_load_glm(self, identity_loader):
        identity = identity_loader.load("glm-5.1")
        assert "GLM" in identity

    def test_load_qwen(self, identity_loader):
        identity = identity_loader.load("qwen3.6-plus")
        assert "Qwen" in identity

    def test_load_mimo(self, identity_loader):
        identity = identity_loader.load("mimo-v2-pro")
        assert "MiMo" in identity

    def test_load_minimax(self, identity_loader):
        identity = identity_loader.load("minimax-m2.7")
        assert "MiniMax" in identity

    def test_load_unknown_fallback(self, identity_loader):
        identity = identity_loader.load("unknown-model-xyz")
        assert "Opencode Go" in identity

    def test_cache_consistency(self, identity_loader):
        a = identity_loader.load("deepseek-v4-pro")
        b = identity_loader.load("deepseek-v4-pro")
        assert a == b
