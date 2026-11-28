import re

PDF_CSS = """
@page { size: A4; margin: 2cm; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 11pt; color: #1a1a1a; line-height: 1.5; }
h1 { font-size: 20pt; margin: 0 0 12pt; }
h2 { font-size: 15pt; margin: 16pt 0 8pt; }
h3 { font-size: 12.5pt; margin: 14pt 0 6pt; }
p, li { margin: 0 0 6pt; }
code { font-family: Courier, monospace; background: #f3f3f3; }
pre { font-family: Courier, monospace; background: #f5f5f5; padding: 8pt; }
table { border-collapse: collapse; }
th, td { border: 1px solid #ccc; padding: 4pt 8pt; }
"""
SUPPORTED_EXTENSIONS = {"docx", "pdf", "md", "markdown", "txt", "text", "json", "csv", "log"}

INLINE = re.compile(
    r"(\*\*(?P<b>.+?)\*\*|__(?P<b2>.+?)__|\*(?P<i>.+?)\*|_(?P<i2>.+?)_|`(?P<c>.+?)`)"
)

HEADING = re.compile(r"^#{1,}\s+(.+?)\s*#*\s*$", re.M)
