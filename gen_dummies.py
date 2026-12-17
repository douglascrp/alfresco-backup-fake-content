#!/usr/bin/env python3
"""Generate the minimal (and valid) dummy files used in place of the original content.

Stdlib for PDF, OOXML, ODF, PNG, GIF, BMP and WAV. ffmpeg (optional, generation time only)
for JPEG, TIFF, MP3, MP4, OGG, WEBM. Results live in dummies/ and should be committed.
"""
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

OUT = Path(__file__).parent / "dummies"


def make_pdf() -> bytes:
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def _zip(path: Path, files: dict, first_stored: str = None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        if first_stored:
            z.writestr(zipfile.ZipInfo(first_stored), files.pop(first_stored), zipfile.ZIP_STORED)
        for name, data in files.items():
            z.writestr(name, data)


CT = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>{}</Types>'
RELS = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="{}"/></Relationships>'
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def make_docx(path):
    _zip(path, {
        "[Content_Types].xml": CT.format('<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'),
        "_rels/.rels": RELS.format("word/document.xml"),
        "word/document.xml": XML + '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p/></w:body></w:document>',
    })


def make_xlsx(path):
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    _zip(path, {
        "[Content_Types].xml": CT.format('<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'),
        "_rels/.rels": RELS.format("xl/workbook.xml"),
        "xl/workbook.xml": XML + f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": XML + f'<worksheet xmlns="{ns}"><sheetData/></worksheet>',
    })


def make_pptx(path):
    p = "http://schemas.openxmlformats.org/presentationml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ct = "application/vnd.openxmlformats-officedocument.presentationml"
    sld = f'<p:sld xmlns:p="{p}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld></p:sld>'
    _zip(path, {
        "[Content_Types].xml": CT.format(f'<Override PartName="/ppt/presentation.xml" ContentType="{ct}.presentation.main+xml"/><Override PartName="/ppt/slides/slide1.xml" ContentType="{ct}.slide+xml"/><Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="{ct}.slideLayout+xml"/><Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="{ct}.slideMaster+xml"/>'),
        "_rels/.rels": RELS.format("ppt/presentation.xml"),
        "ppt/presentation.xml": XML + f'<p:presentation xmlns:p="{p}" xmlns:r="{r}"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst><p:sldSz cx="9144000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": f'<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/slideMaster" Target="slideMasters/slideMaster1.xml"/><Relationship Id="rId2" Type="{rel}/slide" Target="slides/slide1.xml"/></Relationships>',
        "ppt/slides/slide1.xml": XML + sld,
        "ppt/slides/_rels/slide1.xml.rels": f'<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/></Relationships>',
        "ppt/slideLayouts/slideLayout1.xml": XML + f'<p:sldLayout xmlns:p="{p}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld></p:sldLayout>',
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": f'<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/slideMaster" Target="../slideMasters/slideMaster1.xml"/></Relationships>',
        "ppt/slideMasters/slideMaster1.xml": XML + f'<p:sldMaster xmlns:p="{p}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="{r}"><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": f'<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/></Relationships>',
    })


def make_odf(path, mime, body_xml):
    manifest = ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
                f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{mime}"/>'
                '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>')
    content = ('<?xml version="1.0" encoding="UTF-8"?>\n<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
               'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
               'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" office:version="1.2">'
               f'<office:body>{body_xml}</office:body></office:document-content>')
    _zip(path, {"mimetype": mime, "content.xml": content, "META-INF/manifest.xml": manifest}, first_stored="mimetype")


def _chunk(tag, data):
    c = struct.pack(">I", len(data)) + tag + data
    return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def make_png() -> bytes:
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\xff\xff")
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def make_gif() -> bytes:
    return (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00"
            b"!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")


def make_bmp() -> bytes:
    pix = b"\xff\xff\xff\x00"
    hdr = struct.pack("<2sIHHI", b"BM", 14 + 40 + len(pix), 0, 0, 54)
    dib = struct.pack("<IiiHHIIiiII", 40, 1, 1, 1, 24, 0, len(pix), 2835, 2835, 0, 0)
    return hdr + dib + pix


def make_dwg() -> bytes:
    """Stub DWG: AutoCAD R2000 (AC1015) magic + zero-filled header. Not openable in CAD tools, but
    identified as DWG by file/magic sniffing (enough for Alfresco/Tika)."""
    return b"AC1015" + b"\x00" * 6 + b"\x00\x00\x00\x00\x00\x01\x0f\x00" + b"\x00" * 98


def make_wav() -> bytes:
    data = b"\x00\x00" * 80
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16) + b"data" + struct.pack("<I", len(data)) + data)


def ffmpeg(args, out: Path):
    if not shutil.which("ffmpeg"):
        print(f"WARNING: ffmpeg missing, skipping {out.name}", file=sys.stderr)
        return
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args, str(out)], check=True)


def libreoffice_legacy():
    """Convert the minimal OOXML files into legacy .doc/.xls/.ppt (needs LibreOffice at generation time)."""
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        print("WARNING: LibreOffice missing, skipping .doc/.xls/.ppt", file=sys.stderr)
        return
    for src, fmt, ext in (("min.docx", "doc:MS Word 97", "doc"), ("min.xlsx", "xls:MS Excel 97", "xls"),
                          ("min.pptx", "ppt:MS PowerPoint 97", "ppt")):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([exe, f"-env:UserInstallation=file://{tmp}/profile", "--headless",
                            "--convert-to", fmt, "--outdir", tmp, str(OUT / src)],
                           check=True, capture_output=True)
            shutil.copyfile(Path(tmp) / f"min.{ext}", OUT / f"min.{ext}")


def main():
    OUT.mkdir(exist_ok=True)
    (OUT / "min.pdf").write_bytes(make_pdf())
    make_docx(OUT / "min.docx")
    make_xlsx(OUT / "min.xlsx")
    make_pptx(OUT / "min.pptx")
    make_odf(OUT / "min.odt", "application/vnd.oasis.opendocument.text", "<office:text><text:p/></office:text>")
    make_odf(OUT / "min.ods", "application/vnd.oasis.opendocument.spreadsheet",
             '<office:spreadsheet><table:table table:name="Sheet1"/></office:spreadsheet>')
    make_odf(OUT / "min.odp", "application/vnd.oasis.opendocument.presentation",
             '<office:presentation><draw:page draw:name="p1"/></office:presentation>')
    _zip(OUT / "min.zip", {"empty.txt": ""})
    (OUT / "min.png").write_bytes(make_png())
    (OUT / "min.gif").write_bytes(make_gif())
    (OUT / "min.bmp").write_bytes(make_bmp())
    (OUT / "min.dwg").write_bytes(make_dwg())
    (OUT / "min.wav").write_bytes(make_wav())
    img = ["-f", "lavfi", "-i", "color=c=white:s=16x16:d=1", "-frames:v", "1"]
    ffmpeg(img + ["-q:v", "31"], OUT / "min.jpg")
    ffmpeg(img, OUT / "min.tif")
    aud = ["-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t", "0.1"]
    ffmpeg(aud + ["-b:a", "8k"], OUT / "min.mp3")
    ffmpeg(aud, OUT / "min.ogg")
    vid = ["-f", "lavfi", "-i", "color=c=black:s=16x16:r=1:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart"]
    ffmpeg(vid, OUT / "min.mp4")
    ffmpeg(["-f", "lavfi", "-i", "color=c=black:s=16x16:r=1:d=1", "-c:v", "libvpx", "-b:v", "10k"], OUT / "min.webm")
    libreoffice_legacy()
    for f in sorted(OUT.iterdir()):
        print(f"{f.name:12} {f.stat().st_size:6} bytes")


if __name__ == "__main__":
    main()
