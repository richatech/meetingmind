import { useEffect, useState } from "react";

const API = "http://localhost:8000";

const badge = {
  processing: "bg-amber-100 text-amber-800 animate-pulse",
  done: "bg-emerald-100 text-emerald-800",
  failed: "bg-red-100 text-red-800",
};

export default function App() {
  const [meetings, setMeetings] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [uploading, setUploading] = useState(false);

  const load = () =>
    fetch(`${API}/meetings`).then((r) => r.json()).then(setMeetings);

  useEffect(() => { load(); }, []);

  // poll only while something is still processing
  useEffect(() => {
    if (!meetings.some((m) => m.status === "processing")) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [meetings]);

  async function handleUpload(e) {
    const file = e.target.files[0];
    if (!file) return;
    setUploading(true);
    const body = new FormData();
    body.append("file", file);
    body.append("title", file.name);
    const m = await fetch(`${API}/meetings`, { method: "POST", body }).then((r) => r.json());
    setUploading(false);
    setSelectedId(m.id);
    load();
  }

  const selected = meetings.find((m) => m.id === selectedId);

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800">
      <header className="flex items-center justify-between border-b bg-white px-6 py-4">
        <h1 className="text-xl font-semibold">MeetingMind</h1>
        <label className="cursor-pointer rounded-lg bg-indigo-600 px-4 py-2 text-sm text-white transition hover:bg-indigo-700">
          {uploading ? "Uploading…" : "Upload recording"}
          <input type="file" accept="audio/*,video/*" className="hidden" onChange={handleUpload} />
        </label>
      </header>

      {/* 1 column on phones, 3 columns from the md breakpoint up */}
      <main className="mx-auto grid max-w-6xl grid-cols-1 gap-6 p-6 md:grid-cols-3">
        <aside className="space-y-2 md:col-span-1">
          {meetings.length === 0 && <p className="text-sm text-slate-500">No meetings yet.</p>}
          {meetings.map((m) => (
            <button
              key={m.id}
              onClick={() => setSelectedId(m.id)}
              className={`flex w-full items-center justify-between rounded-lg border bg-white p-3 text-left transition hover:shadow ${
                m.id === selectedId ? "ring-2 ring-indigo-500" : ""
              }`}
            >
              <span className="truncate pr-2">{m.title}</span>
              <span className={`rounded-full px-2 py-0.5 text-xs ${badge[m.status]}`}>{m.status}</span>
            </button>
          ))}
        </aside>

        <section className="rounded-xl border bg-white p-6 md:col-span-2">
          {!selected && <p className="text-slate-500">Select or upload a meeting.</p>}
          {selected?.status === "failed" && <p className="text-red-600">{selected.error}</p>}
          {selected?.summary && (
            <div className="space-y-6">
              <Block title="Summary"><p>{selected.summary.summary}</p></Block>
              <Block title="Action items"><List items={selected.summary.action_items} /></Block>
              <Block title="Decisions"><List items={selected.summary.decisions} /></Block>
            </div>
          )}
          {selected?.transcript && (
            <details className="mt-6">
              <summary className="cursor-pointer text-sm font-medium text-slate-600">Transcript</summary>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{selected.transcript}</p>
            </details>
          )}
        </section>
      </main>
    </div>
  );
}

const Block = ({ title, children }) => (
  <div>
    <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h2>
    {children}
  </div>
);

const List = ({ items }) =>
  items.length === 0 ? <p className="text-slate-400">None</p> : (
    <ul className="list-disc space-y-1 pl-5">{items.map((i, n) => <li key={n}>{i}</li>)}</ul>
  );