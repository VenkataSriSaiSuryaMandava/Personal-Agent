export type DocumentParagraph = { text: string; style: "Name" | "Section" | "Role" | "Bullet" | "Body" | "Space" };

const bulletMarker = /^[-*•▪◦‣–]\s+(.+)$/;
const dateRange = /\b(?:19|20)\d{2}\s*(?:[-–—]|to)\s*(?:(?:19|20)\d{2}|present|current)\b/i;
const sectionTitle = /^(?:professional summary|summary|profile|role-relevant skills|technical skills|core skills|skills|professional experience|work experience|experience|education|projects|selected projects|research|research experience|publications|certifications|awards|volunteer experience|languages):?$/i;

export function documentParagraphs(text: string): DocumentParagraph[] {
  const lines = text.replace(/\r\n?/g, "\n").trim().split("\n");
  const resume = !/^Dear\b/i.test(lines[0]) && lines.some(line => sectionTitle.test(line.trim()));
  return lines.map((line, index) => {
    const trimmed = line.trim();
    if (!trimmed) return { text: "", style: "Space" };
    const bullet = bulletMarker.exec(trimmed);
    if (bullet) return { text: "• " + bullet[1], style: "Bullet" };
    if (resume && sectionTitle.test(trimmed)) return { text: trimmed, style: "Section" };
    const next = lines[index + 1]?.trim() ?? "";
    const afterNext = lines[index + 2]?.trim() ?? "";
    if (resume && index > 0 && ((dateRange.test(trimmed) && bulletMarker.test(next)) ||
        (dateRange.test(next) && bulletMarker.test(afterNext)))) return { text: line, style: "Role" };
    return { text: line, style: resume && index === 0 ? "Name" : "Body" };
  });
}

export const documentStyles = `
  .application-paper { background: #fff; color: #21252a; font: 10.5pt/1.25 Arial, sans-serif; }
  .application-paper p { margin: 0 0 3pt; white-space: pre-wrap; overflow-wrap: break-word; orphans: 2; widows: 2; }
  .application-paper .Name { font-size: 17pt; font-weight: bold; margin-bottom: 6pt; break-after: avoid; }
  .application-paper .Section { font-size: 11pt; font-weight: bold; margin: 8pt 0 3pt; break-after: avoid; }
  .application-paper .Role { break-after: avoid; }\n  .application-paper .Bullet { padding-inline-start: 12pt; text-indent: -11pt; }
  .application-paper .Space { height: 5pt; margin: 0; }
`;
