"""Makes small PDF files without a library, so that a test controls each letter."""
import zlib


def pdf(pages, title=None, compress=True, encrypt=False, count=None):
    """Each page is a list of (size, text) lines. Text "~" at a line end is the mark that PDF programs give for a split word."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for lines in pages:
        body, y = b"", 780
        for size, text in lines:
            y -= size * 1.5
            shown = text.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            body += b"BT /F1 %d Tf 50 %d Td (%s) Tj ET\n" % (size, y, shown)
        body += b"BT /F1 40 Tf 0 1 -1 0 30 200 Tm (SIDEWAYS STAMP) Tj ET\n" if lines and lines[0][0] == 20 else b""
        data = zlib.compress(body) if compress else body
        objects.append(b"<< /Length %d %s>>\nstream\n%s\nendstream" % (len(data), b"/Filter /FlateDecode " if compress else b"", data))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % len(objects))
        kids.append(len(objects))
    refs = b" ".join(b"%d 0 R" % k for k in kids) * 1
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (count or len(kids), refs)
    trailer = b""
    if title is not None:
        objects.append(b"<< /Title (%s) /Author (Ann Writer) >>" % title.encode())
        trailer += b" /Info %d 0 R" % len(objects)
    if encrypt:
        objects.append(b"<< /Filter /Standard /V 1 /R 2 /P -44 /O <" + b"11" * 32 + b"> /U <" + b"22" * 32 + b"> >>")
        trailer += b" /Encrypt %d 0 R /ID [<00> <00>]" % len(objects)
    out, places = b"%PDF-1.4\n", []
    for number, data in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, data)
    table = b"".join(b"%010d 00000 n \n" % p for p in places)
    return out + b"xref\n0 %d\n0000000000 65535 f \n%strailer\n<< /Size %d /Root 1 0 R%s >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, table, len(objects) + 1, trailer, len(out))


TEXT = "The client waits five seconds for network activity and then stops."
PAPER = [[(20, "A Study of Waiting"), (20, "in Networks"), (10, "Ann Writer"), (10, TEXT)], [(10, "We found that 41% of clients never stop."), (10, "# not a heading"), (10, "```"), (10, "A <script>alert(1)</script> in text")],
         [], [(10, "The transformer model is attention-based."), (10, "This trans-"), (10, "former is attention-"), (10, "based and English-"), (10, "to be safe.")]]
