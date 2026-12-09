#!/usr/bin/env python3
"""出差暂停到期后，重新启用对应的渠道队列行和代理规则。

分配任务每次调用。恢复日之前直接退出，不请求飞书。
只处理 lib/daily_least_assign.ASSIGNMENT_PAUSE 里登记的人：
- 渠道顺序队列表：是否启用=停用，且暂停到期日等于登记的恢复日
- 代理优先规则表：是否启用=停用，且备注含「出差暂停，YYYY-MM-DD自动恢复」

历史已停用、没有这次暂停标记的行不会被打开。
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from assignment_fields import AGENT_RULE_TABLE, CHANNEL_QUEUE_TABLE  # noqa: E402
from daily_least_assign import (  # noqa: E402
    ASSIGNMENT_PAUSE,
    TZ_SHANGHAI,
    assignment_pause_note,
    should_resume_agent_hold,
    should_resume_queue_hold,
)
from feishu_utils import (  # noqa: E402
    FEISHU_APP_TOKEN,
    extract_text,
    feishu_api,
    get_feishu_token,
)

log = logging.getLogger("resume-assignment-holds")
DRY_RUN = os.environ.get("ASSIGN_PAUSE_RESUME_DRY_RUN", "false").lower() == "true"


def _cell_date(value) -> date | None:
    if value in (None, "", []):
        return None
    if isinstance(value, list):
        return _cell_date(value[0] if value else None)
    if isinstance(value, dict):
        return _cell_date(value.get("value", value.get("text")))
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, TZ_SHANGHAI).date()
    text = str(value)
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    return None


def _search(token: str, table_id: str, body: dict) -> list[dict]:
    items: list[dict] = []
    page_token = ""
    while True:
        url = (
            f"https://open.feishu.cn/open-apis/bitable/v1/apps/{FEISHU_APP_TOKEN}"
            f"/tables/{table_id}/records/search?page_size=100"
        )
        if page_token:
            url += f"&page_token={page_token}"
        resp = feishu_api("POST", url, token=token, json=body, max_retries=3)
        data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"飞书查询失败 table={table_id}: {data}")
        chunk = data.get("data", {})
        items.extend(chunk.get("items", []))
        if not chunk.get("has_more"):
            return items
        page_token = chunk.get("page_token", "")
        if not page_token:
            return items


def _update(token: str, table_id: str, record_id: str, fields: dict) -> None:
    resp = feishu_api(
        "PUT",
        (
            f"https://open.feishu.cn/open-apis/bitable/v1/apps/{FEISHU_APP_TOKEN}"
            f"/tables/{table_id}/records/{record_id}"
        ),
        token=token,
        json={"fields": fields},
        max_retries=3,
    )
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"飞书更新失败 {table_id} {record_id}: {data}")


def _enabled_text(value) -> str:
    return extract_text(value).strip()


def resume(token: str, today: date | None = None) -> int:
    today = today or datetime.now(ZoneInfo("Asia/Shanghai")).date()
    if not any(today >= resume_on for _, resume_on in ASSIGNMENT_PAUSE.values()):
        log.info("恢复日未到 today=%s，跳过", today.isoformat())
        return 0

    changed = 0
    for name in ASSIGNMENT_PAUSE:
        queue_rows = _search(
            token,
            CHANNEL_QUEUE_TABLE,
            {
                "filter": {
                    "conjunction": "and",
                    "conditions": [{"field_name": "业务员", "operator": "is", "value": [name]}],
                },
                "field_names": ["业务员", "是否启用", "暂停到期日", "队列名称", "渠道"],
            },
        )
        for row in queue_rows:
            fields = row.get("fields", {})
            if not should_resume_queue_hold(
                name,
                _enabled_text(fields.get("是否启用")),
                _cell_date(fields.get("暂停到期日")),
                today,
            ):
                continue
            log.info(
                "恢复队列 %s %s %s",
                name,
                extract_text(fields.get("渠道")),
                extract_text(fields.get("队列名称")),
            )
            changed += 1
            if not DRY_RUN:
                _update(
                    token,
                    CHANNEL_QUEUE_TABLE,
                    row["record_id"],
                    {"是否启用": "启用", "暂停到期日": None},
                )

        agent_rows = _search(
            token,
            AGENT_RULE_TABLE,
            {
                "filter": {
                    "conjunction": "and",
                    "conditions": [{"field_name": "业务员", "operator": "is", "value": [name]}],
                },
                "field_names": ["业务员", "是否启用", "备注", "规则名称"],
            },
        )
        marker = assignment_pause_note(name)
        for row in agent_rows:
            fields = row.get("fields", {})
            note = extract_text(fields.get("备注"))
            if not should_resume_agent_hold(name, _enabled_text(fields.get("是否启用")), note, today):
                continue
            restored = note.replace(marker, "").strip("；; \n")
            log.info("恢复代理规则 %s %s", name, extract_text(fields.get("规则名称")))
            changed += 1
            if not DRY_RUN:
                _update(
                    token,
                    AGENT_RULE_TABLE,
                    row["record_id"],
                    {"是否启用": "启用", "备注": restored or None},
                )
    log.info("恢复完成 changed=%s dry_run=%s", changed, DRY_RUN)
    return changed


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    resume(get_feishu_token())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
