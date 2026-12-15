"""Cria documentos do Word, planilhas do Excel e apresentações do PowerPoint do zero, sem precisar do Office.
O conteúdo vem num texto simples (parecido com Markdown) que a IA escreve; ver o schema de criar_documento."""
import re

# cores do Jarvis
FUNDO, AZUL, CIANO, TEXTO = "03070D", "3D8BFF", "22D3EE", "E6EEF8"


def _linhas(conteudo):
    return [l.rstrip() for l in str(conteudo).replace("\r", "").split("\n")]


def _marcador(linha):
    """(nível, texto) de '- item' / '* item' / '1. item'; None se não for marcador. 2 espaços = 1 nível."""
    m = re.match(r"^(\s*)(?:[-*•]|\d+[.)])\s+(.*)$", linha)
    return (len(m.group(1).expandtabs(2)) // 2, m.group(2)) if m else None


def docx(conteudo, arq, titulo):
    from docx import Document
    doc = Document()
    doc.core_properties.title = titulo
    for l in _linhas(conteudo):
        m = re.match(r"^(#{1,4})\s+(.*)$", l)
        if m:
            doc.add_heading(m.group(2), len(m.group(1)) - 1 if len(m.group(1)) > 1 else 0)
        elif re.match(r"^\s*\d+[.)]\s", l):
            doc.add_paragraph(_marcador(l)[1], style="List Number")
        elif (b := _marcador(l)):
            doc.add_paragraph(b[1], style="List Bullet 2" if b[0] else "List Bullet")
        elif l.strip():
            doc.add_paragraph(l.strip())
    doc.save(arq)


def _celula(v):
    """Texto da IA -> número quando for número (1.234,56 / 1234.5 / R$ 10,00 / 15%), para somas funcionarem."""
    v = v.strip()
    if v.startswith("="):
        return v
    s = re.sub(r"^R\$\s*", "", v)
    pct = s.endswith("%")
    s = s.rstrip("%").strip()
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?|-?\d+,\d+", s):  # formato brasileiro
        s = s.replace(".", "").replace(",", ".")
    try:
        n = float(s)
    except ValueError:
        return v
    n = n / 100 if pct else n
    return int(n) if n.is_integer() and not pct and "." not in s else n  # "180,00" continua com centavos


def xlsx(conteudo, arq, titulo):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws, usada = wb.active, False
    ws.title = titulo[:31] or "Planilha"
    for l in _linhas(conteudo):
        m = re.match(r"^#{1,4}\s+(.*)$", l)
        if m:  # '## Nome' começa outra aba (a 1ª, se vazia, só ganha o nome)
            nome = re.sub(r"[\[\]:*?/\\]", "", m.group(1))[:31] or "Aba"
            ws = ws if not usada else wb.create_sheet()
            ws.title, usada = nome, False
            continue
        if not l.strip() or re.fullmatch(r"[\s|:\-]+", l):  # linha vazia ou separador de tabela Markdown |---|
            continue
        textos = l.strip().strip("|").split("|")
        ws.append([_celula(c) for c in textos])
        for c, txt in zip(ws[ws.max_row], textos):
            if isinstance(c.value, float):
                c.number_format = "0.00%" if txt.strip().endswith("%") else "#,##0.00"
        usada = True
    for ws in wb.worksheets:  # cabeçalho em destaque e largura das colunas pelo texto
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor=AZUL)
        ws.freeze_panes = "A2"
        for col in ws.columns:
            larg = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(larg + 2, 10), 60)
    wb.save(arq)


def pptx(conteudo, arq, titulo):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)  # 16:9
    slides = []  # [título, [(nível, texto)]]
    for l in _linhas(conteudo):
        m = re.match(r"^#{1,4}\s+(.*)$", l)
        if m:
            slides.append([m.group(1), []])
        elif l.strip():
            if not slides:
                slides.append([titulo, []])
            b = _marcador(l)
            slides[-1][1].append(b if b else (0, l.strip()))
    for nome, itens in slides or [[titulo, []]]:
        s = prs.slides.add_slide(prs.slide_layouts[1] if itens else prs.slide_layouts[0])
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = RGBColor.from_string(FUNDO)
        tit = s.shapes.title
        if itens:
            tit.left, tit.top, tit.width, tit.height = Inches(0.7), Inches(0.4), Inches(11.9), Inches(1.2)
        else:  # slide só com título: capa centralizada
            tit.left, tit.top, tit.width, tit.height = Inches(0.7), Inches(2.6), Inches(11.9), Inches(2.0)
        tit.text = nome
        for p in tit.text_frame.paragraphs:
            p.font.color.rgb, p.font.bold = RGBColor.from_string(CIANO), True
        corpo = [ph for ph in s.placeholders if ph.placeholder_format.idx == 1]
        if not corpo:
            continue
        corpo = corpo[0]
        if not itens:  # capa: o subtítulo vazio sai
            corpo._element.getparent().remove(corpo._element)
            continue
        corpo.left, corpo.top, corpo.width, corpo.height = Inches(0.7), Inches(1.8), Inches(11.9), Inches(5.2)
        tf = corpo.text_frame
        for i, (nivel, texto) in enumerate(itens):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text, p.level = texto, min(nivel, 4)
            p.font.color.rgb = RGBColor.from_string(TEXTO)
            p.font.size = Pt(24 if nivel == 0 else 20)
    prs.save(arq)


TIPOS = {"docx": docx, "xlsx": xlsx, "pptx": pptx}
