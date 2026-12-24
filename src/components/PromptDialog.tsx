import { useRef, useState } from "react";
import { Copy, Download } from "lucide-react";
import { Modal } from "./Controls";
import { useWorkspace } from "../app/workspace";
import { buildPrompt } from "../domain/prompt";

export function PromptDialog({ close }: { close: () => void }) {
  const { resume, query, data, current, rows, sample } = useWorkspace();
  const content = buildPrompt(
    resume.name,
    query,
    data.asOf,
    current.length,
    rows,
    sample,
  );
  const textarea = useRef<HTMLTextAreaElement>(null);
  const [message, set] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(content);
      set("Copied");
    } catch {
      textarea.current?.select();
      set("Text selected. Use Ctrl+C or Cmd+C to copy.");
    }
  }
  return (
    <Modal label="Gap analysis prompt" close={close}>
      <h2>Gap analysis prompt</h2>
      <p>
        {sample ? "Sample counts" : "Counts"} reflect your current job filters
        and resume. Use this prompt with your preferred model.
      </p>
      <textarea
        ref={textarea}
        readOnly
        value={content}
        aria-label="Gap analysis prompt"
      />
      <div className="actions">
        <a
          className="btn"
          download="ascend-gap-prompt.txt"
          href={"data:text/plain;charset=utf-8," + encodeURIComponent(content)}
        >
          <Download />
          Download
        </a>
        <button className="btn primary" onClick={copy}>
          <Copy />
          Copy prompt
        </button>
      </div>
      <p role="status">{message}</p>
    </Modal>
  );
}
