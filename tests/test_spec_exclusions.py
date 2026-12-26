import os


def _run_spec_linux_binary_filter(spec_rel: str, sample_binaries):
    """AST-extract and execute the real Linux EXCLUDE_BINARIES filter from a .spec file."""
    import ast
    import types

    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    spec_path = os.path.join(repo_root, spec_rel)
    with open(spec_path, "r", encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source, filename=spec_path)
    linux_ifs = [
        node for node in tree.body
        if isinstance(node, ast.If) and "linux" in ast.unparse(node.test)
    ]
    assert linux_ifs, f"{spec_rel} missing Linux binary exclusion block"
    mod = ast.Module(body=linux_ifs, type_ignores=[])
    analysis = types.SimpleNamespace(binaries=list(sample_binaries))
    fake_sys = types.SimpleNamespace(platform="linux")
    ns = {"sys": fake_sys, "os": os, "a": analysis}
    exec(compile(mod, spec_path, "exec"), ns)
    return analysis.binaries


def test_filter_linux_binaries():
    sample_binaries = [
        ("libglib-2.0.so.0", "/usr/lib/libglib-2.0.so.0", "BINARY"),
        ("libgio-2.0.so.0", "/usr/lib/libgio-2.0.so.0", "BINARY"),
        ("libgobject-2.0.so.0", "/usr/lib/libgobject-2.0.so.0", "BINARY"),
        ("libgmodule-2.0.so.0", "/usr/lib/libgmodule-2.0.so.0", "BINARY"),
        ("libsqlite3.so.0", "/usr/lib/libsqlite3.so.0", "BINARY"),
        ("libcrypto.so.3", "/usr/lib/libcrypto.so.3", "BINARY"),
    ]

    for spec_rel in (
        "packaging/librarian_management.spec",
        "packaging/student_management.spec",
        "packaging/booth_app.spec",
    ):
        filtered = _run_spec_linux_binary_filter(spec_rel, sample_binaries)
        names = [x[0] for x in filtered]
        assert "libsqlite3.so.0" in names, spec_rel
        assert "libcrypto.so.3" in names, spec_rel
        assert "libglib-2.0.so.0" not in names, spec_rel
        assert "libgio-2.0.so.0" not in names, spec_rel
        assert "libgobject-2.0.so.0" not in names, spec_rel
        assert "libgmodule-2.0.so.0" not in names, spec_rel


def test_build_rpm_script_uses_absolute_path():
    script_path = os.path.join(os.path.dirname(__file__), "..", "packaging", "installers", "rpm", "build_rpm.sh")
    with open(script_path, "r", encoding="utf-8") as f:
        content = f.read()

    assert "ABS_DIST_BIN_PATH=" in content
    assert 'cp "$ABS_DIST_BIN_PATH"' in content


def test_dead_files_and_duplicate_docs_removed():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    removed_paths = [
        "application_layer_design.md",
        "database_layer_design.md",
        "design_doc.md",
        "ui_layer_design.md",
        "query_lm_studio.py",
        "seed_sample_students.py",
        "packaging/booth_app_windows.spec",
        "packaging/librarian_management_windows.spec",
        "packaging/student_management_windows.spec",
        "core/library/models.py",
        "core/shared/errors.py",
    ]
    for rel in removed_paths:
        assert not os.path.exists(os.path.join(repo_root, rel)), f"Dead file still exists: {rel}"

    # Canonical files must remain
    for kept in [
        "doc/design_doc.md",
        "wiki/index.md",
        "packaging/librarian_management.spec",
        "packaging/student_management.spec",
        "packaging/booth_app.spec",
        "core/student/models.py",
        "core/shared/result.py",
    ]:
        assert os.path.exists(os.path.join(repo_root, kept)), f"Required file missing: {kept}"


def test_installer_iss_has_per_app_id_and_rpm_sanitizes_hyphen_version():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    iss_path = os.path.join(repo_root, "packaging", "installers", "windows", "installer.iss")
    with open(iss_path, "r", encoding="utf-8") as f:
        iss_content = f.read()
    assert "AppId={{C78DFE32-0941-4E7B-BFA6-92AE8997321F}-{#AppName}" in iss_content

    rpm_path = os.path.join(repo_root, "packaging", "installers", "rpm", "build_rpm.sh")
    with open(rpm_path, "r", encoding="utf-8") as f:
        rpm_content = f.read()
    assert 'RPM_VERSION="${VERSION//-/~}"' in rpm_content
    assert "Version:        $RPM_VERSION" in rpm_content


def test_ci_and_release_workflows_follow_standard_release_pipeline():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    workflows_dir = os.path.join(repo_root, ".github", "workflows")

    assert not os.path.exists(os.path.join(workflows_dir, "build.yml")), "Legacy build.yml must be removed"
    ci_path = os.path.join(workflows_dir, "ci.yml")
    rel_path = os.path.join(workflows_dir, "release.yml")
    assert os.path.exists(ci_path), "test-only ci.yml must exist"
    assert os.path.exists(rel_path), "release.yml missing"

    with open(ci_path, "r", encoding="utf-8") as f:
        ci_yml = f.read()
    assert "action-gh-release" not in ci_yml
    assert "publish-release" not in ci_yml
    assert "contents: write" not in ci_yml

    with open(rel_path, "r", encoding="utf-8") as f:
        rel_yml = f.read()
    assert "- main" in rel_yml
    assert "- 'v*.*.*'" in rel_yml
    assert "workflow_dispatch:" in rel_yml
    assert 'python-version: "3.12"' in rel_yml
    assert "branches:\n      - dev" not in rel_yml
    assert "needs: [test]" in rel_yml
    assert "needs.test.outputs.version" in rel_yml
    assert "needs.test.outputs.tag" in rel_yml
    assert "RELEASE_NOTES.md" in rel_yml
    assert "SHA256SUMS.txt" in rel_yml
    assert "generate_release_notes: true" in rel_yml


def test_setup_files_and_app_version_synchronized():
    from core.shared.version import APP_VERSION, get_version

    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    version_file = os.path.join(repo_root, "VERSION")
    assert os.path.exists(version_file)
    with open(version_file, "r", encoding="utf-8") as f:
        ver = f.read().strip()

    import re
    assert re.match(r"^\d+\.\d+\.\d+", ver)
    assert APP_VERSION == ver
    assert get_version() == ver

    iss_path = os.path.join(repo_root, "packaging", "installers", "windows", "installer.iss")
    with open(iss_path, "r", encoding="utf-8") as f:
        iss_content = f.read()
    assert f'#define AppVersion "{ver}"' in iss_content
    assert "VersionInfoProductVersion={#AppVersion}" in iss_content

    for script_rel in [
        "packaging/installers/deb/build_deb.sh",
        "packaging/installers/rpm/build_rpm.sh",
        "packaging/installers/macos/create_dmg.sh",
    ]:
        with open(os.path.join(repo_root, script_rel), "r", encoding="utf-8") as f:
            script_txt = f.read()
        assert "REPO_VERSION_FILE=" in script_txt
        assert 'DEFAULT_VERSION=$( [ -f "$REPO_VERSION_FILE" ]' in script_txt

    for spec_rel in [
        "packaging/librarian_management.spec",
        "packaging/student_management.spec",
        "packaging/booth_app.spec",
    ]:
        with open(os.path.join(repo_root, spec_rel), "r", encoding="utf-8") as f:
            spec_txt = f.read()
        assert "version=APP_VERSION" in spec_txt
        assert "('../VERSION', '.')" in spec_txt


def test_package_scripts_and_release_checksum_integrity():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    # Test debian pre-release version sanitization
    deb_path = os.path.join(repo_root, "packaging", "installers", "deb", "build_deb.sh")
    with open(deb_path, "r", encoding="utf-8") as f:
        deb_content = f.read()
    assert 'DEB_VERSION="${VERSION//-/~}"' in deb_content
    assert "Version: $DEB_VERSION" in deb_content

    # Test release workflow does not self-include SHA256SUMS.txt
    rel_path = os.path.join(repo_root, ".github", "workflows", "release.yml")
    with open(rel_path, "r", encoding="utf-8") as f:
        rel_yml = f.read()
    assert "sha256sum * > SHA256SUMS.txt" not in rel_yml
    assert "sha256sum * > ../SHA256SUMS.txt" in rel_yml


def _extract_spec_datas_globs(spec_path: str) -> list[str]:
    import ast

    with open(spec_path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=spec_path)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "datas" for t in node.targets
        ):
            list_node = node.value.left if isinstance(node.value, ast.BinOp) else node.value
            if isinstance(list_node, ast.List):
                return [
                    elt.elts[0].value
                    for elt in list_node.elts
                    if isinstance(elt, ast.Tuple)
                    and len(elt.elts) == 2
                    and isinstance(elt.elts[0], ast.Constant)
                    and isinstance(elt.elts[0].value, str)
                ]
    raise AssertionError(f"Could not extract datas list from {spec_path}")


def test_pyinstaller_specs_bundle_all_qml_assets():
    import fnmatch
    from pathlib import Path

    repo_root = Path(__file__).resolve().parent.parent
    specs = {
        "packaging/librarian_management.spec": "apps/librarian_management_app/qml",
        "packaging/student_management.spec": "apps/student_management_app/qml",
        "packaging/booth_app.spec": "apps/booth_app/qml",
    }
    for spec_rel, app_qml_rel in specs.items():
        patterns = [p.removeprefix("../") for p in _extract_spec_datas_globs(str(repo_root / spec_rel))]
        for root_dir in (repo_root / app_qml_rel, repo_root / "apps/common_qml"):
            for asset in root_dir.rglob("*"):
                if asset.is_file() and (asset.suffix in {".qml", ".js"} or asset.name == "qmldir"):
                    rel = asset.relative_to(repo_root).as_posix()
                    assert any(fnmatch.fnmatch(rel, pat) for pat in patterns), (
                        f"{spec_rel} datas misses {rel}"
                    )

