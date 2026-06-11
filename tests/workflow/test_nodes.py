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
