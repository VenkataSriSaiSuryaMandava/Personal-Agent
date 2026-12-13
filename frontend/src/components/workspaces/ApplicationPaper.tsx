import { documentParagraphs, documentStyles } from "@/lib/application-layout";

export default function ApplicationPaper({ content }: { content: string }) {
  return <div className="application-paper career-paper-preview">
    <style>{documentStyles}</style>
    {documentParagraphs(content).map((line, index) =>
      <p key={index} className={line.style}>{line.text}</p>)}
  </div>;
}
