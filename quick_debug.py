#!/usr/bin/env python3
"""
Quick debug launcher - one-command Wire server debugging.

Usage:
    python quick_debug.py [method]

Methods:
    client   - Launch debug client (方案1)
    stdin    - Launch stdin debug (方案2)
    both     - Launch both for comparison

Example:
    python quick_debug.py client -i "你的问题"
    python quick_debug.py stdin
    python quick_debug.py both
"""

import subprocess
import sys
from pathlib import Path


def main():
    script_dir = Path(__file__).parent

    if len(sys.argv) < 2:
        method = "client"
    else:
        method = sys.argv[1]

    if method == "client":
        # 运行方案1：Debug客户端
        args = [sys.executable, str(script_dir / "debug_wire_client.py")] + sys.argv[2:]
        print(f"[INFO] Starting debug client: {' '.join(args)}\n")
        subprocess.run(args, cwd=str(script_dir))

    elif method == "stdin":
        # 运行方案2：stdin重建向
        import platform
        if platform.system() == "Windows":
            script = str(script_dir / "run_wire_debug.bat")
        else:
            script = f"bash {str(script_dir / 'run_wire_debug.sh')}"

        args = sys.argv[2:]
        cmd = f"{script} {' '.join(args)}" if args else script
        print(f"[INFO] Starting stdin debug: {cmd}\n")
        subprocess.run(cmd, shell=True, cwd=str(script_dir))

    elif method == "both":
        # 同时启动两个
        print("[INFO] Starting both debug methods (press Ctrl+C to stop)\n")
        print("[INFO] Method 1 - Debug Client")
        print("=" * 60)
        try:
            args = [sys.executable, str(script_dir / "debug_wire_client.py")] + sys.argv[2:]
            subprocess.run(args, cwd=str(script_dir))
        except KeyboardInterrupt:
            print("\n[INFO] Debug client stopped\n")

    elif method == "help":
        print(__doc__)

    else:
        print(f"[ERROR] Unknown method: {method}")
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()

