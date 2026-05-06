# S3 Files File Manager

Repository name: `s3-files-sample-file-manager-app`

This is a small Flask sample app for an AWS verification article. It shows that an application on EC2 can read and write Amazon S3 Files through normal filesystem operations under a mounted directory such as `/mnt/s3files`.

The app intentionally does not use AWS SDK, boto3, or the S3 API. The implementation uses Python filesystem operations such as `Path.iterdir()`, `Path.write_text()`, `Path.rename()`, `Path.unlink()`, and `Path.rmdir()`.

Do not expose this app to the internet. It is a verification app without authentication.

## Purpose

Use this app after Amazon S3 Files has been mounted on an EC2 instance. The browser talks to a Flask app on EC2, and the Flask app operates files below `STORAGE_ROOT` as normal directories and files.

Default storage root:

```bash
/mnt/s3files
```

Override it with:

```bash
export STORAGE_ROOT=/path/to/storage
```

At startup and on each page load, the app checks that `STORAGE_ROOT` exists, is a directory, and is writable. If not, it renders a clear browser error instead of crashing.

## Prerequisites

- Amazon Linux 2023 EC2 instance
- S3 Files mounted at `/mnt/s3files`
- EC2 IAM role, Security Group, VPC, mount target, and S3 bucket already configured separately
- Python 3
- No S3 API usage from this app
- No boto3 or AWS SDK dependency

## Local Development

```bash
cd s3-files-sample-file-manager-app
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
mkdir -p local-storage
STORAGE_ROOT=./local-storage flask run --host 0.0.0.0 --port 8000
```

Or:

```bash
./scripts/run_dev.sh
```

Open:

```text
http://localhost:8000
```

## EC2 Setup on Amazon Linux 2023

Copy or clone this repository to the EC2 instance. The examples below use `/opt/s3-files-sample-file-manager-app`.

```bash
sudo mkdir -p /opt/s3-files-sample-file-manager-app
sudo chown ec2-user:ec2-user /opt/s3-files-sample-file-manager-app
cd /opt/s3-files-sample-file-manager-app
# copy the repository files here, or git clone into this directory
```

Install packages and Python dependencies:

```bash
sudo dnf update -y
sudo dnf install -y python3 python3-pip python3-devel
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Confirm that S3 Files is mounted and writable:

```bash
ls -la /mnt/s3files
touch /mnt/s3files/write-check.txt
rm /mnt/s3files/write-check.txt
```

Start once for a manual check:

```bash
STORAGE_ROOT=/mnt/s3files PORT=8000 .venv/bin/gunicorn --bind 0.0.0.0:8000 app:app
```

Open from a browser:

```text
http://<EC2_PUBLIC_IP_OR_PRIVATE_DNS>:8000
```

For public access testing, allow TCP 8000 from your own IP only. This sample should not be opened broadly to the internet.

## systemd

Service file path in this repository:

```text
systemd/s3-files-file-manager.service
```

Install it:

```bash
sudo cp systemd/s3-files-file-manager.service /etc/systemd/system/s3-files-file-manager.service
sudo systemctl daemon-reload
sudo systemctl enable s3-files-file-manager.service
sudo systemctl start s3-files-file-manager.service
sudo systemctl status s3-files-file-manager.service
```

View logs:

```bash
journalctl -u s3-files-file-manager.service -f
```

The service listens on port `8000` by default and uses:

```text
STORAGE_ROOT=/mnt/s3files
```

Edit `/etc/systemd/system/s3-files-file-manager.service` if your mount path, service user, or install directory is different.

## Verification Scenario

1. Open the app in a browser.
2. Create a `demo` directory.
3. Open `demo`.
4. Create `hello.txt` with text such as `hello from s3 files`.
5. Edit the file content in the browser.
6. Rename the file to `hello-renamed.txt`.
7. Download the file.
8. Open the S3 console and confirm that the same object is visible in the backing bucket.
9. Add a file from the S3 console, then refresh the app and confirm it appears.
10. Delete the file from the app.

## Article Observation Points

- The app does not use the S3 API.
- From the app, S3 Files appears as ordinary directories and files.
- File creation, editing, rename, and delete are implemented as normal filesystem operations.
- The data can also be confirmed in the S3 console.
- Unlike a traditional S3 app, this code does not directly call `put_object`, `get_object`, `copy_object`, or `delete_object`.
- For production use, separately evaluate performance, consistency, permissions, audit logging, error handling, concurrent edits, authentication, and authorization.

## Features

- Browse files and directories below `STORAGE_ROOT`
- Breadcrumb navigation without allowing escape from `STORAGE_ROOT`
- Create directories
- Upload files, with a default 20 MB limit
- Create text files
- View and edit `.txt`, `.md`, `.json`, `.csv`, `.log`, `.yaml`, `.yml`, and `.ini` files
- Avoid browser display for text files larger than 1 MB
- Rename files and directories with filesystem rename
- Delete files with unlink
- Delete empty directories with rmdir
- Download files

## Security Notes

This is still a verification app. It has basic safeguards, but it is not a production file manager.

Implemented safeguards:

- Path traversal prevention
- Absolute path rejection
- Storage access restricted to `STORAGE_ROOT`
- Dangerous file names rejected
- Upload size limit
- Flask debug mode disabled in production entrypoint and systemd
- No hardcoded AWS credentials, account IDs, or regions
- Uploaded files are never executed by the app
- Jinja2 HTML escaping is used for rendered values

## POSIX Permissions

S3 Files exposes S3 data as a POSIX-style file system. Objects created directly in S3 may appear on EC2 with default owner and permission metadata such as `root:root` and `0644`. If the Flask service runs as `ec2-user`, it can read such files but may not be able to edit them.

If editing fails with permission denied, adjust the file or directory permissions through the mounted file system, or use an S3 Files access point that enforces the UID/GID expected by the application.

Not implemented:

- Authentication
- Authorization
- Malware scanning
- Recursive directory delete
- Concurrent edit conflict detection

## Tests

Run:

```bash
pytest
```

The tests cover path traversal, absolute path rejection, normal relative path resolution, and dangerous file name rejection.
