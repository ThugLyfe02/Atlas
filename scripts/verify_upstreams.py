"""Verify pinned gitlinks and populated working trees without running upstream code."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "vendor/infinitary-apps": ("2a5ca49550e1c21d686de67065d122880bc5edd8", "MIT"),
    "vendor/rakazo": ("1f917c190681dc821b85b8300538c7d80ee50f06", "Apache-2.0"),
}

def git(*args, cwd=ROOT):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()

def verify():
    receipts = []
    for path, (pin, license_id) in PINS.items():
        entry = git("ls-tree", "HEAD", "--", path)
        if entry != f"160000 commit {pin}\t{path}":
            raise RuntimeError(f"unexpected gitlink: {path}")
        checkout = ROOT / path
        if not (checkout / ".git").exists():
            raise RuntimeError(f"submodule not initialized: {path}")
        if git("rev-parse", "HEAD", cwd=checkout) != pin:
            raise RuntimeError(f"checkout revision mismatch: {path}")
        if git("status", "--porcelain", "--untracked-files=no", cwd=checkout):
            raise RuntimeError(f"modified tracked files: {path}")
        package = json.loads((checkout / "package.json").read_text())
        if package.get("license") != license_id:
            raise RuntimeError(f"license mismatch: {path}")
        if not (checkout / "LICENSE").is_file():
            raise RuntimeError(f"license file absent: {path}")
        receipts.append({"path": path, "commit": pin, "license": license_id,
                         "package_manager": package.get("packageManager"),
                         "runtime_verified": False})
    return receipts

if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
