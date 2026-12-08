import pytest

from apex import cloudmodel, envfile
from apex.guide.llm import LLMError

URL = "https://api.cloudflare.com/client/v4/accounts/abc/ai/v1"
ENV = "CANGI_LLM_API_KEY=secret\nCANGI_LLM_BASE_URL=%s/\nCANGI_LLM_MODEL=@cf/openai/gpt-oss-20b\n" % URL


@pytest.fixture
def no_defaults(monkeypatch, tmp_path):
    monkeypatch.setattr(envfile, "default_candidates", lambda: [tmp_path / "none" / ".env"])


def test_reads_the_chosen_file_without_touching_the_environment(tmp_path, no_defaults):
    env = tmp_path / "cloud.env"
    env.write_text(ENV)
    environ = {}
    config, path = cloudmodel.cloud_config(str(env), environ)
    assert (config.api_key, config.base_url, config.model) == ("secret", URL, "@cf/openai/gpt-oss-20b")
    assert path == env and environ == {}
    # model, host and file only: never the token
    assert cloudmodel.describe(config, path) == "@cf/openai/gpt-oss-20b at api.cloudflare.com, from %s" % env


def test_environment_wins_over_the_file(tmp_path, no_defaults):
    env = tmp_path / ".env"
    env.write_text(ENV)
    config, _ = cloudmodel.cloud_config(str(env), {"CANGI_LLM_MODEL": "@cf/meta/llama"})
    assert config.model == "@cf/meta/llama"


def test_default_locations_include_the_user_config_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(envfile, "PROJECT", tmp_path / "project")
    (tmp_path / "apex-gui").mkdir()
    (tmp_path / "apex-gui" / ".env").write_text(ENV)
    if envfile.config_dir() != tmp_path / "apex-gui":
        pytest.skip("XDG config folder is Linux only")
    _, path = cloudmodel.cloud_config("", {})
    assert path == tmp_path / "apex-gui" / ".env"


def test_missing_values_are_named(tmp_path, no_defaults):
    env = tmp_path / ".env"
    env.write_text("CANGI_LLM_API_KEY=secret\n")
    with pytest.raises(LLMError, match="CANGI_LLM_BASE_URL, CANGI_LLM_MODEL"):
        cloudmodel.cloud_config(str(env), {})


def test_no_file_and_no_environment_says_where_it_looked(no_defaults):
    with pytest.raises(LLMError, match="set CANGI_LLM_API_KEY"):
        cloudmodel.cloud_config("", {})


def test_chosen_file_must_exist(tmp_path):
    with pytest.raises(LLMError, match="not found"):
        cloudmodel.cloud_config(str(tmp_path / "missing.env"), {})


def test_plain_http_is_refused(tmp_path, no_defaults):
    env = tmp_path / ".env"
    env.write_text(ENV.replace("https://", "http://"))
    with pytest.raises(LLMError, match="https"):
        cloudmodel.cloud_config(str(env), {})
