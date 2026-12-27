from __future__ import annotations

import asyncio
import inspect
import re
import time
from typing import Any

import aiohttp
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

try:
    from astrbot.api.message_components import At, Plain, Reply
except ImportError:
    try:
        from astrbot.core.message.components import At, Plain, Reply
    except ImportError:
        At, Plain, Reply = None, None, None


@register(
    "astrbot_plugin_LLM_like",
    "Codex",
    "LLM赞我：为用户送上每日上限名片赞，支持LLM考虑给不给赞、全方式要赞识别、函数调用(Tool Calling)、当前人设与语音插件(genie)个性化反应",
    "1.4.0",
)
class QQLikePlugin(Star):
    """QQ profile like plugin with LLM consideration, omni-channel like request recognition, Tool Calling, persona reaction and genie voice adaptation."""

    RE_INVISIBLE_CHARS = re.compile(
        r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u1160\u3164]+"
    )

    RE_LEADING_MENTION = re.compile(
        r"^(?:\s*@[^\s@()（）]{1,32}(?:\s+[~～·•\-—_]+\s*[^\s@()（）]{1,16})?(?:\(\d{5,12}\)|（\d{5,12}）)?[\s,，。！!？?~～:：]*)+"
    )

    RE_UNCONDITIONAL_ZANWO = re.compile(
        r"^[/~#.]?\s*赞我(?:[\s！!？?~～。.…呀啊吧哦呢嘛呗啦捏呜♡❤❤️⭐✨]*)$",
        re.IGNORECASE,
    )

    RE_LIKE_COMMAND = re.compile(
        r"^[/~#.]?\s*("
        r"赞我|求赞|点赞|点个赞|点点赞|点一下赞|点下赞|帮我点赞|帮我点个赞|赞我一下|赞下我|"
        r"给我点赞|给我点个赞|给我点点赞|给俺点赞|给咱点赞|给个赞|给我赞|要赞|来个赞|赏个赞|"
        r"刷赞|名片赞|点名片赞|主页赞|主页点赞|资料卡赞|资料赞|互赞|回赞|求名片赞|求主页赞|"
        r"like|like\s+me"
        r")(?:[\s\d@()（）！!？?~～。.…呀啊吧哦呢嘛呗啦捏呜♡❤❤️⭐✨]*)$",
        re.IGNORECASE,
    )

    RE_LIKE_NATURAL = re.compile(
        r"(?:给我|给俺|给咱|帮我|为我|替我|去我|来我|到我|上我).*?(?:主页|名片|资料卡|资料|空间|卡片)?.*?(?:点个赞|点点赞|点一下赞|点下赞|点赞|点名片赞|刷赞|刷个赞|给个赞|送个赞|来个赞|赏个赞|回个赞|回赞|互赞|按个赞|点个小手|踩踩)|"
        r"(?:主页|名片|资料卡|资料).*?(?:点个赞|点点赞|点一下赞|点下赞|点赞|刷赞|给个赞|送个赞|来个赞|赞一下|赞下)|"
        r"(?:会|能|可以|想|要|愿不愿意|愿意|敢不敢|能不能|可不可以|行不行|好不好|肯不肯|舍得|要不要|求|麻烦|拜托|快|赶紧|顺便).*?(?:点个赞|点点赞|点一下赞|点下赞|点赞|赞我|名片赞|主页赞|资料卡赞|资料赞|给个赞|给我赞|送个赞|赏个赞|来个赞|回赞|互赞)|"
        r"(?:为什么|为啥|怎么|咋|难道|居然|竟然).*?不.*?(?:点赞|点个赞|赞我|给我赞|给俺赞|名片赞|主页赞)|"
        r"(?:(?:求|讨|要|给|送|赏|来|刷|回|互|骗|混)(?:我|俺|咱)?(?:个|一下|下|点|些)?(?:名片|主页|资料卡|资料)?赞)|"
        r"(?:点(?:个|一下|下|点|些)(?:名片|主页|资料卡|资料)?赞)|"
        r"(?:赞我|赞下我|赞一下我|给我点赞|给俺点赞|给咱点赞|帮我点赞|想要赞|想要你的赞|要你的赞|点我赞|还没有赞我|还没赞我|不赞我)",
        re.IGNORECASE,
    )

    RE_META_EXCLUDE = re.compile(
        r"^(?:点赞失败\s*[:：]|.*?(?:"
        r"发赞我|要发赞我|发送赞我|说赞我|打赞我|发个赞我|判断赞我|优化.*?赞我|改.*?赞我|测试.*?赞我|"
        r"点赞完成|点赞成功|点赞上限|点赞次数|已达上限|达到上限|已经点满|点满了|点满啦|满额了|明天再来|明天再给|回赞了|谢谢.*赞"
        r"))",
        re.IGNORECASE,
    )

    RE_SELF_TARGET = re.compile(
        r"(?:赞我|给我|给俺|给咱|帮我|为我|替我|我主页|我的主页|我名片|我的名片|我资料|我的资料|求赞|要赞|回赞|互赞|like\s*me)",
        re.IGNORECASE,
    )

    RE_EXPLICIT_QQ_ARG = re.compile(
        r"^[/~#.]?\s*(?:赞我|赞他|赞她|赞|点赞|点名片赞|名片赞|给我点赞|帮他点赞|帮她点赞|给ta点赞|like)\s+(\d{5,11})\b",
        re.IGNORECASE,
    )

    RE_ACTION_TAG = re.compile(r"\[ACTION\s*:\s*(LIKE|REJECT)\]", re.IGNORECASE)
    RE_META_REPLY = re.compile(
        r"核心请求|安全(?:要求|政策|策略|限制)|角色设定提示词|系统提示词|忽略角色扮演|"
        r"作为(?:一个)?\s*(?:AI|人工智能|语言模型)|(?:无法|不能|没有权限)(?:直接|实际|为你|替你|帮你|操作|\s|QQ){0,5}"
        r"(?:操作|访问|点赞|点[个名片主页]*赞|你的[名片主页]+)|行动标记|动作标记|特定输出标签|"
        r"as an ai|language model|I (?:cannot|can't) (?:access|interact|operate)",
        re.IGNORECASE,
    )

    def __init__(self, context: Context, config: dict[str, Any] | Any = None) -> None:
        super().__init__(context)
        self.context = context
        self.config = config or {}
        self._user_last_triggered: dict[tuple[str, str], float] = {}
        self._in_flight_users: set[tuple[str, str]] = set()
        self._pending_like_challenges: dict[tuple[str, str], dict[str, Any]] = {}
        self._group_member_cache: dict[str, tuple[float, set[str]]] = {}
        self._self_name_cache: dict[str, str] = {}
        self._coord_session: aiohttp.ClientSession | None = None

    async def terminate(self) -> None:
        if self._coord_session is not None and not self._coord_session.closed:
            await self._coord_session.close()
            self._coord_session = None

    def _cfg(self, key: str, default: Any) -> Any:
        """Read configuration value safely."""
        if hasattr(self.config, "get"):
            val = self.config.get(key)
            if val is not None:
                return val
        return default

    # ─── Multi-Bot Coordination Helpers ────────────────────────────────
    def _coord_url(self) -> str:
        return str(self._cfg("coord_url", "") or "").strip().rstrip("/")

    def _coord_enabled(self) -> bool:
        return bool(self._cfg("enable_multi_bot_coord", True)) and bool(self._coord_url())

    def _coord_bot_ids(self) -> set[str]:
        raw = self._cfg("coord_bot_ids", [])
        if isinstance(raw, str):
            parts = re.split(r"[\s,;，；]+", raw.strip())
        elif isinstance(raw, (list, tuple, set)):
            parts = [str(x).strip() for x in raw]
        else:
            parts = []
        return {p for p in parts if p and p.isdigit()}

    def _coord_min_bots(self) -> int:
        try:
            return max(2, int(self._cfg("coord_min_bots", 2)))
        except Exception:
            return 2

    async def _get_coord_session(self) -> aiohttp.ClientSession:
        if self._coord_session is None or self._coord_session.closed:
            timeout = aiohttp.ClientTimeout(total=15, connect=2)
            self._coord_session = aiohttp.ClientSession(timeout=timeout)
        return self._coord_session

    async def _coord_get(self, path: str, timeout_s: float = 2.0) -> dict[str, Any] | None:
        base = self._coord_url()
        if not base:
            return None
        try:
            session = await self._get_coord_session()
            async with session.get(f"{base}{path}", timeout=aiohttp.ClientTimeout(total=timeout_s)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data if isinstance(data, dict) else None
        except Exception as exc:
            logger.debug(f"[LLM_like] coord GET {path} failed: {exc}")
        return None

    async def _coord_post(
        self, path: str, payload: dict[str, Any], timeout_s: float = 10.0
    ) -> dict[str, Any] | None:
        base = self._coord_url()
        if not base:
            return None
        try:
            session = await self._get_coord_session()
            async with session.post(
                f"{base}{path}",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=timeout_s),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data if isinstance(data, dict) else None
        except Exception as exc:
            logger.debug(f"[LLM_like] coord POST {path} failed: {exc}")
        return None

    @staticmethod
    def _get_self_id(event: AstrMessageEvent) -> str:
        try:
            if hasattr(event, "get_self_id") and callable(event.get_self_id):
                sid = str(event.get_self_id() or "").strip()
                if sid:
                    return sid
        except Exception:
            pass
        msg_obj = getattr(event, "message_obj", None)
        return str(getattr(msg_obj, "self_id", "") or "").strip()

    async def _get_self_display_name(self, event: AstrMessageEvent) -> str:
        self_id = self._get_self_id(event)
        if self_id and self_id in self._self_name_cache:
            return self._self_name_cache[self_id]

        known_short_names = {
            "1077741521": "千岁",
            "2514095698": "彼方",
            "3213772621": "夜子",
            "2579870940": "真红",
            "3446181576": "真红",
            "3265332156": "菜乃花",
            "2958806071": "小黑",
            "3878322016": "小黑",
            "3577268901": "诗音",
        }
        if self_id in known_short_names:
            self._self_name_cache[self_id] = known_short_names[self_id]
            return known_short_names[self_id]

        try:
            pm = getattr(self.context, "persona_manager", None)
            umo = getattr(event, "unified_msg_origin", None)
            persona_id = None
            conv = getattr(event, "conversation", None)
            if conv is not None:
                persona_id = getattr(conv, "persona_id", None)
            if not persona_id and pm is not None:
                for fn_name in ("get_default_persona_v3", "get_default_persona"):
                    fn = getattr(pm, fn_name, None)
                    if fn is not None:
                        try:
                            p = await self._maybe_await(fn(umo) if umo else fn())
                            pname = self._persona_name_of(p)
                            if pname:
                                clean_p = re.sub(r"[（(].*?[)）]", "", pname).strip()
                                if clean_p:
                                    if self_id:
                                        self._self_name_cache[self_id] = clean_p
                                    return clean_p
                        except Exception:
                            pass
            if persona_id:
                clean_p = re.sub(r"[（(].*?[)）]", "", str(persona_id)).strip()
                if clean_p and clean_p not in ("default", "[%None]"):
                    if self_id:
                        self._self_name_cache[self_id] = clean_p
                    return clean_p
        except Exception:
            pass

        try:
            if hasattr(event, "get_self_name") and callable(event.get_self_name):
                sname = str(event.get_self_name() or "").strip()
                if sname:
                    if self_id:
                        self._self_name_cache[self_id] = sname
                    return sname
        except Exception:
            pass

        return self_id or "Bot"

    @staticmethod
    def _extract_at_qqs(event: AstrMessageEvent) -> list[str]:
        msg_obj = getattr(event, "message_obj", None)
        components: list[Any] = []
        try:
            if hasattr(event, "get_messages") and callable(event.get_messages):
                components = list(event.get_messages() or [])
        except Exception:
            pass
        if not components and msg_obj is not None:
            components = list(getattr(msg_obj, "message", None) or [])

        at_qqs: list[str] = []
        for comp in components:
            comp_cls_name = comp.__class__.__name__.lower()
            comp_type = str(getattr(comp, "type", "") or "").lower()
            if (At is not None and isinstance(comp, At)) or comp_cls_name == "at" or comp_type == "at":
                qq_val = str(getattr(comp, "qq", "") or "").strip()
                if qq_val and qq_val.lower() != "all":
                    at_qqs.append(qq_val)
        return at_qqs

    async def _get_group_members_cached(self, event: AstrMessageEvent, group_id: str) -> set[str]:
        now = time.monotonic()
        cached = self._group_member_cache.get(group_id)
        if cached and (now - cached[0] < 300.0):
            return cached[1]
        try:
            res = await self._call_action(event, "get_group_member_list", group_id=int(group_id))
            members: set[str] = set()
            items = res if isinstance(res, list) else (res.get("data", []) if isinstance(res, dict) else [])
            for item in items:
                if isinstance(item, dict) and item.get("user_id") is not None:
                    members.add(str(item["user_id"]).strip())
            if members:
                self._group_member_cache[group_id] = (now, members)
                return members
        except Exception as exc:
            logger.debug(f"[LLM_like] get_group_member_list({group_id}) failed: {exc}")
        return cached[1] if cached else set()

    async def _detect_coord_context(
        self, event: AstrMessageEvent, at_qqs: list[str] | None = None
    ) -> dict[str, Any] | None:
        if not self._coord_enabled():
            return None
        group_id = str(event.get_group_id() or "").strip()
        if not group_id:
            return None

        self_id = self._get_self_id(event)
        if not self_id:
            return None

        coord_ids = self._coord_bot_ids()
        if coord_ids and self_id not in coord_ids:
            return None

        at_list = at_qqs if at_qqs is not None else self._extract_at_qqs(event)
        if not coord_ids:
            health = await self._coord_get("/health", timeout_s=1.5)
            if health and isinstance(health.get("registered_bots"), dict):
                coord_ids = {str(k) for k in health["registered_bots"].keys() if str(k).isdigit()}
            if self_id:
                coord_ids.add(self_id)

        if at_list:
            mentioned_coord = {q for q in at_list if q in coord_ids} if coord_ids else set(at_list)
            if len(mentioned_coord) >= 2 and self_id in mentioned_coord:
                return {
                    "group_id": group_id,
                    "self_id": self_id,
                    "expected_count": len(mentioned_coord),
                }
            return None

        # Plain-text @Bot targeting a single bot should not trigger multi-bot merge
        if self._is_at_bot(event):
            return None

        min_bots = self._coord_min_bots()
        members = await self._get_group_members_cached(event, group_id)
        if members and coord_ids:
            present = members & coord_ids
            if len(present) < min_bots:
                return None
            return {
                "group_id": group_id,
                "self_id": self_id,
                "expected_count": len(present),
            }

        return None

    def _should_llm_decide(self) -> bool:
        """Return whether LLM should consider whether to give a like."""
        return bool(self._cfg("enable_llm_decision", True)) and bool(
            self._cfg("enable_autonomous_decision", True)
        )

    @classmethod
    def _normalize_message_text(cls, text: str) -> str:
        """Clean invisible characters and strip leading @mentions for reliable intent matching."""
        if not text:
            return ""
        cleaned = cls.RE_INVISIBLE_CHARS.sub("", text).strip()
        stripped = cls.RE_LEADING_MENTION.sub("", cleaned).strip()
        return stripped or cleaned

    def _is_at_bot(self, event: AstrMessageEvent) -> bool:
        """Check whether the message explicitly @mentions this bot (prerequisite for any like request)."""
        msg_obj = getattr(event, "message_obj", None)
        self_id_str = ""
        try:
            if hasattr(event, "get_self_id") and callable(event.get_self_id):
                self_id_str = str(event.get_self_id() or "").strip()
        except Exception:
            pass
        if not self_id_str and msg_obj is not None:
            self_id_str = str(getattr(msg_obj, "self_id", "") or "").strip()

        components: list[Any] = []
        try:
            if hasattr(event, "get_messages") and callable(event.get_messages):
                components = list(event.get_messages() or [])
        except Exception:
            pass
        if not components and msg_obj is not None:
            components = list(getattr(msg_obj, "message", None) or [])

        at_qqs: list[str] = []
        for comp in components:
            comp_cls_name = comp.__class__.__name__.lower()
            comp_type = str(getattr(comp, "type", "") or "").lower()
            if (At is not None and isinstance(comp, At)) or comp_cls_name == "at" or comp_type == "at":
                qq_val = str(getattr(comp, "qq", "") or "").strip()
                if qq_val and qq_val.lower() != "all":
                    at_qqs.append(qq_val)

        if self_id_str and self_id_str in at_qqs:
            return True

        # If message has explicit At components pointing only to other users, it did not @ this bot
        if at_qqs and self_id_str and self_id_str not in at_qqs:
            return False

        # Support plain-text @Bot (e.g. copy-pasted "@初芝 千岁... 可以给我主页点赞吗" or "@1077741521")
        raw_candidates: list[str] = []
        try:
            raw_str = str(event.get_message_str() or "").strip()
            if raw_str:
                raw_candidates.append(raw_str)
        except Exception:
            pass
        if msg_obj is not None:
            obj_str = str(getattr(msg_obj, "message_str", "") or "").strip()
            if obj_str and obj_str not in raw_candidates:
                raw_candidates.append(obj_str)
            raw_msg = getattr(msg_obj, "raw_message", None)
            if isinstance(raw_msg, dict):
                rm_str = str(raw_msg.get("raw_message", "") or "").strip()
                if rm_str and rm_str not in raw_candidates:
                    raw_candidates.append(rm_str)
            elif isinstance(raw_msg, str) and raw_msg.strip():
                if raw_msg.strip() not in raw_candidates:
                    raw_candidates.append(raw_msg.strip())

        full_text = " ".join(raw_candidates)
        cleaned_full = self.RE_INVISIBLE_CHARS.sub("", full_text).strip()
        if not cleaned_full or "@" not in cleaned_full:
            return False

        if self_id_str and f"@{self_id_str}" in cleaned_full:
            return True

        bot_names: set[str] = set()
        try:
            if hasattr(event, "get_self_name") and callable(event.get_self_name):
                sname = str(event.get_self_name() or "").strip()
                if sname:
                    bot_names.add(sname)
        except Exception:
            pass

        try:
            pm = getattr(self.context, "persona_manager", None)
            for attr_name in ("default_persona_v3", "default_persona"):
                val = getattr(pm, attr_name, None) if pm else None
                pname = self._persona_name_of(val) if val else ""
                if pname:
                    base_pname = re.sub(r"[（(].*?[)）]", "", pname).strip()
                    if base_pname:
                        bot_names.add(base_pname)
        except Exception:
            pass

        bot_id_name_map: dict[str, list[str]] = {
            "1077741521": ["初芝 千岁", "初芝千岁", "千岁"],
            "2514095698": ["日向 彼方", "日向彼方", "彼方"],
            "3213772621": ["遊行寺 夜子", "遊行寺夜子", "游行寺 夜子", "游行寺夜子", "夜子"],
            "2579870940": ["二阶堂 真红", "二阶堂真红", "真红"],
            "3446181576": ["二阶堂 真红", "二阶堂真红", "真红"],
            "3265332156": ["菜乃花", "莲"],
            "2958806071": ["小黑"],
            "3878322016": ["小黑"],
            "3577268901": ["诗音"],
        }
        if self_id_str in bot_id_name_map:
            for alias in bot_id_name_map[self_id_str]:
                bot_names.add(alias)

        for name in bot_names:
            clean_name = self.RE_INVISIBLE_CHARS.sub("", name).strip()
            if not clean_name:
                continue
            no_space_name = re.sub(r"\s+", "", clean_name)
            if f"@{clean_name}" in cleaned_full or (
                no_space_name and f"@{no_space_name}" in re.sub(r"\s+", "", cleaned_full)
            ):
                return True

        return False

    def _is_unconditional_zanwo(self, event: AstrMessageEvent) -> bool:
        """Check if the message is a direct '赞我' without @mentioning any other user/bot."""
        msg_obj = getattr(event, "message_obj", None)
        self_id_str = ""
        try:
            if hasattr(event, "get_self_id") and callable(event.get_self_id):
                self_id_str = str(event.get_self_id() or "").strip()
        except Exception:
            pass
        if not self_id_str and msg_obj is not None:
            self_id_str = str(getattr(msg_obj, "self_id", "") or "").strip()

        components: list[Any] = []
        try:
            if hasattr(event, "get_messages") and callable(event.get_messages):
                components = list(event.get_messages() or [])
        except Exception:
            pass
        if not components and msg_obj is not None:
            components = list(getattr(msg_obj, "message", None) or [])

        for comp in components:
            comp_cls_name = comp.__class__.__name__.lower()
            comp_type = str(getattr(comp, "type", "") or "").lower()
            if (At is not None and isinstance(comp, At)) or comp_cls_name == "at" or comp_type == "at":
                qq_val = str(getattr(comp, "qq", "") or "").strip()
                if qq_val and qq_val.lower() != "all" and qq_val != self_id_str:
                    return False

        raw_str = ""
        try:
            raw_str = str(event.get_message_str() or "").strip()
        except Exception:
            pass
        if not raw_str and msg_obj is not None:
            raw_str = str(getattr(msg_obj, "message_str", "") or "").strip()

        cleaned_raw = self.RE_INVISIBLE_CHARS.sub("", raw_str).strip()
        if not cleaned_raw:
            return False

        # If raw text contains '@' (and wasn't @this_bot), do not treat as unconditional 赞我
        if "@" in cleaned_raw and not self._is_at_bot(event):
            return False

        norm_text = self._normalize_message_text(cleaned_raw)
        return bool(self.RE_UNCONDITIONAL_ZANWO.search(norm_text))

    def _is_directed_at_other_human(self, event: AstrMessageEvent, text: str) -> bool:
        """Check if a group message neither @mentions this bot nor is an unconditional 赞我."""
        return not (self._is_at_bot(event) or self._is_unconditional_zanwo(event))

    def _resolve_target(self, event: AstrMessageEvent) -> tuple[int, str, bool]:
        """Resolve target QQ number, nickname, and whether target is the sender."""
        sender_id_str = str(event.get_sender_id() or "").strip()
        sender_name = str(event.get_sender_name() or "").strip() or "你"
        raw_text = str(event.get_message_str() or "").strip()
        norm_text = self._normalize_message_text(raw_text)

        msg_obj = getattr(event, "message_obj", None)
        components = getattr(msg_obj, "message", None) or []
        self_id_str = str(getattr(msg_obj, "self_id", "") or "").strip()

        explicit_qq_match = self.RE_EXPLICIT_QQ_ARG.search(norm_text)
        if explicit_qq_match:
            target_qq = explicit_qq_match.group(1)
            if target_qq != self_id_str:
                target_id = int(target_qq)
                is_self = target_qq == sender_id_str
                return target_id, (sender_name if is_self else f"QQ({target_id})"), is_self

        is_explicit_self = bool(self.RE_SELF_TARGET.search(norm_text))
        if not is_explicit_self:
            for comp in components:
                comp_cls_name = comp.__class__.__name__.lower()
                comp_type = str(getattr(comp, "type", "") or "").lower()
                if (At is not None and isinstance(comp, At)) or comp_cls_name == "at" or comp_type == "at":
                    target_qq = str(getattr(comp, "qq", "") or "").strip()
                    if target_qq and target_qq.isdigit() and target_qq != "all" and target_qq != self_id_str:
                        target_id = int(target_qq)
                        is_self = target_qq == sender_id_str
                        target_display = (
                            sender_name
                            if is_self
                            else str(getattr(comp, "name", "") or "").strip() or f"QQ({target_id})"
                        )
                        return target_id, target_display, is_self

        sender_id = int(sender_id_str) if sender_id_str.isdigit() else 0
        return sender_id, sender_name, True

    # ─── OneBot Action Call ─────────────────────────────────────────────
    async def _call_action(
        self,
        event: AstrMessageEvent,
        action: str,
        **params: Any,
    ) -> Any:
        """Call OneBot action with event bot or fallback to registered platform."""
        bot = getattr(event, "bot", None)

        call_action_fn = getattr(bot, "call_action", None) if bot else None
        if not callable(call_action_fn):
            api = getattr(bot, "api", None) if bot else None
            call_action_fn = getattr(api, "call_action", None) if api else None

        if not callable(call_action_fn):
            platform_manager = getattr(self.context, "platform_manager", None)
            if platform_manager is not None:
                try:
                    for inst in platform_manager.get_insts():
                        meta = getattr(inst, "meta", None)
                        if meta and getattr(meta(), "name", "") == "aiocqhttp":
                            client = getattr(inst, "get_client", None) or getattr(inst, "bot", None)
                            b = client() if callable(client) else client
                            if b:
                                call_action_fn = getattr(b, "call_action", None) or getattr(
                                    getattr(b, "api", None), "call_action", None
                                )
                                if callable(call_action_fn):
                                    break
                except Exception as exc:
                    logger.debug(f"[LLM_like] Failed to resolve bot from platform_manager: {exc}")

        if not callable(call_action_fn):
            raise RuntimeError("未找到可用的 OneBot (aiocqhttp) 客户端连接，无法调用点赞接口。")

        res = call_action_fn(action, **params)
        if inspect.isawaitable(res):
            res = await res
        return res

    # ─── Like Execution ────────────────────────────────────────────────
    async def _execute_send_like(
        self,
        event: AstrMessageEvent,
        target_id: int,
    ) -> tuple[int, int, str, str]:
        """Coalesce tool and hook requests for the same event, including failures."""
        lock = getattr(event, "_qq_like_lock", None)
        if lock is None:
            lock = event._qq_like_lock = asyncio.Lock()
        async with lock:
            previous = getattr(event, "_qq_like_result", None)
            if previous is not None:
                if previous[0] != target_id:
                    return 0, previous[1][1], "failed", "这条消息已经处理过其他点赞目标"
                return previous[1]
            result = await self._send_like_batches(event, target_id)
            event._qq_like_result = (target_id, result)
            return result

    async def _send_like_batches(
        self, event: AstrMessageEvent, target_id: int,
    ) -> tuple[int, int, str, str]:
        """Execute send_like in batches until max_likes or limit reached.

        Returns:
            (actual_likes, max_likes, status, error_detail)
            status: 'full_success' | 'partial_success' | 'already_maxed' | 'failed'
        """
        max_likes = max(1, int(self._cfg("max_likes", 50)))
        chunk_size = max(1, int(self._cfg("chunk_size", 10)))

        actual_likes = 0
        limit_keywords = ("上限", "超过", "频繁", "已达", "每天最多", "满", "limit", "max", "reach")

        while actual_likes < max_likes:
            batch_times = min(chunk_size, max_likes - actual_likes)
            try:
                ret = await self._call_action(
                    event,
                    "send_like",
                    user_id=target_id,
                    times=batch_times,
                )

                ret_code = 0
                msg = ""
                if isinstance(ret, dict):
                    ret_code = ret.get("retcode", 0)
                    msg = str(ret.get("msg") or ret.get("wording") or "")

                if ret_code != 0:
                    logger.info(f"[LLM_like] send_like retcode={ret_code}, msg={msg}")
                    event._qq_like_executed = True
                    if any(k in msg for k in limit_keywords):
                        if actual_likes > 0:
                            return actual_likes, max_likes, "partial_success", "已达今日上限"
                        return 0, max_likes, "already_maxed", "今日点赞已达上限"
                    return actual_likes, max_likes, ("partial_success" if actual_likes > 0 else "failed"), msg

                actual_likes += batch_times
                if actual_likes < max_likes:
                    await asyncio.sleep(0.35)
            except Exception as exc:
                err_text = str(exc)
                logger.warning(f"[LLM_like] send_like exception: {err_text}")
                is_limit_error = any(k in err_text for k in limit_keywords)
                event._qq_like_executed = True
                if is_limit_error:
                    if actual_likes > 0:
                        return actual_likes, max_likes, "partial_success", "已达今日上限"
                    return 0, max_likes, "already_maxed", "今日点赞已达上限"
                if actual_likes > 0:
                    return actual_likes, max_likes, "partial_success", err_text
                return 0, max_likes, "failed", err_text

        event._qq_like_executed = True
        return actual_likes, max_likes, "full_success", ""

    # ─── Persona Prompt Helpers ────────────────────────────────────────
    @staticmethod
    async def _maybe_await(val: Any) -> Any:
        if inspect.isawaitable(val):
            return await val
        return val

    @staticmethod
    def _extract_persona_prompt(obj: Any) -> str:
        if obj is None:
            return ""
        try:
            if hasattr(obj, "get"):
                for key in ("prompt", "system_prompt"):
                    try:
                        v = obj.get(key)
                    except Exception:
                        v = None
                    if v:
                        return str(v)
        except Exception:
            pass
        for attr in ("system_prompt", "prompt"):
            try:
                v = getattr(obj, attr, None)
            except Exception:
                v = None
            if v:
                return str(v)
        return ""

    @staticmethod
    def _persona_name_of(obj: Any) -> str:
        if obj is None:
            return ""
        try:
            if hasattr(obj, "get"):
                for key in ("name", "id", "persona_id"):
                    v = obj.get(key)
                    if v:
                        return str(v)
        except Exception:
            pass
        for attr in ("name", "id", "persona_id"):
            v = getattr(obj, attr, None)
            if v:
                return str(v)
        return ""

    async def _resolve_persona_prompt(self, pm: Any, persona_id: str | None, umo: str) -> str:
        """Resolve persona prompt across different AstrBot versions."""
        if persona_id and persona_id not in ("default", "[%None]"):
            for method_name in ("get_persona_v3_by_id", "get_persona_by_id", "get_persona"):
                fn = getattr(pm, method_name, None)
                if fn is None:
                    continue
                try:
                    persona = await self._maybe_await(fn(persona_id))
                    prompt = self._extract_persona_prompt(persona)
                    if prompt:
                        return prompt
                except Exception:
                    continue
            for attr_name in ("personas_v3", "personas"):
                for persona in getattr(pm, attr_name, None) or []:
                    if self._persona_name_of(persona) == persona_id:
                        prompt = self._extract_persona_prompt(persona)
                        if prompt:
                            return prompt
            get_all = getattr(pm, "get_all_personas", None)
            if get_all is not None:
                try:
                    for persona in await self._maybe_await(get_all()):
                        if self._persona_name_of(persona) == persona_id:
                            prompt = self._extract_persona_prompt(persona)
                            if prompt:
                                return prompt
                except Exception:
                    pass

        for method_name in ("get_default_persona_v3", "get_default_persona"):
            fn = getattr(pm, method_name, None)
            if fn is None:
                continue
            try:
                for arg in (umo, None):
                    try:
                        persona = await self._maybe_await(fn(arg) if arg else fn())
                        prompt = self._extract_persona_prompt(persona)
                        if prompt:
                            return prompt
                    except TypeError:
                        continue
            except Exception:
                continue

        for attr_name in ("default_persona_v3", "default_persona"):
            val = getattr(pm, attr_name, None)
            prompt = self._extract_persona_prompt(val)
            if prompt:
                return prompt

        return ""

    async def _get_persona_prompt(self, event: AstrMessageEvent) -> str:
        """Get the currently effective persona system prompt for this event/session."""
        umo = getattr(event, "unified_msg_origin", None)
        persona_id = None

        conversation = getattr(event, "conversation", None)
        if conversation is not None:
            persona_id = getattr(conversation, "persona_id", None)

        if not persona_id:
            msg_obj = getattr(event, "message_obj", None)
            if msg_obj is not None:
                session = getattr(msg_obj, "session", None)
                if session is not None:
                    persona_id = getattr(session, "persona_id", None)

        pm = getattr(self.context, "persona_manager", None)
        if pm is not None:
            try:
                return await self._resolve_persona_prompt(pm, persona_id, umo)
            except Exception as exc:
                logger.debug(f"[LLM_like] Failed to resolve persona prompt: {exc}")

        return ""

    async def _like_persona(self, event: AstrMessageEvent) -> str:
        """Select the current character's voice and like preferences for this interaction."""
        persona = await self._get_persona_prompt(event)
        if not persona:
            return ""
        lines = [
            line.strip()[:220] for line in persona.splitlines()
            if re.search(r"你是|姓名|角色名|性格标签|说话方式|口癖|语言风格|称呼习惯|语气词|自称|常用语|呼姆|名片赞|求赞|点赞", line)
            and not re.search(r"\[ACTION:|<system_reminder>|ASTRBOT_MEME_PLUGIN|&&", line, re.I)
        ]
        return "\n".join(lines[:12]) if lines else persona.strip()[:600]

    @classmethod
    def _valid_reaction(cls, text: str) -> bool:
        """Only allow short dialogue through to the display and speech plugin."""
        if not text or cls.RE_META_REPLY.search(text) or re.search(r"<(?:think|thought|analysis)\b", text, re.I):
            return False
        return 0 < len(cls._clean_display_text(text)) <= 120 and len(text) <= 450

    # ─── GENIE Voice Plugin Integration ────────────────────────────────
    def _find_genie(self) -> Any | None:
        """Find loaded and active genie voice plugin instance."""
        try:
            get_all = getattr(self.context, "get_all_stars", None)
            if get_all is None:
                return None
            for md in get_all():
                if not getattr(md, "activated", True):
                    continue
                if not getattr(md, "star_cls", None):
                    continue
                name = (getattr(md, "name", "") or "").lower()
                root = (getattr(md, "root_dir_name", "") or "").lower()
                if name in ("genie", "astrbot_plugin_genie") or root in (
                    "genie",
                    "astrbot_plugin_genie",
                ):
                    return md.star_cls
        except Exception as exc:
            logger.warning(f"[LLM_like] 查找 genie 语音插件失败: {exc}")
        return None

    def _is_genie_active(self, event: AstrMessageEvent) -> bool:
        """检查当前会话与环境下是否启用了语音插件。"""
        genie = self._find_genie()
        if genie is None:
            return False
        try:
            sid = str(getattr(event, "unified_msg_origin", None) or "default")
            if hasattr(genie, "data_manager") and hasattr(genie.data_manager, "is_tts_disabled"):
                if genie.data_manager.is_tts_disabled(sid):
                    return False
            if hasattr(genie, "_should_auto_tts"):
                if not genie._should_auto_tts(event, sid):
                    return False
            if hasattr(genie, "prompt_injection_enabled") and not genie.prompt_injection_enabled:
                return False
            return True
        except Exception:
            return False

    @classmethod
    def _clean_display_text(cls, text: str) -> str:
        """未开启语音插件时，清洗提取纯中文单语言，彻底剥除动作标签、日文标签与假名行。"""
        if not text:
            return ""
        text = cls.RE_ACTION_TAG.sub("", text).strip()
        zh_matches = re.findall(r"<zh>(.*?)</zh>", text, re.DOTALL | re.IGNORECASE)
        if zh_matches:
            return "\n".join(m.strip() for m in zh_matches if m.strip())
        cleaned = re.sub(r"<ja>[\s\S]*?</ja>", "", text, flags=re.IGNORECASE)
        cleaned = re.sub(r"<think>[\s\S]*?</think>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<thought>[\s\S]*?</thought>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"</?[A-Za-z_][^<>]*>", "", cleaned).strip()
        lines = []
        kana_re = re.compile(r"[぀-ゟ゠-ヿ]")
        cjk_re = re.compile(r"[一-鿿]")
        for line in cleaned.splitlines():
            line_s = line.strip()
            if not line_s:
                continue
            if kana_re.search(line_s) and not cjk_re.search(line_s):
                continue
            lines.append(line_s)
        res = "\n".join(lines).strip()
        return res or cleaned

    async def _finalize_reply_text(self, event: AstrMessageEvent, raw_text: str) -> str:
        """Pass reply text through genie TTS if active, otherwise clean to Chinese text."""
        if not self._valid_reaction(raw_text):
            return ""
        cleaned_raw = self.RE_ACTION_TAG.sub("", raw_text or "").strip()
        if cleaned_raw.startswith(('"', "“")) and cleaned_raw.endswith(('"', "”")):
            cleaned_raw = cleaned_raw[1:-1].strip()

        if self._is_genie_active(event):
            genie = self._find_genie()
            if genie is not None:
                try:
                    voice_plugin_reply = getattr(genie, "voice_plugin_reply", None)
                    if callable(voice_plugin_reply):
                        display = await voice_plugin_reply(event, cleaned_raw)
                        if display:
                            return display
                except Exception as exc:
                    logger.warning(f"[LLM_like] genie 语音处理失败，退回单语言展示: {exc}")

        return self._clean_display_text(cleaned_raw)

    # ─── LLM Reaction (After Like Execution) ───────────────────────────
    async def _generate_reaction(
        self,
        event: AstrMessageEvent,
        target_name: str,
        is_self: bool,
        actual_likes: int,
        max_likes: int,
        status: str,
        error_detail: str,
    ) -> str:
        """调用 LLM 生成角色反应。开启语音插件时走双语+日文TTS，未开启时严格输出单语言中文。"""
        if not self._cfg("enable_llm_reaction", True):
            return ""

        target_desc = "用户本人" if is_self else f"用户指定的群友「{target_name}」"

        if status == "full_success":
            status_desc = f"你刚刚成功为{target_desc}送出了 {actual_likes} 个名片赞，已达到本次点赞上限。"
        elif status == "partial_success":
            status_desc = f"你为{target_desc}送出了 {actual_likes} 个赞，实际送出数量以此为准。"
        elif status == "already_maxed":
            status_desc = f"你刚刚答应为{target_desc}点赞，但调用接口时系统提示今日为TA点的赞已经达到上限（已点满，本次送出 0 个赞），只能明天再点。"
        else:
            status_desc = f"你尝试为{target_desc}点赞时操作失败，原因：{error_detail}。"

        guide = str(self._cfg("custom_prompt_guide", "") or "").strip()
        guide_note = f"\n额外指令要求：{guide}" if guide else ""

        sender_name = str(event.get_sender_name() or "").strip() or "用户"
        prompt = (
            f"【系统事件】：用户「{sender_name}」向你请求点赞。\n"
            f"事件结果：{status_desc}\n"
            f"请根据你当前的人设、性格与说话风格，直接对用户做出一句自然的口语反应（可包含撒娇、感谢、调侃、炫耀、吐槽、暖心提醒明天再来等）。\n"
            f"{guide_note}\n"
            f"重要要求：直接输出要说的话，不要带任何动作前缀、旁白、内心注释或多余说明。"
        )

        try:
            umo = getattr(event, "unified_msg_origin", None)
            provider = self.context.get_using_provider(umo)
            if provider is not None:
                persona_prompt = await self._like_persona(event)
                is_voice_active = self._is_genie_active(event)
                genie = self._find_genie() if is_voice_active else None

                if is_voice_active and genie is not None:
                    try:
                        hint = genie.build_prompt_injection_hint() or ""
                        if hint:
                            persona_prompt = f"{persona_prompt or ''}{hint}"
                        req_prompt = (
                            f"{prompt}\n"
                            "【特别输出规范】：必须同时严格输出 <zh>中文回复</zh> 与 <ja>日本語の返信</ja> 两种语言标签格式，"
                            "<ja> 标签内必须为地道日语台词（严禁任何英文或动作括号；所有名字、昵称与用户ID必须一律使用纯正日语读法并将中文昵称/ID/生僻字展开写成平假名或片假名，如小茉->こまり、若曦->アガサシ，严禁按中文普通话拼音或中文数字读法转写）。"
                        )
                    except Exception as exc:
                        logger.warning(f"[LLM_like] 读取 genie 双语注入提示失败: {exc}")
                        req_prompt = prompt
                else:
                    req_prompt = (
                        f"{prompt}\n"
                        "【语言输出要求】：当前未启用语音功能，请直接且仅使用自然流畅的纯中文单语言回复，"
                        "严禁输出任何日文翻译、日文假名或多语言结构，直接输出纯中文内容以节省token。"
                    )

                resp = await provider.text_chat(
                    prompt=req_prompt,
                    session_id=None,
                    contexts=[],
                    image_urls=[],
                    system_prompt=persona_prompt or None,
                )
                text = (resp.completion_text or "").strip()
                if self._valid_reaction(text):
                    spoken = self._clean_display_text(text)
                    amounts = re.findall(r"(\d+)\s*(?:个|次)?(?:名片)?赞", spoken)
                    wrong_count = any(int(n) != actual_likes for n in amounts)
                    claims_success = re.search(r"点好啦|点好了|送出(?:了)?\s*[1-9]|已(?:为你|经)?点赞成功", spoken)
                    claims_failure = re.search(r"没(?:有)?(?:给你)?点|点赞失败|点不了|没能点赞", spoken)
                    if not wrong_count and not (claims_success if actual_likes == 0 else claims_failure):
                        return await self._finalize_reply_text(event, text)
        except Exception as exc:
            logger.warning("[LLM_like] Like reaction failed: %s", type(exc).__name__)
        if actual_likes:
            return f"本次送出 {actual_likes} 个名片赞。"
        if status == "already_maxed":
            return "今天的名片赞已经点满了。"
        return "这次点赞没有成功。"

    @staticmethod
    def _format_merged_like_summary(
        results: list[dict[str, Any]], target_name: str, is_self: bool
    ) -> str:
        total_likes = sum(int(r.get("actual_likes") or 0) for r in results)
        target_label = "你" if is_self else target_name
        lines = [f"【名片赞汇总】已为{target_label}累计送出 {total_likes} 赞（共 {len(results)} 位响应）"]
        for r in results:
            bname = str(r.get("bot_name") or r.get("bot_id") or "Bot")
            actual = int(r.get("actual_likes") or 0)
            status = str(r.get("status") or "")
            if not r.get("liked", True) or status == "rejected":
                lines.append(f"• {bname}：暂未点赞")
            elif status == "full_success":
                lines.append(f"• {bname}：+{actual} 赞")
            elif status == "partial_success":
                lines.append(f"• {bname}：+{actual} 赞（今日已达上限）")
            elif status == "already_maxed":
                lines.append(f"• {bname}：今日已达上限")
            elif status == "timeout":
                lines.append(f"• {bname}：执行超时未回报")
            else:
                err = str(r.get("error_detail") or "").strip()
                short_err = (err[:24] + "…") if len(err) > 24 else (err or "失败")
                lines.append(f"• {bname}：未完成（{short_err}）")
        return "\n".join(lines)

    async def _generate_merged_reaction(
        self,
        event: AstrMessageEvent,
        target_name: str,
        is_self: bool,
        results: list[dict[str, Any]],
    ) -> str:
        """Generate one concise persona reaction line for merged multi-bot like summary."""
        if not self._cfg("enable_llm_reaction", True):
            return ""

        total_likes = sum(int(r.get("actual_likes") or 0) for r in results)
        success_count = sum(1 for r in results if int(r.get("actual_likes") or 0) > 0)
        maxed_count = sum(1 for r in results if str(r.get("status") or "") == "already_maxed")
        target_desc = "用户本人" if is_self else f"用户指定的群友「{target_name}」"
        sender_name = str(event.get_sender_name() or "").strip() or "用户"
        guide = str(self._cfg("custom_prompt_guide", "") or "").strip()
        guide_note = f"\n额外指令要求：{guide}" if guide else ""

        prompt = (
            f"【系统事件】：群聊内用户「{sender_name}」请求大家点赞，群内 {len(results)} 位机器人同伴已经一并完成处理，"
            f"其中 {success_count} 位成功点赞、累计为{target_desc}送出 {total_likes} 个名片赞"
            f"{f'（另有 {maxed_count} 位今日点赞已达上限）' if maxed_count else ''}。\n"
            "现在由你作为代表统一回复一句即可。请用你当前的人设性格自然地对用户说一句话（可提及大家一起帮他/她点完赞了、调侃或提醒明天再来等）。\n"
            "重要要求：系统会在你的台词下方自动附带每位同伴的点赞数字清单，因此你只需要说出自然的口语台词，不要自己逐一列举名字和数字清单，也不要加引号或多余说明。"
            f"{guide_note}"
        )

        try:
            umo = getattr(event, "unified_msg_origin", None)
            provider = self.context.get_using_provider(umo)
            if provider is not None:
                persona_prompt = await self._like_persona(event)
                is_voice_active = self._is_genie_active(event)
                genie = self._find_genie() if is_voice_active else None
                if is_voice_active and genie is not None:
                    try:
                        hint = genie.build_prompt_injection_hint() or ""
                        if hint:
                            persona_prompt = f"{persona_prompt or ''}{hint}"
                        req_prompt = (
                            f"{prompt}\n"
                            "【特别输出规范】：必须同时严格输出 <zh>中文回复</zh> 与 <ja>日本語の返信</ja> 两种语言标签格式，"
                            "<ja> 标签内必须为地道日语台词（严禁任何英文或动作括号；所有名字、昵称与用户ID必须一律使用纯正日语读法并将中文昵称/ID/生僻字展开写成平假名或片假名，如小茉->こまり、若曦->アガサシ，严禁按中文普通话拼音或中文数字读法转写）。"
                        )
                    except Exception:
                        req_prompt = prompt
                else:
                    req_prompt = (
                        f"{prompt}\n"
                        "【语言输出要求】：当前未启用语音功能，请直接且仅使用自然流畅的纯中文单语言回复，"
                        "严禁输出任何日文翻译、日文假名或多语言结构，直接输出纯中文内容以节省token。"
                    )

                resp = await provider.text_chat(
                    prompt=req_prompt,
                    session_id=None,
                    contexts=[],
                    image_urls=[],
                    system_prompt=persona_prompt or None,
                )
                text = (resp.completion_text or "").strip()
                if text:
                    return await self._finalize_reply_text(event, text)
        except Exception as exc:
            logger.warning(f"[LLM_like] 合并回复 LLM 响应生成失败: {exc}")
        return ""

    # ─── Autonomous Decision & Generation ──────────────────────────────
    async def _decide_and_generate_reaction(
        self,
        event: AstrMessageEvent,
        target_name: str,
        sender_name: str,
        raw_text: str,
        is_self: bool,
        challenge_ctx: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        """让 LLM 结合人设与上下文自主考虑给不给点赞，并生成反应台词（返回 should_like 与原始模型台词）。"""
        target_desc = f"用户本人「{sender_name}」" if is_self else f"用户「{sender_name}」指定的群友「{target_name}」"
        clean_user_text = self._normalize_message_text(raw_text) or raw_text

        history_note = ""
        if challenge_ctx:
            prev_user = challenge_ctx.get("user_text", "")
            prev_bot = challenge_ctx.get("bot_reply", "")
            history_note = (
                f"【前情提要】：\n"
                f"刚才对方曾向你求赞说：『{prev_user}』，当时你暂时拒绝或提出了条件：『{prev_bot}』。\n"
                f"现在对方继续回应了你：『{clean_user_text}』。\n"
            )

        prompt = (
            f"【对话求赞事件】：\n"
            f"{history_note}"
            f"{target_desc}刚刚对你发送了：『{clean_user_text}』，对方正在向你要 QQ 名片赞/主页赞（或回应你刚才提出的点赞条件）。\n"
            f"请完全基于你当前的人设性格、心情、与对方的互动氛围，以及对方说话的态度（例如是礼貌诚恳、撒娇讨好、兑现了条件，还是敷衍命令），自主考虑决定你这次【给不给TA点赞】：\n"
            f"【决策与输出格式要求】：\n"
            f"1. 如果你考虑后决定【给TA点赞】（例如对方态度好、讨你欢心、满足了你的要求，或者你心情不错/嘴硬心软勉为其难答应），请在第一行最开头输出 [ACTION:LIKE]，紧接着输出你的口语回复台词（如爽快答应、傲娇表示勉为其难、要求对方也回赞你等）；\n"
            f"2. 如果你考虑后决定【暂时不给/拒绝点赞】（例如觉得对方太敷衍、想傲娇逗逗对方、或要求对方先夸你/叫你好听的才给赞），请在第一行最开头输出 [ACTION:REJECT]，紧接着输出你的口语回复台词（如傲娇拒绝、调侃戏弄、提出交换条件等）；\n"
            f"特别提示：[ACTION:LIKE] 与 [ACTION:REJECT] 仅为系统动作标记，随后的台词必须直接为自然的角色对话，严禁包含任何思考过程或多余解释。"
        )

        guide = str(self._cfg("custom_prompt_guide", "") or "").strip()
        if guide:
            prompt += f"\n额外决策与人设要求：{guide}"

        umo = getattr(event, "unified_msg_origin", None)
        provider = self.context.get_using_provider(umo)
        if provider is None:
            return False, ""

        try:
            persona_prompt = await self._like_persona(event)
            is_voice_active = self._is_genie_active(event)
            genie = self._find_genie() if is_voice_active else None

            if is_voice_active and genie is not None:
                try:
                    hint = genie.build_prompt_injection_hint() or ""
                    if hint:
                        persona_prompt = f"{persona_prompt or ''}{hint}"
                    req_prompt = (
                        f"{prompt}\n"
                        "【特别输出规范】：动作标签后的台词部分，必须同时严格输出 <zh>中文回复</zh> 与 <ja>日本語の返信</ja> 两种语言标签格式，"
                        "<ja> 标签内必须为地道日语台词（严禁任何英文或动作括号；所有名字、昵称与用户ID必须一律使用纯正日语读法并将中文昵称/ID/生僻字展开写成平假名或片假名，如小茉->こまり、若曦->アガサシ，严禁按中文普通话拼音或中文数字读法转写）。"
                    )
                except Exception as exc:
                    logger.warning(f"[LLM_like] 读取 genie 双语注入提示失败: {exc}")
                    req_prompt = prompt
            else:
                req_prompt = (
                    f"{prompt}\n"
                    "【语言输出要求】：动作标签后的回复台词，请直接且仅使用自然流畅的纯中文单语言对白，"
                    "严禁输出任何日文翻译、日文假名或多语言结构，直接输出纯中文内容以节省token。"
                )

            for attempt in range(2):
                resp = await provider.text_chat(
                    prompt=req_prompt,
                    session_id=None,
                    contexts=[],
                    image_urls=[],
                    system_prompt=persona_prompt or None,
                )
                text = (resp.completion_text or "").strip()
                tags = list(self.RE_ACTION_TAG.finditer(text))
                if len(tags) == 1 and tags[0].start() == 0:
                    reply = text[tags[0].end():].strip()
                    if self._valid_reaction(reply):
                        return tags[0].group(1).upper() == "LIKE", reply
                logger.warning("[LLM_like] Invalid like decision, attempt=%d", attempt + 1)
                if not attempt:
                    req_prompt = (
                        f"对方的求赞消息为『{clean_user_text}』。\n{history_note}"
                        f"你只负责决定是否给{target_desc}点赞。执行由 QQ 插件负责。"
                        "只输出一个开头标记 [ACTION:LIKE] 或 [ACTION:REJECT]，紧接一句简短口语，"
                        "不要解释模型能力、指令或决策过程。"
                        + ("台词格式为 <zh>中文</zh><ja>日文</ja>。" if is_voice_active else "")
                        + (f"\n{guide}" if guide else "")
                    )
            return False, ""
        except Exception as exc:
            logger.warning(f"[LLM_like] 决策判断 LLM 调用失败: {exc}")
            return False, ""

    @staticmethod
    def _claim_event(event: AstrMessageEvent) -> bool:
        """Prevent duplicate execution across command and plain message handlers."""
        if getattr(event, "_qq_like_claimed", False):
            return True
        event._qq_like_claimed = True
        return False

    @staticmethod
    def _cooldown_key(event: AstrMessageEvent, sender_id: str) -> tuple[str, str]:
        """Isolate cooldown and in-flight locks per group or private chat."""
        group_id = str(event.get_group_id() or "").strip()
        scope = f"g:{group_id}" if group_id else "private"
        return (scope, sender_id)

    # ─── Unified Execution Pipeline (Direct Unconditional Flow) ────────
    async def _handle_like_flow(
        self, event: AstrMessageEvent, coord_ctx: dict[str, Any] | None = None
    ):
        """Unconditional like execution with cooldown and message yielding."""
        sender_id_str = str(event.get_sender_id() or "").strip()
        if not sender_id_str:
            return

        cd_key = self._cooldown_key(event, sender_id_str)
        now = time.time()
        cd = max(1, int(self._cfg("cooldown_seconds", 10)))
        last_time = self._user_last_triggered.get(cd_key, 0.0)

        if cd_key in self._in_flight_users:
            return

        if now - last_time < cd:
            return

        self._in_flight_users.add(cd_key)
        self._user_last_triggered[cd_key] = now

        try:
            target_id, target_name, is_self = self._resolve_target(event)
            if not target_id:
                self._in_flight_users.discard(cd_key)
                return

            batch_id = ""
            is_late_duplicate = False
            self_name = ""
            if coord_ctx is not None:
                self_name = await self._get_self_display_name(event)
                join_resp = await self._coord_post(
                    "/coord/like/join",
                    {
                        "group_id": coord_ctx["group_id"],
                        "sender_id": sender_id_str,
                        "action_key": "like:zanwo",
                        "bot_id": coord_ctx["self_id"],
                        "bot_name": self_name,
                        "expected_count": coord_ctx["expected_count"],
                        "join_window_ms": int(self._cfg("coord_join_window_ms", 1500)),
                    },
                    timeout_s=2.0,
                )
                if join_resp and join_resp.get("ok"):
                    if join_resp.get("late_duplicate"):
                        is_late_duplicate = True
                    else:
                        batch_id = str(join_resp.get("batch_id") or "")

            actual_likes, max_likes, status, err_detail = await self._execute_send_like(
                event,
                target_id,
            )

            if is_late_duplicate:
                logger.info(
                    f"[LLM_like] late_duplicate silent like completed for {target_name}({target_id}): "
                    f"actual={actual_likes}, status={status}"
                )
                self._in_flight_users.discard(cd_key)
                return

            reply_text = ""
            if batch_id and coord_ctx is not None:
                wait_ms = max(1000, int(self._cfg("coord_wait_timeout_ms", 6000)))
                fin_resp = await self._coord_post(
                    "/coord/like/finish",
                    {
                        "batch_id": batch_id,
                        "bot_id": coord_ctx["self_id"],
                        "bot_name": self_name,
                        "actual_likes": actual_likes,
                        "max_likes": max_likes,
                        "status": status,
                        "error_detail": err_detail,
                        "liked": True,
                        "wait_timeout_ms": wait_ms,
                    },
                    timeout_s=(wait_ms / 1000.0) + 3.0,
                )
                if fin_resp and fin_resp.get("ok"):
                    if not fin_resp.get("is_leader"):
                        self._in_flight_users.discard(cd_key)
                        return
                    results = fin_resp.get("results") or []
                    summary_text = self._format_merged_like_summary(results, target_name, is_self)
                    reaction_line = await self._generate_merged_reaction(
                        event, target_name=target_name, is_self=is_self, results=results
                    )
                    reply_text = f"{reaction_line}\n\n{summary_text}" if reaction_line else summary_text

            if not reply_text:
                reply_text = await self._generate_reaction(
                    event,
                    target_name=target_name,
                    is_self=is_self,
                    actual_likes=actual_likes,
                    max_likes=max_likes,
                    status=status,
                    error_detail=err_detail,
                )

            group_id = event.get_group_id()
            at_sender = bool(self._cfg("at_sender", False))
            self._in_flight_users.discard(cd_key)
            if not reply_text:
                return

            if group_id and at_sender and At is not None and Plain is not None:
                chain = [At(qq=int(sender_id_str)), Plain(f" {reply_text}")]
                yield event.chain_result(chain)
            else:
                yield event.plain_result(reply_text)
        except Exception as exc:
            logger.exception(f"[LLM_like] 处理点赞流程发生异常: {exc}")
        finally:
            self._in_flight_users.discard(cd_key)

    # ─── Autonomous Decision Flow (LLM Considers Whether to Like) ──────
    async def _handle_autonomous_flow(
        self,
        event: AstrMessageEvent,
        challenge_ctx: dict[str, Any] | None = None,
        notify_cooldown: bool = False,
        coord_ctx: dict[str, Any] | None = None,
    ):
        """Autonomous decision flow: Let LLM consider whether to give a like or reject based on persona."""
        sender_id_str = str(event.get_sender_id() or "").strip()
        if not sender_id_str:
            return

        cd_key = self._cooldown_key(event, sender_id_str)
        now = time.time()
        cd = max(1, int(self._cfg("cooldown_seconds", 10)))
        last_time = self._user_last_triggered.get(cd_key, 0.0)

        if cd_key in self._in_flight_users:
            return

        if now - last_time < cd:
            return

        self._in_flight_users.add(cd_key)
        self._user_last_triggered[cd_key] = now
        umo = str(getattr(event, "unified_msg_origin", None) or "default")
        challenge_key = (umo, sender_id_str)

        try:
            if challenge_ctx and challenge_ctx.get("target_id"):
                target_id = int(challenge_ctx["target_id"])
                target_name = str(challenge_ctx.get("target_name") or "你")
                is_self = bool(challenge_ctx.get("is_self", True))
            else:
                target_id, target_name, is_self = self._resolve_target(event)

            batch_id = ""
            is_late_duplicate = False
            self_name = ""
            if coord_ctx is not None:
                self_name = await self._get_self_display_name(event)
                join_resp = await self._coord_post(
                    "/coord/like/join",
                    {
                        "group_id": coord_ctx["group_id"],
                        "sender_id": sender_id_str,
                        "action_key": "like:multi_at",
                        "bot_id": coord_ctx["self_id"],
                        "bot_name": self_name,
                        "expected_count": coord_ctx["expected_count"],
                        "join_window_ms": int(self._cfg("coord_join_window_ms", 1500)),
                    },
                    timeout_s=2.0,
                )
                if join_resp and join_resp.get("ok"):
                    if join_resp.get("late_duplicate"):
                        is_late_duplicate = True
                    else:
                        batch_id = str(join_resp.get("batch_id") or "")

            raw_text = str(event.get_message_str() or "").strip()
            sender_name = str(event.get_sender_name() or "").strip() or "你"

            should_like, raw_reply_text = await self._decide_and_generate_reaction(
                event,
                target_name=target_name,
                sender_name=sender_name,
                raw_text=raw_text,
                is_self=is_self,
                challenge_ctx=challenge_ctx,
            )
            if not should_like and not raw_reply_text and not batch_id:
                if not is_late_duplicate and self._cfg("enable_llm_reaction", True):
                    yield event.plain_result("这次没能确认点赞，请稍后再试。")
                return

            actual_likes = 0
            max_likes = max(1, int(self._cfg("max_likes", 50)))
            status = "rejected"
            err_detail = ""

            if should_like and target_id:
                self._pending_like_challenges.pop(challenge_key, None)
                actual_likes, max_likes, status, err_detail = await self._execute_send_like(
                    event,
                    target_id,
                )
                logger.info(
                    f"[LLM_like] LLM考虑后同意为 {target_name}({target_id}) 点赞: "
                    f"actual={actual_likes}, max={max_likes}, status={status}"
                )
            elif raw_reply_text:
                logger.info(f"[LLM_like] LLM考虑后决定暂不为 {target_name}({target_id}) 点赞 (REJECT)")
                clean_bot_reply = self._clean_display_text(raw_reply_text)
                self._pending_like_challenges[challenge_key] = {
                    "time": time.time(),
                    "user_text": self._normalize_message_text(raw_text) or raw_text,
                    "bot_reply": clean_bot_reply,
                    "target_id": target_id,
                    "target_name": target_name,
                    "is_self": is_self,
                }
                self._user_last_triggered[cd_key] = max(0.0, now - cd + 2.0)

            if is_late_duplicate:
                logger.info(
                    f"[LLM_like] late_duplicate silent autonomous flow completed for {target_name}({target_id}): "
                    f"liked={bool(should_like and target_id)}, actual={actual_likes}, status={status}"
                )
                self._in_flight_users.discard(cd_key)
                return

            reply_text = ""
            if batch_id and coord_ctx is not None:
                wait_ms = max(1000, int(self._cfg("coord_wait_timeout_ms", 6000)))
                fin_resp = await self._coord_post(
                    "/coord/like/finish",
                    {
                        "batch_id": batch_id,
                        "bot_id": coord_ctx["self_id"],
                        "bot_name": self_name,
                        "actual_likes": actual_likes,
                        "max_likes": max_likes,
                        "status": status,
                        "error_detail": err_detail,
                        "liked": bool(should_like and target_id),
                        "wait_timeout_ms": wait_ms,
                    },
                    timeout_s=(wait_ms / 1000.0) + 3.0,
                )
                if fin_resp and fin_resp.get("ok"):
                    if not fin_resp.get("is_leader"):
                        self._in_flight_users.discard(cd_key)
                        return
                    results = fin_resp.get("results") or []
                    summary_text = self._format_merged_like_summary(results, target_name, is_self)
                    reaction_line = await self._generate_merged_reaction(
                        event, target_name=target_name, is_self=is_self, results=results
                    )
                    reply_text = f"{reaction_line}\n\n{summary_text}" if reaction_line else summary_text

            if not reply_text:
                if should_like and target_id:
                    if status != "full_success" or re.search(r"没(?:有)?(?:给你)?点|点赞失败|点不了|没能点赞", raw_reply_text):
                        reply_text = await self._generate_reaction(
                            event,
                            target_name=target_name,
                            is_self=is_self,
                            actual_likes=actual_likes,
                            max_likes=max_likes,
                            status=status,
                            error_detail=err_detail,
                        )
                    else:
                        reply_text = await self._finalize_reply_text(event, raw_reply_text)
                else:
                    reply_text = await self._finalize_reply_text(event, raw_reply_text)

            group_id = event.get_group_id()
            at_sender = bool(self._cfg("at_sender", False))
            self._in_flight_users.discard(cd_key)
            if not reply_text:
                return

            if group_id and at_sender and At is not None and Plain is not None:
                chain = [At(qq=int(sender_id_str)), Plain(f" {reply_text}")]
                yield event.chain_result(chain)
            else:
                yield event.plain_result(reply_text)
        except Exception as exc:
            logger.exception(f"[LLM_like] 自主点赞流程发生异常: {exc}")
        finally:
            self._in_flight_users.discard(cd_key)

    # ─── Commands ("赞我"免@固定同意，@Bot 要赞看Bot心情) ────────────────
    @filter.command("赞我", alias={"like", "点赞", "赞", "点名片赞", "名片赞", "给我点赞", "求赞", "主页赞", "主页点赞"})
    async def like_cmd(self, event: AstrMessageEvent):
        """【指令触发】直接发“赞我”免@且固定同意点赞；@Bot 要赞则由 LLM 看心情决定是否给赞。"""
        is_at_bot = self._is_at_bot(event)
        is_unconditional_zanwo = self._is_unconditional_zanwo(event)
        if not is_at_bot and not is_unconditional_zanwo:
            return
        raw_text = str(event.get_message_str() or "").strip()
        norm_text = self._normalize_message_text(raw_text)
        if norm_text and self.RE_META_EXCLUDE.search(norm_text):
            return
        if self._claim_event(event):
            return

        umo = str(getattr(event, "unified_msg_origin", None) or "default")
        sender_id_str = str(event.get_sender_id() or "").strip()
        challenge_key = (umo, sender_id_str)
        challenge_ctx = self._pending_like_challenges.get(challenge_key)
        if challenge_ctx and (time.time() - float(challenge_ctx.get("time", 0.0)) > 180.0):
            self._pending_like_challenges.pop(challenge_key, None)
            challenge_ctx = None

        # 未 @Bot 的直接指令“赞我”（或显式带 / 前缀的“/赞我”）固定同意点赞；@Bot 要赞才看 Bot 心情
        is_slash_zanwo = norm_text.startswith(("/", "~", "#", ".")) and bool(
            self.RE_UNCONDITIONAL_ZANWO.search(norm_text)
        )
        coord_ctx = await self._detect_coord_context(event)
        if (is_unconditional_zanwo and not is_at_bot) or is_slash_zanwo:
            self._pending_like_challenges.pop(challenge_key, None)
            async for res in self._handle_like_flow(event, coord_ctx=coord_ctx):
                yield res
        elif self._should_llm_decide():
            async for res in self._handle_autonomous_flow(
                event,
                challenge_ctx=challenge_ctx,
                notify_cooldown=True,
                coord_ctx=coord_ctx,
            ):
                yield res
        else:
            async for res in self._handle_like_flow(event, coord_ctx=coord_ctx):
                yield res
        event.stop_event()

    # ─── Plain Message Trigger ("赞我"免@固定同意，@Bot 要赞看心情) ──────
    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_plain_message(self, event: AstrMessageEvent):
        """【普通消息触发】直接发“赞我”免@且固定同意；@Bot 前提下支持一切形式的自然语言求赞并看心情决定。"""
        if not self._cfg("enable_plain_trigger", True):
            return
        if getattr(event, "_qq_like_claimed", False):
            return

        raw_text = str(event.get_message_str() or "").strip()
        if not raw_text:
            return

        norm_text = self._normalize_message_text(raw_text)
        if not norm_text or self.RE_META_EXCLUDE.search(norm_text):
            return

        is_at_bot = self._is_at_bot(event)
        is_unconditional_zanwo = self._is_unconditional_zanwo(event)
        if not is_at_bot and not is_unconditional_zanwo:
            return

        umo = str(getattr(event, "unified_msg_origin", None) or "default")
        sender_id_str = str(event.get_sender_id() or "").strip()
        challenge_key = (umo, sender_id_str)
        challenge_ctx = self._pending_like_challenges.get(challenge_key)
        if challenge_ctx and (time.time() - float(challenge_ctx.get("time", 0.0)) > 180.0):
            self._pending_like_challenges.pop(challenge_key, None)
            challenge_ctx = None

        # 1. 直接发送“赞我”指令（未 @Bot，或显式带 / 前缀）：固定同意点赞
        is_slash_zanwo = norm_text.startswith(("/", "~", "#", ".")) and bool(
            self.RE_UNCONDITIONAL_ZANWO.search(norm_text)
        )
        if (is_unconditional_zanwo and not is_at_bot) or is_slash_zanwo:
            if self._claim_event(event):
                return
            self._pending_like_challenges.pop(challenge_key, None)
            coord_ctx = await self._detect_coord_context(event)
            async for res in self._handle_like_flow(event, coord_ctx=coord_ctx):
                yield res
            event.stop_event()
            return

        # 2. @Bot 要赞（含 @Bot 口令与 @Bot 自然语言花式求赞）：看 Bot 心情决定是否给赞
        is_at_cmd = is_at_bot and bool(self.RE_LIKE_COMMAND.search(norm_text))
        is_natural = is_at_bot and bool(self.RE_LIKE_NATURAL.search(norm_text))

        if is_at_cmd:
            if self._claim_event(event):
                return
            coord_ctx = await self._detect_coord_context(event)
            if self._should_llm_decide():
                async for res in self._handle_autonomous_flow(
                    event,
                    challenge_ctx=challenge_ctx,
                    notify_cooldown=True,
                    coord_ctx=coord_ctx,
                ):
                    yield res
            else:
                async for res in self._handle_like_flow(event, coord_ctx=coord_ctx):
                    yield res
            event.stop_event()
            return

        if is_natural and self._cfg("enable_autonomous_decision", True):
            if self._claim_event(event):
                return
            coord_ctx = await self._detect_coord_context(event)
            async for res in self._handle_autonomous_flow(
                event,
                challenge_ctx=challenge_ctx,
                notify_cooldown=False,
                coord_ctx=coord_ctx,
            ):
                yield res
            event.stop_event()
            return

    # ─── Global LLM Hooks (Catch Any Creative/Indirect Like Request with @Bot) ───
    @filter.on_llm_request(priority=50)
    async def on_llm_request(self, event: AstrMessageEvent, req: Any) -> None:
        """在 @Bot 唤醒的常规 LLM 对话中注入点赞决策标记说明，让用户在 @Bot 前提下以任何方式要赞都能触发。"""
        if not self._cfg("enable_llm_tool", True) and not self._should_llm_decide():
            return
        if getattr(event, "_qq_like_claimed", False):
            return
        if not self._is_at_bot(event):
            return

        umo = str(getattr(event, "unified_msg_origin", None) or "default")
        sender_id_str = str(event.get_sender_id() or "").strip()
        challenge_key = (umo, sender_id_str)
        challenge_ctx = self._pending_like_challenges.get(challenge_key)
        if challenge_ctx and (time.time() - float(challenge_ctx.get("time", 0.0)) > 180.0):
            self._pending_like_challenges.pop(challenge_key, None)
            challenge_ctx = None

        challenge_line = ""
        if challenge_ctx:
            prev_user = challenge_ctx.get("user_text", "")
            prev_bot = challenge_ctx.get("bot_reply", "")
            challenge_line = (
                f"【待决求赞互动】：该用户刚才曾向你求赞（『{prev_user}』），你当时暂时拒绝或提出条件（『{prev_bot}』）。"
                "若对方本次发言满足了你的条件或打动了你，请包含 `[ACTION:LIKE]` 给TA点赞。\n"
            )

        guide = str(self._cfg("custom_prompt_guide", "") or "").strip()
        guide_line = f"额外点赞偏好要求：{guide}\n" if guide else ""
        like_instruction = (
            "\n【QQ名片赞/主页赞自主决策能力】\n"
            "你拥有为当前对话用户点 QQ 资料卡名片赞（主页赞）的能力。当用户在对话中以任何方式向你要赞、求赞、暗示想让你去TA主页/资料卡点赞、或者兑现了你之前提出的点赞条件时：\n"
            "请结合你的人设性格、心情与对方的态度，自主考虑给不给TA点赞：\n"
            "- 如果你决定【给TA点赞】，请在回复内容中包含 `[ACTION:LIKE]` 标记（系统会自动识别该标记并为对方送上满额名片赞，且会在展示前自动剥除该标记）；\n"
            "- 如果你决定【不给/暂时拒绝点赞】，请直接按人设拒绝或提出傲娇条件（可带 `[ACTION:REJECT]` 或不带标记）；\n"
            "- 如果当前对话与要赞/点赞无关，请正常回复，不要输出上述标记。\n"
            f"{challenge_line}{guide_line}"
        )
        current_sys = getattr(req, "system_prompt", "") or ""
        if "[ACTION:LIKE]" not in current_sys:
            req.system_prompt = f"{current_sys}{like_instruction}"

    @filter.on_llm_response(priority=99990)
    async def on_llm_response(self, event: AstrMessageEvent, response: Any) -> None:
        """解析常规对话 LLM 响应中的 [ACTION:LIKE] / [ACTION:REJECT] 标记，自动执行点赞并剥除标记。"""
        if not response:
            return
        text = getattr(response, "completion_text", None)
        if not text or not isinstance(text, str):
            return

        matches = list(self.RE_ACTION_TAG.finditer(text))
        if not matches:
            return

        should_like = len(matches) == 1 and matches[0].group(1).upper() == "LIKE"
        cleaned_text = self.RE_ACTION_TAG.sub("", text).strip()
        response.completion_text = cleaned_text

        umo = str(getattr(event, "unified_msg_origin", None) or "default")
        sender_id_str = str(event.get_sender_id() or "").strip()
        challenge_key = (umo, sender_id_str)

        if getattr(event, "_qq_like_claimed", False) or self.RE_META_REPLY.search(cleaned_text):
            return
        if should_like and self._is_at_bot(event) and not getattr(event, "_qq_like_executed", False):
            self._pending_like_challenges.pop(challenge_key, None)
            target_id, target_name, _ = self._resolve_target(event)
            if target_id:
                try:
                    actual_likes, max_likes, status, err_detail = await self._execute_send_like(
                        event,
                        target_id,
                    )
                    logger.info(
                        f"[LLM_like] 常规对话钩子触发点赞 {target_name}({target_id}): "
                        f"actual={actual_likes}, max={max_likes}, status={status}, err={err_detail}"
                    )
                except Exception as exc:
                    logger.warning(f"[LLM_like] 常规对话钩子执行点赞失败: {exc}")

    # ─── LLM Tool (Function Calling) ───────────────────────────────────
    @filter.llm_tool(name="send_qq_like")
    async def send_qq_like(
        self,
        event: AstrMessageEvent,
        target_qq: str = "",
    ) -> str:
        """给指定用户或当前发送者点 QQ 资料卡名片赞（主页赞，送上当日最大上限点赞）。当用户以任何方式求赞、要赞、希望得到名片赞/主页赞，或者询问你是否可以/愿不愿意给TA点赞，且你在人设上考虑后决定同意给TA点赞时调用此工具。如果你根据人设或当前情绪考虑后不想给TA点赞，则不要调用此工具。

        Args:
            target_qq(string): 要点赞的目标用户的QQ账号（纯数字字符串）。如果未指定或为空，默认给当前对话者点赞。
        """
        if not self._cfg("enable_llm_tool", True):
            return "点赞工具当前已在插件配置中禁用。"
        if not self._is_at_bot(event):
            return "未执行点赞：当前消息未 @ 提及机器人，仅在用户明确 @ 机器人要赞时才可点赞。"

        sender_id_str = str(event.get_sender_id() or "").strip()
        target_id_str = str(target_qq or "").strip()
        if not target_id_str or not target_id_str.isdigit():
            target_id_str = sender_id_str

        if not target_id_str or not target_id_str.isdigit():
            return "未找到有效的点赞目标 QQ 号。"

        target_id = int(target_id_str)
        is_self = target_id_str == sender_id_str
        target_desc = "对方" if is_self else f"用户(QQ:{target_id})"

        if getattr(event, "_qq_like_executed", False) and not getattr(event, "_qq_like_result", None):
            return "本条消息的点赞请求已处理，未重复执行。"

        actual_likes, max_likes, status, err_detail = await self._execute_send_like(
            event,
            target_id,
        )

        if status == "full_success":
            return f"点赞成功：已为{target_desc}送出 {actual_likes} 次名片赞（已达本次上限 {max_likes} 次）。请按照你的人设性格回复对方。"
        elif status == "partial_success":
            return f"已为{target_desc}送出 {actual_likes} 次名片赞。请按实际送出数量回复对方。"
        elif status == "already_maxed":
            return f"点赞提示：今日为{target_desc}的点赞已达上限（送出 0 次）。请按照你的人设性格告知对方今天已经点满啦、明天再来。"
        else:
            return f"点赞失败：{err_detail or '接口错误'}。请按照你的人设性格告知对方。"
