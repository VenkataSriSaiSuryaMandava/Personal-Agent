"use client";

import { useEffect, useState, useRef } from "react";
import { workspaceFetch } from "@/lib/session-client";
import {
  ArrowLeft,
  ArrowUp,
  CalendarDays,
  CheckCircle2,
  ChevronRight,
  FileText,
  Folder,
  Folders,
  LockKeyhole,
  Search,
  Sparkles,
  SquarePen,
} from "lucide-react";
import "./Notes.css";

type Exchange = { question:string; summary:string; ids:string[]; intent?:string};
type Note = {
  clarify:boolean;
  entities:string[];
  id: string;
  original: string;
  body: string;
  category: string;
  created: string;
  zone: string;
  pinned: number;
  archived: number;
  revision: number;
  event_revision: number | null;
  scheduled: string | null;
  clock:string;
  status: string | null;
  title: string | null;
};

const categories = ["Interviews", "Applications", "Rejections", "Personal", "Tasks", "General"];
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;

function localDay(value: Date) {
  return new Date(value.getTime() - value.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function eventDay(note: Note) {
  if (!note.scheduled) return "";
  return new Intl.DateTimeFormat("sv-SE", {timeZone:note.zone}).format(new Date(note.scheduled));
}

async function local<T>(body?: object): Promise<T> {
  const response = await workspaceFetch("/api/agent/workspaces/notes", body ? {
    method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body)
  } : {});
  if (!response.ok) throw new Error(response.status===409
    ? "The linked record changed. Reopen Notes before editing."
    : "Check the date and time zone, then retry.");
  return response.json();
}

async function records(body?: object) {
  return (await local<{notes:Note[]}>(body)).notes;
}

function readable(day: string) {
  return new Date(day+"T12:00:00").toLocaleDateString(undefined,{
    month:"short",day:"numeric",year:"numeric",weekday:"short"
  });
}

const tones:Record<string,string> = {
  Interviews:"#609e80", Applications:"#7096bc", Rejections:"#c67969",
  Tasks:"#cc9b45", Personal:"#9877be", General:"#859590"
};

export default function Notes() {
  const [notes,setNotes]=useState<Note[]>([]);
  const [tab,setTab]=useState<"Capture"|"Ask AI"|"Library">("Capture");
  const library=tab==="Library";
  const [captureDraft,setCaptureDraft]=useState("");
  const [questionDraft,setQuestionDraft]=useState("");
  const message=tab==="Capture" ? captureDraft : questionDraft;
  const setMessage=tab==="Capture" ? setCaptureDraft : setQuestionDraft;
  const [query,setQuery]=useState("");
  const [category,setCategory]=useState("");
  const [date,setDate]=useState("");
  const [archive,setArchive]=useState(false);
  const [busy,setBusy]=useState(false);
  const [status,setStatus]=useState("");
  const [thread,setThread] = useState<Exchange[]>([]);
  const [focus,setFocus] = useState("");
  const [assist,setAssist] = useState(false);
  const [suggestion,setSuggestion] = useState("");
  const scroll = useRef<HTMLDivElement>(null);
  const last = thread.at(-1);

  const [editing,setEditing]=useState("");
  useEffect(()=>{
    let current=true;
    const noteId = location.hash.slice(1);
    records().then(rows=>{
      if(!current) return;
      setNotes(rows);
      const source = rows.find(n=>n.id===noteId);
      if(source) {
        setArchive(!!source.archived);
        setTab("Library");
        setCategory(source.category);
        setFocus(source.id);
      }
    }).catch(()=>{if(current)setStatus("Unable to load notes. Reload to retry.")});
    return ()=>{current=false};
  },[]);
  useEffect(()=>{
    const list=scroll.current;
    if(!list) return;
    if(focus) document.getElementById(focus)?.scrollIntoView({block:"nearest"});
    else if(!library) list.scrollTop=list.scrollHeight;
  },[library,thread,focus,notes,editing]);

  const visible=notes.filter(n=>!!n.archived===archive);
  const events=visible.filter(n=>n.status==="planned" && eventDay(n)>=localDay(new Date()))
    .sort((a,b)=>eventDay(a).localeCompare(eventDay(b)));
  const results=library ? visible.filter(n=>(!category || n.category===category) &&
    (!date || n.created.startsWith(date)) && [n.title,n.body,n.original,n.category].join(" ").toLowerCase().includes(query.toLowerCase()))
    : tab==="Ask AI" && last ? last.ids.flatMap(id=>notes.filter(n=>n.id===id && !n.archived)) : [];
  const groups = Array.from(
    new Set(visible.map(note => note.category))
  ).sort((a, b) => a.localeCompare(b));

  const folderView =
    library && !category && !query.trim() && !date;

  const shown = folderView
    ? [...results]
        .sort((a, b) =>
          b.created.localeCompare(a.created)
        )
        .slice(0, 5)
    : results;

  const navItems = [
    { label: "Capture", Icon: SquarePen },
    { label: "Ask AI", Icon: Sparkles },
    { label: "Library", Icon: Folders },
  ] as const;

  async function send(text:string) {
    if(busy || !text.trim()) return;
    if (tab==="Capture") {
      await write(text.trim());
      return;
    }
    setBusy(true);
    try {
      const prompt=text.trim();
      const response=await local<Omit<Exchange,"question">>({text:prompt,zone,ask:true,assist});
      setThread([{question:prompt,...response}]);
      setFocus("");
      setMessage("");
      setStatus(assist && !response.intent ? "Answered locally." : "");
    } catch {setStatus("Search failed. Your message is still here.")}
    finally {setBusy(false)}
  }

  async function suggest(note:Note) {
    setBusy(true);
    try{
      const result=await local<{intent:string|null}>({text:note.body,zone,assist:true});
      const options:Record<string,string>={REJECTION:"Rejections",TASK:"Tasks",INTERVIEW:"Interviews"};
      const value=options[result.intent ?? ""];
      setSuggestion(value || "");
      setStatus(value ? "Suggestion ready. Review and save." : "No suggestion. Local editing is available.");
    }catch{setStatus("Use the local category field instead.")}
    finally{setBusy(false)}
  }

  async function write(text:string,n?:Note,changes:object={}) {
    setBusy(true);
    try {
      const rows=await records({text,zone:n?.zone ?? zone,...(n && {id:n.id,revision:n.revision,event_revision:n.event_revision,category:n.category,
        pinned:!!n.pinned,archived:!!n.archived,event:eventDay(n)||null,clock:n.clock}),...changes});
      setNotes(rows);
      setFocus("");
      setSuggestion("");
      setEditing("");
      if(!n) setCaptureDraft("");
      const saved=rows.find(r=>r.body===text);
      const duplicate=!n && notes.some(row=>row.id===saved?.id);

      setStatus(n ? "Library updated." :
        duplicate ? "Already saved today." :
        saved?.clarify ? "Saved successfully. Confirm event details in Library." :
        "Saved successfully");
    } catch (e) {setStatus(e instanceof Error ? e.message : "Could not save. Reload to check for changes.")}
    finally {setBusy(false)}
  }

  return <section
    className="notes-space native-memory"
    data-tab={tab}
    data-answer={Boolean(last)}
    aria-label="Personal memory"
  >
    <header className="memory-toolbar">
      <nav
        className="memory-segments"
        aria-label="Memory sections"
      >
        {navItems.map(({ label, Icon }) => (
          <button
            key={label}
            type="button"
            disabled={busy}
            aria-pressed={tab===label}
            onClick={()=>{
              setTab(label);
              setFocus("");
              setEditing("");
              setSuggestion("");
              setStatus("");
            }}
          >
            <Icon size={16} aria-hidden="true" />
            <span>{label}</span>
          </button>
        ))}
      </nav>
    </header>
    <div ref={scroll} className="notes-scroll">
    {library ? <>
      <div className="memory-library-controls">
        <div className="memory-search">
          <Search size={17} aria-hidden="true" />

          <input
            type="search"
            aria-label="Search all notes"
            placeholder="Search your memory"
            value={query}
            onChange={e=>{
              setQuery(e.target.value);
              setCategory("");
              setFocus("");
            }}
          />
        </div>

        <button
          type="button"
          className="memory-archive-button"
          aria-pressed={archive}
          onClick={()=>{
            setArchive(!archive);
            setCategory("");
            setFocus("");
            setEditing("");
          }}
        >
          {archive ? "Archived" : "Active"}
        </button>
      </div>

      <div className="memory-library-heading">
        <div>
          {(category || query || date) && (
            <button
              type="button"
              className="memory-back"
              onClick={()=>{
                setCategory("");
                setQuery("");
                setDate("");
                setFocus("");
                setEditing("");
              }}
            >
              <ArrowLeft size={15} aria-hidden="true" />
              All folders
            </button>
          )}

          <h2>
            {query
              ? "Search results"
              : category ||
                (archive ? "Archived folders" : "Folders")}
          </h2>
        </div>

        <label className="memory-date-filter">
          <CalendarDays size={15} aria-hidden="true" />
          <input
            type="date"
            aria-label="Filter by creation date"
            value={date}
            onChange={e=>{
              setDate(e.target.value);
              setFocus("");
            }}
          />
        </label>
      </div>

      {folderView && (
        <>
          <div className="note-groups memory-folders">
            {groups.map(name=>(
              <button
                type="button"
                key={name}
                className="memory-folder"
                onClick={()=>{
                  setCategory(name);
                  setFocus("");
                  setEditing("");
                  setSuggestion("");
                  scroll.current?.scrollTo({top:0});
                }}
              >
                <span
                  className="memory-folder-icon"
                  style={{
                    color: tones[name] || tones.General
                  }}
                >
                  <Folder
                    size={58}
                    fill="currentColor"
                    strokeWidth={1.1}
                    aria-hidden="true"
                  />
                </span>

                <strong>{name}</strong>

                <small>
                  {visible.filter(
                    n=>n.category===name
                  ).length} notes
                </small>
              </button>
            ))}
          </div>

          {!groups.length && (
            <div className="memory-empty">
              <Folders size={36} aria-hidden="true" />
              <h3>No folders yet</h3>
              <p>Saved notes appear here by category.</p>
              <button
                type="button"
                onClick={()=>setTab("Capture")}
              >
                Capture a note
              </button>
            </div>
          )}

          {!!events.length && (
            <details className="notes-agenda">
              <summary>
                Upcoming events · {events.length}
              </summary>

              {events.map(n=>(
                <button
                  type="button"
                  key={n.id}
                  onClick={()=>{
                    setQuery("");
                    setCategory(n.category);
                    setDate("");
                    setFocus(n.id);
                  }}
                >
                  <time>
                    {readable(eventDay(n))} {n.clock}
                  </time>
                  {n.title}
                </button>
              ))}
            </details>
          )}
        </>
      )}

      {!!shown.length && (
        <div className="memory-list-heading">
          <span>
            {folderView ? "Recently saved" : "Notes"}
          </span>

          <small>
            {folderView
              ? `${visible.length} total`
              : `${results.length} results`}
          </small>
        </div>
      )}

    </> : <>
      {tab==="Capture" ? (
        <div className="notes-welcome memory-welcome">
          <div className="memory-orb" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <h2>What’s on your mind?</h2>
          <p>Write it. Remember it.</p>
        </div>
      ) : last ? (
        <div className="memory-conversation">
          <div className="memory-conversation-toolbar">
            <button
              type="button"
              className="memory-back"
              disabled={busy}
              onClick={()=>{
                setThread([]);
                setStatus("");
                setFocus("");
              }}
            >
              <SquarePen size={15} aria-hidden="true" />
              New conversation
            </button>
          </div>

          <div className="notes-turn">
            <p>{last.question}</p>

            <div className="memory-answer">
              <Sparkles size={20} aria-hidden="true" />
              <div>{last.summary}</div>
            </div>
          </div>

          {!!results.length && (
            <div className="memory-list-heading">
              <span>Referenced memories</span>
              <small>{results.length}</small>
            </div>
          )}
        </div>
      ) : (
        <div className="notes-welcome memory-welcome">
          <div
            className="memory-ask-icon"
            aria-hidden="true"
          >
            <Sparkles size={34} />
          </div>

          <h2>How can I help?</h2>
          <p>Ask about your saved memories.</p>

          <div className="memory-suggestions">
            {[
              "What do I have coming up?",
              "What interviews have I saved?",
              "Summarize my recent notes.",
            ].map(prompt=>(
              <button
                type="button"
                key={prompt}
                disabled={busy}
                onClick={()=>setQuestionDraft(prompt)}
              >
                {prompt}
                <ChevronRight
                  size={14}
                  aria-hidden="true"
                />
              </button>
            ))}
          </div>
        </div>
      )}
    </>}
    {library && !folderView && !results.length && (
      <div className="memory-empty">
        <Search size={28} aria-hidden="true" />
        <h3>No matching notes</h3>
        <p>Try another search or date.</p>
      </div>
    )}
    {shown.map(n=><article key={n.id} id={n.id} data-match={focus===n.id}>
      <div className="note-meta"><b style={{borderColor:tones[n.category] || tones.General}}>{n.category}</b>
      <time dateTime={n.created}>{readable(n.created.slice(0,10))} · {n.zone}</time>
      {n.pinned ? "★" : ""}</div>
      {n.entities.length>0 && <small>{n.entities.join(" · ")}</small>}
      <details open={!library || focus===n.id || undefined}>
      <summary>
        <FileText
          size={17}
          aria-hidden="true"
          className="memory-note-icon"
          style={{
            color: tones[n.category] || tones.General
          }}
        />
        {n.title || n.category}
      </summary><p>{n.body}</p>{n.original!==n.body && <p>Original · {n.original}</p>}</details>
      {n.scheduled && <p className="note-event"><time>{readable(eventDay(n))} {n.clock}</time> · {n.status} · {n.title}</p>}
      {library && n.clarify && !n.scheduled &&
        <p className="note-clarify">Event details need confirmation. Select Edit to add a date and optional time.</p>}
      {library && (editing===n.id ? <form className="note-edit" onSubmit={e=>{
        e.preventDefault();
        const data=new FormData(e.currentTarget);
        void write(String(data.get("body")),n,{category:data.get("category"),event:data.get("event")||null,clock:data.get("event") ? data.get("clock") : ""});
      }}>
        <textarea name="body" defaultValue={n.body} required maxLength={8000}/>
        <input key={suggestion} name="category" list="note-categories" aria-label="Category" defaultValue={suggestion||n.category} required maxLength={60}/>
        <datalist id="note-categories">{categories.map(c=><option key={c} value={c}/>)}</datalist>
        {assist && <button type="button" disabled={busy} onClick={()=>suggest(n)}>Suggest category</button>}
        <label>Event date <input type="date" name="event" defaultValue={eventDay(n)}/></label>
        <label>Time · {n.zone} <input type="time" name="clock" defaultValue={n.clock}/></label>
        <button disabled={busy}>Save</button><button type="button" onClick={()=>{setEditing("");setFocus("");setSuggestion("")}}>Close</button>
      </form> : <footer>
        <button onClick={()=>{setEditing(n.id);setSuggestion("");setFocus(n.id)}}>Edit</button>
        <button disabled={busy} onClick={()=>write(n.body,n,{pinned:!n.pinned})}>{n.pinned?"Unpin":"Pin"}</button>
        <button disabled={busy} onClick={()=>write(n.body,n,{archived:!n.archived})}>{archive?"Restore":"Archive"}</button>
        {n.scheduled && <>
      <button disabled={busy} onClick={()=>{if(confirm("Remove the linked Calendar event and keep this note?")) void write(n.body,n,{event:null,clock:""})}}>Remove event</button>
      {n.status==="planned" &&
        <button disabled={busy}
          onClick={()=>{
            if(confirm("Cancel this Calendar event?"))
              void write(n.body,n,{event_status:"cancelled"})
          }}>
          Cancel event
        </button>}
      {n.status==="cancelled" &&
        <button disabled={busy}
          onClick={()=>void write(n.body,n,{
            event_status:"planned"
          })}>
          Restore event
        </button>}
      <button disabled={busy}
        onClick={()=>{
          if(confirm("Replace the linked Calendar title with a generated title?"))
            void write(n.body,n,{
              regenerate_title:true
            })
        }}>
        Regenerate title
      </button>
    </>}
        <button disabled={busy} onClick={()=>{if(confirm("Delete note and linked event?")) void write(n.body,n,{remove:true})}}>Delete</button>
      </footer>)}
    </article>)}
    </div>
    {status && (
      <div className="note-notice">
        {status.startsWith("Saved successfully") && (
          <CheckCircle2 size={18} aria-hidden="true" />
        )}
        <p role="status">{status}</p>
        <button
          type="button"
          aria-label="Dismiss notification"
          onClick={()=>setStatus("")}
        >×</button>
      </div>
    )}
    {!library && <div className="notes-bottom">
      <form className="note-composer" onSubmit={e=>{e.preventDefault();void send(message)}}>
        <textarea
          rows={3}
          aria-label={
            tab==="Capture" ? "Capture note" : "Ask AI"
          }
          placeholder={
            tab==="Capture"
              ? "Write anything…"
              : "Ask anything about your memory…"
          }
          maxLength={8000}
          value={message}
          disabled={busy}
          onChange={e=>setMessage(e.target.value)}
          onKeyDown={e=>{
            if(
              e.key==="Enter" &&
              (e.metaKey || e.ctrlKey) &&
              !e.nativeEvent.isComposing
            ){
              e.preventDefault();
              void send(message);
            }
          }}
        />

        <div className="memory-composer-actions">
          <small>
            {busy
              ? "Working…"
              : "⌘ / Ctrl + Enter"}
          </small>

          <button
            type="submit"
            className="memory-send"
            disabled={busy || !message.trim()}
            aria-label={
              tab==="Capture" ? "Save note" : "Send question"
            }
          >
            <ArrowUp size={21} aria-hidden="true" />
          </button>
        </div>
      </form>
      {tab==="Ask AI" && <label className="note-consent"><input type="checkbox" checked={assist} onChange={e=>setAssist(e.target.checked)}/>
        Use Gemini for fixed examples only · Note text stays local</label>}

      <div className="memory-privacy">
        <LockKeyhole size={12} aria-hidden="true" />
        Private memory · Owner workspace
      </div>
    </div>}
  </section>
}
