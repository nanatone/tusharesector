"""Cross-PC one-click launcher: sync latest A-share closing dashboard, open HTML, optionally push to GitHub."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import webbrowser

try:
    from scripts import update
except ImportError:
    import update

ROOT = Path(__file__).resolve().parents[1]
RELEASE_FILES = (
    "site/data/snapshot.json",
    "site/data/daily_report.xlsx",
    "site/data/latest.json",
    "site/data/offline.js",
    "history/review_history.json.gz",
)


def _run_git(args: list[str], root: Path = ROOT, timeout: int = 30) -> subprocess.CompletedProcess[str] | None:
    if not shutil.which("git") or not (root / ".git").exists():
        return None
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def sync_from_remote_if_clean(root: Path = ROOT) -> bool:
    """Fast-forward from origin/main when working tree is clean so we reuse cloud updates in ~1s."""
    status = _run_git(["status", "--porcelain"], root=root, timeout=10)
    if not status or status.returncode != 0 or status.stdout.strip():
        return False
    fetched = _run_git(["fetch", "origin", "main"], root=root, timeout=20)
    if not fetched or fetched.returncode != 0:
        return False
    behind = _run_git(["rev-list", "--count", "HEAD..origin/main"], root=root, timeout=10)
    ahead = _run_git(["rev-list", "--count", "origin/main..HEAD"], root=root, timeout=10)
    if (
        behind and behind.returncode == 0 and behind.stdout.strip().isdigit() and int(behind.stdout.strip()) > 0
        and ahead and ahead.returncode == 0 and ahead.stdout.strip() == "0"
    ):
        merged = _run_git(["merge", "--ff-only", "origin/main"], root=root, timeout=20)
        if merged and merged.returncode == 0:
            print("[同步] 已从 GitHub 拉取云端最新快照（免重复抓取）", flush=True)
            return True
    return False


def ensure_token(root: Path = ROOT, *, interactive: bool = True) -> bool:
    """Ensure TUSHARE_TOKEN is available from env or gitignored .env; optionally prompt once on a new PC."""
    if update.load_tushare_token(root):
        return True
    if not interactive or not sys.stdin.isatty():
        print("[提示] 未检测到 TUSHARE_TOKEN（可配置环境变量或在根目录 .env 中写入），将仅打开现有快照。", flush=True)
        return False
    print("", flush=True)
    print("首次在这台电脑运行，未检测到 TUSHARE_TOKEN。", flush=True)
    print("可将 Token 写入本目录 .env（已被 .gitignore 屏蔽，绝不上传 GitHub，且随你的私人 Google Drive 跨电脑同步）。", flush=True)
    entered = input("请输入 TUSHARE_TOKEN（直接回车跳过本次取数、直接打开现有看板）：").strip()
    if not entered:
        return False
    env_path = root / ".env"
    env_path.write_text(f"TUSHARE_TOKEN={entered}\n", encoding="utf-8")
    print(f"[配置] 已保存到 {env_path.name}（后续换电脑打开此云盘目录将自动识别）", flush=True)
    return True


def push_release_if_changed(root: Path = ROOT) -> bool:
    """Commit and push ONLY the 5 published release artifacts when changed; fail gracefully if git unavailable."""
    existing_targets = [rel for rel in RELEASE_FILES if (root / rel).is_file()]
    if not existing_targets:
        return False
    diff_chk = _run_git(["status", "--porcelain", "--", *existing_targets], root=root, timeout=10)
    if not diff_chk or diff_chk.returncode != 0 or not diff_chk.stdout.strip():
        return False
    added = _run_git(["add", "--", *existing_targets], root=root, timeout=15)
    if not added or added.returncode != 0:
        print("[线上同步] 跳过 Git 同步（当前电脑未配置 Git 仓库）", flush=True)
        return False
    staged = _run_git(["diff", "--cached", "--quiet", "--", *existing_targets], root=root, timeout=10)
    if not staged or staged.returncode == 0:
        return False
    committed = _run_git(
        [
            "-c", "user.name=nanatone",
            "-c", "user.email=136706411+nanatone@users.noreply.github.com",
            "commit", "--only", "-m", "Update closing dashboard snapshot (local sync)",
            "--", *existing_targets,
        ],
        root=root,
        timeout=20,
    )
    if not committed or committed.returncode != 0:
        print("[线上同步] 本地提交未完成（不影响本机查看最新网页与 Excel）", flush=True)
        return False
    pushed = _run_git(["push", "origin", "HEAD:main"], root=root, timeout=45)
    if pushed and pushed.returncode == 0:
        print("[线上同步] 已推送至 GitHub，线上网页与手机端约 30 秒后同步为最新！", flush=True)
        return True
    print("[线上同步] GitHub 推送未成功（可能无网络或未登录 Git 凭据），本机与 Google Drive 文件已是最新的。", flush=True)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="一键检查/拉取最新 A 股盘后数据并打开看板")
    parser.add_argument("--force", action="store_true", help="强制重新拉取当日数据")
    parser.add_argument("--no-open", action="store_true", help="只更新数据，不自动打开浏览器（适合计划任务静默运行）")
    parser.add_argument("--no-push", action="store_true", help="只更新本机与云盘文件，不推送到 GitHub")
    parser.add_argument("--no-prompt", action="store_true", help="缺少 Token 时不等待交互输入")
    args = parser.parse_args(argv)

    print("============================================================", flush=True)
    print("  A 股盘后总控看板 · 一键更新并打开最新数据", flush=True)
    print("============================================================", flush=True)

    sync_from_remote_if_clean(ROOT)

    update_ok = False
    if ensure_token(ROOT, interactive=not args.no_prompt):
        cmd = [sys.executable, "-u", str(ROOT / "scripts" / "update.py")]
        if args.force:
            cmd.append("--force")
        print("[取数] 正在核对并更新最新交易日数据（已是最新约 2 秒跳过）...", flush=True)
        proc = subprocess.run(cmd, cwd=ROOT, check=False)
        update_ok = proc.returncode == 0
        if not update_ok:
            print("[警告] 本次取数未完整完成，将先为你打开当前可读快照。", flush=True)

    index_html = ROOT / "site" / "index.html"
    if not args.no_open and index_html.is_file():
        print(f"[打开] 正在浏览器中打开看板：{index_html}", flush=True)
        webbrowser.open(index_html.resolve().as_uri())

    if update_ok and not args.no_push:
        push_release_if_changed(ROOT)

    return 0 if update_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
