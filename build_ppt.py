"""Build the source-audited, editable Instant Xerox pitch deck.

Run: .venv/bin/python build_ppt.py
Authoring dependencies: python-pptx and LibreOffice (soffice).
Set SOFFICE to the executable path if it is outside PATH.
The default build runs the existing tests before making any test-count claim.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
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
OUT = ROOT / 'Instant_Xerox_Pitch_V2.pptx'
SLIDE_COUNT = 12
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
    box(parent, x + .3 * scale, y, 1.4 * scale, .9 * scale, LIGHT, None, False)
    box(parent, x, y + .6 * scale, 2 * scale, 1.1 * scale, PANEL if dark else INK)
    box(parent, x + .3 * scale, y + 1.25 * scale, 1.4 * scale, 1 * scale, WHITE, BORDER, False)
    for index in range(3):
        line(parent, x + .5 * scale, y + (1.52 + index * .18) * scale,
             x + 1.45 * scale, y + (1.52 + index * .18) * scale, INDIGO, 2)
    dot(parent, x + 1.65 * scale, y + .84 * scale, .11 * scale, GREEN)


def qr(parent, x, y, size):
    # Scans to an illustrative label, never to a payment address.
    matrix = qrcode.QRCode(border=2, box_size=1)
    matrix.add_data('Instant Xerox UI preview'); matrix.make(fit=True)
    cells = matrix.get_matrix(); unit = size / len(cells)
    box(parent, x, y, size, size, WHITE, None, False)
    for row, values in enumerate(cells):
        for col, active in enumerate(values):
            if active:
                box(parent, x + col * unit, y + row * unit, unit, unit, INK, None, False, 'QR module')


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
    text(slide, 'INSTANT XEROX', .62, 7.05, 3.0, .32, 14, color, True, name='Brand footer')
    text(slide, str(number).zfill(2), 12.1, 7.05, .60, .32, 14, color, align=PP_ALIGN.RIGHT, name='Slide number')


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
    passed = len(re.findall(r'^test_.* \.\.\. ok$', log, re.MULTILINE))
    if not match or passed < 1 or passed != int(match[1]) or not re.search(r'^OK$', log, re.MULTILINE):
        raise RuntimeError('The test log does not report a fully passing suite.')
    total = int(match[1])
    (BUILD / 'source_audit.json').write_text(json.dumps({'files': inventory, 'routes': routes,
        'test_count': total, 'passed': passed, 'test_result': 'OK', 'utc': datetime.now(timezone.utc).isoformat()}, indent=2))
    print(f'{passed}/{total} automated tests passed.')
    return routes, passed, total


def build(routes, passed, total):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    prs.core_properties.title = 'Instant Xerox (V2)'
    prs.core_properties.subject = 'Zero-login automated library print kiosk'
    prs.core_properties.author = 'Logic Legends'
    prs.core_properties.last_modified_by = 'Logic Legends'
    prs.core_properties.comments = 'Campus implementation and proposed commercial extension.'
    white_on_dark = 'E2E8F0'
    muted_on_dark = 'CBD5E1'
    tint = 'EEF2FF'
    mint = 'DCFCE7'
    amber = 'FEF3C7'
    pale_red = 'FEE2E2'
    dark_green = '047857'
    dark_red = 'B91C1C'

    # 1: Lead with the existing printer and the hardware requirement.
    s = slide_base(prs, 1, dark=True)
    box(s, .62, 1.03, .12, .62, INDIGO, radius=False)
    text(s, 'Instant Xerox (V2)', .90, 1.10, 8.2, 1.08, 51, WHITE, True, name='Title')
    text(s, 'Zero-Login Automated\nLibrary Print Kiosk', .92, 2.35, 7.5, 1.21, 29, white_on_dark)
    text(s, 'Upgrading existing library PCs\nand wired printers', .92, 4.05, 7.4, .83, 21, muted_on_dark)
    text(s, 'Logic Legends • PVPSIT, Vijayawada', .92, 6.78, 7.4, .34, 17, WHITE, True)
    g = group(s, 'Existing hardware hero')
    box(g, 9.10, 1.05, 3.60, 5.80, PANEL, '334155')
    printer_icon(g, 9.85, 1.51, 1.04, True)
    text(g, '₹0', 9.44, 4.11, 2.92, 1.17, 68, GREEN, True, PP_ALIGN.CENTER)
    text(g, 'New hardware', 9.34, 5.51, 3.12, .45, 19, WHITE, True, PP_ALIGN.CENTER)
    animate(s, [[g]])
    notes(s, 'Instant Xerox turns a working library PC and a compatible wired printer into a self-service print station. Students use their phones to submit and review documents, then release their jobs with a PIN. The ₹0 claim is for additional hardware when the library already owns the PC and printer. Paper, toner, networking and operating costs are separate.',
          ['README.md: overview and features', 'main.py: student and kiosk routes', 'printer.py: OS spooler support'])

    # 2: Three campus obstacles with a visual cue for each.
    s = slide_base(prs, 2, 'The real campus printing problem')
    cards = []
    for index, (heading, body, accent) in enumerate([
        ('Shared-PC\nprivacy risk', 'Students log into WhatsApp Web or Gmail to transfer files on a shared computer.', INDIGO),
        ('UPI screenshot\nscams', 'Staff spend time checking screenshots that can be edited or reused.', RED),
        ('Hardware\nreplacement cost', 'A dedicated kiosk adds upfront cost while the library’s wired printer still works.', INDIGO),
    ]):
        x = .62 + index * 4.16
        g = group(s, heading.replace('\n', ' '))
        box(g, x, 1.65, 3.77, 4.98, WHITE, BORDER)
        box(g, x + .27, 1.96, 3.23, 1.56, pale_red if index == 1 else tint)
        if index == 0:
            box(g, x + 1.02, 2.19, 1.70, .98, DARK)
            box(g, x + 1.17, 2.32, 1.40, .53, WHITE)
            dot(g, x + 1.76, 2.47, .22, INDIGO)
        elif index == 1:
            box(g, x + 1.30, 2.14, 1.15, 1.18, WHITE, RED)
            text(g, '₹', x + 1.47, 2.31, .80, .65, 33, dark_red, True, PP_ALIGN.CENTER)
            line(g, x + 1.14, 3.20, x + 2.60, 2.24, RED, 3)
        else:
            printer_icon(g, x + 1.27, 2.09, .61)
        box(g, x + .30, 3.77, .45, .07, accent, radius=False)
        text(g, heading, x + .30, 4.02, 3.17, .93, 23, INK, True, name='Panel heading')
        text(g, body, x + .30, 5.14, 3.17, 1.18, 17, MUTED)
        cards.append(g)
    animate(s, [cards], 'push')
    notes(s, 'The project started with a familiar campus workflow: moving files through personal messaging or email accounts, asking the counter to check payment evidence, and relying on a printer attached to the library PC. These are problem scenarios. A commercial kiosk would have an equipment and installation cost, but no procurement quote was supplied, so the slide does not state an amount.',
          ['e_way_to_print_final_hackathon_build_plan.md: campus workflow and hardware motivation'])

    # 3: One click for each student action.
    s = slide_base(prs, 3, 'How a student prints in five steps')
    steps = [
        ('Scan desk\nQR', '/kiosk', 'Browser only. No app or login.'),
        ('Upload &\npreview', 'Student page /', 'Review files and accept the disclaimer.'),
        ('Pay exact\namount', 'UPI QR', 'Download or scan. ₹2 per side plus paise offset.'),
        ('Receive\na PIN', '4 digits', 'Payment status refreshes every 2 seconds.'),
        ('Release\nprint', 'Library kiosk', 'Enter PIN. The PC spools and deletes the input PDF.'),
    ]
    for i in range(4):
        x = .60 + i * 2.477
        line(s, x + 2.19, 3.00, x + 2.43, 3.00, INDIGO, 2, True)
    nodes = []
    for i, (heading, label, body) in enumerate(steps):
        x = .60 + i * 2.477
        g = group(s, heading.replace('\n', ' '))
        box(g, x, 1.70, 2.17, 4.59, WHITE, BORDER)
        dot(g, x + .20, 1.97, .50, INDIGO if i < 3 else GREEN)
        text(g, str(i + 1), x + .20, 1.99, .50, .45, 15, WHITE if i < 3 else DARK, True, PP_ALIGN.CENTER)
        text(g, heading, x + .20, 2.69, 1.77, .86, 20, INK, True)
        text(g, label, x + .20, 3.79, 1.77, .39, 14, INDIGO, True)
        line(g, x + .20, 4.29, x + 1.97, 4.29)
        text(g, body, x + .20, 4.49, 1.77, 1.50, 15, MUTED)
        nodes.append(g)
    animate(s, [[node] for node in nodes])
    notes(s, 'Start at the kiosk desk QR. On the phone, queue files and preview them locally before submission. The library PC validates and combines the files and calculates the exact amount. The student can import the downloaded QR in a UPI app or have another phone scan it. After counter approval or a verified MacroDroid alert, the next status poll can show the PIN. Enter it at the kiosk to submit the job and remove its upload.',
          ['main.py: kiosk_qr, upload, qr, status, kiosk_release', 'billing.py: ₹2 per selected side × copies, then paise offset when needed', 'assets/student.js: 2000 ms polling interval after a response'])

    # 4: Explain the merge, local review and students’ acknowledgement.
    s = slide_base(prs, 4, 'V2 helps students catch mistakes before paying')
    merge = group(s, 'Files to a single job')
    box(merge, .62, 1.55, 12.08, 2.27, WHITE, BORDER)
    for i, kind in enumerate(['PDF', 'JPG', 'PNG', 'WebP']):
        x = .88 + i * 1.20
        box(merge, x, 2.16, 1.02, .87, tint, 'C7D2FE')
        text(merge, kind, x, 2.34, 1.02, .49, 17, INDIGO, True, PP_ALIGN.CENTER)
    line(merge, 5.72, 2.62, 6.43, 2.62, INDIGO, 2.3, True)
    text(merge, 'One print-ready PDF, one bill', 6.65, 1.96, 5.73, .53, 22, INK, True)
    text(merge, 'Images fit A4 portrait pages. The server merges files in queue order.', 6.65, 2.67, 5.65, .80, 17, MUTED)
    panels = []
    for x, heading, body, fill in [
        (.62, 'Preview each original', 'Open the local file in Chrome. Remove mistakes before uploading.', tint),
        (6.80, 'Accept responsibility', 'Check your files and print settings. Acknowledge the disclaimer to generate the QR.', amber),
    ]:
        g = group(s, heading)
        box(g, x, 4.13, 5.90, 2.25, fill)
        text(g, heading, x + .28, 4.43, 5.30, .48, 22, INK, True)
        text(g, body, x + .28, 5.13, 5.28, .88, 17, MUTED)
        panels.append(g)
    animate(s, [[merge], panels], 'wipe')
    notes(s, 'The browser’s Preview button opens the selected file through a local object URL, so reviewing it never uploads it. Users can remove files or add more before payment. Editing the queue or print settings clears the acknowledgement. On the PC, Pillow decodes and orients images, composites transparency on white and PyMuPDF fits each image to a portrait A4 page with margins. PyMuPDF also merges PDFs in order. The backend bills the selected sides of the combined file.',
          ['assets/student.js: file queue, local object URLs, acknowledgement reset', 'student_upload_pay/code.html: responsibility warning and disabled submit button', 'billing.py: merge_uploaded_files, count_pdf_pages and parse_page_range', 'tests/test_backend.py: V2 merge and invalid batch coverage'])

    # 5: Editable mockups of the screens, compressed to fit a single slide.
    s = slide_base(prs, 5, 'Three live web apps')
    student = mock_window(s, .62, 5.16, 'Student  /')
    kiosk = mock_window(s, 6.00, 3.10, 'Kiosk  /kiosk')
    admin = mock_window(s, 9.32, 3.38, 'Attendant  /admin')
    for y, filename in [(2.35, 'notes.pdf'), (2.83, 'photo.png')]:
        mock_label(student, filename, .83, y, 2.01)
        mock_label(student, 'Preview', 2.98, y, 1.08, tint, INDIGO)
        mock_label(student, 'Remove', 4.20, y, 1.30, pale_red, dark_red)
    mock_label(student, '☐  Accept responsibility', .83, 3.35, 4.67, amber, INK)
    qr(student, .93, 3.96, 1.35)
    text(student, 'Payment QR', 2.50, 4.04, 2.99, .33, 16, INK, True)
    mock_label(student, 'Download QR Image', 2.49, 4.48, 3.01, INDIGO, WHITE)
    text(student, '1 Download  2 Import  3 Pay', .86, 5.47, 4.70, .33, 14, INK)
    mock_label(student, 'PAID   Release PIN 0123', .83, 5.98, 4.67, mint, dark_green)
    qr(kiosk, 6.75, 2.35, 1.60)
    text(kiosk, 'Desk QR', 6.22, 4.02, 2.66, .37, 16, INK, True, PP_ALIGN.CENTER)
    for i, digit in enumerate('0123'):
        mock_label(kiosk, digit, 6.24 + i * .66, 4.56, .54, tint, INDIGO)
    text(kiosk, 'Touch or keyboard', 6.23, 5.08, 2.65, .35, 14, MUTED, align=PP_ALIGN.CENTER)
    mock_label(kiosk, 'PRINT NOW', 6.23, 5.98, 2.64, INDIGO, WHITE)
    for y, label, fill, color in [(2.35, 'MANUAL / MACRODROID', tint, INDIGO),
                                   (2.96, 'Edit merchant UPI', LIGHT, INK),
                                   (3.57, 'Today’s revenue', mint, dark_green),
                                   (4.34, 'Live print queue', LIGHT, INK)]:
        mock_label(admin, label, 9.54, y, 2.94, fill, color)
    mock_label(admin, 'Approve', 9.54, 5.98, 2.94, INDIGO, WHITE)
    text(s, 'Scan or import the QR in PhonePe, GPay, or BHIM.', .63, 6.68, 12.04, .33, 14, MUTED)
    animate(s, [[student], [kiosk, admin]], 'push')
    notes(s, 'These editable mockups condense the three real pages. On the student page, preview or remove queued files, acknowledge the disclaimer and upload. The payment card shows the exact amount and QR. Download the image, import it with Scan QR and Upload from Gallery in a UPI app, then pay. At the kiosk, the desk QR starts the browser flow and the keypad accepts touch or keyboard input. The admin dashboard can change UPI details live and approve or immediately print a waiting job. The sample QR graphics and PIN are illustrative.',
          ['stitch_instant_xerox_printing_system: all three code.html screens and assets', 'assets/student.js, kiosk.js, admin.js and common.js'])

    # 6: The three local components under FastAPI.
    s = slide_base(prs, 6, 'How the library PC runs the system', dark=True)
    api = group(s, 'FastAPI routes')
    box(api, 2.52, 1.55, 8.29, 1.43, PANEL, '475569')
    text(api, 'FastAPI  /  main.py', 2.84, 1.79, 7.63, .43, 23, WHITE, True, PP_ALIGN.CENTER)
    text(api, 'Handles uploads, QR, status, payments and cleanup.',
         2.80, 2.31, 7.72, .38, 16, muted_on_dark, align=PP_ALIGN.CENTER)
    line(s, 6.66, 2.98, 6.66, 3.44, '94A3B8', 2)
    line(s, 2.52, 3.44, 10.80, 3.44, '94A3B8', 2)
    nodes = []
    for i, (heading, file_name, body, accent) in enumerate([
        ('PyMuPDF + Pillow', 'billing.py', 'Merges files and counts sides. Price = ₹2 × sides × copies, plus any offset.', 'A5B4FC'),
        ('SQLite WAL', 'database.py', 'Keeps job state, unique pending amounts, active PINs and used UTRs.', 'A5B4FC'),
        ('Native OS spooler', 'printer.py', 'SumatraPDF.exe on Windows or CUPS on Ubuntu. Prints without a dialog.', GREEN),
    ]):
        x = .62 + i * 4.14
        line(s, x + 1.90, 3.44, x + 1.90, 3.87, '94A3B8', 2, True)
        g = group(s, heading)
        box(g, x, 3.87, 3.80, 2.71, PANEL, '334155')
        text(g, heading, x + .23, 4.15, 3.34, .43, 20, WHITE, True)
        text(g, file_name, x + .23, 4.71, 3.34, .31, 15, accent)
        text(g, body, x + .23, 5.19, 3.34, 1.13, 16, white_on_dark)
        nodes.append(g)
    animate(s, [[api], nodes])
    notes(s, 'The FastAPI routes and all PDF processing run on the library PC. PyMuPDF validates print ranges against the merged PDF. SQLite uses WAL and unique indexes for pending amounts and active paid PINs. Write transactions serialize amount assignment and print release. A unique used-UTR table prevents reuse when a reference is recorded. The printer module sends the range, copy and duplex options to the configured OS print queue. A successful spool submission precedes deletion and the PRINTED state.',
          ['main.py declared routes: ' + ', '.join(routes), 'database.py: WAL, foreign keys, jobs, settings and used_utrs', 'billing.py and printer.py: processing, validation, billing and OS dispatch'])

    # 7: Follow requests from mobile data to the local service.
    s = slide_base(prs, 7, 'How a phone on 5G reaches the library PC')
    text(s, 'A campus router can block outside connections to the PC.', .63, 1.27, 12.02, .43, 18, MUTED)
    nodes = []
    for i, (title, subtitle, fill) in enumerate([
        ('Student phone', 'Scans the desk QR\nand opens HTTPS', WHITE),
        ('Cloudflare edge', '*.trycloudflare.com', tint),
        ('Library PC', 'cloudflared forwards to\nlocalhost:8000', WHITE),
    ]):
        x = .62 + i * 4.33
        g = group(s, title)
        box(g, x, 2.13, 3.42, 2.48, fill, BORDER)
        text(g, title, x + .20, 2.48, 3.02, .57, 21, INK, True, PP_ALIGN.CENTER)
        text(g, subtitle, x + .20, 3.30, 3.02, .75, 16, MUTED, align=PP_ALIGN.CENTER)
        nodes.append(g)
    line(s, 4.10, 3.38, 4.90, 3.38, INDIGO, 2, True)
    line(s, 8.44, 3.38, 9.23, 3.38, INDIGO, 2, True)
    line(s, 10.98, 4.61, 10.98, 4.98, dark_green, 2)
    line(s, 10.98, 4.98, 6.66, 4.98, dark_green, 2)
    line(s, 6.66, 4.98, 6.66, 4.63, dark_green, 2, True)
    text(s, 'The PC opens the outbound tunnel.', 6.68, 5.08, 5.43, .35, 15, dark_green)
    band = group(s, 'Local storage and hosting')
    box(band, .62, 5.77, 12.08, .85, PANEL)
    text(band, '₹0 cloud-server cost     •     No port forwarding     •     Uploads stored on the PC',
         .92, 5.96, 11.48, .46, 17, WHITE, True, PP_ALIGN.CENTER)
    animate(s, [nodes, [band]], 'wipe')
    notes(s, 'A Quick Tunnel gives the running local service a temporary public HTTPS URL. The phone sends HTTPS requests to Cloudflare. The PC has already opened the outbound encrypted connection, so the library need not expose an inbound router port. The traffic passes through Cloudflare, while the application saves print input on local disk and uses no cloud bucket. No hosted application server is part of the demo. Quick Tunnels are intended for testing and have a temporary hostname.',
          ['start_windows.ps1: cloudflared tunnel --url http://localhost:8000', 'START_GUIDE.md: Quick Tunnel and PUBLIC_BASE_URL', 'Cloudflare Quick Tunnels: https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/'])

    # 8: Distinguish document cleanup from persistent job records.
    s = slide_base(prs, 8, 'Why the print job needs a four-digit PIN')
    nodes = []
    for index, (title, body, accent) in enumerate([
        ('Release at pickup', 'Enter the paid job’s PIN when you’re ready to collect the pages.', INDIGO),
        ('Trust the server’s count', 'The server sets the price. BEGIN IMMEDIATE prevents concurrent amount collisions.', INDIGO),
        ('Block replay with HTTP 409', 'Reject reused 12-digit payment references and replay of printed jobs.', RED),
        ('Delete the input PDF', 'Remove it after spooling. Unpaid jobs expire after 15 minutes.', GREEN),
    ]):
        x, y = .62 + index % 2 * 6.18, 1.64 + index // 2 * 2.51
        g = group(s, title)
        box(g, x, y, 5.90, 2.16, WHITE, BORDER)
        shield(g, x + .31, y + .47, .65, accent)
        text(g, title, x + 1.18, y + .29, 4.45, .46, 19, INK, True)
        text(g, body, x + 1.18, y + .94, 4.44, .89, 16, MUTED)
        nodes.append(g)
    animate(s, [nodes[:2], nodes[2:]])
    notes(s, 'The PIN ties release to a paid job and lets a user choose when to submit it from the kiosk. It is a short bearer code, not proof of physical presence. SQLite serializes release so retries cannot print the same job twice. UTRs are recorded when supplied, and MacroDroid recognizes 12-digit references. The 409 response blocks reuse of a stored UTR or a release of the printed job. PIN values may be recycled for later paid jobs. Unpaid PDFs older than 15 minutes are cleaned on startup and every five minutes. Local job metadata and UTR records remain. Spooler acceptance triggers file deletion, while a spooler failure keeps the PDF available for retry.',
          ['main.py: unlock_job, kiosk_release, print_and_wipe, expire_waiting_jobs', 'database.py: unique indexes and used_utrs', 'tests/test_backend.py and tests/test_printer.py: replay and rollback coverage'])

    # 9: Compare one working payment path with one future integration.
    s = slide_base(prs, 9, 'Campus payments and the commercial extension')
    columns = []
    rows = [
        ('Campus mode', 'LIVE TODAY', GREEN, [
            'Direct merchant UPI QR', '0% gateway fee in this flow',
            'Approve in /admin or use MacroDroid', 'For staffed campus counters']),
        ('Razorpay / Cashfree', 'PROPOSED', INDIGO, [
            'Dynamic QR for 24/7 print shops', 'About 2% + GST at standard rates',
            'Signed webhooks release PINs', 'API refunds for eligible unprinted jobs']),
    ]
    for index, (title, tag, accent, values) in enumerate(rows):
        x = .62 + index * 6.18
        g = group(s, title)
        box(g, x, 1.65, 5.90, 4.90, WHITE, BORDER)
        box(g, x, 1.65, 5.90, 1.24, PANEL)
        text(g, tag, x + .28, 1.84, 5.34, .31, 14, GREEN if index == 0 else 'A5B4FC', True)
        text(g, title, x + .28, 2.25, 5.34, .43, 23, WHITE, True)
        for j, value in enumerate(values):
            y = 3.03 + j * .84
            if j: line(g, x + .27, y - .08, x + 5.63, y - .08)
            dot(g, x + .32, y + .29, .10, accent)
            text(g, value, x + .55, y + .10, 5.02, .52, 17, INK)
        columns.append(g)
    animate(s, [[columns[0]], [columns[1]]], 'push')
    notes(s, 'Today the app sends money straight to the configured merchant UPI account. No gateway participates in that path and the project does not deduct a gateway commission. The attendant checks payment or MacroDroid matches a receiving-phone alert by amount. A commercial integration could obtain a per-job QR and verify provider callbacks without a cashier. Razorpay lists 2% plus GST. Cashfree lists a standard domestic gateway figure of 1.95% plus GST in its pricing materials. Actual fees depend on provider terms and offers. Refunds would need a new workflow and provider API integration. A merchant handle such as @okbizaxis is illustrative and depends on the configured account.',
          ['main.py: upi_uri, qr, macrodroid, admin_approve', 'Razorpay pricing: https://razorpay.com/pricing/', 'Cashfree published terms: https://www.cashfree.com/payment-gateway-charges/', 'Refunds API: https://razorpay.com/docs/api/refunds'])

    # 10: A labelled concept with the provider-specific QR event.
    s = slide_base(prs, 10, 'How unattended Razorpay printing could work')
    steps = [
        ('Create a job QR', 'Request a fixed-amount QR and save its ID with the job.'),
        ('Student pays', 'Open a UPI app. Razorpay confirms payment.'),
        ('Verify the callback', 'Check signed qr_code.credited and captured status.'),
        ('Unlock the PIN', 'Match the amount and release the PIN automatically.'),
    ]
    line(s, .89, 1.97, .89, 5.63, 'C7D2FE', 3)
    nodes = []
    for i, (heading, body) in enumerate(steps):
        y = 1.56 + i * 1.19
        g = group(s, heading)
        dot(g, .64, y + .17, .50, INDIGO if i < 3 else GREEN)
        text(g, str(i + 1), .64, y + .19, .50, .45, 15, WHITE if i < 3 else DARK, True, PP_ALIGN.CENTER)
        text(g, heading, 1.36, y + .05, 6.42, .44, 20, INK, True)
        text(g, body, 1.36, y + .55, 6.55, .43, 15, MUTED)
        nodes.append(g)
    concept = group(s, 'Proposed payment screen')
    box(concept, 8.39, 1.58, 4.31, 4.71, PANEL)
    text(concept, 'Payment preview', 8.66, 1.85, 3.78, .40, 18, WHITE, True, PP_ALIGN.CENTER)
    text(concept, '₹2.00', 8.66, 2.40, 3.78, .68, 36, WHITE, True, PP_ALIGN.CENTER)
    qr(concept, 9.72, 3.27, 1.65)
    mock_label(concept, 'Verified  •  PIN 0123', 8.76, 5.28, 3.57, mint, dark_green)
    text(s, 'Commercial Architecture Extension', .63, 6.56, 6.4, .36, 16, INDIGO, True)
    text(s, 'Reuses the FastAPI job and PIN logic', 7.15, 6.56, 5.55, .36, 15, MUTED, align=PP_ALIGN.RIGHT)
    animate(s, [[nodes[0], concept], [nodes[1]], nodes[2:]])
    notes(s, 'This is a proposed implementation and a non-payment preview. V2 does not include a payment gateway client. A Razorpay QR API integration can create a single-use fixed-amount QR. Persist its ID against our print job. The QR-specific qr_code.credited webhook contains both QR identity and payment details. Require a valid webhook signature, a captured payment, the known QR ID, the expected INR amount and a transaction ID that has not been used. The general payment.captured event can also reconcile payment status when linked. After these checks, the existing FastAPI job and PIN logic can run automatically. Refunds for eligible cancelled unprinted jobs would require additional reconciliation and refund handling.',
          ['Razorpay QR API: https://razorpay.com/docs/api/qr-codes/create', 'QR webhook events and captured status: https://razorpay.com/docs/webhooks/qr-codes', 'Signing and retries: https://razorpay.com/docs/webhooks/validate-test', 'main.py: unlock_job and status'])

    # 11: Local deployment and live test receipt.
    s = slide_base(prs, 11, 'Deployment and test proof')
    deployment = group(s, 'Deployment on Windows and Ubuntu')
    box(deployment, .62, 1.61, 5.64, 5.10, PANEL)
    text(deployment, 'Windows library PC', .90, 1.89, 5.07, .50, 23, WHITE, True)
    text(deployment, '.\\setup_windows.ps1\n.\\start_windows.ps1', .90, 2.57, 5.07, 1.00, 21, 'C7D2FE')
    text(deployment, 'Ubuntu', .90, 3.84, 5.07, .39, 20, WHITE, True)
    text(deployment, 'CUPS, cloudflared and Uvicorn', .90, 4.38, 5.07, .40, 16, white_on_dark)
    line(deployment, .90, 5.13, 5.98, 5.13, '475569')
    text(deployment, 'Change UPI in /admin without a restart.', .90, 5.45, 5.07, .67, 17, white_on_dark)
    metrics = []
    for i, (value, label, color) in enumerate([
        (f'{passed}/{total}', 'Automated tests passed', dark_green), ('0', 'Student logins', INDIGO),
        ('2 sec', 'Status poll interval', INDIGO), ('15 min', 'Unpaid expiry threshold', INDIGO),
    ]):
        x, y = 6.58 + (i % 2) * 3.13, 1.61 + (i // 2) * 2.63
        g = group(s, label)
        box(g, x, y, 3.00, 2.47, WHITE, BORDER)
        text(g, value, x + .22, y + .35, 2.56, .91, 40, color, True)
        text(g, label, x + .22, y + 1.56, 2.55, .60, 15, INK)
        metrics.append(g)
    animate(s, [[deployment], metrics[:2], metrics[2:]], 'wipe')
    notes(s, f'The build ran the project test suite and counted {passed} passing tests out of {total} reported. It uses generated uploads, disposable storage, dry-run printing and mocked spooler calls. The 2-second setting is a polling interval. The 15-minute setting is the unpaid job age threshold. Windows setup checks for Python and installs dependencies. The starter opens a temporary Cloudflare tunnel, discovers SumatraPDF and starts Uvicorn. Ubuntu uses CUPS. UPI settings are stored in SQLite when the attendant saves them.',
          ['.pitch_build/tests.txt: current unittest output', 'tests/test_backend.py and tests/test_printer.py', 'setup_windows.ps1, start_windows.ps1 and START_GUIDE.md', 'assets/student.js and main.py: poll and expiry logic'])

    # 12: One click per demo action and a distinct Q&A close.
    s = slide_base(prs, 12, dark=True)
    text(s, 'Live Demo Time', .65, .88, 12.05, 1.08, 53, WHITE, True, name='Title')
    nodes = []
    for i, (heading, body) in enumerate([
        ('Scan & upload', 'Add a PDF or image.'), ('Preview & pay ₹2', 'Use the exact QR amount.'),
        ('Approve & print', 'Enter PIN. Show file deletion.'), ('Replay the PIN', 'Expect HTTP 409.'),
    ]):
        x = .62 + i * 3.12
        g = group(s, heading)
        box(g, x, 2.55, 2.90, 2.65, PANEL, '334155')
        dot(g, x + .24, 2.82, .50, RED if i == 3 else GREEN)
        text(g, str(i + 1), x + .24, 2.84, .50, .45, 15, DARK, True, PP_ALIGN.CENTER)
        text(g, heading, x + .23, 3.55, 2.44, .57, 18, WHITE, True)
        text(g, body, x + .23, 4.25, 2.44, .68, 15, muted_on_dark)
        nodes.append(g)
    text(s, '₹2 is the base price for one side, one copy.', .65, 5.74, 8.31, .38, 16, white_on_dark)
    qa = text(s, 'Q&A', 9.66, 5.61, 3.04, 1.20, 56, GREEN, True, PP_ALIGN.RIGHT)
    animate(s, [[nodes[0]], [nodes[1]], [nodes[2]], [nodes[3], qa]])
    notes(s, 'Prepare an innocuous one-page sample or image. Scan the desk QR, add the file and preview it before accepting the disclaimer. Select one side and one copy. When demonstrating a live payment, verify the receiving merchant account and pay the amount displayed, including any paise offset. Approve the test job in the admin screen and enter its PIN at the kiosk. Show the print queue and check that the input PDF is gone. Reusing the PIN for that printed job should return HTTP 409.',
          ['START_GUIDE.md: demo deployment and verification', 'main.py: kiosk release and local input deletion', 'billing.py: base rate and paise allocation'])

    validate(prs)
    draft = BUILD / OUT.name
    prs.save(draft)
    validate_package(draft)
    pdf = export_pdf(draft, prs)
    shutil.copyfile(draft, OUT)
    shutil.copyfile(pdf, OUT.with_suffix('.pdf'))
    return OUT


def mock_window(slide, x, width, title):
    window = group(slide, title)
    box(window, x, 1.58, width, 4.92, WHITE, BORDER)
    box(window, x, 1.58, width, .58, PANEL)
    text(window, title, x + .20, 1.69, width - .40, .34, 16, WHITE, True)
    return window


def mock_label(parent, label, x, y, width, fill=LIGHT, color=INK):
    box(parent, x, y, width, .40, fill)
    text(parent, label, x + .04, y + .03, width - .08, .33, 14, color, True, PP_ALIGN.CENTER)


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
                if size < 14:
                    issues.append((index, shape.text, 'text below 14 pt'))
                try:
                    font = ImageFont.truetype('DejaVuSans-Bold.ttf' if run.font.bold else 'DejaVuSans.ttf', round(size * 2))
                except OSError:
                    continue  # Visual rendering remains required on machines without this font.
                width = shape.width / 914400 * 144
                current = ''
                line_count = 1
                for word in paragraph.text.split():
                    if font.getlength(word) > width:
                        issues.append((index, word, 'word exceeds box width'))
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
    assert len(prs.slides) == SLIDE_COUNT
    validate_text_geometry(prs)
    counts = []
    for index, slide in enumerate(prs.slides, 1):
        content = visible_text(slide)
        count = len(content.split())
        counts.append(count)
        assert count <= 75, (index, count, content)
        assert slide.notes_slide.notes_text_frame.text.strip(), index
        for shape in walk_shapes(slide):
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
        for i in range(1, SLIDE_COUNT + 1):
            root = etree.fromstring(package.read(f'ppt/slides/slide{i}.xml'))
            assert len(root.findall('p:transition', ns)) == 1
            assert root.find('p:transition', ns).get(f'{{{P14}}}dur') == '500'
            assert etree.QName(root.find('p:transition', ns)[0]).localname in {'fade', 'push', 'wipe'}
            assert root.find(".//p:cTn[@nodeType='clickEffect']", ns) is not None
            ids = [x.get('id') for x in root.findall('.//p:cTn', ns)]
            assert len(ids) == len(set(ids)), (i, 'duplicate time IDs')
            shapes = {x.get('id') for x in root.findall('.//p:cNvPr', ns)}
            assert all(x.get('spid') in shapes for x in root.findall('.//p:spTgt', ns))
            note = etree.fromstring(package.read(f'ppt/notesSlides/notesSlide{i}.xml'))
            note_text = ' '.join(note.xpath('//a:t/text()', namespaces=ns))
            assert 'Notes' in note_text and 'Sources' in note_text
    print('Package XML, transition durations, animation targets and speaker notes checked.')


def export_pdf(draft, prs):
    """Render the animated slides as a static deck and check text survives export."""
    import pymupdf

    soffice = os.getenv('SOFFICE') or shutil.which('soffice') or shutil.which('libreoffice')
    if not soffice:
        install = next(Path('/opt').glob('libreoffice*/program/soffice'), None)
        if install is None:
            raise RuntimeError('Set SOFFICE to the LibreOffice executable to export the PDF.')
        soffice = str(install)
    pdf = draft.with_suffix('.pdf')
    pdf.unlink(missing_ok=True)
    with TemporaryDirectory(prefix='instant-xerox-impress-') as profile:
        subprocess.run([soffice, f'-env:UserInstallation={Path(profile).as_uri()}',
                        '--headless', '--convert-to', 'pdf', '--outdir', str(BUILD), str(draft)],
                       check=True, timeout=120)

    previews = BUILD / 'v2_previews'
    previews.mkdir(exist_ok=True)
    with pymupdf.open(pdf) as document:
        assert len(document) == len(prs.slides), 'PDF page count differs from slide count'
        for index, (page, slide) in enumerate(zip(document, prs.slides), 1):
            actual = ' '.join(page.get_text().split())
            for shape in walk_shapes(slide):
                if shape.has_text_frame and shape.text.strip():
                    expected = ' '.join(shape.text.split())
                    assert expected in actual, (index, expected, 'text missing from PDF')
            for word in page.get_text('words'):
                assert page.rect.contains(pymupdf.Rect(word[:4])), (index, word, 'text outside page')
            page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False).save(
                previews / f'slide_{index:02d}.png')
    print(f'Validated {SLIDE_COUNT} PDF pages and rendered previews in {previews}.')
    return pdf


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--skip-tests', action='store_true', help='Reuse an existing passing test receipt for visual-only rebuilds.')
    args = parser.parse_args()
    print(build(*source_audit(args.skip_tests)))
