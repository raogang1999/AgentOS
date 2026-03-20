#!/usr/bin/env python3
"""file_tool.py — 容器内文件操作工具

用法:
    python3 /tools/file_tool.py list [path]
    python3 /tools/file_tool.py read <path>
    python3 /tools/file_tool.py write <path> <content>
    python3 /tools/file_tool.py append <path> <content>

安全约束: 写操作限 /workspace，读操作允许 /workspace 和 /tmp/projects
"""
import os
import sys

WORKSPACE = "/workspace"
PROJECTS = "/tmp/projects"

# 读操作允许的前缀
READABLE_PREFIXES = (WORKSPACE, PROJECTS)


def safe_path(path: str, *, write: bool = False) -> str:
    """路径安全检查

    write=False: 允许 /workspace 和 /tmp/projects（只读）
    write=True:  仅允许 /workspace
    """
    # 处理相对路径：相对于 /workspace
    if not path.startswith("/"):
        path = os.path.join(WORKSPACE, path)
    resolved = os.path.realpath(path)
    if write:
        if not resolved.startswith(WORKSPACE):
            print(f"ERROR: path '{path}' is outside /workspace", file=sys.stderr)
            sys.exit(1)
    else:
        if not any(resolved.startswith(p) for p in READABLE_PREFIXES):
            print(f"ERROR: path '{path}' is not readable", file=sys.stderr)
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
    path = safe_path(path, write=True)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)
    print(f"OK: wrote {len(content)} bytes to {path}")


def cmd_append(path: str, content: str) -> None:
    path = safe_path(path, write=True)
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
