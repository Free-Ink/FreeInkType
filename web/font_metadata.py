"""Small, static sfnt tables. The browser supplies all outlines and character mappings."""
from base64 import b64encode
from io import BytesIO
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont


def metadata(family, bold=False, han=False, italic=False):
    style = 'Bold' if bold else 'Italic' if italic else 'Regular'
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(['.notdef'])
    builder.setupCharacterMap({})
    builder.setupGlyf({'.notdef': TTGlyphPen(None).glyph()})
    builder.setupHorizontalMetrics({'.notdef': (1000, 0)})
    builder.setupHorizontalHeader(ascent=940, descent=-250)
    builder.setupNameTable(dict(familyName=family, styleName=style, fullName=f'{family} {style}',
                                psName=family.replace(' ', '') + '-' + style,
                                uniqueFontIdentifier=f'{family}-{style}-1',
                                version='Version 1.0', licenseDescription='SIL Open Font License 1.1'))
    builder.setupOS2(sTypoAscender=940, sTypoDescender=-250, usWinAscent=940, usWinDescent=250,
                     usWeightClass=700 if bold else 400, fsSelection=32 if bold else 1 if italic else 64,
                     ulUnicodeRange1=0 if han else 3, ulUnicodeRange2=0x080f0000 if han else 0)
    builder.setupPost(keepGlyphNames=False, italicAngle=-12 if italic else 0)
    builder.font['head'].macStyle = int(bold) + 2 * int(italic)
    builder.font['head'].created = builder.font['head'].modified = 3850000000
    buf = BytesIO()
    builder.save(buf)
    font = TTFont(buf, recalcTimestamp=False)
    return {tag: b64encode(font.getTableData(tag)).decode()
            for tag in ('head','hhea','OS/2','post','name','maxp')}
