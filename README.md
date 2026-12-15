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

## 笔的力度（v1.3.0）

右边“笔的力度”分开调四样，都按“笔高定位”记下的纸面高度算：

- **力度**：落笔时比纸面再往下压多少毫米（落笔 Z = 纸面 + 力度）。
- **抬笔**：笔画之间笔尖离开纸面多少毫米。Z0 是 Z 轴最高处，所以最多只能抬到“纸面高度”那么多；不够就把笔在笔夹里往上装一点，再做笔高定位。
- **跟随**：压得越深抬得越高（抬笔 = 抬笔 + 跟随 × 力度），对付“压深了就连笔”。
- **笔锋**：0 是整笔同样力度；调大后起笔多压一点、稍慢（顿笔），收笔逐渐变轻（出锋），每一笔还有一点不同。

中间的“力度试写页”写一块 5 种力度 × 几种抬笔高度的格子，每格几个字加一排间隔 1.2 mm 的短竖（抬笔不够短竖会被拖线连起来）。写完点最满意的一格就用它的设置。跟随和笔锋都为 0 时，生成的 G-code 和以前完全一样。

## 数学公式
正文里用 LaTeX 写法：`$...$` 嵌在行内，`$$...$$` 单独居中一行，一个公式写在同一行里。文字框上方有插入按钮。
```
求 $\lim_{x \to 0} \frac{\sin x}{x}$ 和 $f_{X|Y}(x|y)$
$$f(x,y)=\begin{cases} e^{-x}, & 0<y<x, \\ 0, & \text{其他.} \end{cases}$$
```
支持上下标、分数、根号、lim / ∑ / ∫ 的上下限、`\left \middle \right` 自动拉伸括号、cases 与矩阵、希腊字母和常用符号。公式里的字形统一用霞鹜文楷（手写体缺数学符号），分数线、根号、大括号按内容长度画。高的公式会自动多占几行。写不出来的公式按原样显示，方便发现写错的地方。实现在 `xiezitai/mathtex.py`。
分布律表格用 `\begin{array}{c|ccc} \diagbox{X}{Y} & 0 & 1 & 2 \\ \hline 0 & ... \end{array}`：每行占纸上一格，`|` 画竖线、`\hline` 画横线，`\diagbox` 是带斜线的表头。作业版面通常把“首行缩进”设为 0。

## 数学作业模式
文字框上方切到“数学作业”：不用 `$` 和 LaTeX，除中文外都按公式排（`xiezitai/shorthand.py`）。
```
36. P(A)=1/5   P(bar(ABC))=2/5
int_0^2 int_0^(2x) c dy dx => c=1/4
F(x,y)={
  0    x<1 或 y<2
  1    x>=2, y>=3
}
表
X\Y  2    3
2    0    1/2
```
`/` 把两边紧挨着的部分放上下（`1/2x` 是 2x 分之一，`1/2 x` 是二分之一乘 x）；两个空格分开两个算式；`H1` 是下标；分段函数以 `{` 结尾、`}` 收尾；表格以一行“表”开头、空行结束。`$...$` 仍然可用。

## 导入 Word
文字框上方“导入 Word”读取 `.docx`（`xiezitai/docx_import.py`）：正文照原样，Word 公式编辑器（`Alt`+`=`）里的公式转成 `$…$`，表格转成带线号的表格公式，自动编号会补回题号。MathType / 旧版公式对象和图片读不到，导入后会提示数量。导入后请对照原稿核对。

排版：放不下的长算式会在 `=`、`+`、`−` 前换行；数学模式下以 `=` 开头的行和上一行的等号对齐。
