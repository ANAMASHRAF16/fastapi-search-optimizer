"""
Build a Lambda deployment zip.

Bundles the FastAPI app + dependencies into lambda/lambda_package.zip
that you upload via the Lambda Console.

Usage (from the project root):
    python lambda/build.py

The asyncpg wheel ships C extensions, so we must install for the same
platform/Python version Lambda uses. We invoke pip with explicit
--platform and --python-version so wheels match Lambda's environment.

Requires pip >= 22.0.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
LAMBDA_DIR = ROOT / "lambda"
BUILD_DIR = LAMBDA_DIR / "build"
ZIP_PATH = LAMBDA_DIR / "lambda_package.zip"

LAMBDA_RUNTIME_PY = "3.11"
LAMBDA_PLATFORM = "manylinux2014_x86_64"

DEPENDENCIES = [
    "fastapi==0.115.0",
    "mangum==0.17.0",
    "asyncpg==0.29.0",
    "python-dotenv==1.0.1",
]


def main():
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    BUILD_DIR.mkdir(parents=True)
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()

    print(f"Installing dependencies to {BUILD_DIR}...")
    subprocess.check_call([
        sys.executable, "-m", "pip", "install",
        "--platform", LAMBDA_PLATFORM,
        "--python-version", LAMBDA_RUNTIME_PY,
        "--only-binary=:all:",
        "--implementation", "cp",
        "--target", str(BUILD_DIR),
        "--upgrade",
        *DEPENDENCIES,
    ])

    print("Copying application code...")
    shutil.copy(LAMBDA_DIR / "handler.py", BUILD_DIR / "handler.py")
    src_dst = BUILD_DIR / "src"
    src_dst.mkdir(exist_ok=True)
    (src_dst / "__init__.py").write_text("")
    shutil.copy(ROOT / "src" / "main_fixed.py", src_dst / "main_fixed.py")

    print(f"Zipping {BUILD_DIR} -> {ZIP_PATH}...")
    shutil.make_archive(str(ZIP_PATH).replace(".zip", ""), "zip", root_dir=BUILD_DIR)

    size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(f"\nDone. {ZIP_PATH} ({size_mb:.1f} MB)")
    print("Upload this zip in the Lambda Console under Code > Upload from > .zip file.")


if __name__ == "__main__":
    main()
