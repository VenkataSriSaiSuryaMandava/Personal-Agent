import { documentParagraphs } from "./application-layout";

// Minimal standards-based OOXML document export.
// Runs entirely in the browser. No network requests.

const encoder = new TextEncoder();

function xml(value: string) {
  return Array.from(value)
    .filter(character => {
      const n = character.codePointAt(0) ?? 0;

      return (
        n === 9 || n === 10 || n === 13 ||
        (n >= 32 && n <= 0xd7ff) ||
        (n >= 0xe000 && n <= 0xfffd) ||
        (n >= 0x10000 && n <= 0x10ffff)
      );
    })
    .join("")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function crc32(bytes: Uint8Array) {
  let crc = 0xffffffff;

  for (const byte of bytes) {
    crc ^= byte;

    for (let bit = 0; bit < 8; bit++) {
      crc =
        (crc >>> 1) ^
        ((crc & 1) ? 0xedb88320 : 0);
    }
  }

  return (crc ^ 0xffffffff) >>> 0;
}

function archive(files: Record<string, string>) {
  const parts: Uint8Array<ArrayBuffer>[] = [];
  const directory: Uint8Array<ArrayBuffer>[] = [];

  let offset = 0;
  let directorySize = 0;

  const entries = Object.entries(files);

  for (const [path, content] of entries) {
    const name = encoder.encode(path);
    const data = encoder.encode(content);
    const checksum = crc32(data);

    const local = new Uint8Array(30 + name.length);
    const header = new DataView(local.buffer);

    header.setUint32(0, 0x04034b50, true);
    header.setUint16(4, 20, true);
    header.setUint16(6, 0x0800, true);
    header.setUint16(12, 33, true);
    header.setUint32(14, checksum, true);
    header.setUint32(18, data.length, true);
    header.setUint32(22, data.length, true);
    header.setUint16(26, name.length, true);

    local.set(name, 30);

    const central = new Uint8Array(46 + name.length);
    const index = new DataView(central.buffer);

    index.setUint32(0, 0x02014b50, true);
    index.setUint16(4, 20, true);
    index.setUint16(6, 20, true);
    index.setUint16(8, 0x0800, true);
    index.setUint16(14, 33, true);
    index.setUint32(16, checksum, true);
    index.setUint32(20, data.length, true);
    index.setUint32(24, data.length, true);
    index.setUint16(28, name.length, true);
    index.setUint32(42, offset, true);

    central.set(name, 46);

    parts.push(local, data);
    directory.push(central);

    offset += local.length + data.length;
    directorySize += central.length;
  }

  const end = new Uint8Array(22);
  const trailer = new DataView(end.buffer);

  trailer.setUint32(0, 0x06054b50, true);
  trailer.setUint16(8, entries.length, true);
  trailer.setUint16(10, entries.length, true);
  trailer.setUint32(12, directorySize, true);
  trailer.setUint32(16, offset, true);

  return new Blob(
    [...parts, ...directory, end],
    {
      type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    },
  );
}

export function createApplicationDocx(content: string) {
  if (!content.trim()) {
    throw new Error("Document content is empty.");
  }

  if (content.length > 100000) {
    throw new Error("Document exceeds export limits.");
  }

  const paragraphs = documentParagraphs(content)
    .map(({ text, style }) => {
      const runs = text.split("\t").map(part =>
        `<w:t xml:space="preserve">${xml(part)}</w:t>`
      ).join("<w:tab/>");
      return `<w:p><w:pPr><w:pStyle w:val="${style}"/></w:pPr><w:r>${runs}</w:r></w:p>`;
    })
    .join("");

  return archive({
    "[Content_Types].xml": `<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>`,

    "_rels/.rels": `<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>`,

    "word/_rels/document.xml.rels": `<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>`,

    "word/styles.xml": `<?xml version="1.0" encoding="UTF-8"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults>
<w:rPrDefault><w:rPr>
<w:rFonts w:ascii="Arial" w:hAnsi="Arial"/>
<w:sz w:val="21"/>
<w:szCs w:val="21"/>
</w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr>
<w:spacing w:after="60" w:line="300" w:lineRule="auto"/>
</w:pPr></w:pPrDefault>
</w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Body"><w:name w:val="Body"/></w:style>
<w:style w:type="paragraph" w:styleId="Name"><w:name w:val="Candidate name"/><w:pPr><w:keepNext/><w:spacing w:after="120"/></w:pPr><w:rPr><w:b/><w:sz w:val="34"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Section"><w:name w:val="Resume section"/><w:pPr><w:keepNext/><w:spacing w:before="160" w:after="60"/></w:pPr><w:rPr><w:b/><w:sz w:val="22"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Role"><w:name w:val="Experience header"/><w:pPr><w:keepNext/></w:pPr></w:style>\n<w:style w:type="paragraph" w:styleId="Bullet"><w:name w:val="Resume accomplishment"/><w:pPr><w:ind w:left="240" w:hanging="220"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Space"><w:name w:val="Paragraph spacer"/><w:pPr><w:spacing w:after="0" w:line="100" w:lineRule="exact"/></w:pPr></w:style>
</w:styles>`,

    "word/document.xml": `<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body>
${paragraphs}
<w:sectPr>
<w:pgSz w:w="12240" w:h="15840"/>
<w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080" w:header="720" w:footer="720" w:gutter="0"/>
</w:sectPr>
</w:body>
</w:document>`,
  });
}

export function downloadApplicationDocx(
  title: string,
  content: string,
) {
  const documentBlob = createApplicationDocx(content);

  const filename =
    title.trim()
      .replace(/[^a-zA-Z0-9._-]+/g, "-")
      .replace(/^[.-]+|[.-]+$/g, "")
      .slice(0, 100) || "application-document";

  const url = URL.createObjectURL(documentBlob);
  const link = document.createElement("a");

  link.href = url;
  link.download = filename + ".docx";

  document.body.appendChild(link);

  try {
    link.click();
  } finally {
    link.remove();

    window.setTimeout(
      () => URL.revokeObjectURL(url),
      1000,
    );
  }
}
