# tests/workflow/test_nodes.py
from PIL import Image
from packages.workflow.nodes.base import RunContext
from packages.workflow.nodes.input_node import InputHandler
from packages.workflow.nodes.crop_node import CropHandler

def _img(color, size=(40, 40)):
    return Image.new("RGB", size, color)

def test_input_emits_seeded_images():
    imgs = [_img("red"), _img("blue")]
    ctx = RunContext(node_id="n1", source_images={"n1": imgs})
    out = InputHandler().run({}, {}, ctx)
    assert out["images"] == imgs

def test_crop_trims_uniform_border():
    # white 40x40 with a 10x10 black square at (15,15) -> bbox shrinks to subject
    img = Image.new("RGB", (40, 40), "white")
    for x in range(15, 25):
        for y in range(15, 25):
            img.putpixel((x, y), (0, 0, 0))
    out = CropHandler().run({"images": [img]}, {"padding": 0.0}, RunContext(node_id="c"))
    w, h = out["images"][0].size
    assert (w, h) == (10, 10)

def test_crop_padding_expands_box():
    img = Image.new("RGB", (40, 40), "white")
    for x in range(15, 25):
        for y in range(15, 25):
            img.putpixel((x, y), (0, 0, 0))
    out = CropHandler().run({"images": [img]}, {"padding": 0.5}, RunContext(node_id="c"))
    w, h = out["images"][0].size
    assert w > 10 and h > 10  # padded beyond the 10px subject

from packages.workflow.nodes.imagegen_node import ImageGenHandler

class _FakeSceneGen:
    def __init__(self):
        self.calls = []
    def generate(self, product_image, reference_images, prompt_hint="", n=1):
        self.calls.append((prompt_hint, n))
        return [Image.new("RGB", (8, 8), "green") for _ in range(n)]

def test_imagegen_one_image_per_prompt_times_n():
    fake = _FakeSceneGen()
    handler = ImageGenHandler(provider_factory=lambda p, m: fake)
    params = {"prompts": ["正面", "反面", " "], "n_per_prompt": 2}
    out = handler.run({"images": [_img("red"), _img("blue")]}, params, RunContext(node_id="g"))
    # 2 non-blank prompts * 2 each = 4 images; blank prompt skipped
    assert len(out["images"]) == 4
    assert fake.calls == [("正面", 2), ("反面", 2)]

def test_imagegen_requires_input_images():
    handler = ImageGenHandler(provider_factory=lambda p, m: _FakeSceneGen())
    try:
        handler.run({"images": []}, {"prompts": ["x"]}, RunContext(node_id="g"))
        assert False, "expected ValueError"
    except ValueError:
        pass

from packages.workflow.nodes.upscale_node import UpscaleHandler
from packages.workflow.nodes.watermark_node import WatermarkHandler
from packages.workflow.nodes.archive_node import ArchiveHandler

def test_upscale_resizes_by_scale():
    out = UpscaleHandler().run({"images": [_img("red", (10, 20))]}, {"scale": 3}, RunContext(node_id="u"))
    assert out["images"][0].size == (30, 60)

def test_watermark_passthrough():
    src = [_img("red"), _img("blue")]
    out = WatermarkHandler().run({"images": src}, {}, RunContext(node_id="w"))
    assert out["images"] == src

def test_archive_passthrough_marks_final():
    events = []
    ctx = RunContext(node_id="a", on_event=events.append)
    src = [_img("red")]
    out = ArchiveHandler().run({"images": src}, {"folder": "archive"}, ctx)
    assert out["images"] == src
    assert any(e.get("payload", {}).get("final") for e in events)
