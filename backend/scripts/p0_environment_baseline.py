#!/usr/bin/env python3
"""Read-only comparison of the checkout, miniapp artifact and running Docker stacks."""

import argparse
import hashlib
import inspect
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
MINIAPP = ROOT / "apps" / "miniapp"
MANIFEST = "release-baseline.json"
PACKAGE_LIMIT = 2_000_000
ARTIFACT_METADATA = {MANIFEST, "project.private.config.json", ".DS_Store"}
SERVICES = {
    "wechat-shop-real": ("api", "sync", "alerts", "expiry"),
    "wechat-shop-preprod": ("api", "sync", "alerts"),
    "storefront-review": ("api",),
    "p0-11-preview": ("api", "sync", "alerts"),
    "p0-11-0054": ("api", "sync", "alerts"),
}
DEFAULT_ENVIRONMENTS = ("wechat-shop-real", "wechat-shop-preprod", "storefront-review")


def fingerprint(root, files):
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def backend_fingerprint(root):
    return fingerprint(root, [
        root / "alembic.ini", root / "requirements.txt",
        *root.glob("app/**/*.py"), *root.glob("alembic/**/*.py"),
    ])


def miniapp_source():
    return fingerprint(MINIAPP, [
        MINIAPP / "package.json", MINIAPP / "package-lock.json", MINIAPP / "vite.config.ts",
        *(path for path in (MINIAPP / "src").rglob("*") if path.is_file() and not path.name.startswith(".")),
    ])


def artifact_files(path):
    return (item for item in path.rglob("*") if item.is_file() and item.name not in ARTIFACT_METADATA)


def miniapp_artifact(path):
    for name in ("app.json", "project.config.json"):
        if not (path / name).is_file():
            raise ValueError(f"小程序产物缺少 {name}")
    return fingerprint(path, artifact_files(path))


def miniapp_package_sizes(path):
    app = json.loads((path / "app.json").read_text(encoding="utf-8"))
    roots = [Path(package["root"]) for package in app.get("subPackages", [])]
    sizes = {"主包": 0, **{root.as_posix(): 0 for root in roots}}
    for item in artifact_files(path):
        relative = item.relative_to(path)
        package_name = next((root.as_posix() for root in roots if relative.is_relative_to(root)), "主包")
        sizes[package_name] += item.stat().st_size
    oversized = [f"{name}（{size:,} 字节）" for name, size in sizes.items() if size > PACKAGE_LIMIT]
    if oversized:
        raise ValueError(f"小程序单包超过 {PACKAGE_LIMIT:,} 字节的发布预算：{'、'.join(oversized)}")
    return sizes


MIGRATION_HEADS = """
from alembic.config import Config
from alembic.script import ScriptDirectory
heads = sorted(ScriptDirectory.from_config(Config('alembic.ini')).get_heads())
"""
RUNTIME_INFO = (
    "import hashlib, json, os, sys\nfrom pathlib import Path\n"
    + inspect.getsource(fingerprint) + "\n" + inspect.getsource(backend_fingerprint)
    + MIGRATION_HEADS
    + """
data = {"release": os.getenv("XIANLINJI_PREPROD_RELEASE"), "migration_heads": heads,
        "backend_sha256": backend_fingerprint(Path.cwd())}
if sys.argv[1] == "api":
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError
    from app.db.session import SessionLocal
    try:
        with SessionLocal() as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            data["database_heads"] = sorted(db.scalars(text("SELECT version_num FROM alembic_version")).all())
    except SQLAlchemyError:
        data["database_heads"] = None
print(json.dumps(data))
"""
)


def run(args, *, cwd=ROOT):
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=15)
    if result.returncode:
        raise RuntimeError(f"{args[0]} 检查失败（退出码 {result.returncode}）")
    return result.stdout.strip()


def workspace_baseline():
    python = BACKEND / ".venv" / "bin" / "python"
    return {
        "git_commit": run(["git", "rev-parse", "HEAD"]),
        "worktree_dirty": bool(run(["git", "status", "--porcelain"])),
        "backend_sha256": backend_fingerprint(BACKEND),
        "migration_heads": json.loads(run(
            [str(python if python.is_file() else sys.executable), "-c", MIGRATION_HEADS + "\nimport json; print(json.dumps(heads))"],
            cwd=BACKEND,
        )),
    }


def record_miniapp(path, api_origin):
    if not api_origin or not any(api_origin.encode() in js.read_bytes() for js in path.rglob("*.js")):
        raise ValueError("编译产物中找不到指定的 API 入口")
    data = {
        **workspace_baseline(),
        "source_sha256": miniapp_source(),
        "artifact_sha256": miniapp_artifact(path),
        "api_origin": api_origin,
        "package_bytes": miniapp_package_sizes(path),
    }
    (path / MANIFEST).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data


def check_miniapp(path, findings):
    data = {"directory": str(path)}
    try:
        data["artifact_sha256"] = miniapp_artifact(path)
        data["package_bytes"] = miniapp_package_sizes(path)
        manifest = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
        if not all(isinstance(manifest.get(key), str) for key in
                   ("git_commit", "source_sha256", "artifact_sha256", "api_origin")):
            raise ValueError("小程序来源清单缺少版本字段")
        data["manifest"] = manifest
        if manifest["artifact_sha256"] != data["artifact_sha256"]:
            findings.append("小程序产物与来源清单不一致")
        if manifest["source_sha256"] != miniapp_source():
            findings.append("小程序产物与当前小程序源码不一致")
        if manifest.get("package_bytes") != data["package_bytes"]:
            findings.append("小程序来源清单与实际包体大小不一致")
    except FileNotFoundError:
        findings.append("小程序产物缺少可核对的编译来源清单")
    except (ValueError, OSError, AttributeError, KeyError) as exc:
        findings.append(f"小程序产物无法核对：{exc}")
    return data


def check_environment(name, workspace, findings):
    report = {}
    listing = run(["docker", "ps", "--filter", f"label=com.docker.compose.project=xianlinji-{name}",
                   "--format", '{{.Label "com.docker.compose.service"}}\t{{.Names}}\t{{.Image}}'])
    containers = {}
    for row in listing.splitlines():
        service, container, image = row.split("\t")
        containers.setdefault(service, []).append((container, image))
    for service in SERVICES[name]:
        label = f"{name}/{service}"
        matches = containers.get(service, [])
        if len(matches) != 1:
            findings.append(f"{label} 运行容器数为 {len(matches)}，无法确认版本")
            continue
        container, image = matches[0]
        try:
            image_id = run(["docker", "inspect", "--type", "container", "--format", "{{.Image}}", container])
            data = json.loads(run(["docker", "exec", container, "python", "-c", RUNTIME_INFO, service]))
        except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            findings.append(f"{label} 无法读取运行版本（{type(exc).__name__}）")
            continue
        report[service] = {"container": container, "image": image, "image_id": image_id, **data}
        if data["backend_sha256"] != workspace["backend_sha256"]:
            findings.append(f"{label} 镜像源码与工作区版本不同")
        if data["migration_heads"] != workspace["migration_heads"]:
            findings.append(f"{label} 镜像迁移头 {data['migration_heads']} 与工作区 {workspace['migration_heads']} 不同")
        if service == "api":
            database = data["database_heads"]
            if database is None:
                findings.append(f"{label} 无法通过只读查询读取数据库迁移头")
            else:
                if database != data["migration_heads"]:
                    findings.append(f"{label} 数据库迁移头 {database} 与 API 镜像 {data['migration_heads']} 不同")
                if database != workspace["migration_heads"]:
                    findings.append(f"{label} 数据库迁移头 {database} 与工作区 {workspace['migration_heads']} 不同")
        if service != "api" and "api" in report and image_id != report["api"]["image_id"]:
            findings.append(f"{label} 后台任务与 API 使用了不同镜像")
    return report


def check(args):
    workspace = workspace_baseline()
    findings = []
    environments = {
        name: check_environment(name, workspace, findings)
        for name in dict.fromkeys(args.environment or DEFAULT_ENVIRONMENTS)
    }
    miniapp = check_miniapp(args.miniapp.resolve(), findings)
    if manifest := miniapp.get("manifest"):
        if manifest.get("backend_sha256") != workspace["backend_sha256"]:
            findings.append("小程序来源清单与当前后端源码不一致")
        if manifest.get("migration_heads") != workspace["migration_heads"]:
            findings.append("小程序来源清单与当前迁移头不一致")
    print(json.dumps({
        "status": "drift" if findings else "matched",
        "workspace": workspace, "environments": environments, "miniapp": miniapp, "findings": findings,
    }, ensure_ascii=False, indent=2))
    return int(bool(findings))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    compare = commands.add_parser("check")
    compare.add_argument("--environment", choices=SERVICES, action="append")
    compare.add_argument("--miniapp", type=Path, default=MINIAPP / "dist/dev/mp-weixin")
    record = commands.add_parser("record-miniapp")
    record.add_argument("directory", type=Path)
    record.add_argument("--api-origin", required=True)
    package = commands.add_parser("check-package")
    package.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "check":
            return check(args)
        if args.command == "check-package":
            sizes = miniapp_package_sizes(args.directory.resolve())
        else:
            sizes = record_miniapp(args.directory.resolve(), args.api_origin)["package_bytes"]
        print(json.dumps({"limit_bytes": PACKAGE_LIMIT, "package_bytes": sizes}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"无法完成版本检查：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
