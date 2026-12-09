"""Export the existing E1 display SVG; normalize its Ground-only THR label only.

All data marks, interval endpoints, positions, scales and method order are
preserved in the editable SVG. No experiment, analysis or resampling is run.
"""
from pathlib import Path
import subprocess
import tempfile
import gi
import cairo
import xml.etree.ElementTree as ET

gi.require_version('Rsvg', '2.0')
from gi.repository import Rsvg

root = Path(__file__).resolve().parents[1]
svg = root / 'figures/Figure9_E1_ICAPS_Refined.svg'
text = svg.read_text()
svg.write_text(text.replace('>Ground-only-THR<', '>Ground-only THR<'))
x, y, width, height = map(float, ET.parse(svg).getroot().attrib['viewBox'].split())
handle = Rsvg.Handle.new_from_file(str(svg))
pdf = svg.with_suffix('.pdf')
with tempfile.TemporaryDirectory() as temp:
    intermediate = Path(temp) / 'display.pdf'
    surface = cairo.PDFSurface(str(intermediate), width, height)
    viewport = Rsvg.Rectangle()
    viewport.x, viewport.y, viewport.width, viewport.height = 0, 0, width, height
    assert handle.render_document(cairo.Context(surface), viewport)
    surface.finish()
    subprocess.run(['gs', '-q', '-dBATCH', '-dNOPAUSE', '-sDEVICE=pdfwrite',
                    '-dNoOutputFonts', '-sOutputFile=' + str(pdf), str(intermediate)], check=True)
print('E1 display exported from its unchanged data/geometry SVG.')
