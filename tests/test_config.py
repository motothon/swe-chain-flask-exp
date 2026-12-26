import json
import os
import textwrap
from datetime import timedelta

import pytest

import flask


# config keys used for the TestConfig
TEST_KEY = "foo"
SECRET_KEY = "config"


def common_object_test(app):
    assert app.secret_key == "config"
    assert app.config["TEST_KEY"] == "foo"
    assert "TestConfig" not in app.config


def test_config_from_pyfile():
    app = flask.Flask(__name__)
    app.config.from_pyfile(f"{__file__.rsplit('.', 1)[0]}.py")
    common_object_test(app)


def test_config_from_pyfile_pathlike():
    import pathlib

    app = flask.Flask(__name__)
    app.config.from_pyfile(pathlib.Path(__file__).with_suffix(".py"))
    common_object_test(app)


def test_config_root_path_pathlike(tmp_path):
    import pathlib

    (tmp_path / "settings.py").write_text("TEST_KEY = 'foo'\nSECRET_KEY = 'config'\n")
    config = flask.Config(pathlib.Path(tmp_path))
    assert config.from_pyfile("settings.py")
    assert config["TEST_KEY"] == "foo"
    assert config.from_file(pathlib.Path("settings.py"), load=lambda f: {}) is True


def test_config_from_file_pathlike():
    import pathlib

    app = flask.Flask(__name__)
    current_dir = pathlib.Path(__file__).parent
    app.config.from_file(current_dir / "static" / "config.json", json.load)
    common_object_test(app)


def test_config_from_object():
    app = flask.Flask(__name__)
    app.config.from_object(__name__)
    common_object_test(app)


def test_config_from_file():
    app = flask.Flask(__name__)
    current_dir = os.path.dirname(os.path.abspath(__file__))
    app.config.from_file(os.path.join(current_dir, "static", "config.json"), json.load)
    common_object_test(app)


def test_config_from_file_toml():
    tomllib = pytest.importorskip("tomllib", reason="tomllib added in 3.11")
    app = flask.Flask(__name__)
    current_dir = os.path.dirname(os.path.abspath(__file__))
    app.config.from_file(
        os.path.join(current_dir, "static", "config.toml"), tomllib.load, text=False
    )
    common_object_test(app)


def test_config_from_file_binary_tomli():
    tomli = pytest.importorskip("tomli")
    app = flask.Flask(__name__)
    current_dir = os.path.dirname(os.path.abspath(__file__))
    assert app.config.from_file(
        os.path.join(current_dir, "static", "config.toml"), tomli.load, text=False
    )
    common_object_test(app)


def test_config_from_file_binary_mode_passes_bytes(tmp_path):
    (tmp_path / "c.bin").write_bytes(b"SECRET_KEY=config\nTEST_KEY=foo\n")
    seen = []

    def load(f):
        data = f.read()
        seen.append(data)
        return dict(line.split("=") for line in data.decode().splitlines())

    app = flask.Flask(__name__)
    assert app.config.from_file(str(tmp_path / "c.bin"), load, text=False)
    assert isinstance(seen[0], bytes)
    common_object_test(app)

    # default stays text mode
    app = flask.Flask(__name__)
    seen.clear()
    app.config.from_file(str(tmp_path / "c.bin"), lambda f: seen.append(f.read()) or {})
    assert isinstance(seen[0], str)


def test_config_from_file_binary_missing(tmp_path):
    app = flask.Flask(__name__)
    with pytest.raises(OSError, match="Unable to load configuration file"):
        app.config.from_file(str(tmp_path / "missing.toml"), load=None, text=False)
    assert not app.config.from_file(
        str(tmp_path / "missing.toml"), load=None, text=False, silent=True
    )


def test_config_from_mapping():
    app = flask.Flask(__name__)
    app.config.from_mapping({"SECRET_KEY": "config", "TEST_KEY": "foo"})
    common_object_test(app)

    app = flask.Flask(__name__)
    app.config.from_mapping([("SECRET_KEY", "config"), ("TEST_KEY", "foo")])
    common_object_test(app)

    app = flask.Flask(__name__)
    app.config.from_mapping(SECRET_KEY="config", TEST_KEY="foo")
    common_object_test(app)

    app = flask.Flask(__name__)
    with pytest.raises(TypeError):
        app.config.from_mapping({}, {})


def test_config_from_class():
    class Base:
        TEST_KEY = "foo"

    class Test(Base):
        SECRET_KEY = "config"

    app = flask.Flask(__name__)
    app.config.from_object(Test)
    common_object_test(app)


def test_config_from_envvar(monkeypatch):
    monkeypatch.setattr("os.environ", {})
    app = flask.Flask(__name__)
    with pytest.raises(RuntimeError) as e:
        app.config.from_envvar("FOO_SETTINGS")
        assert "'FOO_SETTINGS' is not set" in str(e.value)
    assert not app.config.from_envvar("FOO_SETTINGS", silent=True)

    monkeypatch.setattr(
        "os.environ", {"FOO_SETTINGS": f"{__file__.rsplit('.', 1)[0]}.py"}
    )
    assert app.config.from_envvar("FOO_SETTINGS")
    common_object_test(app)


def test_from_prefixed_env(monkeypatch):
    monkeypatch.setenv("FLASK_STRING", "value")
    monkeypatch.setenv("FLASK_BOOL", "true")
    monkeypatch.setenv("FLASK_INT", "1")
    monkeypatch.setenv("FLASK_FLOAT", "1.2")
    monkeypatch.setenv("FLASK_LIST", "[1, 2]")
    monkeypatch.setenv("FLASK_DICT", '{"k": "v"}')
    monkeypatch.setenv("NOT_FLASK_OTHER", "other")

    app = flask.Flask(__name__)
    assert app.config.from_prefixed_env() is True

    assert app.config["STRING"] == "value"
    assert app.config["BOOL"] is True
    assert app.config["INT"] == 1
    assert app.config["FLOAT"] == 1.2
    assert app.config["LIST"] == [1, 2]
    assert app.config["DICT"] == {"k": "v"}
    assert "OTHER" not in app.config
    assert "NOT_FLASK_OTHER" not in app.config


def test_from_prefixed_env_custom_prefix(monkeypatch):
    monkeypatch.setenv("FLASK_A", "a")
    monkeypatch.setenv("NOT_FLASK_A", "b")

    app = flask.Flask(__name__)
    app.config.from_prefixed_env("NOT_FLASK")

    assert app.config["A"] == "b"


def test_from_prefixed_env_custom_loads(monkeypatch):
    monkeypatch.setattr("os.environ", {"FLASK_A": "a", "FLASK_B": "b"})

    app = flask.Flask(__name__)
    app.config.from_prefixed_env(loads=str.upper)

    assert app.config["A"] == "A"
    assert app.config["B"] == "B"


def test_from_prefixed_env_malformed_value(monkeypatch):
    monkeypatch.setattr(
        "os.environ", {"FLASK_BAD_LIST": "[1, 2", "FLASK_BAD_DICT": "{'k': 1}"}
    )

    app = flask.Flask(__name__)
    app.config.from_prefixed_env()

    assert app.config["BAD_LIST"] == "[1, 2"
    assert app.config["BAD_DICT"] == "{'k': 1}"


def test_from_prefixed_env_nested(monkeypatch):
    # Use a plain dict so key case is preserved on all platforms.
    monkeypatch.setattr(
        "os.environ",
        {
            "FLASK_EXIST__ok": "other",
            "FLASK_EXIST__inner__ik": "2",
            "FLASK_EXIST__new__more": '{"k": false}',
            "FLASK_NEW__K": "v",
        },
    )

    app = flask.Flask(__name__)
    app.config["EXIST"] = {"ok": "value", "flag": True, "inner": {"ik": 1}}
    app.config["UNRELATED"] = "keep"
    app.config.from_prefixed_env()

    assert app.config["EXIST"] == {
        "ok": "other",
        "flag": True,
        "inner": {"ik": 2},
        "new": {"more": {"k": False}},
    }
    assert app.config["NEW"] == {"K": "v"}
    assert app.config["UNRELATED"] == "keep"


def test_config_from_envvar_missing(monkeypatch):
    monkeypatch.setattr("os.environ", {"FOO_SETTINGS": "missing.cfg"})
    with pytest.raises(IOError) as e:
        app = flask.Flask(__name__)
        app.config.from_envvar("FOO_SETTINGS")
    msg = str(e.value)
    assert msg.startswith(
        "[Errno 2] Unable to load configuration file (No such file or directory):"
    )
    assert msg.endswith("missing.cfg'")
    assert not app.config.from_envvar("FOO_SETTINGS", silent=True)


def test_config_missing():
    app = flask.Flask(__name__)
    with pytest.raises(IOError) as e:
        app.config.from_pyfile("missing.cfg")
    msg = str(e.value)
    assert msg.startswith(
        "[Errno 2] Unable to load configuration file (No such file or directory):"
    )
    assert msg.endswith("missing.cfg'")
    assert not app.config.from_pyfile("missing.cfg", silent=True)


def test_config_missing_file():
    app = flask.Flask(__name__)
    with pytest.raises(IOError) as e:
        app.config.from_file("missing.json", load=json.load)
    msg = str(e.value)
    assert msg.startswith(
        "[Errno 2] Unable to load configuration file (No such file or directory):"
    )
    assert msg.endswith("missing.json'")
    assert not app.config.from_file("missing.json", load=json.load, silent=True)


def test_custom_config_class():
    class Config(flask.Config):
        pass

    class Flask(flask.Flask):
        config_class = Config

    app = Flask(__name__)
    assert isinstance(app.config, Config)
    app.config.from_object(__name__)
    common_object_test(app)


def test_session_lifetime():
    app = flask.Flask(__name__)
    app.config["PERMANENT_SESSION_LIFETIME"] = 42
    assert app.permanent_session_lifetime.seconds == 42


def test_send_file_max_age():
    app = flask.Flask(__name__)
    assert not hasattr(flask.Flask, "send_file_max_age_default")
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600

    with app.test_request_context():
        assert app.get_send_file_max_age(None) == 3600
        app.config["SEND_FILE_MAX_AGE_DEFAULT"] = timedelta(hours=2)
        assert app.get_send_file_max_age(None) == 7200
        app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 30
        assert app.get_send_file_max_age(None) == 30
        app.config["SEND_FILE_MAX_AGE_DEFAULT"] = None
        assert app.get_send_file_max_age(None) is None


def test_get_namespace():
    app = flask.Flask(__name__)
    app.config["FOO_OPTION_1"] = "foo option 1"
    app.config["FOO_OPTION_2"] = "foo option 2"
    app.config["BAR_STUFF_1"] = "bar stuff 1"
    app.config["BAR_STUFF_2"] = "bar stuff 2"
    foo_options = app.config.get_namespace("FOO_")
    assert 2 == len(foo_options)
    assert "foo option 1" == foo_options["option_1"]
    assert "foo option 2" == foo_options["option_2"]
    bar_options = app.config.get_namespace("BAR_", lowercase=False)
    assert 2 == len(bar_options)
    assert "bar stuff 1" == bar_options["STUFF_1"]
    assert "bar stuff 2" == bar_options["STUFF_2"]
    foo_options = app.config.get_namespace("FOO_", trim_namespace=False)
    assert 2 == len(foo_options)
    assert "foo option 1" == foo_options["foo_option_1"]
    assert "foo option 2" == foo_options["foo_option_2"]
    bar_options = app.config.get_namespace(
        "BAR_", lowercase=False, trim_namespace=False
    )
    assert 2 == len(bar_options)
    assert "bar stuff 1" == bar_options["BAR_STUFF_1"]
    assert "bar stuff 2" == bar_options["BAR_STUFF_2"]


@pytest.mark.parametrize("encoding", ["utf-8", "iso-8859-15", "latin-1"])
def test_from_pyfile_weird_encoding(tmpdir, encoding):
    f = tmpdir.join("my_config.py")
    f.write_binary(
        textwrap.dedent(
            f"""
            # -*- coding: {encoding} -*-
            TEST_VALUE = "föö"
            """
        ).encode(encoding)
    )
    app = flask.Flask(__name__)
    app.config.from_pyfile(str(f))
    value = app.config["TEST_VALUE"]
    assert value == "föö"


def test_config_from_json_removed():
    app = flask.Flask(__name__)
    assert not hasattr(app.config, "from_json")
