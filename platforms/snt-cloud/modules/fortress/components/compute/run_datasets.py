"""
The script of the Glue jobs: runs the datasets of one source of a vault with the app's `run_datasets`.

Glue puts the app on the path (`--extra-py-files`); the job reads `system.yaml` from S3 itself (`--system`,
the role can read it), so it does not depend on where Glue would put a file. The default arguments of the
job say what to run; a `--payload` JSON, which the app's own Glue compute sends, wins over them.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def _parse(argv: list[str]) -> argparse.Namespace:
    _parser = argparse.ArgumentParser(allow_abbrev=False)
    _parser.add_argument("--system")
    _parser.add_argument("--vault")
    _parser.add_argument("--source")
    _parser.add_argument("--datasets")
    _parser.add_argument("--payload")

    # Glue adds arguments of its own (`--JOB_NAME`, `--extra-py-files`, ...)
    _args, _ = _parser.parse_known_args(argv)
    return _args


def download_system(uri: str) -> Path:
    """Download the `s3://bucket/key` of the system setting to a temporary file."""
    import boto3

    _url = urlparse(uri)
    if _url.scheme != "s3" or not _url.netloc or not _url.path.strip("/"):
        raise ValueError(f"`--system` must be an s3://bucket/key URI, got '{uri}'")
    _path: Path = Path(tempfile.mkdtemp()) / "system.yaml"
    boto3.client("s3").download_file(_url.netloc, _url.path.lstrip("/"), str(_path))
    return _path


def build_payload(argv: list[str]) -> dict[str, Any]:
    _args = _parse(argv)
    _payload: dict[str, Any] = {}
    for _key in ("vault", "source", "datasets"):
        _value: str | None = getattr(_args, _key)
        if _value:
            _payload[_key] = _value
    if _args.payload:
        _payload.update(json.loads(_args.payload))
    return _payload


def main(
    argv: list[str] | None = None,
) -> dict[str, Any]:
    _argv: list[str] = sys.argv[1:] if argv is None else argv
    _payload: dict[str, Any] = build_payload(_argv)

    _system: str | None = _parse(_argv).system
    if not _system:
        raise ValueError("the job needs `--system`, the s3:// URI of its system.yaml")
    # Always the file of the job, so a payload cannot point the job at another setting
    os.environ["FORTRESS_SYSTEM_SETTING"] = str(download_system(_system))

    from app.entrypoint import run_datasets

    _result: dict[str, Any] = run_datasets.handler(_payload)
    print(json.dumps(_result, default=str))
    return _result


if __name__ == "__main__":
    main()
