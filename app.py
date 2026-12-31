"""AI 缓存清理 - 启动入口。

    python app.py            打开桌面窗口（需要 pywebview，否则自动用浏览器）
    python app.py --browser  用默认浏览器打开
    python app.py --report   只在终端输出扫描报告，不启动界面
    python app.py --clean --tool cursor  预览 Cursor 的安全清理项
    python app.py --serve --port 8765   只启动本地服务（开发调试用）
"""
import argparse
import errno
import json
import os
import sys
import time
import webbrowser

from aicleaner.fsutil import format_size as fmt


def _json(data):
    print(json.dumps(data, ensure_ascii=False))


def report(tools=None, priority=None, as_json=False):
    from aicleaner.rules import AGE_STEPS, PRIORITIES
    from aicleaner.scanner import TOOL_NAMES, Scanner

    res = Scanner().scan()
    items = res["items"] = [i for i in res["items"] if (not tools or i["tool"] in tools)
                            and (priority is None or i["priority"] == priority)]
    if tools:
        res["tools"] = [t for t in res["tools"] if t["key"] in tools]
    if as_json:
        return _json(res)
    print(f"扫描用时 {res['elapsed']} 秒，共发现 {len(items)} 项，合计 {fmt(sum(i['total'] for i in items))}\n")
    for pri in sorted(PRIORITIES):
        group = [i for i in items if i["priority"] == pri]
        if not group:
            continue
        print(f"== {PRIORITIES[pri]['label']}（{fmt(sum(i['total'] for i in group))}）")
        for i in group:
            age = i["default_age"] if i["age_by"] else 0
            clean = i["buckets"][max(k for k, s in enumerate(AGE_STEPS) if s <= age)]
            tip = f"  可清理 {fmt(clean)}" + (f"（{age} 天前）" if age else "") if i["selectable"] else ""
            print(f"  {fmt(i['total']):>10}  {TOOL_NAMES.get(i['tool'], i['tool'])} / {i['name']}{tip}")
        print()


def clean(args):
    from aicleaner import engine, paths
    from aicleaner.cleaner import Cleaner
    from aicleaner.rules import RULES
    from aicleaner.scanner import TOOL_NAMES

    priority = args.priority or 1  # 与界面默认勾选一致，不隐式清理会话或模型
    requests = [{"id": r.id, "age": r.age if args.age is None else args.age}
                for r in RULES if r.priority == priority and r.priority <= 3
                and (not args.tool or r.tool in args.tool)]
    if not args.yes:
        preview = engine.preview_many(requests, limit=10 if args.json else 3)
        preview["items"] = [i for i in preview["items"] if i["count"] or i["blocked"]]
        if args.json:
            return _json(dict(preview, dry_run=True, mode=args.mode))
        print(f"只读预览（dry-run，优先级 {priority}，{args.mode}），未删除任何内容。")
        for item in preview["items"]:
            print(f"{TOOL_NAMES[item['tool']]} / {item['name']} [{item['id']}]："
                  f"{item['count']} 项，{fmt(item['size'])}，拦截 {item['blocked']} 项")
            for sample in item["samples"]:
                print(f"  {fmt(sample['size']):>10}  {sample['path']}")
        print(f"合计 {preview['count']} 项，预计可释放 {fmt(preview['size'])}，"
              f"拦截 {preview['blocked']} 项。确认执行需显式传入 --yes。")
        return

    cleaner = Cleaner()
    items = cleaner.run(requests, args.mode)
    result = cleaner.status()["report"]
    blocked = sum(i["blocked"] for i in items)
    if args.json:
        _json(dict(result, dry_run=False, blocked=blocked))
    else:
        for item in items:
            if item["removed"] or item["failed"] or item["blocked"]:
                print(f"{item['name']} [{item['id']}]：{fmt(item['freed'])}，"
                      f"失败 {item['failed']} 项，拦截 {item['blocked']} 项")
                for error in item["errors"]:
                    print(f"  {error}", file=sys.stderr)
        trash = "废纸篓" if paths.platform_name() == "macos" else "回收站"
        action = "已永久删除" if args.mode == "delete" else f"已移入{trash}（清空后释放空间）"
        print(f"{action} {fmt(result['freed'])}，失败 {result['failed']} 项，拦截 {blocked} 项。")
    return 1 if result["failed"] or blocked else 0


def main():
    from aicleaner import APP_NAME, __version__
    from aicleaner.rules import TOOL_MAP

    ap = argparse.ArgumentParser(description=APP_NAME, allow_abbrev=False)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--browser", action="store_true", help="用浏览器打开界面")
    ap.add_argument("--port", type=int, default=0)
    action = ap.add_mutually_exclusive_group()
    action.add_argument("--report", action="store_true", help="只输出扫描报告")
    action.add_argument("--clean", action="store_true", help="默认只预览优先级 1 的安全清理项")
    ap.add_argument("--json", action="store_true", help="输出 JSON，单独使用时输出扫描报告")
    ap.add_argument("--tool", action="append", choices=TOOL_MAP, metavar="KEY", help="按工具筛选，可重复")
    ap.add_argument("--priority", type=int, choices=range(1, 6), help="只选择指定级别（4、5 不可清理）")
    confirm = ap.add_mutually_exclusive_group()
    confirm.add_argument("--dry-run", action="store_true", help="只预览，不清理")
    confirm.add_argument("--yes", action="store_true", help="确认执行 --clean")
    ap.add_argument("--mode", choices=("recycle", "delete"), help="回收或永久删除，默认回收")
    ap.add_argument("--age", type=int, metavar="DAYS", help="覆盖支持按时间清理的规则天数")
    ap.add_argument("--serve", action="store_true", help="只启动本地服务，不打开窗口")
    ap.add_argument("--fake-root", help="测试用：把用户目录指向这个文件夹")
    args = ap.parse_args()
    if not 0 <= args.port <= 65535:
        ap.error("--port 必须在 0 到 65535 之间")
    if args.age is not None and args.age < 0:
        ap.error("--age 必须是非负整数")
    if args.clean and args.priority in (4, 5):
        ap.error("优先级 4 和 5 属于建议保留/未识别项，不支持清理")
    if not args.clean and (args.yes or args.dry_run or args.mode or args.age is not None):
        ap.error("--yes、--dry-run、--mode 和 --age 需配合 --clean 使用")
    if args.clean and (args.browser or args.serve):
        ap.error("--clean 不能与 --browser 或 --serve 一起使用")
    if args.fake_root is not None:
        if not args.fake_root.strip():
            ap.error("--fake-root 不能为空")
        os.environ["AICLEAN_FAKE_ROOT"] = os.path.abspath(args.fake_root)
    if args.report or args.json or args.clean:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        if args.clean:
            args.mode = args.mode or "recycle"
            return clean(args)
        return report(args.tool, args.priority, args.json)
    if args.tool or args.priority:
        ap.error("--tool 和 --priority 需配合 --report、--json 或 --clean 使用")

    from aicleaner.server import serve

    try:
        _, httpd, url = serve(args.port)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) == 10048:
            ap.error(f"端口 {args.port} 已被占用，请更换 --port 或使用 --port 0 自动选择空闲端口")
        raise
    webview = None
    if not args.browser and not args.serve:
        try:
            import webview
        except ImportError:
            webview = None
    if webview:
        webview.create_window(APP_NAME, url, width=1360, height=880, min_size=(960, 640))
        webview.start()
    else:
        print(f"{APP_NAME} 已启动：{url}  （按 Ctrl+C 退出）", flush=True)
        if not args.serve:
            webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    httpd.shutdown()


if __name__ == "__main__":
    sys.exit(main())
