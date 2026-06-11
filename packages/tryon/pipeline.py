from __future__ import annotations

from PIL import Image

from packages.tryon.base import (
    AllCandidatesBlockedError,
    Candidate,
    GarmentAnalyst,
    ModerationBlockedError,
    OnEvent,
    ProgressEvent,
    QualityCritic,
    TryOnGenerator,
    TryOnResult,
)
from packages.tryon.critic import CriticPanel, default_gates
from packages.tryon.prompts import DEFAULT_WEIGHTS, build_corrective_feedback


def _noop_event(_: ProgressEvent) -> None:
    return None


def run_tryon(
    garments: Image.Image | list[Image.Image],
    model: Image.Image,
    *,
    pose_directive: str,
    pose_reference: Image.Image | None,
    analyst: GarmentAnalyst,
    generator: TryOnGenerator,
    critics: list[QualityCritic],
    n_candidates: int,
    max_rounds: int,
    accept_threshold: int,
    weights: dict[str, float] | None = None,
    gates: dict[str, int] | None = None,
    on_event: OnEvent | None = None,
) -> TryOnResult:
    if not critics:
        raise ValueError("At least one critic is required")
    garment_images = _normalize_garments(garments)
    weights = weights or DEFAULT_WEIGHTS
    gates = gates or default_gates()
    emit = on_event or _noop_event

    emit(
        ProgressEvent(
            "analyze",
            f"分析服装参考图（{len(garment_images)} 张）...",
            payload={
                "garment_reference_count": len(garment_images),
                "progress": 0.04,
            },
        )
    )
    spec = analyst.analyze(garment_images)
    emit(
        ProgressEvent(
            "analyze",
            "服装真值已锁定",
            payload={
                "spec": spec.to_dict(),
                "progress": 0.12,
            },
        )
    )

    best: Candidate | None = None
    feedback = ""
    all_candidates: list[Candidate] = []
    rounds_run = 0
    blocked_count = 0
    last_block_message = ""

    for round_idx in range(max(1, max_rounds)):
        rounds_run = round_idx + 1

        round_candidates: list[Candidate] = []
        target_candidates = max(1, n_candidates)
        for target_idx in range(target_candidates):
            event_payload = _progress_payload(
                "generate",
                round_idx,
                target_idx,
                target_candidates,
                max_rounds,
            )
            event_payload["feedback"] = feedback
            emit(
                ProgressEvent(
                    "generate",
                    f"第 {round_idx + 1} 轮生成候选 {target_idx + 1}/{target_candidates}",
                    round=round_idx,
                    index=target_idx,
                    payload=event_payload,
                )
            )
            try:
                images = generator.generate(
                    garment_images,
                    model,
                    spec,
                    pose_directive,
                    corrective_feedback=feedback,
                    pose_reference=pose_reference,
                    n=1,
                )
            except ModerationBlockedError as exc:
                # A single moderation block must not kill the whole job: skip this
                # candidate and keep going. If nothing is ever produced we surface
                # a recoverable AllCandidatesBlockedError after the loop.
                blocked_count += 1
                last_block_message = str(exc)
                emit(
                    ProgressEvent(
                        "blocked",
                        f"候选 {target_idx + 1}/{target_candidates} 被图片安全系统拦截，已跳过",
                        round=round_idx,
                        index=target_idx,
                        payload={
                            "moderation_blocked": True,
                            "detail": last_block_message,
                            **_progress_payload(
                                "retry",
                                round_idx,
                                target_idx,
                                target_candidates,
                                max_rounds,
                            ),
                        },
                    )
                )
                continue
            if not images:
                emit(
                    ProgressEvent(
                        "retry",
                        f"候选 {target_idx + 1}/{target_candidates} 未返回图像",
                        round=round_idx,
                        index=target_idx,
                        payload=_progress_payload(
                            "retry",
                            round_idx,
                            target_idx,
                            target_candidates,
                            max_rounds,
                        ),
                    )
                )
                continue

            img = images[0]
            idx = len(round_candidates)
            emit(
                ProgressEvent(
                    "candidate",
                    "候选生成",
                    round=round_idx,
                    index=idx,
                    image=img,
                    payload=_progress_payload(
                        "candidate",
                        round_idx,
                        idx,
                        target_candidates,
                        max_rounds,
                    ),
                )
            )
            reports = []
            for critic in critics:
                emit(
                    ProgressEvent(
                        "critique",
                        f"{critic.name} 评审中",
                        round=round_idx,
                        index=idx,
                        payload=_progress_payload(
                            "critique",
                            round_idx,
                            idx,
                            target_candidates,
                            max_rounds,
                        ),
                    )
                )
                reports.append(
                    critic.review(img, garment_images, model, spec, pose_directive)
                )
            merged = CriticPanel.merge_reports(
                reports,
                weights=weights,
                gates=gates,
                accept_threshold=accept_threshold,
            )
            candidate = Candidate(
                image=img,
                round=round_idx,
                index=idx,
                reports=reports,
                merged=merged,
            )
            all_candidates.append(candidate)
            round_candidates.append(candidate)
            emit(
                ProgressEvent(
                    "merge",
                    "评分完成",
                    round=round_idx,
                    index=idx,
                    payload={
                        "report": merged.to_dict(),
                        "reports": [report.to_dict() for report in reports],
                        **_progress_payload(
                            "merge",
                            round_idx,
                            idx,
                            target_candidates,
                            max_rounds,
                        ),
                    },
                )
            )

        if not round_candidates:
            emit(
                ProgressEvent(
                    "retry",
                    "本轮未返回候选图",
                    round=round_idx,
                    payload=_progress_payload(
                        "retry",
                        round_idx,
                        0,
                        target_candidates,
                        max_rounds,
                    ),
                )
            )
            continue

        round_best = max(round_candidates, key=lambda c: c.merged.total)
        best = round_best if best is None else max(best, round_best, key=lambda c: c.merged.total)
        if round_best.merged.accepted:
            emit(
                ProgressEvent(
                    "accept",
                    "通过验收",
                    round=round_idx,
                    payload={"progress": 0.95},
                )
            )
            return TryOnResult(spec, round_best, all_candidates, rounds_run, True)

        feedback = build_corrective_feedback(round_best.merged)
        emit(
            ProgressEvent(
                "retry",
                "未达标，按缺陷重生成",
                round=round_idx,
                payload={
                    "feedback": feedback,
                    **_progress_payload(
                        "retry",
                        round_idx,
                        target_candidates - 1,
                        target_candidates,
                        max_rounds,
                    ),
                },
            )
        )

    if best is None:
        if blocked_count:
            raise AllCandidatesBlockedError(
                last_block_message
                or "所有候选图都被图片安全系统拦截，未生成任何图像。"
            )
        raise RuntimeError("Try-on generation returned no candidates")
    emit(ProgressEvent("done", "轮次耗尽，返回历史最佳", payload={"progress": 0.95}))
    return TryOnResult(spec, best, all_candidates, rounds_run, False)


def _normalize_garments(garments: Image.Image | list[Image.Image]) -> list[Image.Image]:
    if isinstance(garments, list):
        out = garments
    else:
        out = [garments]
    if not out:
        raise ValueError("At least one garment reference image is required")
    return out


def _progress_payload(
    stage: str,
    round_idx: int,
    candidate_idx: int,
    total_candidates: int,
    max_rounds: int,
) -> dict:
    total_rounds = max(1, max_rounds)
    candidates = max(1, total_candidates)
    candidate = max(0, min(candidate_idx, candidates - 1))
    round_span = 0.82 / total_rounds
    base = 0.13 + round_idx * round_span
    candidate_span = round_span / candidates
    stage_offsets = {
        "generate": 0.10,
        "candidate": 0.38,
        "critique": 0.58,
        "merge": 0.86,
        "retry": 0.98,
    }
    offset = stage_offsets.get(stage, 0.10)
    progress = base + candidate * candidate_span + candidate_span * offset
    return {
        "progress": min(0.95, max(0.0, progress)),
        "candidate_current": candidate + 1,
        "candidate_total": candidates,
        "round_current": round_idx + 1,
        "round_total": total_rounds,
    }
