# 写字台

小抄铺自己的写字机软件：文字 → 单线手写字 → G 代码 → GRBL 写字机。支持预览上直接排版修改、导入小抄铺订单码、一个程序管理多台写字机。

## 运行
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python run.py
```
打开 http://127.0.0.1:8790 。Windows 安装包在 Releases 页面下载。

## 目录
- `xiezitai/skeleton.py`：把字体字形转成单线笔画（骨架化）
- `xiezitai/layout.py`：排版和手写抖动（`Page` 纸张参数，`Hand` 随机程度）
- `xiezitai/gcode.py`：生成 G 代码（`Machine` 机器参数，存在 `machine.json`）
- `xiezitai/sim.py`：把 G 代码读回来画成图，检查文件本身是否正确
- `fonts/`：霞鹜文楷（SIL OFL 许可，见 `OFL-LXGWWenKai.txt`）

## 常用命令
```
python tools/make_gcode.py samples/lab-report.txt --out out/lab-report --seed 7
python tools/sample_page.py fonts/LXGWWenKai-Regular.ttf out/page.png
python tools/glyph_sheet.py fonts/LXGWWenKai-Regular.ttf "永字八法" out/sheet.png
```
`make_gcode` 每页输出一个 `.gcode` 和一张 `-sim.png`（蓝色是落笔书写，红色细线是抬笔空走）。

## 连机前要在 `machine.json` 里确认的
- `pen`：`servo`（舵机，`M3 S..`）还是 `z`（Z 轴步进）
- `servo_up` / `servo_down` 或 `z_up` / `z_down`：抬笔、落笔的具体数值
- `flip_x` / `flip_y` / `swap_xy` / `offset_x` / `offset_y`：机器原点和坐标方向
- `pen_down_delay` / `pen_up_delay`：落笔、抬笔后的停顿，一页约 2600 次抬落笔，这两项对总时间影响最大
- `draw_feed` / `travel_feed`：书写和空走速度（毫米/分钟）

默认值参考了商用写字软件给 GRBL 机器的出厂设置，**未经实机验证**。
