# 资料库（手工 seed 阶段）

按类别组织参考场景图：

```
data/seed_scenes/
├── kitchen/
│   ├── 01.jpg
│   ├── 02.jpg
│   └── ...
├── outdoor/
├── minimal_desk/
├── bedroom/
└── cafe/
```

放入图片后运行：

```bash
python scripts/seed_library.py
```

会生成 `manifest.json`，被 `packages/asset_library/retriever.py` 读取。

## 建议

- 每个类别 ≥5 张高质量图（光线、构图风格相近）。
- 类别命名使用 snake_case，对应 Streamlit 选项卡。
- Week 3 起将由 `workers/scraper/` 自动填充，届时手工库可保留作为基线。
