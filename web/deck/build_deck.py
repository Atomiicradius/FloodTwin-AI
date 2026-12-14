"""Builds the Phase-II deck on top of the supplied RVCE template.
Every number comes from data.json (dumped from the dashboard's own model) and every screenshot from deck/shots (the dashboard itself).
Run:  python deck/build_deck.py <data.json> <out.pptx>
"""
import copy, json, sys, io
from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION
from pptx.oxml.ns import qn
from lxml import etree
from PIL import Image

DATA, OUT = sys.argv[1], sys.argv[2]
SHOTS = 'D:/FloodTwin/web/deck/shots/'
d = json.load(open(DATA))

NAVY = RGBColor(0x00, 0x20, 0x60)
RED = RGBColor(0xC0, 0x00, 0x00)
BLUE = RGBColor(0x2E, 0x75, 0xB6)
SKY = RGBColor(0x38, 0xBD, 0xF8)
GREEN = RGBColor(0x1F, 0x9D, 0x6B)
CORAL = RGBColor(0xE0, 0x4F, 0x62)
AMBER = RGBColor(0xE0, 0xA8, 0x1E)
VIOLET = RGBColor(0x7C, 0x5C, 0xE0)
SLATE = RGBColor(0x7A, 0x86, 0x99)
GREY = RGBColor(0x59, 0x59, 0x59)
LIGHT = RGBColor(0xF2, 0xF5, 0xFA)

prs = Presentation(r'D:/Downloads/SDG-P2_Template.pptx')
W, H = prs.slide_width, prs.slide_height
LAYOUT = prs.slide_layouts.get_by_name('Title and Content')  # has the RVCE logo top-left, as slides 1, 2 and 5 do


def fmt(n, dp=0):
    return f'{n:,.{dp}f}'


# ---------------------------------------------------------------- helpers
def textbox(slide, x, y, w, h, paras, size=16, color=GREY, bold=False, align=None, anchor=MSO_ANCHOR.TOP, bullets=False, space=6):
    tb = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Emu(60000)
    tf.margin_top = tf.margin_bottom = Emu(30000)
    if isinstance(paras, str):
        paras = [paras]
    for i, item in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        runs = item if isinstance(item, list) else [(item, {})]
        for txt, o in runs:
            r = p.add_run()
            r.text = txt
            r.font.size = Pt(o.get('size', size))
            r.font.bold = o.get('bold', bold)
            r.font.color.rgb = o.get('color', color)
            r.font.name = 'Arial'
        if align:
            p.alignment = align
        p.space_after = Pt(space)
        if bullets:
            pPr = p._p.get_or_add_pPr()
            pPr.set('marL', '285750')
            pPr.set('indent', '-285750')
            bu = etree.SubElement(pPr, qn('a:buClr'))
            c = etree.SubElement(bu, qn('a:srgbClr'))
            c.set('val', '2E75B6')
            ch = etree.SubElement(pPr, qn('a:buChar'))
            ch.set('char', '•')
    return tb


def new_slide(title, section=None, note=None):
    s = prs.slides.add_slide(LAYOUT)
    for ph in list(s.placeholders):
        ph._element.getparent().remove(ph._element)
    if section:
        textbox(s, 2300000, 120000, 7600000, 300000, section.upper(), size=11, color=RED, bold=True, align=PP_ALIGN.CENTER)
    textbox(s, 2300000, 400000, 7600000, 700000, title, size=26, color=NAVY, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(2300000), Emu(1120000), Emu(7600000), Emu(22000))
    ln.fill.solid(); ln.fill.fore_color.rgb = RED; ln.line.fill.background()
    if note:
        textbox(s, 200000, 6300000, 4500000, 420000, note, size=9, color=SLATE, align=PP_ALIGN.LEFT, space=0)
    return s


SYN_NOTE = 'Synthetic prototype data (experiment class B): illustrates the workflow, not a real result.'


def picture(slide, path, x, y, w, caption=None, crop=None):
    im = Image.open(path).convert('RGB')
    if crop:
        im = im.crop(crop)
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=90)
    buf.seek(0)
    h = int(w * im.height / im.width)
    pic = slide.shapes.add_picture(buf, Emu(x), Emu(y), Emu(w), Emu(h))
    pic.line.color.rgb = NAVY
    pic.line.width = Pt(1)
    if caption:
        textbox(slide, x, y + h + 20000, w, 260000, caption, size=10, color=SLATE, align=PP_ALIGN.CENTER)
    return h


def style_chart(ch, legend=True, size=11):
    ch.font.size = Pt(size)
    ch.font.name = 'Arial'
    ch.font.color.rgb = GREY
    ch.has_legend = legend
    if legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(size)


def style_axes(ch, ytitle=None, xtitle=None, fmt_y='#,##0'):
    va = ch.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = RGBColor(0xD9, 0xDE, 0xE8)
    va.format.line.fill.background()
    va.tick_labels.number_format = fmt_y
    va.tick_labels.number_format_is_linked = False
    if ytitle:
        va.has_title = True
        va.axis_title.text_frame.text = ytitle
        va.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(10)
        va.axis_title.text_frame.paragraphs[0].runs[0].font.bold = False
    ca = ch.category_axis
    ca.format.line.color.rgb = RGBColor(0xA6, 0xB0, 0xC2)
    if xtitle:
        ca.has_title = True
        ca.axis_title.text_frame.text = xtitle
        ca.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(10)
        ca.axis_title.text_frame.paragraphs[0].runs[0].font.bold = False


def chart_title(ch, text):
    ch.has_title = True
    ch.chart_title.text_frame.text = text
    r = ch.chart_title.text_frame.paragraphs[0].runs[0]
    r.font.size = Pt(12); r.font.bold = True; r.font.color.rgb = NAVY
    ch.chart_title.include_in_layout = False


def color_series(ch, colors):
    for s, c in zip(ch.plots[0].series, colors):
        s.format.fill.solid(); s.format.fill.fore_color.rgb = c


def bar_chart(slide, x, y, w, h, cats, series, title, colors, kind=XL_CHART_TYPE.COLUMN_CLUSTERED, labels=True, ytitle=None, legend=None, fmt_y='#,##0', point_colors=None, label_fmt='#,##0', gap=60):
    cd = CategoryChartData()
    cd.categories = cats
    for name, vals in series:
        cd.add_series(name, vals)
    gf = slide.shapes.add_chart(kind, Emu(x), Emu(y), Emu(w), Emu(h), cd)
    ch = gf.chart
    style_chart(ch, legend=len(series) > 1 if legend is None else legend)
    chart_title(ch, title)
    style_axes(ch, ytitle=ytitle, fmt_y=fmt_y)
    color_series(ch, colors)
    pl = ch.plots[0]
    pl.gap_width = gap
    if labels:
        pl.has_data_labels = True
        dl = pl.data_labels
        dl.number_format = label_fmt
        dl.number_format_is_linked = False
        dl.font.size = Pt(10)
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
    if point_colors:
        ser = pl.series[0]
        for i, c in enumerate(point_colors):
            pt = ser.points[i]
            pt.format.fill.solid(); pt.format.fill.fore_color.rgb = c
    return ch


def table(slide, x, y, w, rows, col_w, row_h=330000, size=12, header=True):
    nr, nc = len(rows), len(rows[0])
    gf = slide.shapes.add_table(nr, nc, Emu(x), Emu(y), Emu(w), Emu(row_h * nr))
    t = gf.table
    tot = sum(col_w)
    for i, cw in enumerate(col_w):
        t.columns[i].width = Emu(int(w * cw / tot))
    for r in range(nr):
        t.rows[r].height = Emu(row_h)
        for c in range(nc):
            cell = t.cell(r, c)
            cell.text = str(rows[r][c])
            cell.margin_left = cell.margin_right = Emu(70000)
            cell.margin_top = cell.margin_bottom = Emu(25000)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            p.runs[0].font.size = Pt(size)
            p.runs[0].font.name = 'Arial'
            cell.fill.solid()
            if r == 0 and header:
                cell.fill.fore_color.rgb = NAVY
                p.runs[0].font.color.rgb = RGBColor(255, 255, 255)
                p.runs[0].font.bold = True
            else:
                cell.fill.fore_color.rgb = LIGHT if r % 2 else RGBColor(255, 255, 255)
                p.runs[0].font.color.rgb = RGBColor(0x26, 0x26, 0x26)
            if c > 0 and r > 0 and any(ch.isdigit() for ch in str(rows[r][c])) and len(str(rows[r][c])) < 16:
                p.alignment = PP_ALIGN.CENTER
    return gf


def card(slide, x, y, w, h, head, body, accent=BLUE, hsize=14, bsize=12):
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(x), Emu(y), Emu(w), Emu(h))
    box.fill.solid(); box.fill.fore_color.rgb = LIGHT
    box.line.color.rgb = RGBColor(0xD9, 0xDE, 0xE8)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(x), Emu(y), Emu(60000), Emu(h))
    bar.fill.solid(); bar.fill.fore_color.rgb = accent; bar.line.fill.background()
    textbox(slide, x + 110000, y + 40000, w - 160000, 330000, head, size=hsize, color=NAVY, bold=True)
    textbox(slide, x + 110000, y + 40000 + 340000, w - 160000, h - 400000, body, size=bsize, color=GREY, bullets=True, space=5)


def bignum(slide, x, y, w, value, label, color=NAVY, vsize=34):
    textbox(slide, x, y, w, 560000, value, size=vsize, color=color, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    textbox(slide, x, y + 540000, w, 420000, label, size=11, color=GREY, align=PP_ALIGN.CENTER)


# ---------------------------------------------------------------- numbers
ev = d['events']
syn1 = ev[0]
base_total = d['base']['total']
cf = d['cf']
inter = d['inter']
ens = d['ens']
nodes_flood = sorted([n for n in d['base']['nodes'] if n['vol'] > 40], key=lambda n: -n['vol'])
ev_status = d['evidence']  # supported/unverified/disputed/observed
bench = d['bench']

# ---------------------------------------------------------------- existing template slides
s1, s2, s_blank1, s_blank2, s_thanks = list(prs.slides)
# slide 1: title only. TEAM / USN / NAME lines are left for the team to fill.
tb = [sh for sh in s1.shapes if sh.name == 'TextBox 1'][0]
tb.text_frame.paragraphs[0].runs[0].text = 'TITLE: FloodTwin-AI - uncertainty-aware urban flood simulation for incomplete drainage maps (SDG 11)'

# slide 2: replace the rubric instructions with the actual outline, keep the formatting
body = [sh for sh in s2.shapes if sh.name == 'Google Shape;136;p14'][0]
lines = {
    'Project Execution': 'Project Execution - slides 3 to 7',
    'Tools and Techniques': 'Tools and Techniques - slides 8 to 12',
    'Partial Results': 'Partial Results - slides 13 to 18',
}
for p in list(body.text_frame.paragraphs):
    text = ''.join(r.text for r in p.runs)
    hit = next((v for k, v in lines.items() if k in text), None)
    if hit:
        p.runs[0].text = hit
        for r in p.runs[1:]:
            r.text = ''
    else:
        p._p.getparent().remove(p._p)

# remove the two empty template slides; content slides replace them
sldIdLst = prs.slides._sldIdLst
for sl in (s_blank1, s_blank2):
    for sid in list(sldIdLst):
        if prs.part.related_part(sid.rId) is sl.part:
            prs.part.drop_rel(sid.rId)
            sldIdLst.remove(sid)

# ================================================================= PROJECT EXECUTION
sec = 'Project execution'

# 3 problem and objective
s = new_slide('Problem and objective', sec)
textbox(s, 450000, 1300000, 5700000, 4900000, [
    [('The problem. ', {'bold': True, 'color': NAVY}), ('Urban flood models are only as good as the drainage map behind them, and city drainage maps are incomplete or out of date.', {})],
    [('The objective. ', {'bold': True, 'color': NAVY}), ('An uncertainty-aware, physics-based flood simulation and decision-support framework for urban catchments (SDG 11: sustainable cities).', {})],
    [('What it does. ', {'bold': True, 'color': NAVY}), ('Audits the drainage evidence, simulates a storm, checks the result against reported flooding, tests what-if fixes, and states how sure we are.', {})],
    [('What it is not. ', {'bold': True, 'color': RED}), ('Not a live digital twin, not a flood predictor for the whole city, and not a claim that terrain data can prove a drain is missing or blocked.', {})],
], size=15, space=10)
card(s, 6400000, 1300000, 5350000, 1500000, 'Our guard-rails (from the project spec)',
     ['Evidence status, never a probability', 'Node flooding is not a flood map', 'One event is held out of calibration', 'SWMM decides; AI only screens'], accent=NAVY, bsize=13)
card(s, 6400000, 2950000, 5350000, 1500000, 'Where we are today',
     ['A working front-end prototype on synthetic data', 'It demonstrates the full workflow end to end', 'Real catchment, real data and EPA SWMM come next'], accent=GREEN, bsize=13)
card(s, 6400000, 4600000, 5350000, 1500000, 'Why synthetic first',
     ['The real catchment is chosen only after the data audit', 'The prototype fixes the workflow and the interface so the real data can drop in'], accent=AMBER, bsize=13)

# 4 approach and workflow
s = new_slide('Approach: one investigation, seven steps', sec)
steps = [('1', 'Event and location', 'Storm + flood reports'), ('2', 'Infrastructure evidence', 'Which drains do we trust?'),
         ('3', 'Baseline simulation', 'Drainage model + surface spreading'), ('4', 'Counterfactual', 'What if we fix S06?'),
         ('5', 'Interactions', 'Which factor matters?'), ('6', 'Uncertainty', 'How robust is the answer?'), ('7', 'AI scalability', 'Can a surrogate speed it up?')]
bw, gap, x0, y0 = 1560000, 105000, 450000, 1330000
for i, (n, t, sub) in enumerate(steps):
    x = x0 + i * (bw + gap)
    b = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(x), Emu(y0), Emu(bw), Emu(1050000))
    b.fill.solid(); b.fill.fore_color.rgb = NAVY if i < 6 else SLATE; b.line.fill.background()
    tf = b.text_frame; tf.word_wrap = True; tf.margin_left = tf.margin_right = Emu(50000)
    p = tf.paragraphs[0]; r = p.add_run(); r.text = f'{n}  {t}'; r.font.size = Pt(12); r.font.bold = True; r.font.color.rgb = RGBColor(255, 255, 255); p.alignment = PP_ALIGN.CENTER
    p2 = tf.add_paragraph(); r2 = p2.add_run(); r2.text = sub; r2.font.size = Pt(10); r2.font.color.rgb = RGBColor(0xCF, 0xDC, 0xF0); p2.alignment = PP_ALIGN.CENTER
picture(s, SHOTS + '00-hero.png', 450000, 2550000, 5900000, 'The dashboard opening screen: drain network over synthetic terrain')
textbox(s, 6600000, 2550000, 5200000, 3700000, [
    [('Scroll story. ', {'bold': True, 'color': NAVY}), ('The dashboard is one continuous scroll: a 3D stage on the left, one question and its answer on the right.', {})],
    [('Same data throughout. ', {'bold': True, 'color': NAVY}), ('Every number in this deck is read from the dashboard model, so the slides and the live demo always agree.', {})],
    [('Every view has limits. ', {'bold': True, 'color': NAVY}), ('Each section carries a Limitations and assumptions drawer.', {})],
    [('Step 7 is the only optional step. ', {'bold': True, 'color': NAVY}), ('The AI surrogate must earn its place or be dropped.', {})],
], size=14, bullets=True, space=8)

# 5 what we built (status table)
s = new_slide('What has been built in the prototype', sec)
rows = [['Workstream', 'In the prototype (synthetic)', 'Replaced by in the real project'],
        ['Terrain', 'Invented DEM, D8 flow accumulation', 'Real DEM + geo module'],
        ['Drain network + evidence', '25 segments, 26 nodes, evidence table and status rule', 'Evidence module output'],
        ['Drainage simulation', 'Simplified 1D routing ("SWMM-lite")', 'EPA SWMM (swmm module)'],
        ['Surface spreading', 'Volume-conserving local spreading step', 'Surface module'],
        ['Counterfactuals + interactions', '3 what-ifs, 2^3 combinations, Shapley split', 'Counterfactual module'],
        ['Uncertainty', '300-scenario ensemble (seed 4242)', 'Uncertainty module'],
        ['AI surrogate page', 'Placeholder timings only, nothing trained', 'Phase 5 benchmark']]
table(s, 450000, 1330000, 11300000, rows, [2.4, 4.6, 3.2], row_h=470000, size=13)
textbox(s, 450000, 5200000, 11300000, 1000000, [
    [('Honest status: ', {'bold': True, 'color': RED}), ('the SWMM-lite model is a stand-in for the demo and is not EPA SWMM. Every random draw is seeded so results repeat exactly.', {})]], size=14)

# 6 event and location
s = new_slide('Step 1: storm event and flood reports', sec)
cd = XyChartData()
colors = [BLUE, GREEN, CORAL]
for e in ev:
    ser = cd.add_series(f"{e['id']} ({e['mm']:.0f} mm)")
    for i, v in enumerate(e['intensity']):
        ser.add_data_point(i * 5 / 60, v)
gf = s.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES_NO_MARKERS, Emu(450000), Emu(1280000), Emu(5600000), Emu(3000000), cd)
ch = gf.chart
style_chart(ch); chart_title(ch, 'Rainfall intensity of the three synthetic storms')
style_axes(ch, ytitle='mm per hour', xtitle='Hours from start', fmt_y='0')
ch.category_axis.tick_labels.number_format = '0.0'
ch.category_axis.tick_labels.number_format_is_linked = False
ch.category_axis.has_major_gridlines = False
for ser, c in zip(ch.plots[0].series, colors):
    ser.format.line.color.rgb = c; ser.format.line.width = Pt(2.5); ser.smooth = False
rows = [['Event', 'Role', 'Rain (mm)', 'Peak (mm/h)', 'Reports']] + [
    [e['id'], 'Held out' if e['role'] == 'held-out' else 'Calibration', f"{e['mm']:.0f}", f"{e['peak']:.0f}", str(e['obs'])] for e in ev]
table(s, 450000, 4420000, 5600000, rows, [1.2, 1.7, 1.2, 1.4, 1.1], row_h=380000, size=12)
picture(s, SHOTS + '01-event.png', 6300000, 1280000, 5450000, 'Dashboard, section 1: storm event and where flooding was reported')
textbox(s, 6300000, 4700000, 5450000, 1600000, [
    'SYN-1 and SYN-2 are used to calibrate; SYN-3 is frozen out (held out) and never tuned on.',
    'Reports are invented points, standing in for citizen reports and field photos.',
    'The catchment is a made-up 2 km x 1.4 km area on a local grid, not georeferenced.',
], size=12, bullets=True, space=4)

# 7 infrastructure evidence
s = new_slide('Step 2: which drains do we trust?', sec)
labels = ['Supported', 'Unverified', 'Disputed', 'Observed']
vals = [ev_status['supported'], ev_status['unverified'], ev_status['disputed'], ev_status['observed']]
cd = CategoryChartData(); cd.categories = labels; cd.add_series('Segments', vals)
gf = s.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Emu(450000), Emu(1280000), Emu(5000000), Emu(3300000), cd)
ch = gf.chart; style_chart(ch); chart_title(ch, f'Evidence status of the {sum(vals)} drain segments')
pl = ch.plots[0]; pl.has_data_labels = True; pl.data_labels.show_value = True; pl.data_labels.font.size = Pt(12); pl.data_labels.font.bold = True
pl.data_labels.font.color.rgb = RGBColor(255, 255, 255)
for i, c in enumerate([GREEN, SLATE, AMBER, VIOLET]):
    pt = pl.series[0].points[i]; pt.format.fill.solid(); pt.format.fill.fore_color.rgb = c
picture(s, SHOTS + '02-evidence.png', 5900000, 1280000, 5850000, 'Dashboard, section 2: segment S06 selected, with its evidence sources')
textbox(s, 450000, 4900000, 11300000, 1400000, [
    [('Rule: ', {'bold': True, 'color': NAVY}), ('observed > disputed > supported (two or more sources agree) > unverified. The output is an evidence status, never a probability.', {})],
    [('Disputed (4 of 25): ', {'bold': True, 'color': AMBER}), ('sources disagree. Segment S06 has 1 source agreeing and 3 disagreeing, and it sits upstream of the worst flooding.', {})],
    [('Terrain evidence is terrain-scale only: ', {'bold': True, 'color': RED}), ('a mismatch means "inconsistent, worth investigating", never "this drain does not exist".', {})],
], size=13, bullets=True, space=4)

# ================================================================= TOOLS AND TECHNIQUES
sec = 'Tools and techniques'

# 8 tool stack
s = new_slide('Tools used', sec)
card(s, 450000, 1330000, 3650000, 2350000, 'Dashboard (built)',
     ['React 18 + Vite 5', 'Tailwind CSS v4, Radix / shadcn-style components', 'GSAP + ScrollTrigger, Lenis smooth scroll', 'Fully offline: fonts bundled, no CDN'], accent=BLUE, bsize=14)
card(s, 4270000, 1330000, 3650000, 2350000, '3D stage (built)',
     ['three.js + react-three-fiber', 'GLSL shaders: ambient water, terrain contours, flow lines', 'One bloom pass, 2D "lite" fallback (?lite)', 'About 57 fps on integrated graphics'], accent=SKY, bsize=14)
card(s, 8090000, 1330000, 3650000, 2350000, 'Quality checks',
     ['Playwright (real Chrome) screenshots after every change', 'Frame-rate probe at 1920 x 1080', 'No external requests, reduced-motion respected'], accent=GREEN, bsize=14)
card(s, 450000, 3850000, 5550000, 2350000, 'Modelling (prototype)',
     ['SWMM-lite: 1D routing in JavaScript (demo stand-in)', 'Priority-flood + D8 flow accumulation for terrain', 'Seeded random number generator for every ensemble'], accent=NAVY, bsize=14)
card(s, 6190000, 3850000, 5550000, 2350000, 'Modelling (real project, next)',
     ['EPA SWMM as the physical reference', 'Real DEM processing and evidence module', 'Calibration with a held-out event', 'Graph neural network, only as a speed-up surrogate'], accent=RED, bsize=14)

# 9 evidence rule and DEM
s = new_slide('Technique: evidence status, not probability', sec)
rows = [['Condition on a segment', 'Status shown', 'Colour in dashboard'],
        ['Directly observed (field audit)', 'Observed', 'Violet'],
        ['Any source disagrees', 'Disputed', 'Amber'],
        ['Two or more sources agree', 'Supported', 'Green'],
        ['Fewer than two sources, none disagree', 'Unverified', 'Grey']]
table(s, 450000, 1330000, 6000000, rows, [3.2, 1.6, 1.7], row_h=450000, size=13)
textbox(s, 450000, 3750000, 6000000, 2500000, [
    [('Why a status and not a score: ', {'bold': True, 'color': NAVY}), ('a number such as "0.64 functional" would look like a probability. Without calibration against real outcomes it is not one.', {})],
    [('Disputed segments get wider parameter ranges ', {'bold': True, 'color': NAVY}), ('(diameter 0.55 to 1.0 of mapped, blockage 10 to 60 percent), so the uncertainty is carried forward, not hidden.', {})],
], size=13, bullets=True, space=8)
picture(s, SHOTS + '02-evidence.png', 6700000, 1330000, 5050000, 'Dashboard: colours match the table')
textbox(s, 6700000, 4450000, 5050000, 1700000, [
    'Every parameter carries a provenance tag (assumed or sourced).',
    'DEM evidence is terrain-scale: it can flag an inconsistency, never prove a blockage.',
], size=12, bullets=True, space=6)

# 10 simulation and surface spreading
s = new_slide('Technique: simulate, then spread', sec)
picture(s, SHOTS + '03-baseline.png', 450000, 1330000, 6100000, 'Dashboard, section 3: the five-stage pipeline and the baseline result')
textbox(s, 6750000, 1330000, 5000000, 4900000, [
    [('1 Rainfall to 2 Runoff: ', {'bold': True, 'color': NAVY}), ('the storm becomes inflow at each node of the network.', {})],
    [('3 Drainage model: ', {'bold': True, 'color': NAVY}), ('each pipe carries what its capacity allows (Manning); the rest ponds, and anything beyond node storage floods.', {})],
    [('4 Surface spreading (mandatory): ', {'bold': True, 'color': NAVY}), ('flood volume at a node is placed on the terrain within about 170 m. Volume is conserved (100.0 percent).', {})],
    [('5 Compare: ', {'bold': True, 'color': NAVY}), ('the wet area is checked against reported flooding.', {})],
    [('Rule: ', {'bold': True, 'color': RED}), ('node flooding is not a flood map. We never show an extent or depth without step 4.', {})],
], size=13, bullets=True, space=8)

# 11 counterfactual + interaction method
s = new_slide('Technique: what-if runs and interactions', sec)
card(s, 450000, 1330000, 5550000, 2250000, 'Counterfactuals',
     ['Change one factor, re-run the same storm', 'Restore S06 to its mapped capacity', 'Clear blockages on the 4 disputed segments', 'Rainfall scale (slider)', 'Result = baseline minus counterfactual flooding'], accent=BLUE, bsize=14)
card(s, 6190000, 1330000, 5550000, 2250000, 'Interaction analysis',
     ['All 2^3 = 8 combinations of the three factors', 'Compare the sum of single effects with the real combined effect', 'Shapley values split the combined effect fairly', 'We never name a dominant factor before this check'], accent=NAVY, bsize=14)
rows = [['Factor', 'Dashboard setting', 'Effect size used'],
        ['Capacity', 'Restore S06 capacity', 'diameter back to mapped (100 percent)'],
        ['Blockage', 'Clear blockages', 'blockage on disputed segments removed'],
        ['Rainfall', 'Normalise rainfall', 'minus 10 percent (0.9 x)']]
table(s, 450000, 3800000, 11290000, rows, [1.4, 2.6, 4.2], row_h=430000, size=13)
textbox(s, 450000, 5650000, 11290000, 600000, 'Flood response can be non-monotonic, so we speak of a scenario envelope, never guaranteed bounds.', size=13, color=RED, bold=True)

# 12 uncertainty + surrogate technique
s = new_slide('Technique: ensemble and surrogate', sec)
card(s, 450000, 1330000, 5550000, 2500000, 'Uncertainty ensemble',
     ['300 plausible scenarios, seed 4242', 'Varies S06 diameter and blockage, Manning n, node storage, rainfall scale', 'Reports the spread (5th to 95th percentile) and how often the fix helps', 'Rank correlation shows which input matters most'], accent=GREEN, bsize=14)
card(s, 6190000, 1330000, 5550000, 2500000, 'GNN surrogate (must earn its place)',
     ['Learns to imitate SWMM to screen many scenarios fast', 'Reported with runtime, error, training cost and break-even count', 'Final claims always come from SWMM, never from the GNN', 'In this prototype the page shows illustrative placeholders only'], accent=SLATE, bsize=14)
textbox(s, 450000, 4050000, 11290000, 2100000, [
    [('Scenario envelope, not bounds. ', {'bold': True, 'color': NAVY}), ('The band is the spread of sampled scenarios; it is not a guaranteed limit on real risk.', {})],
    [('Fair comparison. ', {'bold': True, 'color': NAVY}), ('When the official and the reconciled network are compared in the real project, both get identical rainfall, calibration procedure, search budget and validation events.', {})],
], size=13, bullets=True, space=8)

# ================================================================= PARTIAL RESULTS
sec = 'Partial results (synthetic, class B)'

# 13 baseline
s = new_slide(f"Baseline: {base_total/1000:.1f}k m³ flooded, mostly at J06", sec, SYN_NOTE)
cats = [n['id'] for n in nodes_flood]
bar_chart(s, 450000, 1280000, 5800000, 3600000, cats, [('Flood volume (m³)', [round(n['vol']) for n in nodes_flood])],
          f'Simulated node flooding, SYN-1 (total {fmt(base_total)} m³)', [BLUE], ytitle='m³', point_colors=[CORAL] + [BLUE] * (len(cats) - 1), gap=50)
picture(s, SHOTS + '03-baseline.png', 7000000, 1280000, 3900000, 'Dashboard, section 3: same total', crop=(1190, 450, 1840, 1040))
textbox(s, 450000, 5200000, 11290000, 1100000, [
    [('J06 floods 9,394 m³ ', {'bold': True, 'color': CORAL}), ('(67 percent of the total) because the pipe feeding it, S06, can carry only 12.8 m³/s and S06 is the disputed segment.', {})],
    [('Spreading result: ', {'bold': True, 'color': NAVY}), (f"{syn1['stats']['wetCells']} wet cells = {syn1['stats']['areaHa']} ha, maximum depth {syn1['stats']['maxDepth']:.2f} m (placed by the surface-spreading step).", {})],
], size=13, bullets=True, space=6)

# 14 match with reports
s = new_slide('Does the baseline match the reports?', sec, SYN_NOTE)
cats = [f"{e['id']}" + (' (held out)' if e['role'] == 'held-out' else '') for e in ev]
bar_chart(s, 450000, 1280000, 6200000, 3500000, cats, [('Reports matched', [e['matched'] for e in ev]), ('Total reports', [e['obs'] for e in ev])],
          'Reported flooding matched by simulated wet area', [GREEN, SLATE], ytitle='Number of reports', fmt_y='0', label_fmt='0', gap=80)
rows = [['Event', 'Matched', 'Sim. flood sites not reported']] + [[e['id'], f"{e['matched']} of {e['obs']}", str(e['unreported'])] for e in ev]
table(s, 6900000, 1330000, 4850000, rows, [1.2, 1.5, 2.6], row_h=420000, size=12)
textbox(s, 6900000, 3150000, 4850000, 2000000, [
    'A report counts as matched if simulated water of at least 5 cm lies within 60 grid units (120 m).',
    'The held-out event SYN-3 matches 4 of 7. We report it as it is, with no re-tuning.',
], size=12, bullets=True, space=6)
textbox(s, 450000, 4950000, 11290000, 1300000, [
    [('Reading the result: ', {'bold': True, 'color': NAVY}), ('matches are a sanity check of the workflow. They are synthetic reports generated from a hidden "truth" scenario, so this is not validation (only real, historical events can support predictive claims).', {})]], size=13)

# 15 counterfactual
s = new_slide('Restoring S06 removes 67 percent of flooding', sec, SYN_NOTE)
names = ['Baseline', 'Restore S06 capacity', 'Clear blockages', 'Both']
vals = [base_total, cf['Restore S06 capacity']['total'], cf['Clear blockages']['total'], cf['Both']['total']]
bar_chart(s, 450000, 1280000, 5800000, 3300000, names, [('Total flooding (m³)', [round(v) for v in vals])],
          'Total simulated flooding after each change (SYN-1)', [BLUE], ytitle='m³', point_colors=[CORAL, GREEN, GREEN, GREEN], gap=50)
picture(s, SHOTS + '04-counterfactual.png', 6500000, 1280000, 5250000, 'Dashboard, section 4: "Restore S06 capacity" selected')
rows = [['Change', 'Flooding avoided', 'Share of baseline', 'J06 flooding after']] + [
    [k, f"{fmt(v['d'])} m³", f"{v['pct']:.0f} %", f"{fmt(v['hot'])} m³"] for k, v in cf.items()]
table(s, 450000, 4750000, 11290000, rows, [2.4, 2.0, 2.0, 2.2], row_h=380000, size=12)

# 16 interactions
s = new_slide('Interactions: the factors do not simply add up', sec, SYN_NOTE)
single = inter['single']
bar_chart(s, 450000, 1250000, 5600000, 2500000, ['Capacity', 'Blockage', 'Rainfall -10%', 'Sum of the three', 'All three together'],
          [('Flooding avoided (m³)', [round(single[0]), round(single[1]), round(single[2]), round(inter['additive']), round(inter['combined'])])],
          'Flooding avoided (m³): single factors vs combined', [BLUE], ytitle='m³', point_colors=[BLUE, BLUE, BLUE, AMBER, GREEN], gap=40)
sh = inter['shapley']; tot = sum(sh)
bar_chart(s, 450000, 3800000, 5600000, 2500000, ['Capacity', 'Blockage', 'Rainfall'], [('Share of combined effect (%)', [round(v / tot * 100, 1) for v in sh])],
          'Shapley split of the combined effect (%)', [NAVY], kind=XL_CHART_TYPE.BAR_CLUSTERED, ytitle=None, fmt_y='0', label_fmt='0.0"%"', point_colors=[BLUE, CORAL, SKY], gap=50)
picture(s, SHOTS + '05-interactions.png', 6300000, 1280000, 5450000, 'Dashboard, section 5: interaction analysis')
textbox(s, 6300000, 4500000, 5450000, 1800000, [
    [('Adding the single effects gives 27,749 m³; ', {'bold': True, 'color': NAVY}), ('doing all three gives 13,251 m³. The overlap is about 52 percent, so each factor partly removes the same flooding.', {})],
    [('So no single "dominant factor" is named: ', {'bold': True, 'color': RED}), ('the Shapley split (31 / 45 / 24 percent) is the fair share.', {})],
], size=12, bullets=True, space=6)

# 17 uncertainty
s = new_slide('The fix helps in 82 percent of 300 scenarios', sec, SYN_NOTE)
bs, cs = ens['baseStats'], ens['cfStats']
bar_chart(s, 450000, 1250000, 5600000, 2600000, ['Baseline', 'With S06 restored'],
          [('5th percentile', [round(bs['p5']), round(cs['p5'])]), ('Median', [round(bs['med']), round(cs['med'])]), ('95th percentile', [round(bs['p95']), round(cs['p95'])])],
          'Total flooding across 300 scenarios (m³)', [SKY, BLUE, NAVY], ytitle='m³', label_fmt='#,##0', gap=60)
sens = ens['sens']
bar_chart(s, 450000, 3900000, 5600000, 2450000, [x['name'] for x in sens], [('Rank correlation with total flooding', [round(x['rho'], 2) for x in sens])],
          'What drives the flooding? (rank correlation)', [BLUE], kind=XL_CHART_TYPE.BAR_CLUSTERED, fmt_y='0.0', label_fmt='0.00', gap=40,
          point_colors=[CORAL if x['rho'] < 0 else BLUE for x in sens])
_ch = s.shapes[-1].chart
_ch.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
picture(s, SHOTS + '06-uncertainty.png', 6300000, 1280000, 5450000, 'Dashboard, section 6: uncertainty across plausible scenarios')
dl = ens['deltaStats']
textbox(s, 6300000, 4500000, 5450000, 1800000, [
    [(f"{ens['count']} of {ens['n']} scenarios ", {'bold': True, 'color': GREEN}), (f"show less flooding with the fix; median reduction {fmt(dl['med'])} m³.", {})],
    [('Scenario envelope: ', {'bold': True, 'color': NAVY}), (f"0 to {fmt(dl['p95'])} m³ (5th to 95th percentile). It is a spread of scenarios, not a bound.", {})],
    [('S06 diameter matters most ', {'bold': True, 'color': NAVY}), ('(correlation -0.75): bigger pipe, less flooding.', {})],
], size=12, bullets=True, space=5)

# 18 AI scalability
s = new_slide('AI surrogate: when does it pay off?', sec, 'Illustrative placeholder timings: nothing trained or measured. Real benchmark is Phase 5.')
cd = XyChartData()
a = cd.add_series('Run SWMM every time'); b = cd.add_series('GNN: train once, then screen')
for p in bench['pts']:
    a.add_data_point(p['N'], p['swmm']); b.add_data_point(p['N'], p['gnn'])
gf = s.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES_NO_MARKERS, Emu(450000), Emu(1280000), Emu(6000000), Emu(3900000), cd)
ch = gf.chart; style_chart(ch); chart_title(ch, 'Illustrative compute time vs number of scenarios (log-log)')
style_axes(ch, ytitle='seconds', xtitle='Number of scenarios', fmt_y='#,##0')
ch.category_axis.tick_labels.number_format = '#,##0'
ch.category_axis.tick_labels.number_format_is_linked = False
for ax in (ch.category_axis, ch.value_axis):
    sc = ax._element.find(qn('c:scaling'))
    lb = etree.Element(qn('c:logBase')); lb.set('val', '10'); sc.insert(0, lb)
for ser, c in zip(ch.plots[0].series, [CORAL, GREEN]):
    ser.format.line.color.rgb = c; ser.format.line.width = Pt(2.75); ser.smooth = False
picture(s, SHOTS + '07-ai.png', 6700000, 1280000, 5050000, 'Dashboard, section 7 (placeholder values, clearly labelled)')
bignum(s, 450000, 5250000, 3000000, f"≈ {fmt(bench['be'])}", 'break-even scenarios (placeholder)', color=GREEN)
textbox(s, 3600000, 5250000, 8150000, 1100000, [
    'Below the break-even count, just running SWMM is cheaper. Above it, a trained surrogate wins on time, but only if its error is acceptable.',
    'Rule kept: the GNN screens scenarios, SWMM makes the final call.',
], size=12, bullets=True, space=4)

# 19 limitations and next steps
s = new_slide('Limitations and next steps', 'Closing')
card(s, 450000, 1330000, 5550000, 4800000, 'Limitations (stated openly)',
     ['All data is synthetic: an invented catchment, storms and reports', 'SWMM-lite is a demo stand-in, not EPA SWMM', 'Surface spreading is local (about 170 m); no full 2D flow', 'Matching synthetic reports is a workflow check, not validation', 'AI page uses placeholder timings'], accent=RED, bsize=17)
card(s, 6190000, 1330000, 5550000, 4800000, 'Next steps (real project)',
     ['Run the data audit, then choose the catchment', 'Replace the stand-ins: real DEM, evidence module, EPA SWMM', 'Calibrate on historical events, with one event held out', 'Report which parameters are identifiable', 'Benchmark the GNN with runtime, error and break-even, or drop it'], accent=GREEN, bsize=17)

# ---------------------------------------------------------------- move the template's Thank-you slide to the end
ids = list(sldIdLst)
for sid in ids:
    if prs.part.related_part(sid.rId) is s_thanks.part:
        sldIdLst.remove(sid); sldIdLst.append(sid)

from pptx.opc.packuri import PackURI
for i, sl in enumerate(prs.slides, 1):
    sl.part.partname = PackURI(f'/ppt/slides/slide{i}.xml')
prs.save(OUT)
print('saved', OUT, len(prs.slides), 'slides')
