"""Render the saved reflection to a one-page PDF without adding student opinions."""
import re
import json
import hashlib
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Flowable
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[1]


class WritingLines(Flowable):
    """Printable space only; never generates or pre-fills student answers."""
    def __init__(self, count, width):
        Flowable.__init__(self)
        self.width=width; self.height=count*18+5; self.count=count

    def draw(self):
        self.canv.setStrokeColor(colors.HexColor('#CCD7DF'));self.canv.setLineWidth(.45)
        for n in range(self.count):
            y=self.height-18*(n+1)
            self.canv.line(0,y,self.width,y)


def build():
    text=(ROOT/'reports/reflection.md').read_text()
    approval_file=ROOT/'provenance/reflection_approval.json'
    approval=json.loads(approval_file.read_text()) if approval_file.exists() else {}
    approved=approval.get('status')=='approved'
    footer=None
    if approved:
        expected=approval['files_sha256']['reflection.md']
        if hashlib.sha256((ROOT/'reports/reflection.md').read_bytes()).hexdigest()!=expected:
            raise ValueError('Reflection text differs from the student-approved version; obtain a new review')
        body,separator,footer=text.rpartition('\n---\n\n')
        if not separator or footer.strip()!=approval['footer']:
            raise ValueError('Approved footer does not match the saved text')
        text=body;footer=footer.strip()
    # Keep labels/text; URLs are available in the linked Markdown source.
    text=re.sub(r'\[([^\]]+)\]\([^)]+\)',r'\1',text)
    styles={
        'title':ParagraphStyle('Title',fontName='Helvetica-Bold',fontSize=17,leading=21,textColor=colors.HexColor('#12263A'),spaceAfter=12),
        'heading':ParagraphStyle('Heading',fontName='Helvetica-Bold',fontSize=11,leading=14,textColor=colors.HexColor('#007F7A'),spaceBefore=10,spaceAfter=5),
        'body':ParagraphStyle('Body',fontName='Helvetica',fontSize=10.4,leading=14.1,textColor=colors.HexColor('#12263A'),spaceAfter=7),
        'note':ParagraphStyle('Note',fontName='Helvetica-Oblique',fontSize=9,leading=12,textColor=colors.HexColor('#536879'),spaceAfter=10),
        'source':ParagraphStyle('Source',fontName='Helvetica',fontSize=8,leading=10,textColor=colors.HexColor('#536879'),spaceBefore=7)}
    if approved:
        styles['body'].fontSize=approval['body_font_points']
        styles['body'].leading=approval['line_spacing_points']
    story=[]
    scaffold='[Student to complete.]' in text
    for block in text.strip().split('\n\n'):
        if block.strip()=='[Student to complete.]':
            story.append(WritingLines(6,A4[0]-96));continue
        if block.startswith('# '): kind='title';block=block[2:]
        elif block.startswith('## '):kind='heading';block=block[3:]
        elif block.startswith('*AI-assisted'):kind='note';block=block.strip('*')
        elif block.startswith('**Sources:**'):kind='source';block=block.replace('**','')
        else:kind='body'
        story.append(Paragraph(escape(block),styles[kind]))
    output=ROOT/'reports/reflection.pdf'
    doc=SimpleDocTemplate(str(output),pagesize=A4,leftMargin=48,rightMargin=48,topMargin=39,bottomMargin=37,
                          title='Reflection' if approved else 'Reflection — Rent the Runway',
                          author='Anna Barla' if approved else 'Student project — AI-assisted draft')
    pages=[]
    def page(canvas,document):
        pages.append(document.page);canvas.setFillColor(colors.HexColor('#536879'))
        if approved:
            canvas.setFont('Helvetica',9);canvas.drawCentredString(A4[0]/2,23,footer)
            return
        canvas.setFont('Helvetica',8)
        note='Incomplete writing scaffold | student answers blank' if scaffold else 'AI-assisted draft | student review pending'
        canvas.drawString(48,22,note+' | source: reports/reflection.md')
    doc.build(story,onFirstPage=page,onLaterPages=page)
    if pages!=[1]: raise ValueError('Reflection must render on exactly one page; do not silently shrink it')
    print('Rendered one-page reflection PDF from saved Markdown; no new student text.')


if __name__=='__main__':build()
