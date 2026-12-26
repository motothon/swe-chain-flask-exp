import os
import subprocess
import sys

import pytest

import flask


def test_explicit_instance_paths(modules_tmpdir):
    with pytest.raises(ValueError) as excinfo:
        flask.Flask(__name__, instance_path="instance")
    assert "must be absolute" in str(excinfo.value)

    app = flask.Flask(__name__, instance_path=str(modules_tmpdir))
    assert app.instance_path == str(modules_tmpdir)


@pytest.mark.xfail(reason="weird interaction with tox")
def test_main_module_paths(modules_tmpdir, purge_module):
    app = modules_tmpdir.join("main_app.py")
    app.write('import flask\n\napp = flask.Flask("__main__")')
    purge_module("main_app")

    from main_app import app

    here = os.path.abspath(os.getcwd())
    assert app.instance_path == os.path.join(here, "instance")


@pytest.mark.xfail(reason="weird interaction with tox")
def test_uninstalled_module_paths(modules_tmpdir, purge_module):
    app = modules_tmpdir.join("config_module_app.py").write(
        "import os\n"
        "import flask\n"
        "here = os.path.abspath(os.path.dirname(__file__))\n"
        "app = flask.Flask(__name__)\n"
    )
    purge_module("config_module_app")

    from config_module_app import app

    assert app.instance_path == str(modules_tmpdir.join("instance"))


@pytest.mark.xfail(reason="weird interaction with tox")
def test_uninstalled_package_paths(modules_tmpdir, purge_module):
    app = modules_tmpdir.mkdir("config_package_app")
    init = app.join("__init__.py")
    init.write(
        "import os\n"
        "import flask\n"
        "here = os.path.abspath(os.path.dirname(__file__))\n"
        "app = flask.Flask(__name__)\n"
    )
    purge_module("config_package_app")

    from config_package_app import app

    assert app.instance_path == str(modules_tmpdir.join("instance"))


def test_installed_module_paths(
    modules_tmpdir, modules_tmpdir_prefix, purge_module, site_packages
):
    site_packages.join("site_app.py").write(
        "import flask\napp = flask.Flask(__name__)\n"
    )
    purge_module("site_app")

    from site_app import app

    assert app.instance_path == modules_tmpdir.join("var").join("site_app-instance")


def test_installed_package_paths(
    modules_tmpdir, modules_tmpdir_prefix, purge_module, monkeypatch
):
    installed_path = modules_tmpdir.mkdir("path")
    monkeypatch.syspath_prepend(installed_path)

    app = installed_path.mkdir("installed_package")
    init = app.join("__init__.py")
    init.write("import flask\napp = flask.Flask(__name__)")
    purge_module("installed_package")

    from installed_package import app

    assert app.instance_path == modules_tmpdir.join("var").join(
        "installed_package-instance"
    )


def test_prefix_package_paths(
    modules_tmpdir, modules_tmpdir_prefix, purge_module, site_packages
):
    app = site_packages.mkdir("site_package")
    init = app.join("__init__.py")
    init.write("import flask\napp = flask.Flask(__name__)")
    purge_module("site_package")

    import site_package

    assert site_package.app.instance_path == modules_tmpdir.join("var").join(
        "site_package-instance"
    )


def test_egg_installed_paths(install_egg, modules_tmpdir, modules_tmpdir_prefix):
    modules_tmpdir.mkdir("site_egg").join("__init__.py").write(
        "import flask\n\napp = flask.Flask(__name__)"
    )
    install_egg("site_egg")
    try:
        import site_egg

        assert site_egg.app.instance_path == str(
            modules_tmpdir.join("var/").join("site_egg-instance")
        )
    finally:
        if "site_egg" in sys.modules:
            del sys.modules["site_egg"]


def test_namespace_package_paths_across_locations(
    modules_tmpdir, monkeypatch, purge_module
):
    for side in ("one", "two"):
        root = modules_tmpdir.mkdir(f"project-{side}")
        pkg = root.mkdir("ns_instance").mkdir(f"pkg_{side}")
        pkg.join("__init__.py").write("import flask\napp = flask.Flask(__name__)\n")
        monkeypatch.syspath_prepend(str(root))
        purge_module(f"ns_instance.pkg_{side}")

    purge_module("ns_instance")
    import ns_instance.pkg_one
    import ns_instance.pkg_two

    assert ns_instance.pkg_one.app.instance_path == str(
        modules_tmpdir.join("project-one").join("instance")
    )
    assert ns_instance.pkg_two.app.instance_path == str(
        modules_tmpdir.join("project-two").join("instance")
    )


def test_sibling_of_prefix_is_not_installed(modules_tmpdir, monkeypatch, purge_module):
    prefix = modules_tmpdir.mkdir("env")
    sibling = modules_tmpdir.mkdir("env2")
    sibling.join("sibling_app.py").write("import flask\napp = flask.Flask(__name__)\n")
    monkeypatch.syspath_prepend(str(sibling))
    monkeypatch.setattr("sys.prefix", str(prefix))
    purge_module("sibling_app")

    import sibling_app

    assert sibling_app.app.instance_path == str(sibling.join("instance"))


def test_script_app_paths(tmp_path):
    """``Flask(__name__)`` in a script run directly finds its paths."""
    script = tmp_path / "script_app.py"
    script.write_text(
        "import flask\n"
        "app = flask.Flask(__name__)\n"
        "print(app.root_path)\n"
        "print(app.instance_path)\n"
    )
    out = subprocess.run(
        [sys.executable, "-W", "error", str(script)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert out == [str(tmp_path), str(tmp_path / "instance")]


def test_unresolvable_import_name_uses_cwd():
    app = flask.Flask("flask_test_no_such_module")
    assert app.root_path == os.getcwd()
    assert app.instance_path == os.path.join(os.getcwd(), "instance")


@pytest.mark.parametrize("name", ["__main__", "invalid..name"])
def test_main_or_invalid_name_package_path_uses_cwd(name, monkeypatch):
    if name == "__main__":
        main = type(sys)("__main__")
        main.__spec__ = None
        monkeypatch.setitem(sys.modules, "__main__", main)

    prefix, package_path = flask.scaffold.find_package(name)
    assert prefix is None
    assert package_path == os.getcwd()
