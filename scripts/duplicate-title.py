"""Create the two title slides using each format's generated title layout."""

import copy
import html
import os
from pathlib import Path
import re
import tempfile
import zipfile
import xml.etree.ElementTree as ET

MARKER = "duplicate-title-placeholder"
SECOND_TITLE = "1001 raisons d’aimer Quarto"
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'


def set_color(run, color, transparent=False):
    properties = run.find(A + 'rPr')
    if properties is None:
        properties = ET.Element(A + 'rPr')
        run.insert(0, properties)
    for child in list(properties):
        if child.tag in (A + 'solidFill', A + 'gradFill', A + 'noFill'):
            properties.remove(child)
    fill = ET.SubElement(properties, A + 'solidFill')
    rgb = ET.SubElement(fill, A + 'srgbClr', {'val': color})
    if transparent:
        ET.SubElement(rgb, A + 'alpha', {'val': '0'})


def duplicate_reveal(path):
    document = path.read_text(encoding="utf-8")
    if MARKER not in document or 'id="duplicate-title"' not in document:
        return

    title = re.search(r'<section id="title-slide".*?</section>', document, re.S)
    placeholder = re.search(r'<section id="duplicate-title".*?</section>', document, re.S)
    if not title or not placeholder:
        raise RuntimeError(f"Could not locate both title slides in {path}")
    original = title.group()
    def title_spans(slide):
        return re.sub(
        r'(<h1 class="title">)(.*?)(</h1>)',
        lambda m: m[1] + '<span class="old-title">' + m[2] + '</span> '
        + '<span class="new-title">' + html.escape(SECOND_TITLE) + '</span>' + m[3],
        slide, count=1, flags=re.S,
        )

    first = title_spans(original)
    second = title_spans(original.replace('id="title-slide"', 'id="duplicate-title"', 1))
    document = document[:title.start()] + first + document[title.end():placeholder.start()] + second + document[placeholder.end():]

    # The theme styles the generated slide by ID. Repeat those exact rules for
    # the second ID so both slides still follow the selected reveal.js theme.
    styles = re.findall(r'<style\b[^>]*>(.*?)</style>', document, re.S)
    for href in re.findall(r'<link\b[^>]*href="([^"]+\.css(?:\?[^\"]*)?)"', document):
        css = path.parent / html.unescape(href.split('?', 1)[0])
        if css.is_file():
            styles.append(css.read_text(encoding="utf-8"))
    rules = []
    for stylesheet in styles:
        for selector, declarations in re.findall(r'([^{}]+)\{([^{}]*)\}', stylesheet):
            if '#title-slide' in selector:
                rules.append(selector.replace('#title-slide', '#duplicate-title') + '{' + declarations + '}')
    rules.append('#title-slide .title, #duplicate-title .title { display: grid; grid-template-columns: 36% 64%; align-items: baseline; font-size: 1.1em; white-space: nowrap; }')
    rules.append('#title-slide .new-title, #title-slide .subtitle { visibility: hidden; }')
    rules.append('#duplicate-title .old-title { color: #c00000; font-weight: bold; text-decoration: line-through; }')
    document = document.replace('</head>', '<style>\n' + '\n'.join(rules) + '\n</style>\n</head>', 1)
    path.write_text(document, encoding="utf-8")


def duplicate_pptx(path):
    with zipfile.ZipFile(path) as archive:
        members = {item.filename: (item, archive.read(item.filename)) for item in archive.infolist()}
    first = 'ppt/slides/slide1.xml'
    second = 'ppt/slides/slide2.xml'
    if second not in members or MARKER.encode() not in members[second][1]:
        return
    first_rels = 'ppt/slides/_rels/slide1.xml.rels'
    second_rels = 'ppt/slides/_rels/slide2.xml.rels'
    relationships = ET.fromstring(members[first_rels][1])
    # A notes page belongs to a single slide. Keep all other relationships,
    # especially the title layout and any images supplied by the template.
    for rel in list(relationships):
        if rel.get('Type', '').endswith('/notesSlide'):
            relationships.remove(rel)
    # The placeholder can carry presenter notes even though its visual content
    # is replaced by a copy of the first title slide.
    placeholder_relationships = ET.fromstring(members[second_rels][1])
    used_ids = {rel.get('Id') for rel in relationships}
    for rel in placeholder_relationships:
        if rel.get('Type', '').endswith('/notesSlide'):
            note_rel = copy.deepcopy(rel)
            number = 1
            while f'rId{number}' in used_ids:
                number += 1
            note_rel.set('Id', f'rId{number}')
            relationships.append(note_rel)
    first_slide = ET.fromstring(members[first][1])
    second_slide = copy.deepcopy(first_slide)

    # Keep the subtitle's space on slide 1, so the author stays in place.
    # Pandoc places subtitle and author in one placeholder, separated by breaks.
    for shape in first_slide.iter(P + 'sp'):
        placeholder = shape.find('./' + P + 'nvSpPr/' + P + 'nvPr/' + P + 'ph')
        if placeholder is None or placeholder.get('type') != 'subTitle':
            continue
        paragraph = shape.find('./' + P + 'txBody/' + A + 'p')
        if paragraph is None:
            continue
        for run in paragraph:
            if run.tag == A + 'br':
                break
            if run.tag == A + 'r':
                set_color(run, '000000', transparent=True)

    # Keep the template's title placeholder and formatting; add the new title
    # as a second run, so both pieces remain editable in PowerPoint.
    for slide, is_second in ((first_slide, False), (second_slide, True)):
      for shape in slide.iter(P + 'sp'):
        placeholder = shape.find('./' + P + 'nvSpPr/' + P + 'nvPr/' + P + 'ph')
        if placeholder is None or placeholder.get('type') not in ('ctrTitle', 'title'):
            continue
        paragraph = shape.find('./' + P + 'txBody/' + A + 'p')
        runs = paragraph.findall(A + 'r') if paragraph is not None else []
        if not runs:
            raise RuntimeError('The PowerPoint title placeholder has no text')
        new_run = copy.deepcopy(runs[-1])
        new_run.find(A + 't').text = '  ' + SECOND_TITLE
        new_run.find(A + 't').set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
        new_properties = new_run.find(A + 'rPr')
        if new_properties is None:
            new_properties = ET.Element(A + 'rPr')
            new_run.insert(0, new_properties)
        new_properties.set('sz', '2200')
        for run in runs:
            properties = run.find(A + 'rPr')
            if properties is None:
                properties = ET.Element(A + 'rPr')
                run.insert(0, properties)
            properties.set('b', '1')
            properties.set('sz', '2200')
            if is_second:
                properties.set('strike', 'sngStrike')
                set_color(run, 'C00000')
        if not is_second:
            set_color(new_run, '000000', transparent=True)
        paragraph.append(new_run)
        body = shape.find('./' + P + 'txBody/' + A + 'bodyPr')
        if body is not None:
            body.set('wrap', 'none')
            for child in list(body):
                if child.tag in (A + 'noAutofit', A + 'spAutoFit', A + 'normAutofit'):
                    body.remove(child)
            ET.SubElement(body, A + 'normAutofit')
        break
      else:
          raise RuntimeError('The PowerPoint title placeholder was not found')

    members[first] = (members[first][0], ET.tostring(first_slide, encoding='utf-8', xml_declaration=True))
    members[second] = (members[second][0], ET.tostring(second_slide, encoding='utf-8', xml_declaration=True))
    members[second_rels] = (members[second_rels][0], ET.tostring(relationships, encoding='utf-8', xml_declaration=True))
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix='.pptx', delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        with zipfile.ZipFile(temp_path, 'w') as archive:
            for info, data in members.values():
                archive.writestr(info, data)
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


for output in os.environ.get('QUARTO_PROJECT_OUTPUT_FILES', '').splitlines():
    path = Path(output)
    if not path.is_file():
        path = Path(os.environ.get('QUARTO_PROJECT_OUTPUT_DIR', '.')) / path
    if path.suffix == '.html' and path.is_file():
        duplicate_reveal(path)
    elif path.suffix == '.pptx' and path.is_file():
        duplicate_pptx(path)
