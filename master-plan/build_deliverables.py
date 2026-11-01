from pathlib import Path
import csv
import html
import re
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether

ROOT = Path(__file__).parent
FONT = Path('C:/Windows/Fonts')
for name, file in [('Segoe','segoeui.ttf'),('SegoeBold','segoeuib.ttf'),('SegoeItalic','segoeuii.ttf')]:
    pdfmetrics.registerFont(TTFont(name, str(FONT / file)))
pdfmetrics.registerFontFamily('Segoe', normal='Segoe', bold='SegoeBold', italic='SegoeItalic', boldItalic='SegoeBold')
TEAL = colors.HexColor('#175E58')
INK = colors.HexColor('#21372F')
MUTED = colors.HexColor('#61736D')
LINE = colors.HexColor('#DCE4DC')
PALE = colors.HexColor('#EFF5F0')
W = 504
styles = {
    'body': ParagraphStyle('body', fontName='Segoe', fontSize=10, leading=14.2, textColor=INK, spaceAfter=7.5),
    'bullet': ParagraphStyle('bullet', fontName='Segoe', fontSize=9.7, leading=13.7, textColor=INK,
                             leftIndent=12, firstLineIndent=-9, spaceAfter=5.5),
    'title': ParagraphStyle('title', fontName='SegoeBold', fontSize=28, leading=32, textColor=INK, spaceAfter=7),
    'subtitle': ParagraphStyle('subtitle', fontName='Segoe', fontSize=18, leading=23, textColor=TEAL, spaceAfter=17),
    'h2': ParagraphStyle('h2', fontName='SegoeBold', fontSize=15, leading=19, textColor=TEAL,
                        spaceBefore=15, spaceAfter=8, keepWithNext=True),
    'h3': ParagraphStyle('h3', fontName='SegoeBold', fontSize=11.3, leading=15, textColor=INK,
                        spaceBefore=10, spaceAfter=6, keepWithNext=True),
    'cell': ParagraphStyle('cell', fontName='Segoe', fontSize=8.4, leading=11.5, textColor=INK),
    'thead': ParagraphStyle('thead', fontName='SegoeBold', fontSize=8.5, leading=11.5, textColor=colors.white),
    'source': ParagraphStyle('source', fontName='Segoe', fontSize=8.6, leading=12.1, textColor=MUTED, spaceAfter=6),
}

def inline(text):
    s = html.escape(text)
    s = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)
    s = re.sub(r'(?<!\*)\*([^*]+)\*(?!\*)', r'<i>\1</i>', s)
    s = re.sub(r'`([^`]+)`', r'<font name="Courier" size="8.6">\1</font>', s)
    # Avoid an unbreakable link span on long repository URLs; PDF viewers also
    # recognize these plain URL strings while Paragraph can wrap them safely.
    return s

class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.states = []
    def showPage(self):
        self.states.append(dict(self.__dict__))
        self._startPage()
    def save(self):
        total = len(self.states)
        for state in self.states:
            self.__dict__.update(state)
            self.setStrokeColor(LINE)
            self.line(48, 42, 564, 42)
            self.setFont('Segoe', 8)
            self.setFillColor(MUTED)
            self.drawString(48, 28, 'MASTER PLAN  /  01 NOV 2026  /  v1.0')
            self.drawRightString(564, 28, f'{self._pageNumber} / {total}')
            super().showPage()
        super().save()

def header(c, doc):
    c.saveState()
    c.setFillColor(TEAL)
    c.rect(48, 750, 24, 3, fill=1, stroke=0)
    c.setFont('SegoeBold', 8)
    c.setFillColor(MUTED)
    c.drawString(80, 748, 'HFTA TERRAIN LAB  /  FARFIELD LAB BETA')
    c.restoreState()

def md_story(text):
    lines = text.splitlines()
    story = []
    paragraph = []
    sources = False
    def flush():
        if paragraph:
            story.append(Paragraph(inline(' '.join(paragraph)), styles['source' if sources else 'body']))
            paragraph.clear()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            flush(); i += 1; continue
        if line.startswith('|'):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                row = [x.strip() for x in lines[i].strip().strip('|').split('|')]
                if not all(re.fullmatch(r':?-+:?', x) for x in row): rows.append(row)
                i += 1
            cols = len(rows[0])
            widths = [100, 300, 104] if cols == 3 else [W / cols] * cols
            if rows[0][0] == 'Milestone': widths = [100, 200, 204]
            formatted = [[Paragraph(inline(t), styles['thead' if j == 0 else 'cell']) for t in row] for j,row in enumerate(rows)]
            table = Table(formatted, colWidths=widths, repeatRows=1, hAlign='LEFT')
            table.setStyle(TableStyle([
                ('BACKGROUND',(0,0),(-1,0),TEAL),('VALIGN',(0,0),(-1,-1),'TOP'),
                ('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),
                ('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8),
                ('ROWBACKGROUNDS',(0,1),(-1,-1),[PALE,colors.white]),
                ('LINEBELOW',(0,0),(-1,-1),.35,LINE),
            ]))
            story.extend([Spacer(1,4),table,Spacer(1,11)])
            continue
        if line.startswith('# '):
            flush(); story.append(Paragraph(inline(line[2:]), styles['title']))
        elif line.startswith('## '):
            flush()
            title = line[3:]
            if title == 'Sources and evidence': sources = True
            story.append(Paragraph(inline(title),styles['subtitle' if title == 'Combined master plan' else 'h2']))
        elif line.startswith('### '):
            flush(); story.append(Paragraph(inline(line[4:]),styles['h3']))
        elif line.startswith('- '):
            flush(); story.append(Paragraph('&#8226; '+inline(line[2:]),styles['bullet']))
        elif re.match(r'^\d+\. ',line):
            flush(); story.append(Paragraph(inline(line),styles['source' if sources else 'bullet']))
        else:
            paragraph.append(line)
        i += 1
    flush()
    return story

doc = SimpleDocTemplate(str(ROOT / 'HFTA_FarField_Master_Plan.pdf'), pagesize=(612,792),
                        leftMargin=48,rightMargin=48,topMargin=60,bottomMargin=57,
                        title='HFTA Terrain Lab / FarField Lab - Combined Master Plan',
                        author='Prepared for Tim, K5OHY', subject='Consolidated audit and beta roadmap')
doc.build(md_story((ROOT / 'MASTER_PLAN.md').read_text(encoding='utf-8')),
          onFirstPage=header,onLaterPages=header,canvasmaker=NumberedCanvas)

tasks = [
('MP01','P0','M0','Snapshot and version baseline','Record code dependencies binary hashes and outputs; preserve rollback','Both reviews; Claude p9','None','S'),
('MP02','P0','M0','Probe Linux and target-host feasibility','Identify architecture and toolchain; load Linux core and run numeric fixtures without production changes','Claude p8; Codex E','MP01','S/M'),
('MP03','P0','M1','Build independent reference suite','Authorized original outputs plus analytic fixtures; isolate missing CLI dependencies; document tolerances','Codex T05; Claude accuracy','MP01','L'),
('MP04','P0','M1','Preserve terrain geometry in reduction','Ridges slopes horizon features and endpoints retained within an explicit budget; dense and engine profiles inspectable','Codex T01','MP01','M'),
('MP05','P0','M1','Fix setback point budget','Full profile plus setback retains terminal feature and identical transformed geometry across methods','Codex T02','MP04','S'),
('MP06','P0','M1','Define peak and method contract','Core and full estimated peaks distinguished across cards lobes pins tables CSV and reports','Codex T03; Claude full-angle UI','MP01','S'),
('MP07','P0','M1','Name and test score definitions','Mean dB power ratio and FOM distinguished; fixtures cover null-heavy examples and normalization','Codex T04; Claude terrain score','MP03','S/M'),
('MP08','P0','M1','Investigate soil and boundary behavior','Compare original analytic and installed-core cases; document compatibility decision instead of tuning to JK','Claude p4; Codex probes','MP03','M'),
('MP09','P0','M1','Reconcile documentation and labels','Range scope and validation claims agree in UI API documentation and exports','Both reviews','MP06;MP07;MP08','S'),
('MP10','P1','M2','Acquire native-resolution terrain windows','Compare controlled source products across representative terrain; retain near-site detail without giant downloads','Claude p6; Codex T07','MP04','M'),
('MP11','P1','M2','Retain provenance and versioned caches','Store product resolution datum interpolation retrieval version reduction and fallback; refresh and atomic writes tested','Codex T08; Claude source labels','MP10','M'),
('MP12','P1','M2','Bound network and compute work','Cold warm failed and canceled requests measured; deadlines cache budgets and sweep concurrency enforced','Claude first-look speed; Codex T09','MP02','M'),
('MP13','P1','M2','Show purpose-specific sensitivity','Separate pin uncertainty alternative locations heading sectors and height tolerances; expose ranking changes without CI claims','Both reviews','MP03;MP10','M'),
('MP14','P1','M3','Add exact frequency input','MHz persists in links projects and all comparisons while band presets remain available','Codex T11','MP06','S'),
('MP15','P1','M3','Import arrival statistics and verify FOM','Source path band coverage and weighting explicit; verified reference cases pass and missing probability visible','Both reviews','MP03;MP07','M'),
('MP16','P2','Later','Evaluate VOACAP generation and context','Document climatology and current-context separation; MUF geometry not labeled live arrival probability','Claude p9; Codex S13; consolidation check','MP15','L'),
('MP17','P1','M3','Save reproducible named projects','Export and reimport inputs raw and reduced terrain provenance versions and result arrays','Codex T13; Claude reports','MP06;MP11','M'),
('MP18','P2','M3','Optimize practical heights and stacks','Objective and constraints explicit; stable rankings under perturbation; no isolated-spike recommendations','Codex T14; comparison research','MP13;MP15','M'),
('MP19','P2','Later','Design arbitrary free-space pattern import','Specify phase polarization orientation frequency and normalization; no double ground reflection','Both reviews','MP03;MP06','L'),
('MP20','P2','Later','Independently qualify vertical models','Radial ground-loss shadow and normalization cases checked before enabling flag','Codex T22; Claude hidden verticals','MP03','L'),
('MP21','P1','M4','Prototype native shell and focused component','Compare accessibility synchronization and maintainability while preserving useful map and chart interactions','Claude option A; Codex native adapter','MP06;MP17','M'),
('MP22','P1','M4','Simplify controls and apply FarField theme','Three setup groups; advanced settings collapsed; light and dark themes; no lost controls in stylesheet consolidation','Both reviews','MP21','M'),
('MP23','P2','M4','Prototype beam-line heading drag','Map and compass stay synchronized; touch drag does not fight page scroll','Claude p7','MP21','S/M'),
('MP24','P1','M4','Clarify chart methods scales and floors','Experimental ranges distinct from saved pins; clipped nulls labeled; polar reference behavior explicit','Codex T17; Claude consistency','MP06;MP21','S'),
('MP25','P1','M4','Create one-page result PDF','Map profile pattern score definition provenance and key limits included with readable print layout','Claude p7; Codex projects','MP07;MP11;MP17','M'),
('MP26','P1','M4','Test phone keyboard and accessibility','Real phone cursor compass map and scroll checks; contrast focus and touch targets verified','Both reviews','MP22;MP24','M'),
('MP27','P1','M1/M5','Extract framework-independent calculation package','Same fixtures match FastAPI and Streamlit adapters; no duplicated physics or shared private project state','Both reviews','MP05;MP06;MP07','M'),
('MP28','P1','M5','Build reproducible Linux artifact','Pinned source compiler and environment; Windows versus Linux outputs compared; no per-rerun compilation','Both reviews','MP02;MP03','L'),
('MP29','P1','M5','Add Terrain analysis page to beta','Precise pin confirmed; meaningful shared units band and location; existing FarField tests pass','Both reviews','MP15;MP17;MP26;MP27;MP28','M'),
('MP30','P1','M5','Verify simultaneous sessions and rollback','Core serialized or isolated; private sessions separated; workloads bounded; previous beta restore tested','Codex T21; hosting review','MP12;MP29','M'),
('MP31','P1','M5','Run beta trial and release checklist','All acceptance evidence recorded; unresolved differences visible; main unchanged until promotion criteria met','Both reviews','MP30','M'),
('MP32','P2','M6','Compare models with controlled RBN/WSPR tests','Matched within-receiver comparisons with power timing and noise confounders; no inferred elevation ground truth','Both reviews','MP15;MP29','L'),
]
with (ROOT/'COMBINED_BACKLOG.csv').open('w',newline='',encoding='utf-8-sig') as f:
    writer=csv.writer(f)
    writer.writerow(['ID','Priority','Milestone','Work item','Acceptance check','Origin','Depends on','Effort','Status'])
    writer.writerows([(*t,'Planned') for t in tasks])
print('Created master PDF and',len(tasks),'combined work items.')
