import os

import pytest

from app import StorageError, safe_path, validate_name


@pytest.fixture()
def storage_root(tmp_path, monkeypatch):
    root = tmp_path / "storage"
    root.mkdir()
    monkeypatch.setenv("STORAGE_ROOT", str(root))
    return root.resolve()


def test_rejects_parent_directory_traversal(storage_root):
    with pytest.raises(StorageError):
        safe_path("../outside.txt")


def test_rejects_nested_parent_directory_traversal(storage_root):
    with pytest.raises(StorageError):
        safe_path("demo/../../outside.txt")


def test_rejects_absolute_path(storage_root):
    with pytest.raises(StorageError):
        safe_path("/etc/passwd")


def test_allows_normal_relative_path(storage_root):
    assert safe_path("demo/hello.txt") == storage_root / "demo" / "hello.txt"


@pytest.mark.parametrize(
    "name",
    [
        "../evil.txt",
        "/tmp/evil.txt",
        "nested/evil.txt",
        "semi;colon.txt",
        "pipe|name.txt",
        "",
    ],
)
def test_rejects_dangerous_file_names(storage_root, name):
    with pytest.raises(StorageError):
        validate_name(name)


def test_allows_simple_file_names(storage_root):
    assert validate_name("hello-renamed.txt") == "hello-renamed.txt"
    assert validate_name("demo folder_01.md") == "demo folder_01.md"
