"""Start the portable web build with Python 3.13 on macOS or Windows."""

import getpass
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import venv
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".config") / "dbchat-web"


def install_and_start():
    env = DATA / "runtime"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        venv.create(env, with_pip=True)
    requirements = ROOT / "requirements-web.txt"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    stamp = env / "installed.txt"
    if not stamp.exists() or stamp.read_text() != digest:
        subprocess.run([str(python), "-m", "pip", "install", "-r", str(requirements)], check=True)
        stamp.write_text(digest)
    return subprocess.call([str(python), str(Path(__file__).resolve()), "--serve", *sys.argv[1:]])


def configure(path):
    print("首次配置。登录用户名为 admin，下面的密码和密钥输入时隐藏。")
    password = getpass.getpass("请设置本地登录密码（至少 8 位 ASCII 字符） ")
    if len(password) < 8 or not password.isascii():
        raise SystemExit("登录密码格式不符，请重新启动。")
    url = input("OpenAI 兼容接口完整 Base URL（含 https 和路径） ").strip().rstrip("/")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.query
        or parsed.fragment
    ):
        raise SystemExit("请输入 HTTPS 模型接口地址。")
    model = input("模型名 [deepseek-v4.1-flash] ").strip() or "deepseek-v4.1-flash"
    key = getpass.getpass("模型 API Key ").strip()
    if not key:
        raise SystemExit("需要填写模型密钥。")
    config = dict(auth_admin_token=password, llm_api_base=url, llm_model=model, llm_api_key=key)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DATA, delete=False) as stream:
        json.dump(config, stream)
    Path(stream.name).replace(path)


def serve():
    sys.path.insert(0, str(ROOT / "src"))
    import uvicorn

    from dbchat.app import create_app
    from dbchat.config import Settings, configure_runtime

    config = DATA / "settings.json"
    if not config.exists() or "--configure" in sys.argv:
        configure(config)
    settings = Settings(
        _env_file=None,
        **json.loads(config.read_text(encoding="utf-8")),
        llm_provider="openai",
        host="127.0.0.1",
        port=int(os.environ.get("DBCHAT_WEB_PORT", "8188")),
        var_dir=DATA / "data",
        web_dist_dir=ROOT / "web/dist",
        rag_doc_path=ROOT / "业务口径.md",
        rag_structure_doc_path=ROOT / "数据字典.md",
        db_name="yunzhou_learning",
        db_port=3306,
        db_user="demo_reader",
        expose_sql_to_user=True,
        expose_thinking=False,
    )
    configure_runtime(settings)
    print(
        f"浏览器打开 http://127.0.0.1:{settings.port}/ ，用 admin 登录。首次使用请在「管理」中编辑数据库连接。"
    )
    uvicorn.run(create_app(settings=settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 13):
        raise SystemExit("请使用 Python 3.13。")
    if not (ROOT / "web/dist/index.html").exists():
        raise SystemExit("缺少前端产物，请先在 web 目录运行 npm ci 和 npm run build。")
    os.umask(0o077)
    if sys.platform == "darwin" and Path("/etc/ssl/cert.pem").is_file():
        os.environ.setdefault("PIP_CERT", "/etc/ssl/cert.pem")
        os.environ.setdefault("SSL_CERT_FILE", "/etc/ssl/cert.pem")
    for name in ("ALL_PROXY", "all_proxy"):
        if os.environ.get(name, "").lower().startswith("socks"):
            os.environ.pop(name)
    DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    if "--serve" in sys.argv:
        serve()
    else:
        raise SystemExit(install_and_start())
