"""결과 문서 생성: runs/<run_id>/ 안에만 쓴다. 숫자·날짜는 모두 calc 결과에서 채운다."""
from __future__ import annotations

import re
from pathlib import Path

from . import calc

DOC_TITLES = {
    "settlement.md": "퇴사 정산서",
    "report_schedule.md": "4대보험 상실신고 일정표",
    "code_review.md": "상실사유 코드 검토 의견",
    "checklist.md": "인수인계·계정 회수 점검표",
    "notice.md": "퇴직자 안내문",
}
UNVERIFIED = "원문 미확인 기준"
CODE_RISK = {
    "11": "회사 지원금에 영향이 없습니다.",
    "32": "회사 지원금에 영향이 없습니다.",
    "12": "노동법 위반 기록·지원금 중단 가능성이 있습니다.",
    "23": "고용지원금 중단·환수, 외국인 고용 제한 가능성이 있습니다.",
    "26-1": "회사에 중대 귀책 입증 책임이 있습니다.",
    "26-2": "회사에 중대 귀책 입증 책임이 있습니다.",
    "26-3": "고용지원금 중단·환수, 외국인 고용 제한 가능성이 있습니다.",
    "41": "초단시간 근로 전환, 임원·대표이사 취임, 체류자격·국적 변경, 사망 등 적용 제외 사유에만 씁니다. 해당 사업장 기준 실업급여 수급자격이 제한됩니다.",
    "42": "투잡·겸업 중 다른 사업장에서 고용보험을 취득한 경우에만 씁니다. 다른 곳에서 자격·취업이 이어지므로 실업급여 대상이 아닙니다.",
}
SCOPE_NOTE = ("※ 범위 밖: 퇴직소득세, 회사별 취업규칙의 특수 규정, 통상임금 최저 보장 비교는 이 문서에 반영하지 않았습니다.")


def category_is_misconduct(c: str) -> bool:
    return c == "misconduct"


def won(n: int) -> str:
    return f"{int(n):,}원"


def build_package(emp: dict, resign_date: str, ref_date: str, loss_category: str, input_code: str,
                  final_code: str | None) -> dict:
    """모든 계산을 한 번에 돌려 결과 묶음을 만든다(LLM 값은 쓰지 않는다)."""
    leave = calc.calc_leave_payout(emp["monthly_ordinary_wage"], emp["leave"]["granted"], emp["leave"]["used"])
    plan = emp["retirement_plan"]
    severance = dc = None
    if plan["type"] == "DC":
        dc = calc.calc_dc_unpaid(plan["annual_wage_total"], plan["dc_paid"], resign_date, ref_date)
    else:
        severance = calc.calc_severance_emp(emp, resign_date)
    deadlines = calc.calc_loss_report_deadlines(resign_date, ref_date, emp["report_status"])
    code = calc.check_loss_code(loss_category, input_code)
    final = final_code or (input_code if code["match"] else None)
    retire_amount = (severance["amount"] if severance else 0)
    dc_amount = (dc["unpaid"] if dc else 0)
    total = leave["amount"] + retire_amount + dc_amount

    warnings = []
    for it in deadlines["items"]:
        if it["state"] == "기한 초과":
            warnings.append(f"{it['label']} 상실신고 기한 초과({it['due_date']})")
        elif it["state"] == "임박":
            warnings.append(f"{it['label']} 상실신고 기한 임박({it['due_date']}, {it['days_left']}일 남음)")
    if dc and dc["unpaid"] > 0:
        w = f"DC 미납 부담금 {won(dc['unpaid'])}, 납입 기한 {dc['due_date']}"
        if dc["overdue"]:
            w += " 초과(지연이자 대상)"
        warnings.append(w)
    if severance and not severance["eligible"]:
        warnings.append("1년 미만 근속이라 퇴직금이 없습니다(연차수당만 정산)")
    if not emp["handover_done"]:
        warnings.append("인수인계 미완료")
    for kind, items in (("계정", emp["accounts"]), ("장비", emp["equipment"])):
        for a in items:
            if a["status"] != "회수완료":
                warnings.append(f"{a['name']} {kind} 미회수")
    if final and code["expected_code"] != final and not (category_is_misconduct(loss_category) and final in calc.MISCONDUCT_SUB):
        warnings.append(f"확정 코드({final})가 경위 기준 기대 코드({code['expected_code']})와 다릅니다(허위 신고 위험 확인)")
    if final and final != input_code:
        warnings.append(f"상실사유 코드 변경: 입력 {input_code or '(없음)'} → 확정 {final}")

    return {"employee_id": emp["employee_id"], "name": emp["name"], "resign_date": resign_date,
            "loss_date": deadlines["loss_date"], "ref_date": ref_date, "plan_type": plan["type"],
            "leave": leave, "severance": severance, "dc": dc, "deadlines": deadlines, "code": code,
            "final_code": final, "total": total, "warnings": warnings}


def allowed_numbers(pkg: dict) -> tuple[set[int], set[str]]:
    """안내문(LLM이 쓴 부분)에 나와도 되는 금액·날짜 집합."""
    nums = {pkg["leave"]["amount"], pkg["total"], pkg["leave"]["daily_ordinary_wage"]}
    dates = {pkg["resign_date"], pkg["loss_date"], pkg["ref_date"]}
    if pkg["severance"]:
        s = pkg["severance"]
        nums |= {s["amount"], s["avg_daily_wage"], s["wage_total_3m"], s["daily_wage_used"], s["ordinary_daily_wage"]}
        dates.add(s["pay_deadline"])
    if pkg["dc"]:
        d = pkg["dc"]
        nums |= {d["unpaid"], d["contribution"], d["paid"]}
        dates.add(d["due_date"])
    dates |= {i["due_date"] for i in pkg["deadlines"]["items"]}
    return nums, dates


def write_documents(run_dir: Path, pkg: dict, emp: dict, notice_note: str = "") -> list[dict]:
    run_dir.mkdir(parents=True, exist_ok=True)
    p = pkg
    L = p["leave"]
    head = f"# {{title}}\n\n- 직원: {p['name']} ({p['employee_id']}) / {emp['department']}\n" \
           f"- 퇴사일(마지막 근무일): {p['resign_date']} / 자격상실일: {p['loss_date']}\n- 업무 기준일: {p['ref_date']}\n\n"
    docs: dict[str, str] = {}

    s = head.format(title=DOC_TITLES["settlement.md"])
    s += f"## 미사용 연차수당\n- 부여 {L['granted']}일, 사용 {L['used']}일, 미사용 {L['unused_days']}일\n" \
         f"- 1일 통상임금 {won(L['daily_ordinary_wage'])}\n- **연차수당 {won(L['amount'])}**\n\n"
    if p["severance"]:
        v = p["severance"]
        s += f"## 퇴직금 ({p['plan_type']}형)\n- 재직일수 {v['service_days']}일\n"
        if v["eligible"]:
            s += (f"- 3개월 임금총액(상여·연차 3/12 반영) {won(v['wage_total_3m'])}, 기간 {v['period_days_3m']}일\n"
                  f"- 1일 평균임금 {won(v['avg_daily_wage'])}, 1일 통상임금 {won(v['ordinary_daily_wage'])}\n"
                  f"- 적용 기준: **{v['used_basis']}** (평균임금이 통상임금보다 적으면 통상임금 적용, 일액 {won(v['daily_wage_used'])})\n"
                  f"- **퇴직금 {won(v['amount'])}** (일액 × 30 × 재직일수/365 [{UNVERIFIED}])\n"
                  f"- 지급 기한 {v['pay_deadline']}\n")
        else:
            s += f"- **퇴직금 0원** ({v['reason']})\n"
    else:
        d = p["dc"]
        s += (f"## DC형 부담금\n- 연 임금총액 기준 부담금 {won(d['contribution'])}, 납입액 {won(d['paid'])}\n"
              f"- **미납 부담금 {won(d['unpaid'])}**, 납입 기한 {d['due_date']}\n")
        if d["unpaid"] > 0:
            s += f"- 참고: {d['interest_note']}\n"
        if d["late_interest_notice"]:
            s += f"- 경고: 납입 기한이 지났습니다. {d['late_interest_notice']}\n"
    s += f"\n## 합계\n- **정산 합계 {won(p['total'])}**\n\n{SCOPE_NOTE}\n"
    docs["settlement.md"] = s

    r = head.format(title=DOC_TITLES["report_schedule.md"])
    r += "| 보험 | 신고 기한 | 상태 | 남은 일수 |\n|---|---|---|---|\n"
    for it in p["deadlines"]["items"]:
        r += f"| {it['label']} | {it['due_date']} | {it['state']} | {it['days_left']} |\n"
    r += ("\n- 건강보험: 상실일부터 14일 이내. 국민연금·고용보험·산재보험: 퇴사일이 속한 달의 다음 달 15일까지 "
          f"(산재보험 기한은 {UNVERIFIED}).\n")
    if p["deadlines"].get("month_end_note"):
        r += f"- {p['deadlines']['month_end_note']}\n"
    r += "\n실제 신고는 이 서비스가 하지 않습니다(일정 확인용).\n"
    docs["report_schedule.md"] = r

    c = p["code"]
    k = head.format(title=DOC_TITLES["code_review.md"])
    k += (f"- 퇴사 경위 범주: {c['category_label']}\n- 기대 코드: {c['expected_code']}\n"
          f"- 인사 프로그램 입력 코드: {c['input_code'] or '(없음)'}\n- 대조 결과: {'일치' if c['match'] else '불일치'}\n"
          f"- 최종 확정 코드: {p['final_code'] or '(미확정)'}\n")
    if not c["match"]:
        k += f"\n{c['note']}\n"
    k += "\n코드만으로 실업급여 수급 여부를 단정하지 않습니다.\n"
    k += "\n## 코드별 회사 위험 안내\n"
    for code in dict.fromkeys(x for x in (p["final_code"], c["expected_code"]) if x):
        k += f"- 코드 {code}: {CODE_RISK.get(code, '확인된 안내 자료가 없습니다(' + UNVERIFIED + ').')}\n"
    k += ("- 위험 안내는 노무법인 2차 안내 자료 기준이며 법령 원문이 아닙니다. 사실과 다른 코드로 신고하면 과태료(건당 최대 300만 원), "
          "부정수급 연대 반환·추가 징수, 형사 고발, 지원금 환수 위험이 있습니다.\n")
    unv = []
    if c["expected_code"] in ("12", "23", "31", "32") or c["category"] == "misconduct":
        unv.append(f"코드 {c['expected_code']}의 의미")
    if c["category"] == "contract_expired_refused_renewal":
        unv.append("재계약 거부 시 코드 11")
    if p["final_code"] in ("12", "23", "31", "32") and f"코드 {p['final_code']}의 의미" not in unv:
        unv.append(f"코드 {p['final_code']}의 의미")
    if c["category"] == "misconduct" or p["final_code"] in calc.MISCONDUCT_SUB:
        unv.append("26 세부 코드(26-1~26-3)와 코드별 회사 위험 안내(노무법인 2차 자료, 법령 원문 아님)")
    if unv:
        k += f"\n※ {UNVERIFIED}: " + ", ".join(unv) + "\n"
    docs["code_review.md"] = k

    ck = head.format(title=DOC_TITLES["checklist.md"])
    ck += f"- 인수인계: {'완료' if emp['handover_done'] else '**미완료**'}\n\n| 구분 | 항목 | 상태 |\n|---|---|---|\n"
    for kind, items in (("계정", emp["accounts"]), ("장비", emp["equipment"])):
        for a in items:
            ck += f"| {kind} | {a['name']} | {a['status']} |\n"
    docs["checklist.md"] = ck

    n = head.format(title=DOC_TITLES["notice.md"])
    n += (f"{p['name']}님, 그동안 수고하셨습니다. 퇴사 처리 결과를 안내드립니다.\n\n"
          f"- 미사용 연차수당: {won(L['amount'])}\n")
    if p["severance"]:
        v = p["severance"]
        n += (f"- 퇴직금: {won(v['amount'])} ({v['pay_deadline']}까지 지급)\n" if v["eligible"]
              else "- 퇴직금: 1년 미만 근속으로 해당 없음\n")
        if p["plan_type"] == "DB":
            n += "- 퇴직연금(DB형): 회사가 운용하며 퇴직 시 연금 수령 절차는 금융기관 안내에 따릅니다.\n"
    else:
        d = p["dc"]
        n += (f"- 퇴직연금(DC형): 미납 부담금 {won(d['unpaid'])}을 {d['due_date']}까지 본인 계좌에 납입합니다. "
              "퇴직연금 계좌는 IRP로 이전할 수 있습니다.\n")
    n += "- 4대보험 상실신고는 회사가 기한 안에 처리합니다.\n"
    if notice_note:
        n += f"\n담당자 안내\n\n{notice_note.strip()}\n"
    n += f"\n{SCOPE_NOTE}\n"
    docs["notice.md"] = n

    for name, text in docs.items():
        (run_dir / name).write_text(text, encoding="utf-8")
    return [{"name": nm, "title": DOC_TITLES[nm]} for nm in docs]


def review_package(run_dir: Path, pkg: dict, notice_note: str, default_year: int) -> list[str]:
    """review_package: 파일 내용과 도구 값을 대조한다. 문제 목록(비어 있으면 통과)."""
    issues = []
    texts = {nm: (run_dir / nm).read_text(encoding="utf-8") for nm in DOC_TITLES if (run_dir / nm).exists()}
    if len(texts) != len(DOC_TITLES):
        issues.append("문서 5종이 모두 만들어지지 않았습니다.")
    st = texts.get("settlement.md", "")
    must = [won(pkg["leave"]["amount"]), won(pkg["total"])]
    if pkg["severance"] and pkg["severance"]["eligible"]:
        must.append(won(pkg["severance"]["amount"]))
    if pkg["dc"]:
        must.append(won(pkg["dc"]["unpaid"]))
    for m in must:
        if m not in st:
            issues.append(f"정산서에 {m}이 없습니다.")
    sch = texts.get("report_schedule.md", "")
    for it in pkg["deadlines"]["items"]:
        if it["due_date"] not in sch:
            issues.append(f"일정표에 {it['label']} 기한 {it['due_date']}이 없습니다.")
    if pkg["final_code"] and pkg["final_code"] not in texts.get("code_review.md", ""):
        issues.append("코드 검토 문서에 최종 코드가 없습니다.")
    if pkg["final_code"] is None:
        issues.append("상실사유 코드가 확정되지 않았습니다.")
    nums, dates = allowed_numbers(pkg)
    for m in re.finditer(r"\d{1,3}(?:,\d{3})+|\d{4,}", notice_note or ""):
        raw = m.group(0)
        v = int(raw.replace(",", ""))
        if v not in nums and not re.fullmatch(r"\d{4}", raw):  # 4자리 연도 표기는 제외
            issues.append(f"안내문 문장의 금액 {raw}이 도구 값과 다릅니다.")
    for d in calc.extract_dates(notice_note or "", default_year):
        if d not in dates:
            issues.append(f"안내문 문장의 날짜 {d}가 도구 값과 다릅니다.")
    return issues
