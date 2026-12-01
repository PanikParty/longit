from rich.console import Console

from long.agent import Agent
from long.ui import ConsoleUI


class B:
    name = "b"
    model = "a"
    def __init__(self, models): self.models = models
    def list_models(self): return self.models
    def set_model(self, m): self.model = m


def make(models, tmp_path, inputs=()):
    it = iter(inputs)
    console = Console(record=True, width=100)
    console.input = lambda *a, **k: next(it)
    ui = ConsoleUI(console)
    return ui, Agent(B(models), tmp_path, ui), console


def test_model_picker_by_number(tmp_path):
    ui, agent, console = make(["a", "b"], tmp_path, inputs=["2"])
    ui._slash("/model", agent)
    assert agent.backend.model == "b"
    assert "1. a" in console.export_text()


def test_model_by_name_and_invalid(tmp_path):
    ui, agent, console = make(["a", "b"], tmp_path)
    ui._slash("/model b", agent)
    assert agent.backend.model == "b"
    ui._slash("/model nope", agent)
    assert agent.backend.model == "b" and "not one of" in console.export_text()


def test_picker_unsupported_backend(tmp_path):
    ui, agent, console = make([], tmp_path)
    agent.backend = type("L", (), {"name": "l"})()
    ui._slash("/model", agent)
    assert "single model file" in console.export_text()


def config_ui(tmp_path):
    ui, agent, console = make(["a", "b"], tmp_path)
    ui.config_path = tmp_path / "cfg" / "config.toml"
    return ui, agent, console


def test_config_show_without_file_then_init(tmp_path):
    ui, agent, console = config_ui(tmp_path)
    ui._slash("/config", agent)
    assert "no config file" in console.export_text()
    ui._slash("/config init", agent)
    assert ui.config_path.is_file()
    ui._slash("/config show", agent)
    assert "[openai]" in console.export_text()
    ui._slash("/config init", agent)
    assert "already exists" in console.export_text()
    ui._slash("/config init --force", agent)
    assert (ui.config_path.parent / "config.toml.bak").is_file()


def test_config_set_saves_and_applies_live_settings(tmp_path):
    from long import config
    from long.agent import Mode
    ui, agent, console = config_ui(tmp_path)
    ui._slash("/config set mode=auto trace=on max_steps=5 openai.model=b", agent)
    assert agent.mode is Mode.AUTO and ui.trace_enabled and agent.max_steps == 5 and agent.backend.model == "b"
    ui._slash("/config set openai.base_url http://gpu:11434/v1", agent)
    out = console.export_text()
    assert "applied now" in out and "applies the next time long starts" in out
    cfg = config.load(ui.config_path)
    assert (cfg.mode, cfg.trace, cfg.max_steps) == ("auto", True, 5)
    assert cfg.openai["model"] == "b" and cfg.openai["base_url"] == "http://gpu:11434/v1"


def test_config_set_quoted_value_and_errors(tmp_path):
    from long import config
    from long.agent import Mode
    ui, agent, console = config_ui(tmp_path)
    ui._slash('/config set llamacpp.model_path="/models/my model.gguf"', agent)
    assert config.load(ui.config_path).llamacpp["model_path"] == "/models/my model.gguf"
    ui._slash("/config set mode=plan mode=yolo", agent)
    assert agent.mode is Mode.MANUAL and config.load(ui.config_path).mode == "manual"
    ui._slash("/config set", agent)
    ui._slash('/config set mode="auto', agent)
    out = console.export_text()
    assert "must be one of" in out and out.count("usage: /config") == 2
