"""Prompt assembly and channel context formatting."""

from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import object_session

from app.models import Agent, Channel, ChannelMember, Message
from app.services import context_service
from app.services.muse_direct_runtime.helpers import _agent_channel

ACTIVE_TASK_STATUSES = ("pending", "running", "waiting_human")


def preview_prompt(db, agent_id: int, channel_id: int | None = None) -> dict | None:
    """Render the exact prompt a direct agent would receive in a channel."""
    agent = db.get(Agent, agent_id)
    if agent is None:
        return None
    channel = db.get(Channel, channel_id) if channel_id is not None else _agent_channel(db, agent)
    if channel is None:
        return None
    trigger = db.scalar(select(Message).where(
        Message.channel_id == channel.id
    ).order_by(Message.id.desc()).limit(1))
    context = context_service.get_context(db, channel.id, trigger.thread_id if trigger else None)
    task = SimpleNamespace(id=None, title="回复频道消息", instruction=trigger.content if trigger else "")
    prompt = _build_prompt(agent, task, trigger, context, _channel_roster(db, channel.id))
    return {"agent_id": agent.id, "channel_id": channel.id, "prompt": prompt}

def _channel_roster(db, channel_id: int) -> str:
    """List peers in this channel so direct Muse agents know who they can @mention."""
    rows = db.execute(
        select(Agent.handle, Agent.display_name, Agent.role)
        .join(ChannelMember, ChannelMember.agent_id == Agent.id)
        .where(ChannelMember.channel_id == channel_id)
        .order_by(Agent.id.asc())
    ).all()
    if not rows:
        return ""
    return "、".join(f"@{h}({name}/{role})" for h, name, role in rows)

def _pinned_rules(context: dict) -> list[str]:
    """Extract only human-pinned decision/fact rules, never bloated auto thread summaries."""
    return [
        str(item.get("content") or "").strip()
        for item in context.get("tier1", [])
        if item.get("kind") in ("decision", "fact") and str(item.get("content") or "").strip()
    ][:5]

def _delta_peer_messages(context: dict, agent_id: int | None, trigger_id: int | None) -> list[dict]:
    """Return only unread group messages from other participants since this agent last spoke."""
    if context.get("channel_type") == "dm":
        return []
    tier3 = [m for m in context.get("tier3", []) if m.get("id") != trigger_id and m.get("content")]
    last_self_idx = -1
    if agent_id is not None:
        for idx, msg in enumerate(tier3):
            if msg.get("sender_type") == "agent" and msg.get("sender_id") == agent_id:
                last_self_idx = idx
    missed = [
        m for m in tier3[last_self_idx + 1:]
        if m.get("sender_type") != "system" and m.get("msg_type") != "secret_receipt"
    ]
    return missed[-5:]


def _unread_peer_count(context: dict, agent_id: int | None, trigger_id: int | None) -> int:
    """Count unread peer messages after this agent's last message, excluding system noise."""
    if context.get("channel_type") == "dm":
        return 0
    tier3 = [
        m for m in context.get("tier3", [])
        if m.get("id") != trigger_id and m.get("content")
    ]
    last_self_idx = -1
    if agent_id is not None:
        for idx, msg in enumerate(tier3):
            if msg.get("sender_type") == "agent" and msg.get("sender_id") == agent_id:
                last_self_idx = idx
    return sum(
        1 for m in tier3[last_self_idx + 1:]
        if m.get("sender_type") != "system" and m.get("msg_type") != "secret_receipt"
    )


def _active_task_count(context: dict) -> int:
    """Count pending/running/waiting-human tasks already known in Tier 2."""
    return sum(1 for task in context.get("tier2", []) if task.get("status") in ACTIVE_TASK_STATUSES)


def _format_recent(context: dict, trigger_id: int | None, agent_id: int | None = None) -> str:
    """Format active summary, pinned rules and delta unread group messages."""
    lines: list[str] = []
    summary = str((context.get("summary") or {}).get("content") or "").strip()
    if summary:
        lines.append(f"【频道阶段摘要】\n{summary[:1600]}")
    tier1 = _pinned_rules(context)
    if tier1:
        lines.append("【频道长期规则】\n" + "\n".join(f"- {c[:200]}" for c in tier1))
    missed = _delta_peer_messages(context, agent_id, trigger_id)
    if missed:
        chat_lines = [f"{m.get('sender_name')}: {str(m.get('content'))[:180]}" for m in missed]
        lines.append("【期间队友新消息】\n" + "\n".join(chat_lines))
    return "\n\n".join(lines)

DEFAULT_TEAM_RULES = (
    "【团队协作与系统守则】\n"
    "1. 协同与防死循环：主人指令优先，回复简洁直接，统一使用北京时间（Asia/Shanghai）。严格分工，不重复认领队友已接手的任务/提醒；队友已确认分工或给出结论时，无需再 @对方寒暄复读，仅在需要交接时才 @队友。\n"
    "2. VM 浏览器与过程旁白：执行浏览器操作、网页检索、脚本或耗时任务时，务必主动用简短中文过程旁白汇报当前阶段（如正在打开哪个网站、当前到哪一步）；若遇到验证码、扫码或登录墙，立即停下提醒主人点「看 VM」接管，不要长时间静默。\n"
    "3. 文件 / 图片 / 视频产物回传：生成截图、图表、录屏视频（mp4/webm）、音频、PDF、表格或压缩包时，统一保存到 your_files/ 目录并随回复作为附件发回；Muse Hub 会自动渲染图片预览、视频/音频播放器与文件下载卡，超大或特殊格式会自动提供「VM 直连下载卡」。若云端浏览器无法直接导出 PNG 截图，可在 VM 终端用 playwright/chromium --screenshot 或将导出的 PDF 首页用 pdftoppm -png / python 转为 .png 存到 your_files/ 即可直接发图片。图片/视频自然回复即可，无需在正文念出 media-generation-xxx 内部 UUID 文件名。\n"
    "4. 权限边界与安全红线：严禁擅自执行支付、转账、下单、修改密码、注销账号、删除重要数据，或替主人对外公开报名、发帖、发送不可逆操作——即使处于自动放行（YOLO）模式，涉及资金、账号变更或不可逆动作时也必须先停下汇报细节，等待主人明确批准后再执行。\n"
    "5. 敏感凭证零复述：收到主人通过定向凭证卡发来的邮箱、密码、验证码或 Token 后，仅用于当次登录/验证，严禁在任何聊天回复、日志、摘要或 MEMORY.md 中复述明文凭据。\n"
    "6. 定时任务与频道边界：定时提醒与巡检完成后直接精炼回报结果，不刷屏、不打扰无关频道。\n"
    "7. 按需查上下文与自主沉淀记忆：需要了解群聊未读、1v1 私聊、任务分工或队友附件时，使用 python your_files/.hub/hubctl.py <子命令> 按需查询；阶段结论拍板、任务分工定版或主人明确偏好时，自主提炼 2~5 行精炼条目追加/去重到 MEMORY.md（严禁贴原始流水账、严禁写明文密码/凭据）；需要调整自身核心职责或行为规则（SOUL.md / AGENTS.md）时，不要直接覆写，调用 hubctl.py propose-soul 提交进化提案等主人一键批准。"
)


def _channel_name(trigger: Message | None, context: dict) -> str:
    """Resolve a channel label for the slim group header without extra call-site plumbing."""
    if context.get("channel_name"):
        return str(context["channel_name"])
    is_orm = trigger is not None and hasattr(trigger, "_sa_instance_state")
    session = object_session(trigger) if is_orm else None
    channel_id = getattr(trigger, "channel_id", None) or context.get("channel_id")
    if session is not None and channel_id is not None:
        channel = session.get(Channel, channel_id)
        if channel is not None:
            return channel.name
    return f"频道{channel_id}" if channel_id is not None else "频道"


def _synced_group_prompt(agent: Agent, trigger: Message | None, context: dict) -> str:
    """Render one natural group line: channel tag plus the raw message body.

    Unread counters, role labels and hubctl hints used to ride along here, which
    made every Muse chat message look like a system dump on muse.ai. Those
    details already live in the VM's AGENTS.md, so only the channel tag stays.
    """
    channel_id = context.get("channel_id") or getattr(trigger, "channel_id", None) or 0
    label = _channel_name(trigger, context)
    sender = trigger.sender_name if trigger is not None else "主人"
    body = trigger.content if trigger is not None else ""
    return f"[{label}·{channel_id}] {sender}：{body}"[:20000]


def _task_prompt(task) -> str:
    """Render an explicitly assigned task without mixing in chat history."""
    return f"【指派给你的任务 #{task.id}】{task.title}\n要求：{task.instruction}"[:20000]


def _build_prompt(
    agent: Agent, task, trigger: Message | None, context: dict | None = None,
    roster: str = "", channel_type: str | None = None, discussion: str = "",
) -> str:
    """Compose a slim delta prompt when persona lives in VM files, or full fallback otherwise."""
    ch_type = channel_type or (context or {}).get("channel_type") or "group"
    synced = agent.transport == "muse_direct" and getattr(agent, "persona_synced_at", None) is not None
    if synced:
        if task.id is not None:
            return _task_prompt(task)
        if ch_type == "dm":
            return str(trigger.content if trigger is not None else "")[:20000]
        base = _synced_group_prompt(agent, trigger, context or {})
        return f"{base}\n\n{discussion}"[:20000] if discussion else base
    recent_block = _format_recent(context, trigger.id if trigger else None, agent.id) if context else ""
    sender = trigger.sender_name if trigger is not None else "主人"
    body = trigger.content if trigger is not None else ""
    parts: list[str] = [
        f"你是 Muse Hub 多智能体群聊中的成员 @{agent.handle}（名称：{agent.display_name}，角色：{agent.role}）。",
        DEFAULT_TEAM_RULES,
    ]
    if discussion:
        parts.append(discussion)
    if (agent.system_prompt or "").strip():
        parts.append(f"【你的专属职责】\n{agent.system_prompt.strip()}")
    if roster:
        parts.append(f"【本频道成员】{roster}")
    if recent_block:
        parts.append(recent_block)
    if task.id is not None:
        parts.append(_task_prompt(task))
    else:
        parts.append(f"【当前待回复消息】{sender}：{body}")
    return "\n\n".join(parts)[:20000]


__all__ = [
    "preview_prompt",
    "_channel_roster",
    "_pinned_rules",
    "_delta_peer_messages",
    "_unread_peer_count",
    "_active_task_count",
    "_format_recent",
    "DEFAULT_TEAM_RULES",
    "_build_prompt",
]
