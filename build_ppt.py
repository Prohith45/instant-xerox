"""Build the source-audited, editable Instant Xerox pitch deck.

Run: .venv/bin/python build_ppt.py
Authoring dependencies only: python-pptx, Pillow, lxml (not runtime requirements).
The default build runs the existing tests before making any test-count claim.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

from lxml import etree
from PIL import ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt
import qrcode

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / '.pitch_build'
OUT = ROOT / 'Instant_Xerox_Pitch.pptx'
FONT = 'DejaVu Sans'
DARK, LIGHT, INK = '0F172A', 'F8FAFC', '0F172A'
INDIGO, GREEN, RED = '4F46E5', '10B981', 'EF4444'
MUTED, BORDER, WHITE, PANEL = '64748B', 'E2E8F0', 'FFFFFF', '1E293B'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P14 = 'http://schemas.microsoft.com/office/powerpoint/2010/main'
MC = 'http://schemas.openxmlformats.org/markup-compatibility/2006'
W, H = 13.333, 7.5


def xml(tag, **attributes):
    element = OxmlElement(tag)
    for key, value in attributes.items():
        element.set(key, str(value))
    return element


def rgb(color):
    return RGBColor.from_string(color)


def box(parent, x, y, w, h, fill=WHITE, stroke=None, radius=True, name='Surface'):
    shape = parent.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                    Inches(x), Inches(y), Inches(w), Inches(h))
    shape.name = name
    if radius:
        shape.adjustments[0] = .12
    if fill:
        shape.fill.solid(); shape.fill.fore_color.rgb = rgb(fill)
    else:
        shape.fill.background()
    if stroke:
        shape.line.color.rgb = rgb(stroke); shape.line.width = Pt(1.2)
    else:
        shape.line.fill.background()
    return shape


def text(parent, value, x, y, w, h, size=20, color=INK, bold=False,
         align=PP_ALIGN.LEFT, name='Body'):
    shape = parent.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    shape.name = name
    tf = shape.text_frame
    tf.clear(); tf.word_wrap = True; tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    for i, line in enumerate(str(value).split('\n')):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = align
        para.space_before = para.space_after = Pt(0)
        para.line_spacing = 1.1
        run = para.add_run(); run.text = line
        run.font.name = FONT; run.font.size = Pt(size)
        run.font.bold = bold; run.font.color.rgb = rgb(color)
    return shape


def line(parent, x1, y1, x2, y2, color=BORDER, width=1.5, arrow=False):
    from pptx.enum.shapes import MSO_CONNECTOR
    shape = parent.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    shape.line.color.rgb = rgb(color); shape.line.width = Pt(width)
    if arrow:
        end = xml('a:tailEnd', type='triangle', w='sm', len='sm')
        shape.line._get_or_add_ln().append(end)
    return shape


def dot(parent, x, y, diameter, fill):
    shape = parent.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(diameter), Inches(diameter))
    shape.fill.solid(); shape.fill.fore_color.rgb = rgb(fill); shape.line.fill.background()
    return shape


def group(slide, name):
    result = slide.shapes.add_group_shape(); result.name = name
    return result


def shield(parent, x, y, size, fill=INDIGO):
    coords = [(0, 0), (.5, -.12), (1, 0), (.92, .65), (.5, 1), (.08, .65)]
    builder = parent.shapes.build_freeform(Inches(x), Inches(y))
    builder.add_line_segments([(Inches(x + a * size), Inches(y + b * size)) for a, b in coords[1:]], close=True)
    shape = builder.convert_to_shape()
    shape.fill.solid(); shape.fill.fore_color.rgb = rgb(fill); shape.line.fill.background()
    # A small editable check mark.
    line(parent, x + .26 * size, y + .40 * size, x + .43 * size, y + .57 * size, WHITE, 3)
    line(parent, x + .43 * size, y + .57 * size, x + .73 * size, y + .25 * size, WHITE, 3)
    return shape


def printer_icon(parent, x, y, scale=1, dark=False):
    fg = WHITE if dark else INK
    box(parent, x + .3 * scale, y, 1.4 * scale, .9 * scale, LIGHT, None, False)
    box(parent, x, y + .6 * scale, 2 * scale, 1.1 * scale, PANEL if dark else INK)
    box(parent, x + .3 * scale, y + 1.25 * scale, 1.4 * scale, 1 * scale, WHITE, BORDER, False)
    for index in range(3):
        line(parent, x + .5 * scale, y + (1.52 + index * .18) * scale,
             x + 1.45 * scale, y + (1.52 + index * .18) * scale, INDIGO, 2)
    dot(parent, x + 1.65 * scale, y + .84 * scale, .11 * scale, GREEN)


def phone_icon(parent, x, y, scale=1, fill=INK):
    box(parent, x, y, 1.15 * scale, 1.9 * scale, fill)
    box(parent, x + .09 * scale, y + .17 * scale, .97 * scale, 1.45 * scale, WHITE)
    dot(parent, x + .5 * scale, y + 1.71 * scale, .13 * scale, GREEN)


def qr(parent, x, y, size):
    # A real local-demo QR, never a fabricated or personal payment address.
    matrix = qrcode.QRCode(border=2, box_size=1)
    matrix.add_data('http://localhost:8000'); matrix.make(fit=True)
    cells = matrix.get_matrix(); unit = size / len(cells)
    box(parent, x, y, size, size, WHITE, None, False)
    for row, values in enumerate(cells):
        for col, active in enumerate(values):
            if active:
                box(parent, x + col * unit, y + row * unit, unit, unit, INK, None, False, 'QR module')


def badge(parent, label, x, y, w, fill=INDIGO, color=WHITE, size=12):
    box(parent, x, y, w, .35, fill)
    return text(parent, label, x + .06, y + .01, w - .12, .31, size, color, True, PP_ALIGN.CENTER)


def notes(slide, script, sources):
    tf = slide.notes_slide.notes_text_frame
    tf.clear()
    for i, (value, heading, bullet) in enumerate([
        ('Notes', True, False), (script, False, True), ('', False, False), ('', False, False),
        ('Sources', True, False), *[(s, False, True) for s in sources],
    ]):
        paragraph = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        run = paragraph.add_run(); run.text = value
        run.font.name = FONT; run.font.size = Pt(12); run.font.bold = heading
        if bullet:
            ppr = paragraph._p.get_or_add_pPr()
            ppr.append(xml('a:buChar', char='•'))


def footer(slide, number, dark=False):
    color = '94A3B8' if dark else MUTED
    text(slide, 'INSTANT XEROX', .58, 7.13, 2.1, .18, 8.5, color, True, name='Brand footer')
    shape = text(slide, '', 12.1, 7.08, .6, .28, 10, color, align=PP_ALIGN.RIGHT, name='Slide number')
    paragraph = shape.text_frame.paragraphs[0]
    fld = xml('a:fld', id='{0D590280-D454-4C32-9671-85A901090000}', type='slidenum')
    props = xml('a:rPr', lang='en-US', sz='1000')
    solid = xml('a:solidFill'); solid.append(xml('a:srgbClr', val=color)); props.append(solid)
    props.append(xml('a:latin', typeface=FONT))
    fld.append(props); value = xml('a:t'); value.text = str(number); fld.append(value)
    paragraph._p.append(fld)


def slide_base(prs, number, title=None, dark=False):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid(); slide.background.fill.fore_color.rgb = rgb(DARK if dark else LIGHT)
    if title:
        text(slide, title, .6, .52, 12.1, .68, 30, WHITE if dark else INK, True, name='Title')
    if number != 1:
        footer(slide, number, dark)
    return slide


def animate(slide, batches, transition='fade'):
    """One click per batch, staggered native fade entrances inside each batch.

    PresentationML mainSeq/clickEffect follows the Office timing model. Targets
    are complete native groups, so labels and vectors enter together.
    """
    root = slide._element
    # Register an ignorable Office 2010 extension for exact transition duration.
    root.set(f'{{{MC}}}Ignorable', 'p14')
    etree.cleanup_namespaces(root, top_nsmap={'p14': P14, 'mc': MC},
                             keep_ns_prefixes=['p14', 'mc', 'p', 'a', 'r'])
    trans = xml('p:transition', spd='fast', advClick='1')
    trans.set(f'{{{P14}}}dur', '500')
    effect = xml('p:' + transition)
    if transition in ('push', 'wipe'): effect.set('dir', 'l')
    trans.append(effect); root.append(trans)
    timing = xml('p:timing'); root.append(timing)
    tnlist = xml('p:tnLst'); timing.append(tnlist)
    par = xml('p:par'); tnlist.append(par)
    ctn = xml('p:cTn', id=1, dur='indefinite', restart='never', nodeType='tmRoot'); par.append(ctn)
    children = xml('p:childTnLst'); ctn.append(children)
    seq = xml('p:seq', concurrent='1', nextAc='seek'); children.append(seq)
    main = xml('p:cTn', id=2, dur='indefinite', nodeType='mainSeq'); seq.append(main)
    main_children = xml('p:childTnLst'); main.append(main_children)
    counter = 3
    def cid():
        nonlocal counter
        current = counter; counter += 1
        return current
    for batch in batches:
        click = xml('p:par'); main_children.append(click)
        click_ctn = xml('p:cTn', id=cid(), fill='hold'); click.append(click_ctn)
        conds = xml('p:stCondLst'); conds.append(xml('p:cond', delay='indefinite')); click_ctn.append(conds)
        click_children = xml('p:childTnLst'); click_ctn.append(click_children)
        for index, shape in enumerate(batch):
            outer = xml('p:par'); click_children.append(outer)
            outer_ctn = xml('p:cTn', id=cid(), fill='hold'); outer.append(outer_ctn)
            conds = xml('p:stCondLst'); conds.append(xml('p:cond', delay=index * 160)); outer_ctn.append(conds)
            child_list = xml('p:childTnLst'); outer_ctn.append(child_list)
            inner = xml('p:par'); child_list.append(inner)
            effect_ctn = xml('p:cTn', id=cid(), presetID=10, presetClass='entr', presetSubtype=0,
                             fill='hold', grpId=0, nodeType='clickEffect' if index == 0 else 'withEffect')
            inner.append(effect_ctn)
            conds = xml('p:stCondLst'); conds.append(xml('p:cond', delay=0)); effect_ctn.append(conds)
            effects = xml('p:childTnLst'); effect_ctn.append(effects)
            target_id = shape.shape_id
            visible = xml('p:set'); effects.append(visible)
            behavior = xml('p:cBhvr'); visible.append(behavior)
            behavior.append(xml('p:cTn', id=cid(), dur=1, fill='hold'))
            target = xml('p:tgtEl'); target.append(xml('p:spTgt', spid=target_id)); behavior.append(target)
            attrs = xml('p:attrNameLst'); attr = xml('p:attrName'); attr.text = 'style.visibility'; attrs.append(attr); behavior.append(attrs)
            to = xml('p:to'); to.append(xml('p:strVal', val='visible')); visible.append(to)
            fade = xml('p:animEffect', transition='in', filter='fade'); effects.append(fade)
            behavior = xml('p:cBhvr'); fade.append(behavior)
            behavior.append(xml('p:cTn', id=cid(), dur=450))
            target = xml('p:tgtEl'); target.append(xml('p:spTgt', spid=target_id)); behavior.append(target)
    for kind, event in [('prevCondLst', 'onPrev'), ('nextCondLst', 'onNext')]:
        conditions = xml('p:' + kind); seq.append(conditions)
        cond = xml('p:cond', evt=event, delay=0); conditions.append(cond)
        target = xml('p:tgtEl'); target.append(xml('p:sldTgt')); cond.append(target)


def source_audit(skip_tests):
    BUILD.mkdir(exist_ok=True)
    # Read every project source, not local payments, personal PDFs or the venv.
    paths = [p for p in ROOT.rglob('*') if p.is_file() and not any(
        part in {'.git', '.venv', 'venv', '__pycache__', 'tmp_prints', '.pitch_build', 'pitch_previews'}
        for part in p.relative_to(ROOT).parts) and p.suffix in {'.py', '.md', '.ps1', '.js', '.css', '.html', '.txt'}]
    inventory = {str(p.relative_to(ROOT)): {'sha256': hashlib.sha256(p.read_bytes()).hexdigest(),
                                           'characters': len(p.read_text())} for p in paths}
    tree = ast.parse((ROOT / 'main.py').read_text())
    routes = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and isinstance(dec.func.value, ast.Name) and dec.func.value.id == 'app':
                    routes.append(f'{dec.func.attr.upper()} {ast.literal_eval(dec.args[0])}')
    test_log = BUILD / 'tests.txt'
    if not skip_tests:
        run = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'],
                             cwd=ROOT, capture_output=True, text=True)
        test_log.write_text(run.stdout + run.stderr)
        if run.returncode: raise RuntimeError(test_log.read_text())
    if not test_log.exists(): raise RuntimeError('Run a full build before --skip-tests.')
    log = test_log.read_text()
    match = re.search(r'Ran (\d+) tests', log)
    assert match and int(match[1]) == 29 and '\nOK' in log, 'Test count/pass status changed'
    (BUILD / 'source_audit.json').write_text(json.dumps({'files': inventory, 'routes': routes,
        'test_count': 29, 'test_result': 'OK', 'utc': datetime.now(timezone.utc).isoformat()}, indent=2))
    return routes


def build(routes):
    prs = Presentation(); prs.slide_width = Inches(W); prs.slide_height = Inches(H)
    prs.core_properties.title = 'Instant Xerox — Zero-Login Automated Library Print Kiosk'
    prs.core_properties.subject = 'Source-audited hackathon pitch'
    prs.core_properties.author = 'Instant Xerox'
    prs.core_properties.keywords = 'FastAPI, UPI, library, kiosk, native animations'
    prs.core_properties.comments = 'All product claims checked against this repository. UI mockups use illustrative values.'

    # 1 — Minimal dark hero with an editable printer illustration.
    s = slide_base(prs, 1, dark=True)
    text(s, 'Instant Xerox', .65, 1.28, 8.5, 1.1, 59, WHITE, True, name='Title')
    text(s, 'Zero-Login Automated\nLibrary Print Kiosk', .7, 2.65, 7.7, 1.2, 28, 'CBD5E1')
    text(s, 'Upgrade existing library PCs', .7, 4.25, 7.3, .45, 22, WHITE)
    hero = group(s, 'Existing hardware investment')
    text(hero, '₹0', 9.15, .9, 3.2, 1.3, 72, GREEN, True)
    text(hero, 'new hardware*', 9.22, 2.23, 3.1, .36, 17, 'CBD5E1')
    printer_icon(hero, 9.08, 3.2, 1.25, True)
    text(s, '*Existing PC and compatible printer', .7, 5.45, 7.6, .32, 14, '94A3B8')
    text(s, 'Logic Legends •  PVPSIT, Vijayawada', .7, 6.75, 8, .35, 13, '94A3B8')
    animate(s, [[hero]])
    notes(s, 'A library already owns a PC and a printer. Our project connects those assets to a simple student flow: upload, pay, receive a PIN, and release the print. Students do not create an account or use WhatsApp Web on the shared machine. The zero-rupee statement refers only to additional hardware when suitable equipment already exists. It does not claim free paper, internet, electricity, or ongoing operation. We will show the working software and the limits of what it verifies.',
          ['README.md: project overview and architecture', 'printer.py: Windows and Linux spooler support', 'main.py: zero-login upload, status and kiosk release routes', 'No total-cost or printer-price study exists in this repository'])

    # 2 — Three visual pain points, without unsupported market statistics.
    s = slide_base(prs, 2, 'The library printing problem')
    specs = [(.65, 'Shared-PC logins', 'WhatsApp Web\nprivacy risk', INDIGO),
             (4.83, 'Payment screenshots', 'Reused proof\nis hard to verify', RED),
             (9.01, 'Wired printers', 'Reuse the equipment\nalready available', INDIGO)]
    cards = []
    for index, (x, heading, body, accent) in enumerate(specs):
        g = group(s, heading); box(g, x, 1.78, 3.67, 4.3, WHITE, BORDER)
        box(g, x, 1.78, 3.67, .07, accent, None, False)
        if index == 0:
            box(g, x + .45, 2.35, 2.75, 1.38, DARK)
            box(g, x + .62, 2.55, 2.4, .8, 'E0E7FF')
            dot(g, x + 1.5, 2.67, .28, INDIGO)
            line(g, x + 1.1, 3.67, x + 2.5, 3.67, MUTED, 3)
        elif index == 1:
            box(g, x + .9, 2.2, 1.8, 1.6, 'FEF2F2', RED)
            text(g, '₹', x + 1.42, 2.46, .7, .65, 40, RED, True)
            line(g, x + .78, 3.68, x + 2.85, 2.25, RED, 3)
        else:
            printer_icon(g, x + .97, 2.25, .8)
        text(g, heading, x + .28, 4.25, 3.1, .68, 20, INK, True, name='Panel heading')
        text(g, body, x + .28, 4.95, 3.05, .83, 19, MUTED)
        cards.append(g)
    animate(s, [cards], 'push')
    notes(s, 'The original build plan identifies three problems: students use personal messaging accounts on shared PCs, attendants have to judge payment screenshots, and useful wired printers remain disconnected from self-service workflows. Those are the design motivations, not quantified research findings. We do not quote a replacement price because the repository has no procurement evidence. Our answer is to reuse compatible equipment, keep student document handling in the app, and base release on a verified job state rather than a screenshot.',
          ['e_way_to_print_final_hackathon_build_plan.md: problem pitch and existing wired machine motivation', 'No measured incident rate, cost benchmark or ₹1 lakh replacement figure is available'])

    # 3 — Four complete editable groups, each revealed on a presenter click.
    s = slide_base(prs, 3, 'Four steps from phone to printer')
    steps = [('Scan desk QR', '/kiosk', '01'), ('Upload PDF', '/', '02'), ('Pay, unlock PIN', '4 digits', '03'), ('Print, delete PDF', 'OS spooler', '04')]
    nodes = []
    for i, (label, sub, number) in enumerate(steps):
        x = .65 + i * 3.15
        if i < 3: line(s, x + 2.67, 3.3, x + 3.05, 3.3, INDIGO, 2.3, True)
        g = group(s, label); box(g, x, 2.0, 2.62, 2.8, WHITE, BORDER)
        dot(g, x + .25, 2.25, .65, GREEN if i > 1 else INDIGO)
        text(g, number, x + .25, 2.28, .65, .52, 20, WHITE, True, PP_ALIGN.CENTER)
        text(g, label, x + .22, 3.15, 2.18, .9, 21, INK, True, name='Panel heading')
        text(g, sub, x + .22, 4.2, 2.18, .32, 14, MUTED)
        nodes.append(g)
    price = group(s, 'Authoritative pricing')
    box(price, .65, 5.45, 12, .8, DARK)
    text(price, '₹2 × selected page sides × copies', .95, 5.57, 11.4, .5, 27, WHITE, True)
    text(s, 'Same rate for duplex; pending collisions add paise', .7, 6.44, 12, .3, 12.5, MUTED)
    animate(s, [[g] for g in nodes] + [[price]])
    notes(s, 'A student scans the kiosk desk QR and uploads a PDF. PyMuPDF counts its actual pages, and the server validates any requested range. The base price is two rupees for every selected page side and copy, including duplex jobs. A waiting job can add one or more paise to avoid an exact-amount collision. A trusted MacroDroid alert or attendant approval unlocks a four-digit PIN. The PC submits the job to its OS spooler and then deletes the uploaded input file.',
          ['main.py: upload, kiosk_qr, unlock_job, print_and_wipe', 'billing.py: count_pdf_pages, parse_page_range, allocate_amount', 'main.py: POST /api/upload, GET /api/qr/{job_id}, GET /api/status/{job_id}, POST /api/kiosk/release'])

    # 4 — Native editable mockups grounded in the inspected Stitch screens.
    s = slide_base(prs, 4, 'Three apps, one workflow')
    screens = []
    for i, (heading, route) in enumerate([('Student', '/'), ('Kiosk', '/kiosk'), ('Attendant', '/admin')]):
        x = .65 + i * 4.18
        g = group(s, heading + ' mockup'); box(g, x, 1.65, 3.66, 4.96, WHITE, BORDER)
        box(g, x, 1.65, 3.66, .55, DARK)
        for d in range(3): dot(g, x + .19 + d * .18, 1.85, .07, '94A3B8')
        text(g, route, x + 1.8, 1.75, 1.55, .27, 12, WHITE, align=PP_ALIGN.RIGHT)
        text(g, heading, x + .23, 2.42, 3.15, .45, 23, INK, True)
        if i == 0:
            box(g, x + .25, 3.08, 3.16, .72, LIGHT, 'A5B4FC')
            text(g, 'sample.pdf', x + .42, 3.24, 2.8, .3, 17)
            text(g, '1 copy', x + .28, 4.02, 3.05, .35, 16, MUTED)
            box(g, x + .25, 4.58, 3.16, .68, INDIGO)
            text(g, 'Pay ₹2.00', x + .4, 4.72, 2.8, .35, 20, WHITE, True, PP_ALIGN.CENTER)
            badge(g, 'PAID   0123', x + .8, 5.64, 2.05, GREEN, INK, 15)
        elif i == 1:
            qr(g, x + .35, 3.03, 1.05)
            text(g, '0 1 2 3', x + 1.63, 3.2, 1.72, .45, 20, INK, True)
            for row in range(3):
                for col in range(3):
                    bx = x + 1.62 + col * .52; by = 3.93 + row * .47
                    box(g, bx, by, .43, .37, LIGHT, BORDER)
                    text(g, str(row * 3 + col + 1), bx, by, .43, .37, 11, INK, align=PP_ALIGN.CENTER)
            box(g, x + .25, 5.65, 3.16, .54, INDIGO)
            text(g, 'PRINT NOW', x + .4, 5.74, 2.8, .32, 16, WHITE, True, PP_ALIGN.CENTER)
        else:
            badge(g, 'MANUAL', x + .25, 3.02, 1.25, PANEL)
            text(g, 'UPI', x + .25, 3.65, .7, .3, 14, MUTED)
            box(g, x + 1.02, 3.56, 1.47, .44, LIGHT, BORDER)
            badge(g, 'Save', x + 2.63, 3.61, .76, INDIGO, WHITE, 11)
            text(g, 'Revenue  ₹0.00', x + .25, 4.3, 3.1, .33, 16)
            line(g, x + .25, 4.95, x + 3.4, 4.95)
            badge(g, 'WAITING', x + .25, 5.18, 1.35, 'FEF3C7', INK, 12)
            text(g, 'Approve', x + 1.98, 5.2, 1.3, .32, 14, INDIGO, True)
        screens.append(g)
    text(s, 'Illustrative mockups', .65, 6.76, 11.9, .26, 11.5, MUTED)
    animate(s, [screens], 'wipe')
    notes(s, 'These are editable mockups of the actual Stitch interfaces, with illustrative values rather than reported usage. The student page handles PDF selection, ranges, copies and a locked amount, then polls for a paid PIN. The fullscreen kiosk offers a desk QR, on-screen keypad and physical keyboard support. The attendant page shows the queue and lets staff switch verification mode, change receiving UPI details, and approve with or without immediate printing. The desktop example QR points only to localhost.',
          ['stitch_instant_xerox_printing_system/student_upload_pay/code.html and assets/student.js', 'stitch_instant_xerox_printing_system/library_pc_kiosk/code.html and assets/kiosk.js', 'stitch_instant_xerox_printing_system/attendant_admin_dashboard/code.html and assets/admin.js', 'assets/common.js and app.css: shared requests, error feedback, reduced-motion rule'])

    # 5 — Dark architecture hub with orthogonal connections.
    s = slide_base(prs, 5, 'Under the hood', True)
    line(s, 3.15, 2.92, 3.6, 2.92, INDIGO, 2.5, True)
    line(s, 6.1, 2.92, 6.55, 2.92, INDIGO, 2.5, True)
    line(s, 9.5, 2.92, 9.05, 2.92, GREEN, 2.5, True)
    line(s, 7.8, 3.72, 7.8, 4.28, '94A3B8', 2)
    line(s, 2.52, 4.28, 10.55, 4.28, '94A3B8', 2)
    for x in [2.52, 6.53, 10.55]: line(s, x, 4.28, x, 4.82, '94A3B8', 2, True)
    nodes = []
    for x, y, w, heading, body, accent in [
        (.65, 2.05, 2.5, 'Student', 'Browser', INDIGO),
        (3.6, 2.05, 2.5, 'Cloudflare', 'HTTPS tunnel', INDIGO),
        (6.55, 2.05, 2.5, 'FastAPI', 'main.py', INDIGO),
        (9.5, 2.05, 3.17, 'Verification', 'MacroDroid / Admin', GREEN),
        (.65, 4.82, 3.74, 'PyMuPDF', 'billing.py', INDIGO),
        (4.66, 4.82, 3.74, 'SQLite WAL', 'database.py', INDIGO),
        (8.68, 4.82, 3.99, 'Native OS spooler', 'SumatraPDF.exe / CUPS', GREEN),
    ]:
        g = group(s, heading); box(g, x, y, w, 1.66, PANEL, '334155')
        box(g, x + .2, y + .25, .07, .45, accent, None, False)
        text(g, heading, x + .43, y + .28, w - .65, .58, 22, WHITE, True)
        text(g, body, x + .43, y + 1.01, w - .65, .36, 14, 'CBD5E1')
        nodes.append(g)
    animate(s, [nodes[:4], nodes[4:]])
    notes(s, 'The phone reaches the library PC through a Cloudflare HTTPS tunnel. FastAPI owns the job lifecycle. PyMuPDF validates PDFs and computes selected sides. SQLite runs in WAL mode, with write transactions protecting exact amounts, active PINs and job release. Payment verification enters through the receiving-phone MacroDroid webhook or authenticated admin approval. The printer module chooses SumatraPDF on Windows or CUPS on Linux. It supports a dry-run override for tests. No paid-gateway integration appears in the implemented routes.',
          ['main.py, database.py, billing.py, printer.py, requirements.txt', 'Complete declared route inventory: ' + '; '.join(routes), 'FastAPI also provides GET /docs, GET /redoc and GET /openapi.json; /assets is a static mount', 'Architecture source files read and hashed in .pitch_build/source_audit.json'])

    # 6 — Four protections. Qualified wording avoids an absolute security claim.
    s = slide_base(prs, 6, 'Security enforced by the backend')
    protections = [(.65, 1.85, 'Count pages', 'PyMuPDF validates PDFs', INDIGO),
                   (6.88, 1.85, 'Lock amounts', 'BEGIN IMMEDIATE + paise offsets', INDIGO),
                   (.65, 4.1, 'Block replay', 'UTR when supplied, PIN: 409', RED),
                   (6.88, 4.1, 'Delete inputs', 'After spooling\nUnpaid expiry >15 min', GREEN)]
    nodes = []
    for x, y, title, detail, accent in protections:
        g = group(s, title); box(g, x, y, 5.78, 1.84, WHITE, BORDER)
        shield(g, x + .34, y + .48, .68, accent)
        text(g, title, x + 1.32, y + .26, 4.15, .53, 23, INK, True)
        text(g, detail, x + 1.32, y + .92, 4.1, .62, 16, MUTED)
        nodes.append(g)
    text(s, 'Authenticated verification; PIN visible only while PAID', .65, 6.48, 12, .34, 13, MUTED)
    animate(s, [nodes[:2], nodes[2:]])
    notes(s, 'The backend counts real PDF pages, rejects malformed ranges, and never accepts a client price. BEGIN IMMEDIATE and a partial unique index keep waiting amounts distinct. Another partial index protects active paid PINs. A supplied UTR goes into a permanent primary-key table, and printed PIN replay returns HTTP 409. Webhook and admin headers use compare_digest. Status hides the PIN outside PAID. Successful spool submission triggers file deletion. Waiting PDFs older than fifteen minutes expire on a five-minute cleanup cycle.',
          ['billing.py: PDF validation, range bounds and deduplication, integer-paise amount allocation', 'database.py: unique_waiting_amount, unique_active_pin, used_utrs primary key, WAL and check constraints', 'main.py: unlock_job, require_webhook_secret, require_admin_pass, status, kiosk_release, print_and_wipe, cleanup_loop', 'UTRs are optional; MacroDroid extracts standalone 12-digit references. This is authenticated alert verification, not bank reconciliation', 'Deletion is unlink, not forensic secure erasure; print acceptance and database commit are not atomic across an application crash'])

    # 7 — A native editable comparison table of the two IMPLEMENTED modes.
    s = slide_base(prs, 7, 'Two modes, one direct UPI payment')
    table = s.shapes.add_table(4, 2, Inches(.65), Inches(1.95), Inches(12.02), Inches(3.7))
    table.name = 'Implemented verification modes'
    values = [('MANUAL', 'MACRODROID'), ('Attendant approval', 'Phone credit alert'),
              ('Admin password', 'Shared webhook secret'), ('Unlock or print', 'Exact-amount PIN unlock')]
    for r, row in enumerate(values):
        for c, value in enumerate(row):
            cell = table.table.cell(r, c)
            cell.fill.solid(); cell.fill.fore_color.rgb = rgb((INDIGO if c == 0 else GREEN) if r == 0 else WHITE)
            cell.margin_left = cell.margin_right = Inches(.28)
            cell.margin_top = cell.margin_bottom = Inches(.1)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame; tf.clear(); tf.word_wrap = True
            para = tf.paragraphs[0]; run = para.add_run(); run.text = value
            run.font.name = FONT; run.font.size = Pt(24 if r == 0 else 22)
            run.font.bold = r == 0; run.font.color.rgb = rgb(WHITE if r == 0 and c == 0 else INK)
    text(s, 'Webhook-ready architecture: extensible to Razorpay/Cashfree for unattended scale', .65, 6.08, 12, .45, 19, MUTED)
    animate(s, [[table]], 'push')
    notes(s, 'Both implemented modes use a direct UPI link and QR to the configured receiving account. An attendant can approve a payment manually, or MacroDroid can forward a credit alert matched to the exact paise amount. A UTR prevents reuse when present. The existing webhook and job-unlock flow provide an extension point for future gateway support. Razorpay or Cashfree integration would require new provider-specific verification and reconciliation code. Neither gateway is implemented, and this slide does not claim plug-and-play support or a provider fee.',
          ['main.py: VerificationMode permits only MACRODROID and MANUAL', 'main.py: POST /api/admin/mode, POST /api/admin/approve/{job_id}, POST /api/webhook/macrodroid', 'requirements.txt: no payment gateway SDK', 'The historical build plan discusses a gateway option; it is not implemented. There is no POST /api/webhook route'])

    # 8 — Deployment commands as a native terminal visual.
    s = slide_base(prs, 8, 'Deploy on the existing library PC')
    metric = group(s, 'Hardware qualification')
    text(metric, '₹0', .65, 2.05, 3.4, 1.25, 72, INDIGO, True)
    text(metric, 'new hardware*', .72, 3.47, 3.4, .46, 21, INK, True)
    text(metric, '*Compatible PC + printer', .72, 4.23, 3.4, .62, 14, MUTED)
    terminal = group(s, 'Deployment scripts')
    box(terminal, 4.63, 1.85, 8.04, 3.5, DARK)
    text(terminal, 'Windows', 5.0, 2.15, 7.2, .42, 21, 'A5B4FC', True)
    text(terminal, '.\\setup_windows.ps1\n.\\start_windows.ps1', 5.0, 2.88, 7.2, 1.0, 22, WHITE)
    text(terminal, 'Ubuntu: CUPS + cloudflared + Uvicorn', 5.0, 4.43, 7.1, .47, 18, 'CBD5E1')
    band = group(s, 'Live UPI settings')
    box(band, .65, 5.75, 12.02, .74, 'E0E7FF')
    text(band, '/admin  Change UPI details without restarting', .93, 5.88, 11.46, .45, 23, INDIGO, True)
    animate(s, [[metric], [terminal, band]], 'wipe')
    notes(s, 'The Windows setup script checks Python 3.11 or newer, installs SumatraPDF and cloudflared with WinGet, recreates a copied Linux virtual environment, installs requirements, and runs tests in dry-run mode. The daily launcher discovers the executables, reads the live tunnel logs with sharing-safe access, sets PUBLIC_BASE_URL and starts Uvicorn. Ubuntu uses CUPS with an optional PDF queue. Existing compatible hardware is the assumption behind zero additional hardware. Receiving UPI settings can be changed live in the admin page.',
          ['setup_windows.ps1: prerequisites, WinGet package scan, Linux venv cleanup, dry-run tests', 'start_windows.ps1: Find-Tool, Read-LiveLog, tunnel URL capture, SUMATRA_PDF_PATH, Uvicorn startup', 'START_GUIDE.md: Ubuntu installation, PUBLIC_BASE_URL, WEBHOOK_SECRET and ADMIN_PASS', 'main.py: POST /api/admin/upi; database.py: saved settings and explicit startup environment overrides', 'The temporary tunnel URL changes each run; MacroDroid must use the current webhook URL'])

    # 9 — Four actual engineering facts, not unmeasured performance promises.
    s = slide_base(prs, 9, 'Engineering proof and reliability')
    metrics = [('29/29', 'Automated tests passed', GREEN), ('0', 'Student logins', INDIGO),
               ('2 sec', 'Status poll interval', INDIGO), ('15 min', 'Unpaid expiry threshold', INDIGO)]
    nodes = []
    for i, (value, label, accent) in enumerate(metrics):
        x = .65 + (i % 2) * 6.23; y = 1.75 + (i // 2) * 2.23
        g = group(s, label); box(g, x, y, 5.78, 1.93, WHITE, BORDER)
        text(g, value, x + .28, y + .12, 5.22, 1.08, 55, accent, True)
        text(g, label, x + .3, y + 1.34, 5.15, .38, 18, INK)
        nodes.append(g)
    animate(s, [nodes[:2], nodes[2:]])
    notes(s, 'The build reruns the full existing suite before printing twenty-nine out of twenty-nine on this slide. Tests exercise actual local HTTP uploads with disposable storage, while printer jobs use dry-run mode or mocked OS commands. They cover exact billing, concurrent amount and PIN allocation, duplicate UTR rejection, release replay, failure rollback and file deletion. Two seconds is the student polling interval, not a guaranteed unlock latency. Fifteen minutes is the pending expiry threshold, checked every five minutes. No real printer reliability percentage has been measured.',
          ['tests/test_backend.py: 22 test methods, real local Uvicorn process, generated PDFs and dry-run printing', 'tests/test_printer.py: 7 tests, CUPS/Sumatra command mocks and failure rollback', '.pitch_build/tests.txt: latest build test result', 'assets/student.js: setTimeout(poll, 2000)', 'main.py: expire_waiting_jobs and cleanup_loop, every 5 minutes', 'A successful unlink path is tested; no 100% production wipe rate or <3-second performance benchmark exists'])

    # 10 — Four reveals for a live demo, with the exact-amount qualification.
    s = slide_base(prs, 10, dark=True)
    text(s, 'Live Demo Time', .65, .75, 11.8, 1.15, 59, WHITE, True, name='Title')
    text(s, 'Try the complete release flow', .7, 2.02, 11.8, .55, 24, 'CBD5E1')
    nodes = []
    for i, label in enumerate(['Scan', 'Pay ₹2*', 'Print & delete', 'Replay: 409']):
        x = .65 + i * 3.15
        g = group(s, label); box(g, x, 3.07, 2.62, 1.82, PANEL, '334155')
        dot(g, x + .22, 3.3, .43, RED if i == 3 else GREEN)
        text(g, str(i + 1), x + .22, 3.31, .43, .36, 15, DARK, True, PP_ALIGN.CENTER)
        text(g, label, x + .22, 4.03, 2.2, .78, 22, WHITE, True)
        nodes.append(g)
    text(s, '*One side, one copy. Pay the displayed amount if offsets apply', .7, 5.38, 11.8, .58, 16, '94A3B8')
    text(s, 'Q&A', 10.15, 6.05, 2.5, .75, 40, GREEN, True)
    animate(s, [[g] for g in nodes])
    notes(s, 'For the live demonstration, prepare a one-page PDF and start the receiving-phone macro or use the manual fallback. Scan the desk QR, upload one copy, and pay the exact displayed amount. Two rupees is the base price, but an active collision can add paise. Show the paid PIN on the phone and type it at the kiosk. Confirm the printer submission and the disappearance of that job’s UUID PDF. Finally, enter the same printed PIN again to demonstrate the 409 replay block. Invite questions about the code and its limits.',
          ['main.py: POST /api/kiosk/release, GET /api/kiosk/qr, POST /api/admin/approve/{job_id}', 'billing.py: selected_pages × copies × 200 paise, active waiting collision increments', 'START_GUIDE.md: live demo verification checklist and local/public URLs', 'Demo expectation: a configured real printer or CUPS-PDF queue. PRINT_DRY_RUN produces no printer output'])

    validate(prs)
    prs.save(OUT)
    validate_package(OUT)
    return OUT


def walk_shapes(parent):
    for shape in parent.shapes:
        yield shape
        if shape.shape_type == 6:
            yield from walk_shapes(shape)


def visible_text(slide):
    parts = []
    for shape in walk_shapes(slide):
        if shape.has_text_frame and shape.name not in {'Brand footer', 'Slide number'}:
            parts.append(shape.text)
        if shape.has_table:
            parts.extend(cell.text for row in shape.table.rows for cell in row.cells)
    return '\n'.join(parts)


def validate_text_geometry(prs):
    """Check editable text boxes for unintentional collisions and font overflow."""
    from itertools import combinations
    issues = []
    for index, slide in enumerate(prs.slides, 1):
        shapes = [s for s in walk_shapes(slide) if s.has_text_frame and s.text.strip()]
        for shape in shapes:
            height = 0
            for paragraph in shape.text_frame.paragraphs:
                if not paragraph.text or not paragraph.runs:
                    continue
                run = paragraph.runs[0]
                size = run.font.size.pt
                try:
                    font = ImageFont.truetype('DejaVuSans-Bold.ttf' if run.font.bold else 'DejaVuSans.ttf', round(size * 2))
                except OSError:
                    continue  # Visual rendering remains required on machines without this font.
                width = shape.width / 914400 * 144
                current = ''
                line_count = 1
                for word in paragraph.text.split():
                    candidate = (current + ' ' + word).strip()
                    if current and font.getlength(candidate) > width:
                        line_count += 1
                        current = word
                    else:
                        current = candidate
                height += line_count * size * 1.1
            if height > shape.height / 914400 * 72 + 2:
                issues.append((index, shape.text, 'text exceeds box height'))
        for first, second in combinations(shapes, 2):
            dx = min(first.left + first.width, second.left + second.width) - max(first.left, second.left)
            dy = min(first.top + first.height, second.top + second.height) - max(first.top, second.top)
            if dx > 1500 and dy > 1500:
                issues.append((index, first.text, second.text, 'text box overlap'))
    (BUILD / 'geometry_report.json').write_text(json.dumps(issues, indent=2))
    assert not issues, issues


def validate(prs):
    assert len(prs.slides) == 10
    validate_text_geometry(prs)
    counts = []
    for index, slide in enumerate(prs.slides, 1):
        content = visible_text(slide)
        count = len(content.split())
        counts.append(count)
        assert count <= 45, (index, count, content)
        assert slide.notes_slide.notes_text_frame.text.strip(), index
        for shape in slide.shapes:
            assert shape.left >= 0 and shape.top >= 0, (index, shape.name)
            assert shape.left + shape.width <= prs.slide_width + 1000, (index, shape.name, 'right overflow')
            assert shape.top + shape.height <= prs.slide_height + 1000, (index, shape.name, 'bottom overflow')
        for shape in walk_shapes(slide):
            if shape.has_text_frame and shape.name in {'Title', 'Subtitle', 'Panel heading'}:
                assert not shape.text.endswith('.'), (index, shape.text)
    (BUILD / 'slide_copy.json').write_text(json.dumps({str(i): {'word_count': n, 'copy': visible_text(prs.slides[i-1])}
                                                     for i, n in enumerate(counts, 1)}, indent=2))
    print('Slide word counts:', counts)


def validate_package(path):
    ns = {'p': P, 'a': A}
    with zipfile.ZipFile(path) as package:
        assert package.testzip() is None
        for filename in package.namelist():
            if filename.endswith(('.xml', '.rels')): etree.fromstring(package.read(filename))
        for i in range(1, 11):
            root = etree.fromstring(package.read(f'ppt/slides/slide{i}.xml'))
            assert len(root.findall('p:transition', ns)) == 1
            assert root.find('p:transition', ns).get(f'{{{P14}}}dur') == '500'
            assert root.find('p:timing', ns) is not None
            ids = [x.get('id') for x in root.findall('.//p:cTn', ns)]
            assert len(ids) == len(set(ids)), (i, 'duplicate time IDs')
            shapes = {x.get('id') for x in root.findall('.//p:cNvPr', ns)}
            assert all(x.get('spid') in shapes for x in root.findall('.//p:spTgt', ns))
            note = etree.fromstring(package.read(f'ppt/notesSlides/notesSlide{i}.xml'))
            note_text = ' '.join(note.xpath('//a:t/text()', namespaces=ns))
            assert 'Notes' in note_text and 'Sources' in note_text
    print('Package XML, relationships, transition durations, animation targets and speaker notes checked.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--skip-tests', action='store_true', help='Reuse an existing passing test receipt for visual-only rebuilds.')
    args = parser.parse_args()
    routes = source_audit(args.skip_tests)
    print(build(routes))
