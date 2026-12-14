#!/usr/bin/env python3
"""FIO-DEV-RUN-02 五线验证的共用支撑。

设计约束（与 FIO-DEV-RUN-01 一脉相承）
--------------------------------------
1. 不修改任何既有文件。需要绕过外部依赖时用**运行期注入**。
2. 不重写业务逻辑。五条线调用的都是仓库既有函数，本包只做「造输入 + 收结果」。
3. 不静默降级。拿不到的结果标 NOT_TESTED / NOT_EXECUTED 并写原因。

本模块只提供三样脚手架：
  - 导入路径准备（并把 sys.dont_write_bytecode 置为 True）
  - 冻结时钟（替换 bot 模块的 datetime，让 _age_hours 走真实代码路径）
  - FetchOutcome 离线构造器（正文抽取不需要网络）
"""

from __future__ import annotations

import sys

# 必须在业务模块 import 之前设置，避免生成新的 .pyc 破坏「既有文件零修改」。
sys.dont_write_bytecode = True

import datetime
import pathlib

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]          # 仓库根
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIXED_TIME_ISO = "2026-11-16T12:00:00+00:00"


# =============================================================================
# 冻结时钟
# =============================================================================
class _FrozenDateTime(datetime.datetime):
    """datetime 子类，now()/utcnow()/today() 一律返回冻结时刻。

    为什么要做子类而不是直接替换 bot._age_hours：
    bot._age_hours 内部写的是 ``datetime.datetime.now(datetime.timezone.utc)``。
    如果把 _age_hours 整个换掉，测的就不是真实函数了。替换 bot 模块名字空间里的
    ``datetime``（模块对象）后，_age_hours 仍然执行自己的真实代码，
    只是取到的「现在」是冻结值——这样边界才测得准。
    """

    _frozen: datetime.datetime | None = None

    @classmethod
    def now(cls, tz=None):
        base = cls._frozen
        if base is None:
            raise RuntimeError("冻结时钟未初始化")
        return base.astimezone(tz) if tz is not None else base.replace(tzinfo=None)

    @classmethod
    def utcnow(cls):
        base = cls._frozen
        if base is None:
            raise RuntimeError("冻结时钟未初始化")
        return base.astimezone(datetime.timezone.utc).replace(tzinfo=None)

    @classmethod
    def today(cls):
        return cls.now()


class _ShimDatetimeModule:
    """bot 模块 ``datetime`` 名称的替身。

    只暴露 bot 实际用到的属性：datetime / timezone / timedelta / date。
    其余属性通过 __getattr__ 透传给真实模块，避免悄悄打断别的代码路径。
    """

    def __init__(self, frozen_aware: datetime.datetime):
        cls = type("_FrozenDateTimeBound", (_FrozenDateTime,), {})
        cls._frozen = frozen_aware
        self.datetime = cls
        self.timezone = datetime.timezone
        self.timedelta = datetime.timedelta
        self.date = datetime.date

    def __getattr__(self, name):
        return getattr(datetime, name)


class frozen_clock:
    """把 bot 模块的 ``datetime`` 替换为冻结版本，退出时还原。

    用法：
        with frozen_clock(bot, "2026-11-16T12:00:00+00:00"):
            ...   # 此时 bot._age_hours / bot._now_utc 都读到同一个「现在」
    """

    def __init__(self, bot_module, iso: str):
        self.bot = bot_module
        self.fixed = datetime.datetime.fromisoformat(iso)
        if self.fixed.tzinfo is None:
            raise ValueError("frozen_clock 需要带时区的 ISO 时间")
        self._original = None

    def __enter__(self):
        self._original = self.bot.datetime
        self.bot.datetime = _ShimDatetimeModule(self.fixed)
        return self.fixed

    def __exit__(self, *exc):
        self.bot.datetime = self._original
        return False


def parse_dt(value: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(value)


# =============================================================================
# FetchOutcome 离线构造器
# =============================================================================
def make_outcome(html: str | bytes, *, url="https://example.com/article",
                 mime="text/html", charset="utf-8", detected_format="html",
                 status_value="ok", truncated=False):
    """用本地 HTML 直接构造 FetchOutcome，全程不触网。

    为什么可行：FetchOutcome 是 frozen dataclass，字段全是标量 + bytes，
    没有任何网络依赖。acquisition.extract_article 只读它的 body / mime /
    charset / detected_format 等字段，因此构造出来的对象与真实抓取回来的
    对象在抽取路径上等价。
    """
    from tools.topic_verifier.acquisition import FetchOutcome
    from tools.topic_verifier.models import FetchStatus

    body = html.encode("utf-8") if isinstance(html, str) else html
    return FetchOutcome(
        url=url,
        final_url=url,
        status=FetchStatus(status_value),
        http_status=200 if status_value == "ok" else None,
        content_type=mime,
        mime=mime,
        charset=charset,
        body=body,
        content_length=len(body),
        truncated=truncated,
        detected_format=detected_format,
    )


HTML_DIR = PKG / "fixtures" / "html"


def load_html(name: str) -> str:
    return (HTML_DIR / name).read_text(encoding="utf-8")
