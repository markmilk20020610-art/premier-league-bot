"""CI 测试桩：让无 requests / google-genai 的干净环境也能导入被测模块。

用法（CI 或本地）：
  PYTHONPATH=tools/ci_stub:<repo-root> python tests/run_all_extended.py --fast

不写任何文件、不连网络、不提供真实凭证；只安装内存中的模块桩。
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

try:
    from tests import _stubs
    _stubs.install()
except Exception:
    pass

if "requests" not in sys.modules:
    import types

    rq = types.ModuleType("requests")

    class RequestException(Exception):
        pass

    class Timeout(RequestException):
        pass

    rq.exceptions = types.SimpleNamespace(
        RequestException=RequestException, Timeout=Timeout,
        ConnectTimeout=Timeout, ReadTimeout=Timeout,
        ConnectionError=RequestException, SSLError=RequestException)
    rq.get = lambda *a, **k: None
    rq.post = lambda *a, **k: None
    sys.modules["requests"] = rq
