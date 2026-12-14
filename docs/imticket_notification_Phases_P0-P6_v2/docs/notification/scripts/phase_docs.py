#!/usr/bin/env python3
"""Generate and maintain append-only execution logs for imticket-v2 notification phases.

Usage (from repository root):
  python3 docs/notification/scripts/phase_docs.py start P0
  python3 docs/notification/scripts/phase_docs.py record P0 --title ... --reason ... --changes ... --validation ... --result ... --evidence ... --next ...
  python3 docs/notification/scripts/phase_docs.py check P0
"""
from __future__ import annotations
import argparse
import datetime as dt
import pathlib
import re
import sys

DOCS = pathlib.Path(__file__).resolve().parent.parent
VALID = {f"P{i}" for i in range(7)}
HEAD = """# {phase}_Exec — 구현·실험 누적 기록

> 근거: [{phase}.md]({phase}.md) · 상태: **미착수** · 모든 측정값은 실제 실행 후에만 기입
> 이 문서는 누적 기록입니다. 실패 기록과 이전 결정을 덮어쓰지 않습니다.

## 빠른 읽기

1. [{phase}.md]({phase}.md)의 목적·시퀀스·TC·Gate를 먼저 읽습니다.
2. 아래 작업 기록을 시간순으로 읽습니다. **결정 이유 → 변경 코드 → 실행 증거 → 결론** 순서입니다.
3. 마지막 `Phase 판정`과 미완료 항목을 확인합니다.

## 검증 현황 (실행 후 상태 갱신)

{cases}

## 작업 기록

"""

def doc_path(phase: str) -> pathlib.Path:
    return DOCS / f"{phase}_Exec.md"

def ensure(phase: str) -> pathlib.Path:
    p = doc_path(phase)
    if not p.exists():
        plan_text = (DOCS / f"{phase}.md").read_text(encoding="utf-8")
        ids = sorted(set(re.findall(rf"\b{phase}-[TF]\d{{2}}\b", plan_text)))
        cases = "\n".join(f"- [ ] `{tc}` — 미실행 (해당 항목의 조건과 증거는 [{phase}.md]({phase}.md) 참조)" for tc in ids)
        if not cases:
            cases = "- [ ] TC 실행 후 결과·재현 명령·증거 입력"
        p.write_text(HEAD.format(phase=phase, cases=cases) + "## Phase 판정\n\n- 상태: 미착수\n- 통과한 TC: 없음\n- 미실행/실패/미확인 TC: 전체\n- 다음 작업: 해당 Phase 계획 확인 후 착수\n", encoding="utf-8")
    return p

def append_before_gate(path: pathlib.Path, content: str) -> None:
    old = path.read_text(encoding="utf-8")
    marker = "## Phase 판정"
    idx = old.find(marker)
    if idx == -1:
        path.write_text(old.rstrip() + "\n\n" + content + "\n", encoding="utf-8")
        return
    path.write_text(old[:idx].rstrip() + "\n\n" + content + "\n\n" + old[idx:], encoding="utf-8")

def now() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S KST")

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="cmd", required=True)
    for name in ("start", "record", "check"):
        sub = subs.add_parser(name)
        sub.add_argument("phase", choices=sorted(VALID))
        if name == "record":
            for arg in ("title", "reason", "changes", "mechanism", "reading", "validation", "result", "evidence", "next"):
                sub.add_argument("--" + arg, required=True)
    args = parser.parse_args()
    plan = DOCS / f"{args.phase}.md"
    if not plan.exists():
        sys.exit(f"Missing plan: {plan}")
    path = ensure(args.phase)
    if args.cmd == "start":
        t = now()
        content = path.read_text(encoding="utf-8")
        if "- 상태: 미착수" in content:
            content = content.replace("- 상태: 미착수", "- 상태: 진행 중", 1)
            content = content.replace("- 다음 작업: 해당 Phase 계획 확인 후 착수", "- 다음 작업: Phase 계획의 첫 구현 항목 실행", 1)
            path.write_text(content, encoding="utf-8")
        append_before_gate(path, f"### [START] {t}\n\n- 계획 읽기: [{args.phase}.md]({args.phase}.md)\n- 시작 상태: 진행 중\n- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적\n")
        print(f"STARTED {path}")
    elif args.cmd == "record":
        data = {name: getattr(args, name).strip() for name in ("title", "reason", "changes", "mechanism", "reading", "validation", "result", "evidence", "next")}
        if any(not x for x in data.values()):
            sys.exit("All record fields must be non-empty; use '미실행' or '미확인' explicitly when necessary")
        append_before_gate(path, f"### [{now()}] {data['title']}\n\n"
            f"- **문제·요구사항 및 판단 이유:** {data['reason']}\n"
            f"- **실제 변경 파일·코드·설정:** {data['changes']}\n"
            f"- **어떻게 동작하는가(실행 흐름·트랜잭션):** {data['mechanism']}\n"
            f"- **코드 읽기/이해 순서:** {data['reading']}\n"
            f"- **검증 명령·조건:** {data['validation']}\n"
            f"- **실행 결과·관측·해석:** {data['result']}\n"
            f"- **증거(로그·run_id·커밋·메트릭):** {data['evidence']}\n"
            f"- **남은 위험·다음 단계:** {data['next']}\n")
        print(f"RECORDED {path}")
    else:
        content = path.read_text(encoding="utf-8")
        events = len(re.findall(r"^### \[\d{4}-\d\d-\d\d", content, re.M))
        started = "### [START]" in content
        gate_unedited = "- 통과한 TC: 없음" in content or "- 상태: 미착수" in content
        print(f"{args.phase}: plan={'yes' if plan.exists() else 'no'} started={started} records={events} gate_review_needed={gate_unedited}")
        if not started or events == 0 or gate_unedited:
            print("CHECK INCOMPLETE: update Phase 판정 manually with real TC evidence before claiming completion")
            sys.exit(1)
        print("CHECK PASSED: record exists and gate was reviewed (not proof that all tests passed)")

if __name__ == "__main__":
    main()
