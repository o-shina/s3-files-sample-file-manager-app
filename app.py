import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from flask import (
    Flask,
    Response,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from werkzeug.exceptions import RequestEntityTooLarge


DEFAULT_STORAGE_ROOT = "/mnt/s3files"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_TEXT_PREVIEW_BYTES = 1 * 1024 * 1024
TEXT_EXTENSIONS = {".txt", ".md", ".json", ".csv", ".log", ".yaml", ".yml", ".ini"}
SAFE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._ -]+$")


app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-only-secret-key")
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES


class StorageError(Exception):
    pass


def storage_root() -> Path:
    return Path(os.environ.get("STORAGE_ROOT", DEFAULT_STORAGE_ROOT)).expanduser().resolve()


def storage_status() -> dict:
    root = storage_root()
    if not root.exists():
        return {"ok": False, "message": f"STORAGE_ROOT does not exist: {root}"}
    if not root.is_dir():
        return {"ok": False, "message": f"STORAGE_ROOT is not a directory: {root}"}
    if not os.access(root, os.W_OK):
        return {"ok": False, "message": f"STORAGE_ROOT is not writable: {root}"}
    return {"ok": True, "message": ""}


def validate_name(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise StorageError("Name is required.")
    if name in {".", ".."}:
        raise StorageError("Name cannot be . or ...")
    if "/" in name or "\\" in name:
        raise StorageError("Name must not contain path separators.")
    if not SAFE_NAME_PATTERN.fullmatch(name):
        raise StorageError("Name can contain only letters, numbers, spaces, dot, underscore, and hyphen.")
    return name


def safe_path(subpath: str = "") -> Path:
    root = storage_root()
    if subpath is None:
        subpath = ""
    candidate = Path(str(subpath))
    if candidate.is_absolute():
        raise StorageError("Absolute paths are not allowed.")
    resolved = (root / candidate).resolve()
    if resolved != root and root not in resolved.parents:
        raise StorageError("Path traversal outside STORAGE_ROOT is not allowed.")
    return resolved


def relative_path(path: Path) -> str:
    rel = path.resolve().relative_to(storage_root())
    return "" if str(rel) == "." else rel.as_posix()


def browse_url(subpath: str) -> str:
    return url_for("index") if not subpath else url_for("browse", subpath=subpath)


def breadcrumbs(current_rel: str) -> list[dict]:
    crumbs = [{"name": "/", "url": url_for("index")}]
    parts = [p for p in current_rel.split("/") if p]
    acc = []
    for part in parts:
        acc.append(part)
        crumbs.append({"name": part, "url": url_for("browse", subpath="/".join(acc))})
    return crumbs


def is_text_file(path: Path) -> bool:
    return path.suffix.lower() in TEXT_EXTENSIONS


def directory_entries(directory: Path) -> list[dict]:
    entries = []
    for item in sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        stat = item.stat()
        rel = relative_path(item)
        entries.append(
            {
                "name": item.name,
                "relpath": rel,
                "kind": "directory" if item.is_dir() else "file",
                "size": "" if item.is_dir() else stat.st_size,
                "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "is_text": item.is_file() and is_text_file(item),
            }
        )
    return entries


def render_storage_error(message: str, status_code: int = 400) -> tuple[str, int]:
    return (
        render_template(
            "error.html",
            title="Storage error",
            storage_root=storage_root(),
            status=storage_status(),
            message=message,
        ),
        status_code,
    )


def render_file_operation_error(operation: str, path: Path, error: OSError) -> tuple[str, int]:
    return render_storage_error(
        f"{operation} failed for {relative_path(path)}. "
        f"Check POSIX owner and permissions on the mounted file. Detail: {error}",
        403 if isinstance(error, PermissionError) else 500,
    )


@app.context_processor
def inject_globals():
    return {
        "storage_root": storage_root(),
        "storage_status": storage_status(),
        "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
        "max_text_preview_mb": MAX_TEXT_PREVIEW_BYTES // (1024 * 1024),
        "browse_url": browse_url,
    }


@app.errorhandler(RequestEntityTooLarge)
def handle_too_large(error):
    return render_storage_error(f"Upload limit is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.", 413)


@app.get("/")
def index():
    return browse("")


@app.get("/browse/<path:subpath>")
def browse(subpath: str):
    status = storage_status()
    if not status["ok"]:
        return render_storage_error(status["message"], 503)
    try:
        directory = safe_path(subpath)
        if not directory.is_dir():
            return render_storage_error("The requested path is not a directory.", 404)
        current_rel = relative_path(directory)
        return render_template(
            "index.html",
            current_rel=current_rel,
            breadcrumbs=breadcrumbs(current_rel),
            entries=directory_entries(directory),
        )
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


@app.post("/upload")
def upload():
    try:
        current_dir = safe_path(request.form.get("current_path", ""))
        if not current_dir.is_dir():
            raise StorageError("Upload target is not a directory.")
        uploaded = request.files.get("file")
        if not uploaded or not uploaded.filename:
            raise StorageError("Choose a file to upload.")
        filename = validate_name(Path(uploaded.filename).name)
        target = safe_path(f"{relative_path(current_dir)}/{filename}" if relative_path(current_dir) else filename)
        with target.open("wb") as f:
            shutil.copyfileobj(uploaded.stream, f)
        flash(f"Uploaded {filename}.")
        return redirect(browse_url(relative_path(current_dir)))
    except OSError as exc:
        return render_file_operation_error("Upload", target, exc)
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


@app.post("/mkdir")
def mkdir():
    try:
        current_dir = safe_path(request.form.get("current_path", ""))
        dirname = validate_name(request.form.get("dirname", ""))
        target = current_dir / dirname
        safe_path(relative_path(target))
        target.mkdir(exist_ok=False)
        flash(f"Created directory {dirname}.")
        return redirect(browse_url(relative_path(current_dir)))
    except FileExistsError:
        return render_storage_error("A file or directory with that name already exists.", 409)
    except OSError as exc:
        return render_file_operation_error("Create directory", target, exc)
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


@app.post("/create-file")
def create_file():
    try:
        current_dir = safe_path(request.form.get("current_path", ""))
        filename = validate_name(request.form.get("filename", ""))
        body = request.form.get("body", "")
        target = current_dir / filename
        safe_path(relative_path(target))
        target.write_text(body, encoding="utf-8")
        flash(f"Created text file {filename}.")
        return redirect(url_for("view_file", subpath=relative_path(target)))
    except OSError as exc:
        return render_file_operation_error("Create file", target, exc)
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


@app.get("/view/<path:subpath>")
def view_file(subpath: str):
    try:
        path = safe_path(subpath)
        if not path.is_file():
            return render_storage_error("The requested path is not a file.", 404)
        if not is_text_file(path):
            return render_storage_error("This file extension is not configured for browser text viewing.", 415)
        too_large = path.stat().st_size > MAX_TEXT_PREVIEW_BYTES
        content = "" if too_large else path.read_text(encoding="utf-8", errors="replace")
        rel = relative_path(path)
        return render_template(
            "view_file.html",
            file_name=path.name,
            file_rel=rel,
            parent_rel=relative_path(path.parent),
            breadcrumbs=breadcrumbs(relative_path(path.parent)),
            content=content,
            too_large=too_large,
        )
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


@app.post("/edit/<path:subpath>")
def edit_file(subpath: str):
    try:
        path = safe_path(subpath)
        if not path.is_file():
            return render_storage_error("The requested path is not a file.", 404)
        if not is_text_file(path):
            return render_storage_error("This file extension is not editable in the browser.", 415)
        path.write_text(request.form.get("body", ""), encoding="utf-8")
        flash(f"Saved {path.name}.")
        return redirect(url_for("view_file", subpath=relative_path(path)))
    except OSError as exc:
        return render_file_operation_error("Save", path, exc)
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


@app.post("/rename")
def rename():
    try:
        source = safe_path(request.form.get("source_path", ""))
        new_name = validate_name(request.form.get("new_name", ""))
        if not source.exists():
            return render_storage_error("The source path does not exist.", 404)
        target = source.with_name(new_name)
        safe_path(relative_path(target))
        if target.exists():
            return render_storage_error("A file or directory with the new name already exists.", 409)
        source.rename(target)
        flash("Renamed by filesystem rename, without S3 API calls.")
        return redirect(browse_url(relative_path(target if target.is_dir() else target.parent)))
    except FileExistsError:
        return render_storage_error("A file or directory with the new name already exists.", 409)
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


@app.get("/download/<path:subpath>")
def download(subpath: str):
    try:
        path = safe_path(subpath)
        if not path.is_file():
            return render_storage_error("The requested path is not a file.", 404)
        return send_file(path, as_attachment=True, download_name=path.name)
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


@app.get("/confirm-delete/<path:subpath>")
def confirm_delete(subpath: str):
    try:
        path = safe_path(subpath)
        if not path.exists():
            return render_storage_error("The requested path does not exist.", 404)
        return render_template(
            "confirm_delete.html",
            target_name=path.name,
            target_rel=relative_path(path),
            parent_rel=relative_path(path.parent),
            kind="directory" if path.is_dir() else "file",
        )
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


@app.post("/delete")
def delete():
    try:
        path = safe_path(request.form.get("target_path", ""))
        parent_rel = relative_path(path.parent)
        if not path.exists():
            return render_storage_error("The requested path does not exist.", 404)
        if path.is_dir():
            path.rmdir()
        else:
            path.unlink()
        flash(f"Deleted {path.name}.")
        return redirect(browse_url(parent_rel))
    except OSError as exc:
        return render_storage_error(f"Delete failed. Directories must be empty. Detail: {exc}", 409)
    except StorageError as exc:
        return render_storage_error(str(exc), 400)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="0.0.0.0", port=port, debug=False)
