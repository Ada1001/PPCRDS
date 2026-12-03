#!/usr/bin/env python3
"""
setup_env.py — BioPipeline 一键环境配置脚本
支持 Windows / macOS / Linux
用法：python setup_env.py [--no-venv] [--mirror tsinghua|aliyun|ustc]
"""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
from pathlib import Path

# ══════════════════════════════════════════════════════════════════════
# 配置区：所有依赖包
# ══════════════════════════════════════════════════════════════════════

# 核心服务端依赖
SERVER_PACKAGES = [
    "flask==3.0.3",
    "flask-socketio==5.3.6",
    "flask-cors==4.0.1",
    "python-engineio==4.9.1",
    "python-socketio==5.11.3",
    "eventlet==0.36.1",           # 异步后端（flask-socketio threading 模式备选）
]

# 视频 / 图像处理
VISION_PACKAGES = [
    "opencv-contrib-python==4.9.0.80",
    "mediapipe==0.10.14",
    "imutils==0.5.4",
    "Pillow==10.3.0",
]

# 数据处理
DATA_PACKAGES = [
    "numpy==1.26.4",
]

# LSL 生理信号流
LSL_PACKAGES = [
    "pylsl==1.16.2",
]

# 测试工具
TEST_PACKAGES = [
    "requests==2.32.3",
    "psutil==5.9.8",
    "tracemalloc",               # 标准库，列出供说明，不实际 pip install
]

# 所有需要 pip 安装的包（去掉标准库）
ALL_PACKAGES = (
    SERVER_PACKAGES
    + VISION_PACKAGES
    + DATA_PACKAGES
    + LSL_PACKAGES
    + [p for p in TEST_PACKAGES if p != "tracemalloc"]
)

# pip 镜像源
MIRRORS = {
    "tsinghua": "https://pypi.tuna.tsinghua.edu.cn/simple",
    "aliyun":   "https://mirrors.aliyun.com/pypi/simple/",
    "ustc":     "https://pypi.mirrors.ustc.edu.cn/simple/",
    "default":  None,
}

# 虚拟环境目录名
VENV_DIR = ".venv"


# ══════════════════════════════════════════════════════════════════════
# 工具函数
# ══════════════════════════════════════════════════════════════════════

def info(msg: str):
    print(f"\033[94m[INFO]\033[0m  {msg}")

def ok(msg: str):
    print(f"\033[92m[ OK ]\033[0m  {msg}")

def warn(msg: str):
    print(f"\033[93m[WARN]\033[0m  {msg}")

def error(msg: str):
    print(f"\033[91m[ERR ]\033[0m  {msg}")

def run(cmd: list, check=True, capture=False) -> subprocess.CompletedProcess:
    """运行命令，实时打印输出"""
    info(f"运行: {' '.join(str(c) for c in cmd)}")
    result = subprocess.run(
        cmd,
        check=check,
        capture_output=capture,
        text=True,
    )
    return result


def get_python_version() -> tuple:
    return sys.version_info[:2]


def check_python():
    major, minor = get_python_version()
    info(f"Python 版本: {major}.{minor}.{sys.version_info.micro}")
    if (major, minor) < (3, 9):
        error("需要 Python >= 3.9，当前版本过低，请升级后重试。")
        sys.exit(1)
    ok("Python 版本检查通过")


def get_venv_python(venv_path: Path) -> Path:
    if platform.system() == "Windows":
        return venv_path / "Scripts" / "python.exe"
    return venv_path / "bin" / "python"


def create_venv(venv_path: Path):
    if venv_path.exists():
        python_exe = get_venv_python(venv_path)
        if python_exe.is_file() and subprocess.run(
            [str(python_exe), "-Im", "pip", "--version"], capture_output=True
        ).returncode == 0:
            info(f"使用现有虚拟环境：{venv_path}")
            return
        error(f"虚拟环境无法运行：{venv_path}。请将 .venv 改名备份，再运行本脚本。")
        sys.exit(1)
    info(f"创建虚拟环境：{venv_path}")
    run([sys.executable, "-m", "venv", str(venv_path)])
    ok("虚拟环境创建完成")


def upgrade_pip(python_exe: Path, mirror_url: str | None):
    info("升级 pip...")
    cmd = [str(python_exe), "-m", "pip", "install", "--upgrade", "pip"]
    if mirror_url:
        cmd += ["-i", mirror_url]
    run(cmd)
    ok("pip 升级完成")


def install_packages(python_exe: Path, packages: list, mirror_url: str | None, group: str):
    if not packages:
        return
    info(f"安装 {group}（{len(packages)} 个包）...")
    cmd = [str(python_exe), "-m", "pip", "install"] + packages
    if mirror_url:
        cmd += ["-i", mirror_url]
    try:
        run(cmd)
        ok(f"{group} 安装完成")
    except subprocess.CalledProcessError:
        error(f"{group} 安装失败，请检查网络或手动安装以下包：")
        for p in packages:
            print(f"    pip install {p}")
        raise


def check_mediapipe_compat():
    """
    mediapipe 在某些平台有额外限制，提前告知用户
    """
    system = platform.system()
    machine = platform.machine()
    major, minor = get_python_version()

    if system == "Darwin" and machine == "arm64":
        warn("检测到 Apple Silicon (M 系列芯片)")
        warn("mediapipe 官方对 arm64 macOS 支持有限，若安装失败请尝试：")
        warn("  pip install mediapipe-silicon  （第三方 wheel）")

    if (major, minor) > (3, 11):
        warn(f"Python {major}.{minor} 可能与 mediapipe==0.10.14 不兼容")
        warn("如遇问题请尝试：pip install mediapipe --pre")


def write_requirements(packages: list, output: Path):
    """生成 requirements.txt 供后续使用"""
    with open(output, "w", encoding="utf-8") as f:
        f.write("# 由 setup_env.py 自动生成\n")
        f.write("# 手动安装：pip install -r requirements.txt\n\n")
        for group_name, group_pkgs in [
            ("# 服务端", SERVER_PACKAGES),
            ("# 视频/图像", VISION_PACKAGES),
            ("# 数据处理", DATA_PACKAGES),
            ("# LSL 信号流", LSL_PACKAGES),
            ("# 测试工具", [p for p in TEST_PACKAGES if p != "tracemalloc"]),
        ]:
            f.write(f"{group_name}\n")
            for p in group_pkgs:
                f.write(f"{p}\n")
            f.write("\n")
    ok(f"requirements.txt 已写入：{output}")


def print_activation_hint(use_venv: bool):
    print("\n" + "═" * 55)
    ok("环境配置完成！")
    print("═" * 55)
    if use_venv:
        system = platform.system()
        if system == "Windows":
            activate = r".\.venv\Scripts\activate.bat"
            print(f"\n激活虚拟环境（Windows CMD）：")
            print(f"    {activate}")
            print(f"\n激活虚拟环境（PowerShell）：")
            print(r"    .\.venv\Scripts\Activate.ps1")
        else:
            activate = "source .venv/bin/activate"
            print(f"\n激活虚拟环境：")
            print(f"    {activate}")
    print("\n在项目根目录执行：")
    if platform.system() == "Windows":
        print(r"    .\启动Python后端.ps1 -Check")
        print(r"    .\启动Python后端.ps1")
    else:
        print("    python data/flask_server.py")
    print()


def verify_install(python_exe: Path):
    """验证关键包是否能正常导入"""
    print()
    info("验证关键包导入...")
    checks = [
        ("flask",          "Flask"),
        ("flask_socketio", "Flask-SocketIO"),
        ("flask_cors",     "Flask-CORS"),
        ("cv2",            "OpenCV"),
        ("mediapipe",      "MediaPipe"),
        ("pylsl",          "pylsl"),
        ("numpy",          "NumPy"),
        ("PIL",            "Pillow"),
        ("imutils",        "imutils"),
    ]
    all_ok = True
    for module, display in checks:
        result = subprocess.run(
            [str(python_exe), "-c", f"import {module}; print({module}.__version__ if hasattr({module}, '__version__') else 'ok')"],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            version = result.stdout.strip()
            ok(f"{display:<20} {version}")
        else:
            error(f"{display:<20} 导入失败")
            all_ok = False

    print()
    if all_ok:
        ok("所有关键包验证通过 ✅")
    else:
        warn("部分包导入失败，请检查上方错误信息")


# ══════════════════════════════════════════════════════════════════════
# 主流程
# ══════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="BioPipeline 一键 Python 环境配置脚本"
    )
    parser.add_argument(
        "--no-venv",
        action="store_true",
        help="不创建虚拟环境，直接安装到当前 Python 环境",
    )
    parser.add_argument(
        "--mirror",
        choices=["tsinghua", "aliyun", "ustc", "default"],
        default="tsinghua",
        help="pip 镜像源（默认：tsinghua，国内推荐）",
    )
    parser.add_argument(
        "--skip-verify",
        action="store_true",
        help="跳过安装后的导入验证",
    )
    args = parser.parse_args()

    mirror_url = MIRRORS[args.mirror]
    use_venv   = not args.no_venv
    project_root = Path(__file__).resolve().parent
    venv_path = project_root / VENV_DIR
    req_path = project_root / "requirements.txt"

    print("═" * 55)
    print("  BioPipeline 一键环境配置")
    print(f"  平台: {platform.system()} {platform.machine()}")
    print(f"  镜像: {args.mirror} ({mirror_url or '官方'})")
    print(f"  虚拟环境: {'启用 → ' + str(venv_path) if use_venv else '禁用（使用系统 Python）'}")
    print("═" * 55)

    # 1. 检查 Python 版本
    check_python()

    # 2. 提前告知平台兼容问题
    check_mediapipe_compat()

    # 3. 创建虚拟环境（可选）
    if use_venv:
        create_venv(venv_path)
        python_exe = get_venv_python(venv_path)
    else:
        python_exe = Path(sys.executable)

    # 4. 升级 pip
    upgrade_pip(python_exe, mirror_url)

    # 5. 按组安装依赖
    install_packages(python_exe, SERVER_PACKAGES,  mirror_url, "服务端依赖")
    install_packages(python_exe, DATA_PACKAGES,    mirror_url, "数据处理")
    install_packages(python_exe, LSL_PACKAGES,     mirror_url, "LSL 信号流")
    install_packages(python_exe, VISION_PACKAGES,  mirror_url, "视频/图像处理")
    install_packages(
        python_exe,
        [p for p in TEST_PACKAGES if p != "tracemalloc"],
        mirror_url,
        "测试工具",
    )

    # 6. 生成 requirements.txt
    write_requirements(ALL_PACKAGES, req_path)

    # 7. 验证安装
    if not args.skip_verify:
        verify_install(python_exe)

    # 8. 打印激活提示
    print_activation_hint(use_venv)


if __name__ == "__main__":
    main()

