from apex import envfile


def test_parse_handles_comments_quotes_and_export():
    text = """# model service
export CANGI_LLM_API_KEY = "abc def"
CANGI_LLM_MODEL=openai/gpt-oss-20b  # default
EMPTY=
not a setting
URL='http://x#y'
"""
    assert envfile.parse(text) == {"CANGI_LLM_API_KEY": "abc def", "CANGI_LLM_MODEL": "openai/gpt-oss-20b",
                                   "EMPTY": "", "URL": "http://x#y"}


def test_load_uses_the_first_file_and_keeps_existing_variables(tmp_path, monkeypatch):
    first, second = tmp_path / "a.env", tmp_path / "b.env"
    first.write_text("APEX_T_KEY=from-file\nAPEX_T_SET=from-file\n")
    second.write_text("APEX_T_OTHER=x\n")
    monkeypatch.delenv("APEX_T_KEY", raising=False)
    monkeypatch.delenv("APEX_T_OTHER", raising=False)
    monkeypatch.setenv("APEX_T_SET", "from-shell")
    assert envfile.load([tmp_path / "missing.env", first, second]) == first
    import os
    assert os.environ["APEX_T_KEY"] == "from-file" and os.environ["APEX_T_SET"] == "from-shell"
    assert "APEX_T_OTHER" not in os.environ
    monkeypatch.delenv("APEX_T_KEY")


def test_load_without_a_file_changes_nothing(tmp_path):
    assert envfile.load([tmp_path / ".env"]) is None
