"""SilkSight-Agent · workflow.py

完整闭环：
  打开工程 → 读取几何 → 硬门禁 → 局部裁剪（显微镜）→ 视觉审查/启发式调整
  → CLI 执行修改 → 复查门禁 → 必要时回滚 → （多轮）→ 输出 HTML 报告
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path

from . import adjuster as adj
from .adjuster import serialize_proposals
from .checkpoint import Checkpoint
from .geometry_gate import (check_conflicts, conflicts_score, conflicts_to_json,
                            orientation_findings, parse_inventory)
from .lceda_bridge import LcedaBridge, LcedaError, SessionContext
from .report import CropRow, SECTIONS_ALL
from .visual_cropper import VisualCropper, legend_for_crops, legend_text


class WorkflowResult(dict):
    """run() 的结构化结果，字段见 run() 尾部。"""


def run(project: str | Path,
        run_dir: str | Path = "out/run1",
        max_rounds: int = 3,
        vlm_config: str | None = None,
        vlm_model: str | None = None,
        no_vlm: bool = False,
        cli: str = "lceda-pro",
        debug: bool = False,
        keep_open: bool = False,
        prepare_only: bool = False,
        review_dir: str | Path | None = None,
        no_report: bool = False,
        sections: tuple = ("summary", "diff", "crops", "annotations",
                           "unresolved", "details"),
        polish_pass: bool = False,
        annotate_headers: bool = False,
        headless: bool = True) -> WorkflowResult:
    """跑一轮完整闭环。vlm_config/vlm_model 为 None 时读项目根 config.yaml。"""
    from .checkpoint import Checkpoint  # 局部导入避免循环
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    bridge = LcedaBridge(cli=cli, debug=debug,
                         _evidence_dir=run_dir / "evidence")
    log_lines: list[str] = []

    def log(msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        log_lines.append(line)

    # ---------------- 打开 ----------------
    log(f"打开工程（副本）: {project}"
        + ("（可见窗口模式——适合录屏演示）" if not headless else ""))
    ctx: SessionContext = bridge.open_pcb(project, headless=headless,
                                          js_dir=Path(__file__).parent / "js")
    log(f"会话就绪: {ctx.describe()}")
    ckpt = Checkpoint(bridge, ctx, run_dir)
    cropper = VisualCropper(bridge, ctx, run_dir)

    def fetch_and_gate():
        raw = bridge.invoke_file(ctx.session_id,
                                 Path(__file__).parent / "js" / "fetch_inventory.js")
        inv = parse_inventory(raw)
        conflicts, stats = check_conflicts(inv)
        return raw, inv, conflicts, stats

    # VLM 客户端（可选）
    vlm = None
    review_prompt = ""
    if not no_vlm:
        try:
            from .vlm_client import VLMClient, load_config
            cfg, review_prompt = load_config(
                Path(vlm_config or Path(__file__).parent.parent / "config.yaml"),
                vlm_model)
            vlm = VLMClient(cfg)
            log(f"VLM 已启用: {cfg.model} @ {cfg.provider}")
        except Exception as e:  # noqa: BLE001 —— 无 key / 无网络时降级为启发式
            vlm = None
            log(f"VLM 不可用（{e}），降级为启发式调整")

    rollback_notes: list[str] = []
    all_changes: list[dict] = []
    reviews: list[dict] = []          # 各轮审查 JSON（供报告提取诊断理由）
    trajectory: list[dict] = []       # 每轮迭代轨迹（报告用）
    polish_items: list[dict] = []     # 朝向规范化明细 [{label, from, to}]
    header_items: list[dict] = []     # 接口丝印分组 [{desig, texts}]

    try:
        # ---------------- 第 0 轮：基线 ----------------
        raw0, inv0, conflicts0, stats0 = fetch_and_gate()
        score0 = conflicts_score(conflicts0)
        log(f"基线：{stats0['conflicts_total']} 冲突（{stats0['conflicts_by_type']}）score={score0}")
        ckpt.capture(inv0, round_no=0, stats=stats0)
        b_full = cropper.full_board("before")
        b_conflicts_json = conflicts_to_json(conflicts0)

        cur_stats, cur_conflicts, cur_inv, cur_score = stats0, conflicts0, inv0, score0
        applied_total = 0
        trajectory.append({"round": "R0", "label": "基线",
                           "conflicts": stats0["conflicts_total"], "score": score0,
                           "source": "几何门禁", "applied": 0, "rollback": False})

        # 报告 crops 段需要基线局部图（与 after 同取景对比）；no_report 时跳过省截图
        want_crops = (not no_report) and "crops" in sections
        baseline_crops = (cropper.crops_for_conflicts(conflicts0, inv0, "baseline")
                          if want_crops else [])

        if prepare_only:
            # 只出基线 + 局部红框图，把冲突与图路径交给外部视觉审查
            crops = cropper.crops_for_conflicts(conflicts0, inv0, "baseline")
            legend = legend_for_crops(crops, inv0)
            info = {
                "conflicts": b_conflicts_json,
                "stats": stats0,
                "crops": [{"annotated": str(p), "conflict_ids":
                           [f"{c.type}:{c.silk_id}->{c.other_id}" for c in cluster]}
                          for _crop, cluster, p in crops],
                "legend": legend,     # 编号 → silk_id/位号/器件/角度 映射，防认错邻居
                "legend_text": legend_text(legend),
            }
            (run_dir / "vlm_review_input.json").write_text(
                json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
            log(f"prepare-only 完成：{stats0['conflicts_total']} 冲突，"
                f"{len(crops)} 张红框图，审查输入见 vlm_review_input.json")
            result = WorkflowResult(project=str(project), before={"stats": stats0},
                                    after={"stats": stats0}, applied_total=0,
                                    rollback_notes=[], improved=None,
                                    prepare_only=True,
                                    review_input=str(run_dir / "vlm_review_input.json"))
            (run_dir / "workflow.log").write_text("\n".join(log_lines), encoding="utf-8")
            (run_dir / "result.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
            return result

        # ---------------- 迭代轮 ----------------
        for r in range(1, max_rounds + 1):
            log(f"===== 第 {r} 轮 =====")
            # 1) 建议
            proposals: list[adj.MoveProposal] = []
            tag = f"r{r}"
            crops = cropper.crops_for_conflicts(cur_conflicts, cur_inv, tag)
            log(f"局部裁剪簇: {len(crops)} 簇")
            injected = None
            if review_dir:
                fp = Path(review_dir) / f"vlm_review_r{r}.json"
                if fp.exists():
                    injected = json.loads(fp.read_text(encoding="utf-8"))
                    log(f"使用注入的视觉审查: {fp.name}")
            if injected is not None:
                review = injected
                round_source = "视觉子代理"
                (run_dir / f"vlm_review_r{r}.json").write_text(
                    json.dumps(review, ensure_ascii=False, indent=1), encoding="utf-8")
                reviews.append(review)
                proposals = adj.vlm_proposals(review, cur_inv)
                log(f"视觉审查建议 {len(proposals)} 条")
            elif vlm and review_prompt:
                legend = legend_for_crops(crops, cur_inv)
                review_items = []
                for crop, cluster, annotated in crops:
                    # 提示词拼入编号→图元映射，防 VLM 把目标位号认成相邻器件
                    prompt = (review_prompt + "\n\n"
                              + legend_text(legend, only_image=annotated.name))
                    review = vlm.review(prompt, [annotated])
                    review_items.extend(review.get("items", []))
                review = {"items": review_items, "legend": legend}
                round_source = "VLM"
                (run_dir / f"vlm_review_r{r}.json").write_text(
                    json.dumps(review, ensure_ascii=False, indent=1), encoding="utf-8")
                reviews.append(review)
                proposals = adj.vlm_proposals(review, cur_inv)
                log(f"VLM 建议 {len(proposals)} 条")
            if not proposals:
                proposals = adj.heuristic_proposals(cur_conflicts, cur_inv)
                round_source = "启发式"
                log(f"启发式建议 {len(proposals)} 条")
            if not proposals:
                log("无建议可执行，提前结束")
                break

            # 2) 快照 → 执行
            ckpt.capture(cur_inv, round_no=r, stats=cur_stats)
            changes = serialize_proposals(proposals)
            out = bridge.invoke_file(ctx.session_id,
                                     Path(__file__).parent / "js" / "apply_silk_changes.js",
                                     args={"changes": changes, "save": True})
            applied_total += len(out.get("applied", []))
            all_changes.append({"round": r, "changes": changes,
                                "errors": out.get("errors", [])})
            log(f"已执行 {len(out.get('applied', []))} 条修改（errors={len(out.get('errors', []))}）")

            # 3) 复查门禁
            rawN, invN, conflictsN, statsN = fetch_and_gate()
            new_score = conflicts_score(conflictsN)
            rb, why = Checkpoint.should_rollback(cur_stats, statsN, cur_conflicts, conflictsN)
            if rb:
                log(f"第 {r} 轮恶化（{why}），回滚")
                all_changes[-1]["rolled_back"] = True
                res = ckpt.rollback()
                rollback_notes.append(f"第 {r} 轮回滚：{why}（恢复 {res['restored']} 条）")
                rawR, invR, conflictsR, statsR = fetch_and_gate()
                cur_inv, cur_conflicts, cur_stats = invR, conflictsR, statsR
                cur_score = conflicts_score(conflictsR)
            else:
                log(f"第 {r} 轮改善（{why}），继续")
                cur_inv, cur_conflicts, cur_stats = invN, conflictsN, statsN
                cur_score = new_score
            trajectory.append({
                "round": f"R{r}",
                "label": "回滚拦截" if rb else f"第 {r} 轮",
                "conflicts": cur_stats["conflicts_total"],
                "score": cur_score,
                "source": round_source,
                "applied": 0 if rb else len(out.get("applied", [])),
                "rollback": rb,
            })
            if cur_stats["conflicts_total"] == 0:
                log("冲突清零，提前结束")
                break

        # ---------------- polish-pass：朝向规范化 + 可读性精修（可选） ----------------
        if polish_pass and cur_stats["conflicts_total"] == 0:
            findings = orientation_findings(cur_inv)
            props: list[adj.MoveProposal] = adj.normalization_proposals(findings)
            log(f"polish: 朝向规范化建议 {len(props)} 条")
            polish_prompt = ""
            if vlm:
                try:
                    from .vlm_client import load_polish_prompt
                    polish_prompt = load_polish_prompt(
                        Path(vlm_config or Path(__file__).parent.parent / "config.yaml"))
                except Exception:  # noqa: BLE001
                    polish_prompt = ""
            if vlm and polish_prompt:
                p_full = cropper.full_board("polish")
                comp_desig = {c["id"]: c.get("designator") or c["id"]
                              for c in cur_inv.components}
                roster = "【丝印花名册】（silk_id 必须逐字取自本表）\n" + "\n".join(
                    f"- 「{s.label}」silk_id={s.id}"
                    f"（{'位号' if s.kind == 'designator' else '文本'}，"
                    f"器件 {comp_desig.get(s.parent, '?')}，当前 {s.rotation:g}°）"
                    for s in cur_inv.all_silks if not s.lock)
                review = vlm.review(polish_prompt + "\n\n" + roster, [p_full])
                vprops = adj.vlm_proposals(review, cur_inv)
                log(f"polish: VLM 可读性建议 {len(vprops)} 条")
                props += vprops
                (run_dir / "vlm_review_polish.json").write_text(
                    json.dumps(review, ensure_ascii=False, indent=1), encoding="utf-8")
            if props:
                ckpt.capture(cur_inv, round_no=99, stats=cur_stats)
                out = bridge.invoke_file(
                    ctx.session_id,
                    Path(__file__).parent / "js" / "apply_silk_changes.js",
                    args={"changes": serialize_proposals(props), "save": True})
                applied_total += len(out.get("applied", []))
                all_changes.append({"round": "polish", "changes": serialize_proposals(props),
                                    "errors": out.get("errors", [])})
                log(f"polish: 已执行 {len(out.get('applied', []))} 条"
                    f"（errors={len(out.get('errors', []))}）")
                rawP, invP, conflictsP, statsP = fetch_and_gate()
                rb, why = Checkpoint.should_rollback(cur_stats, statsP,
                                                     cur_conflicts, conflictsP)
                if rb:   # polish 引入任何新硬冲突 → 既有事务机制拦截
                    log(f"polish 引入新硬冲突（{why}），回滚")
                    res = ckpt.rollback()
                    rollback_notes.append(f"polish 轮回滚：{why}（恢复 {res['restored']} 条）")
                    _r, cur_inv, cur_conflicts, cur_stats = fetch_and_gate()
                    cur_score = conflicts_score(cur_conflicts)
                else:
                    log(f"polish 完成（{why}），采纳")
                    cur_inv, cur_conflicts, cur_stats = invP, conflictsP, statsP
                    cur_score = conflicts_score(cur_conflicts)
                    # 记录实际生效的朝向规范化（仅 rotation 类提案）
                    norm_ids = {p.silk_id for p in props if p.rotation is not None
                                and p.x is None and p.y is None}
                    for f in findings:
                        if f["silk_id"] in norm_ids:
                            polish_items.append({
                                "label": f.get("label") or f["silk_id"],
                                "from": round(float(f["rotation"]), 1),
                                "to": round(float(f["suggested_rotation"]), 1),
                            })
            trajectory.append({
                "round": "R+", "label": "polish 精修",
                "conflicts": cur_stats["conflicts_total"], "score": cur_score,
                "source": "朝向规范化" if polish_items else "无建议",
                "applied": len(polish_items),
                "rollback": any("polish" in n for n in rollback_notes),
            })
        elif polish_pass:
            log("polish-pass 跳过：硬冲突未清零，先解决冲突")

        # ---------------- 排针/接口功能丝印自动补全（可选） ----------------
        header_summary = ""
        if annotate_headers:
            from .header_annotator import annotate_headers
            log("annotate-headers: 识别接插件焊盘并补全网络名功能丝印…")
            ann = annotate_headers(bridge, ctx, cur_inv,
                                   js_dir=Path(__file__).parent / "js")
            header_summary = ann.summary
            log(f"annotate-headers: {header_summary}（校正 "
                f"{len(ann.repositioned)} 条，errors={len(ann.errors)}）")
            # 按器件分组统计实际保留下来的功能丝印（created_id 非空=未被 fail-safe 删除）
            grouped: dict[str, list[str]] = {}
            for a in ann.created:
                if a.created_id:
                    grouped.setdefault(a.component_desig or "?", []).append(a.text)
            header_items = [{"desig": k, "texts": sorted(set(v))}
                            for k, v in sorted(grouped.items())]
            dropped = [a.text for a in ann.deleted]
            if header_items or dropped:
                trajectory.append({
                    "round": "R+", "label": "接口补全",
                    "conflicts": cur_stats["conflicts_total"], "score": cur_score,
                    "source": f"新建 {sum(len(g['texts']) for g in header_items)} 条"
                              + (f"·放弃 {len(dropped)}" if dropped else ""),
                    "applied": sum(len(g["texts"]) for g in header_items),
                    "rollback": False,
                })
            if ann.created or ann.deleted:
                _r, cur_inv, cur_conflicts, cur_stats = fetch_and_gate()
                cur_score = conflicts_score(cur_conflicts)

        # ---------------- 收尾 ----------------
        a_full = cropper.full_board("after")
        a_conflicts_json = conflicts_to_json(cur_conflicts)
        (run_dir / "changes.json").write_text(
            json.dumps(all_changes, ensure_ascii=False, indent=1), encoding="utf-8")

        # 局部显微镜 after 侧：与 baseline 相同取景再截一次，绿框=已解决
        crop_rows = []
        if want_crops:
            applied_batches = [b for b in all_changes if not b.get("rolled_back")]
            moved_ids = {ch["id"] for batch in applied_batches
                         for ch in batch["changes"]}
            label_by_id = {s.id: s.label for s in inv0.all_silks}
            orig_by_id = {s.id: s for s in inv0.all_silks}
            still_ids = {c.silk_id for c in cur_conflicts}
            # 视觉诊断理由：按 silk_id 索引（多轮取首次）
            diag_by_id: dict[str, str] = {}
            for rv in reviews:
                for it in rv.get("items", []):
                    sid = (it.get("suggestion") or {}).get("silk_id")
                    if sid and it.get("reason"):
                        diag_by_id.setdefault(sid, it["reason"])
            # 实际执行动作：按 silk_id 索引
            act_by_id: dict[str, list[str]] = {}
            for batch in applied_batches:
                for ch in batch["changes"]:
                    o = orig_by_id.get(ch["id"])
                    if o is None:
                        continue
                    parts = []
                    if ch.get("x") is not None and ch.get("y") is not None:
                        dx = ch["x"] - o.x
                        dy = ch["y"] - o.y
                        axes = []
                        if abs(dx) > 0.5:
                            axes.append(f"Δx={dx:+.0f}")
                        if abs(dy) > 0.5:
                            axes.append(f"Δy={dy:+.0f}")
                        if axes:
                            parts.append("位移 " + " ".join(axes) + " mil")
                    if ch.get("rotation") is not None:
                        parts.append(f"角度 {o.rotation:g}° → {ch['rotation']:g}°")
                    if parts:
                        act_by_id.setdefault(ch["id"], []).append(
                            f"{label_by_id.get(ch['id'], ch['id'])}: "
                            + "；".join(parts))
            for n, (crop, cluster, _img) in enumerate(baseline_crops, 1):
                width = crop.viewport[2] - crop.viewport[0]
                ac = cropper.crop_region(crop.center, width, f"after_cluster{n:02d}")
                cropper.annotate_after(ac, cluster, cur_conflicts, cur_inv,
                                       f"after_cluster{n:02d}")
                cl_ids = [c.silk_id for c in cluster]
                moved = sorted({label_by_id[i] for i in cl_ids if i in moved_ids})
                still = sorted({label_by_id[i] for i in cl_ids if i in still_ids})
                if still:
                    summary = f"仍有冲突未解决：{'、'.join(still)}"
                elif moved:
                    summary = f"已将 {'、'.join(moved)} 移离冲突区域，本簇冲突清零"
                else:
                    summary = "本簇未做移动（判定为可接受/误报）"
                details = [c.detail for c in cluster if c.detail]
                diagnosis = [diag_by_id[i] for i in cl_ids if i in diag_by_id]
                actions = [a for i in cl_ids for a in act_by_id.get(i, [])]
                crop_rows.append(CropRow(
                    no=n, before_img=f"crops/baseline_cluster{n:02d}_annotated.png",
                    after_img=f"crops/after_cluster{n:02d}_annotated.png",
                    summary=summary, still_conflict=still,
                    details=details, diagnosis=diagnosis, actions=actions))

        result = WorkflowResult(
            project=str(project),
            before={"stats": stats0, "score": score0, "conflicts": b_conflicts_json,
                    "full_img": "crops/before_full.png"},
            after={"stats": cur_stats, "score": cur_score, "conflicts": a_conflicts_json,
                   "full_img": "crops/after_full.png"},
            applied_total=applied_total,
            rollback_notes=rollback_notes,
            improved=cur_stats["conflicts_total"] < stats0["conflicts_total"],
            rounds=len(all_changes),
            polish_applied=sum(len(b["changes"]) for b in all_changes
                               if b.get("round") == "polish"),
            header_annotations=header_summary,
            polish_items=polish_items,
            header_items=header_items,
            trajectory=trajectory,
        )
    finally:
        if not keep_open:
            bridge.close_pcb(ctx)
            log("会话已关闭")

    (run_dir / "workflow.log").write_text("\n".join(log_lines), encoding="utf-8")
    (run_dir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---------------- 报告 ----------------
    if no_report:
        log("跳过报告生成（--no-report）")
        return result
    from .report import generate_report
    report = generate_report(
        run_dir, project,
        stats0, cur_stats, b_conflicts_json, a_conflicts_json,
        "crops/before_full.png", "crops/after_full.png",
        crop_rows=crop_rows, rounds=len(all_changes),
        rollback_notes=rollback_notes, applied_changes=all_changes,
        sections=sections,
        trajectory=trajectory,
        polish_items=polish_items,
        header_items=header_items)
    result["report"] = str(report)
    log(f"报告已生成: {report}")
    return result
    result["report"] = str(report)
    log(f"报告已生成: {report}")
    return result
