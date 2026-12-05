"""Refresh shared Lingtu skill files from a signed CLI release."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
SKILL = Path(".agents/skills/lingtu-content-inspiration")

# Keep the project entry point, private material rules, and workflow contracts.
# These files require a project review when the CLI export changes them.
PROJECT_FILES = {
    "SKILL.md",
    "references/case-access.md",
    "references/cli-upgrade.md",
    "references/creation.md",
    "references/product-materials.md",
    "references/remake-execution.md",
    "references/remake-planning.md",
    "references/remake-v2.md",
    "scripts/remake_batch.py",
    "scripts/remake_server_batch.py",
    "scripts/remake_v2.py",
    "scripts/remake_workflow.py",
    "scripts/setup_cli.py",
    "scripts/test_remake_v2.py",
}


def command(args, cwd, *, accepted=(0,), input_data=None, timeout=120):
    result = subprocess.run(args, cwd=cwd, input=input_data, capture_output=True, timeout=timeout)
    if result.returncode not in accepted:
        detail = result.stderr.decode(errors="replace").strip()
        raise ValueError(f"{Path(args[0]).name} 执行失败（{result.returncode}）" + (f"\n{detail}" if detail else ""))
    return result.stdout


def skill_files(directory):
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError("技能目录不存在或是符号链接")
    files = {}
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory).as_posix()
        if path.is_symlink():
            raise ValueError(f"技能包含符号链接：{relative}")
        if path.is_dir() or "__pycache__" in path.parts or path.name == ".DS_Store":
            continue
        if path.suffix in {".pyc", ".pyo"}:
            continue
        if not path.is_file() or ".git" in path.relative_to(directory).parts:
            raise ValueError(f"技能包含不支持的路径：{relative}")
        files[relative] = path
    return files


def export_skill(root, temporary, cli):
    if cli is None:
        # Install only into the temporary directory and export from that verified binary.
        response = command([
            sys.executable, str(root / SKILL / "scripts/setup_cli.py"),
            "--directory", str(temporary / "bin"), "--json",
        ], root)
        installation = json.loads(response)
        if installation.get("ok") is not True:
            raise ValueError("临时 CLI 未安装成功")
        cli = installation["cli"]
    exported = temporary / "exported"
    command([cli, "skills", "export", "--directory", str(exported), "--json"], root)
    return exported / SKILL.name


def upgrade(root, temporary, cli, dry_run):
    local = skill_files(root / SKILL)
    upstream = skill_files(export_skill(root, temporary, cli))
    if "SKILL.md" not in upstream or "SKILL.md" not in local:
        raise ValueError("缺少灵途图文复刻技能入口 SKILL.md")

    before, after = temporary / "before", temporary / "after"
    before.mkdir()
    after.mkdir()
    changed = []
    review = []
    for relative, source in upstream.items():
        existing = local.get(relative)
        if existing is not None and existing.read_bytes() == source.read_bytes():
            continue
        if relative in PROJECT_FILES:
            review.append(relative)
            continue
        if source.suffix == ".py":
            compile(source.read_bytes(), relative, "exec")
        if existing is not None:
            (before / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(existing, before / relative)
        (after / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, after / relative)
        changed.append(relative)

    for relative in review:
        print(f"保留项目版本，需人工合入 {relative}")
    if not changed:
        print("可自动同步的文件已是当前发布版。")
        return

    status = command([
        "git", "-c", "core.quotePath=false", "--literal-pathspecs", "status", "--porcelain", "--untracked-files=all",
        "--ignored=matching", "--", *(str(SKILL / relative) for relative in changed),
    ], root)
    if status:
        raise ValueError("待同步文件含本地改动，请先核对再运行：\n" + status.decode(errors="replace").strip())

    patch = command([
        "git", "diff", "--no-index", "--binary", "--no-color", "--no-ext-diff", "--no-textconv",
        "--src-prefix=a/", "--dst-prefix=b/", "--", "before", "after",
    ], temporary, accepted=(0, 1))
    apply = ["git", "apply", "-p2", f"--directory={SKILL.as_posix()}", "--whitespace=nowarn"]
    command([*apply, "--check"], root, input_data=patch)
    if not dry_run:
        command(apply, root, input_data=patch)
    for relative in changed:
        print(f"{'将同步' if dry_run else '已同步'} {relative}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="预览文件变更")
    parser.add_argument("--cli", type=Path, help="从指定的已有 CLI 导出")
    args = parser.parse_args()
    try:
        with TemporaryDirectory(prefix="lingtu-project-skill-") as temporary:
            upgrade(ROOT, Path(temporary), args.cli.expanduser().resolve() if args.cli else None, args.dry_run)
    except (OSError, ValueError, KeyError, SyntaxError, subprocess.SubprocessError) as error:
        parser.exit(1, f"项目内技能升级失败：{error}\n")


if __name__ == "__main__":
    main()
