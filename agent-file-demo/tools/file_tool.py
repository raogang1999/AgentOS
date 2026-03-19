#!/usr/bin/env python3
"""file_tool.py — 容器内文件操作工具

用法:
    python3 /tools/file_tool.py list [path]
    python3 /tools/file_tool.py read <path>
    python3 /tools/file_tool.py write <path> <content>
    python3 /tools/file_tool.py append <path> <content>

安全约束: 所有路径必须在 /workspace 下
"""
import os
import sys

WORKSPACE = "/workspace"


def safe_path(path: str) -> str:
    """确保路径在 /workspace 下，防止目录遍历"""
    # 处理相对路径：相对于 /workspace
    if not path.startswith("/"):
        path = os.path.join(WORKSPACE, path)
    resolved = os.path.realpath(path)
    if not resolved.startswith(WORKSPACE):
        print(f"ERROR: path '{path}' is outside /workspace", file=sys.stderr)
        sys.exit(1)
    return resolved


def cmd_list(path: str = WORKSPACE) -> None:
    path = safe_path(path)
    if not os.path.exists(path):
        print(f"ERROR: '{path}' does not exist", file=sys.stderr)
        sys.exit(1)
    if os.path.isfile(path):
        size = os.path.getsize(path)
        print(f"{os.path.basename(path)}  ({size} bytes)")
        return
    for entry in sorted(os.listdir(path)):
        full = os.path.join(path, entry)
        if os.path.isdir(full):
            print(f"  {entry}/")
        else:
            size = os.path.getsize(full)
            print(f"  {entry}  ({size} bytes)")


def cmd_read(path: str) -> None:
    path = safe_path(path)
    if not os.path.exists(path):
        print(f"ERROR: '{path}' does not exist", file=sys.stderr)
        sys.exit(1)
    with open(path) as f:
        print(f.read(), end="")


def cmd_write(path: str, content: str) -> None:
    path = safe_path(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)
    print(f"OK: wrote {len(content)} bytes to {path}")


def cmd_append(path: str, content: str) -> None:
    path = safe_path(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(content)
    print(f"OK: appended {len(content)} bytes to {path}")


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: file_tool.py <list|read|write|append> [args...]",
              file=sys.stderr)
        sys.exit(1)

    action = sys.argv[1]

    if action == "list":
        path = sys.argv[2] if len(sys.argv) > 2 else WORKSPACE
        cmd_list(path)
    elif action == "read":
        if len(sys.argv) < 3:
            print("Usage: file_tool.py read <path>", file=sys.stderr)
            sys.exit(1)
        cmd_read(sys.argv[2])
    elif action == "write":
        if len(sys.argv) < 4:
            print("Usage: file_tool.py write <path> <content>", file=sys.stderr)
            sys.exit(1)
        cmd_write(sys.argv[2], sys.argv[3])
    elif action == "append":
        if len(sys.argv) < 4:
            print("Usage: file_tool.py append <path> <content>",
                  file=sys.stderr)
            sys.exit(1)
        cmd_append(sys.argv[2], sys.argv[3])
    else:
        print(f"Unknown action: {action}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
