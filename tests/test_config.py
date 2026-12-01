import tomllib

import pytest

from long import cli, config


def test_init_writes_defaults_that_load(tmp_path):
    p = tmp_path / "sub" / "config.toml"
    assert config.init(p) is None
    text = p.read_text()
    assert "[openai]" in text and "# manual | auto | plan" in text
    loaded = config.load(p)
    assert loaded == config.Config()


def test_init_refuses_existing_file_unless_forced(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('mode = "auto"\n')
    with pytest.raises(config.ConfigError, match="already exists"):
        config.init(p)
    assert p.read_text() == 'mode = "auto"\n'
    backup = config.init(p, force=True)
    assert backup.read_text() == 'mode = "auto"\n'
    assert config.load(p).mode == "manual"


def test_update_creates_missing_file_from_defaults(tmp_path):
    p = tmp_path / "config.toml"
    assert config.update(p, ["openai.model=llama3.1:8b"]) == [("openai.model", "llama3.1:8b")]
    cfg = config.load(p)
    assert cfg.openai["model"] == "llama3.1:8b"
    assert cfg.openai["base_url"] == config.Config().openai["base_url"]


def test_update_coerces_types_and_keeps_unknown_keys(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('custom = "x"\n[openai]\nmodel = "a"\nextra = [1, 2]\n[other]\nk = true\n')
    config.update(p, ["max_steps=20", "trace=yes", "llamacpp.n_gpu_layers=0", "skills.match=model"])
    data = tomllib.loads(p.read_text())
    assert data["max_steps"] == 20 and data["trace"] is True
    assert data["llamacpp"] == {"n_gpu_layers": 0}
    assert data["skills"] == {"match": "model"}
    assert data["custom"] == "x" and data["openai"] == {"model": "a", "extra": [1, 2]}
    assert data["other"] == {"k": True}


@pytest.mark.parametrize("assignment, message", [
    ("mode=yolo", "must be one of"),
    ("max_steps=many", "whole number"),
    ("trace=maybe", "true or false"),
    ("openai.colour=red", "unknown setting"),
    ("mode", "expected KEY=VALUE"),
])
def test_update_rejects_bad_assignments_without_writing(tmp_path, assignment, message):
    p = tmp_path / "config.toml"
    p.write_text('mode = "auto"\n')
    with pytest.raises(config.ConfigError, match=message):
        config.update(p, ["trace=true", assignment])
    assert p.read_text() == 'mode = "auto"\n'


def test_strings_with_special_characters_round_trip(tmp_path):
    p = tmp_path / "config.toml"
    weird = 'C:\\models\\"q"\tü😀'
    config.update(p, [f"llamacpp.model_path={weird}"])
    assert config.load(p).llamacpp["model_path"] == weird


def test_cli_init_and_set_do_not_start_a_session(tmp_path, capsys):
    p = tmp_path / "config.toml"
    assert cli.main(["--config", str(p), "--init-config", "--set-config", "mode=plan"]) == 0
    out = capsys.readouterr().out
    assert "wrote default config" in out and 'set mode = "plan"' in out
    assert config.load(p).mode == "plan"
    assert cli.main(["--config", str(p), "--init-config"]) == 2
    assert "already exists" in capsys.readouterr().err


def test_cli_rejects_config_flags_with_a_request(tmp_path, capsys):
    p = tmp_path / "config.toml"
    assert cli.main(["--config", str(p), "--set-config", "mode=plan", "show", "log"]) == 2
    assert not p.exists()
