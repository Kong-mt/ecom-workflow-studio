from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Optional

from PIL import Image


class ModerationBlockedError(RuntimeError):
    """Raised when the image provider blocks a request after the safe retry.

    Lives here (not in a provider module) so the provider-agnostic pipeline can
    catch it without importing a specific provider.
    """


class AllCandidatesBlockedError(ModerationBlockedError):
    """Raised when every candidate generation was moderation-blocked and the
    run produced no usable image. Lets the service mark the job as a recoverable
    'blocked' state instead of a hard 'error'."""


@dataclass
class GarmentSpec:
    category: str
    primary_colors: list[str]
    fabric: str
    texture: str
    pattern: str
    structure: list[str]
    logos_text: list[str]
    must_preserve: list[str]
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "category": self.category,
            "primary_colors": self.primary_colors,
            "fabric": self.fabric,
            "texture": self.texture,
            "pattern": self.pattern,
            "structure": self.structure,
            "logos_text": self.logos_text,
            "must_preserve": self.must_preserve,
            "raw": self.raw,
        }


@dataclass
class QCAxisScore:
    axis: str
    score: int
    passed: bool
    defects: list[str]
    fixes: list[str]

    def to_dict(self) -> dict:
        return {
            "axis": self.axis,
            "score": self.score,
            "passed": self.passed,
            "defects": self.defects,
            "fixes": self.fixes,
        }


@dataclass
class QCReport:
    critic: str
    axes: list[QCAxisScore]
    total: float
    accepted: bool
    summary: str
    disagreement: bool = False

    def to_dict(self) -> dict:
        return {
            "critic": self.critic,
            "axes": [axis.to_dict() for axis in self.axes],
            "total": self.total,
            "accepted": self.accepted,
            "summary": self.summary,
            "disagreement": self.disagreement,
        }


@dataclass
class Candidate:
    image: Image.Image
    round: int
    index: int
    reports: list[QCReport]
    merged: QCReport

    def to_public_dict(self, url: str) -> dict:
        return {
            "url": url,
            "round": self.round,
            "index": self.index,
            "reports": [report.to_dict() for report in self.reports],
            "merged": self.merged.to_dict(),
            "total": self.merged.total,
            "accepted": self.merged.accepted,
            "axes": [axis.to_dict() for axis in self.merged.axes],
            "disagreement": self.merged.disagreement,
        }


@dataclass
class TryOnResult:
    spec: GarmentSpec
    best: Candidate
    all_candidates: list[Candidate]
    rounds: int
    accepted: bool


@dataclass
class ProgressEvent:
    stage: str
    message: str
    round: int = 0
    index: int = -1
    image: Optional[Image.Image] = None
    payload: dict = field(default_factory=dict)


OnEvent = Callable[[ProgressEvent], None]


class GarmentAnalyst(ABC):
    @abstractmethod
    def analyze(self, garment_images: list[Image.Image]) -> GarmentSpec:
        ...


class TryOnGenerator(ABC):
    @abstractmethod
    def generate(
        self,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        spec: GarmentSpec,
        pose_directive: str,
        corrective_feedback: str = "",
        pose_reference: Optional[Image.Image] = None,
        n: int = 1,
    ) -> list[Image.Image]:
        ...


class QualityCritic(ABC):
    name: str

    @abstractmethod
    def review(
        self,
        candidate: Image.Image,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        spec: GarmentSpec,
        pose_directive: str,
    ) -> QCReport:
        ...
