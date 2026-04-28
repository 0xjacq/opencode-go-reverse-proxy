from src.agent_detector import AgentDetector


class TestAgentDetector:
    def test_detect_claude_code(self, agent_detector):
        headers = {"User-Agent": "claude-cli/2.1.121 (external, cli)"}
        assert agent_detector.detect(headers) == "claude-code"

    def test_detect_claude_code_session_header(self, agent_detector):
        headers = {"User-Agent": "curl/8.0", "x-claude-code-session-id": "abc123"}
        assert agent_detector.detect(headers) == "claude-code"

    def test_detect_pi_agent(self, agent_detector):
        headers = {"User-Agent": "pi-coding-agent/1.0"}
        assert agent_detector.detect(headers) == "pi-agent"

    def test_detect_cline_originator(self, agent_detector):
        headers = {"originator": "cline"}
        assert agent_detector.detect(headers) == "cline"

    def test_detect_roo_code(self, agent_detector):
        headers = {"originator": "roo-code"}
        assert agent_detector.detect(headers) == "cline"

    def test_detect_kilo_code(self, agent_detector):
        headers = {"originator": "kilo-code"}
        assert agent_detector.detect(headers) == "cline"

    def test_detect_unknown(self, agent_detector):
        assert agent_detector.detect({}) == "unknown"
        assert agent_detector.detect({"User-Agent": "python-requests/2.28"}) == "unknown"

    def test_get_rules_fallback(self, agent_detector):
        rules = agent_detector.get_rules("nonexistent-agent")
        assert rules.agent_id == "unknown"

    def test_list_agents(self, agent_detector):
        agents = agent_detector.list_agents()
        assert "claude-code" in agents
        assert "pi-agent" in agents
        assert "cline" in agents
