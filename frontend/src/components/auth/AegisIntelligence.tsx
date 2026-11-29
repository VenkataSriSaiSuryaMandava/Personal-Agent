"use client";

import {
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
  type CSSProperties,
} from "react";

import "./AegisIntelligence.css";
import { Moon, Sun, Sparkles, Check, Play, Pause } from "lucide-react";
import { useVisualMotion } from "@/lib/appearance-motion";
import { useBrowserAppearance, setBrowserAppearance } from "@/lib/browser-appearance";

const stories = [
  ["INTRODUCING", "Aegis", "Intelligence made personal", "One intelligent workspace. Designed around you.", "#477dff", "#a092eb"],
  ["EVERYDAY LIFE", "Make more", "of every day", "Organize your priorities and focus on what matters", "#719cda", "#a1b4e4"],
  ["CALENDAR", "Make time", "for what matters", "Keep your plans and important events in one place", "#4c9ce5", "#82bfdc"],
  ["AI ASSISTANT", "Big ideas.", "Beautifully simple.", "A personal space for thinking, writing and exploring", "#5869e9", "#b09beb"],
  ["CAREER INTELLIGENCE", "Your future", "in focus", "Discover opportunities and organize your career journey", "#3475cc", "#8395da"],
  ["CODING", "Great ideas.", "Better builds.", "A home for your projects and technical knowledge", "#458cb4", "#657ad6"],
  ["RESEARCH & BROWSER", "Stay curious.", "Go deeper.", "Explore information and keep useful findings organized", "#6966d6", "#a496e7"],
  ["EMAIL", "Thoughtfully", "connected", "Prepare correspondence and keep important messages organized", "#588dd5", "#92b9dc"],
  ["DOCUMENTS & MEMORY", "Everything important", "in its place", "Your documents and personal knowledge, beautifully organized", "#8178c7", "#a3b9dd"],
  ["PRIVACY & SECURITY", "Personal by design.", "Under your control.", "Your private workspace stays separate from Guest access", "#55718f", "#a6b7d4"],
  ["EVERYTHING COMES TOGETHER", "One agent.", "Your entire world.", "Everything you do, beautifully connected", "#526cf1", "#a8a0eb"],
] as const;
const durations = [8000,7000,7000,8000,8000,7000,7000,7000,7000,7000,9000];
const names = ["Tasks","Calendar","Assistant","Career","Email","Coding","Research","Memory","Browser","Documents"];
function Orb({symbol=false}: {symbol?:boolean}) {return <div className="launch-orb"><div className="launch-orb-skin"/>{symbol && <Sparkles size={38}/>}</div>}
function Rows({items}: {items:string[]}) {return <div className="launch-rows">{items.map((item,i)=><div key={item}><span className="launch-row-check">{i===0 && <Check size={13}/>}</span>{item}</div>)}</div>}
function Card({title,children,side="left"}: {title:string;children:ReactNode;side?:string}) {return <section className={`launch-glass launch-${side}`}><small>{title}</small>{children}</section>}
function Events({items}: {items:string[]}) {return <>{items.map(item=><div className="launch-event" key={item}>{item}</div>)}</>}
function Security() {return <div className="launch-security"><svg viewBox="0 0 100 115" aria-hidden="true"><defs><linearGradient id="launchShield"><stop stopColor="#64caff"/><stop offset="1" stopColor="#b8a6ef"/></linearGradient></defs><path className="launch-shield-outline" pathLength="1" d="M50 6Q26 23 9 25V58Q9 86 50 108Q91 86 91 58V25Q74 23 50 6Z" fill="#729aff15" stroke="url(#launchShield)" strokeWidth="3" strokeLinejoin="round"/><path className="launch-shield-check" pathLength="1" d="M31 56L44 69 72 40" fill="none" stroke="url(#launchShield)" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round"/></svg><div>{["Private Owner access","Isolated Guest workspace","Personal data protection","Permission enforcement","Security and audit controls"].map((label,i)=><div className="launch-security-row" key={label} style={{"--delay":`${.8+i*.95}s`} as CSSProperties}><svg viewBox="0 0 20 20" aria-hidden="true"><path pathLength="1" d="M4 10L8 14 16 6" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/></svg>{label}</div>)}</div></div>}
function Ecosystem({running}: {running:boolean}) {
  const root=useRef<HTMLDivElement>(null);
  const angle=useRef(0);
  useEffect(()=>{const el=root.current;if(!el)return;let frame=0;let last=performance.now();const draw=(now:number)=>{const dt=Math.min(100,now-last);last=now;if(running&&!document.hidden&&!el.closest("main")?.querySelector("dialog:modal"))angle.current+=dt*.00019;names.forEach((_,i)=>{const a=i*Math.PI*2/names.length+angle.current;const x=50+37*Math.cos(a),y=50+34*Math.sin(a);const node=el.querySelector<HTMLElement>(`[data-orbit="${i}"]`);if(node){node.style.left=`${x}%`;node.style.top=`${y}%`;node.style.transform=`translate(-50%,-50%) scale(${.94+.06*Math.sin(a)})`;}el.querySelectorAll(`[data-line="${i}"]`).forEach(path=>path.setAttribute("d",`M300 140 Q${(300+x*6)/2+10} ${(140+y*2.8)/2-9} ${x*6} ${y*2.8}`));});if(running)frame=requestAnimationFrame(draw);};draw(last);return()=>cancelAnimationFrame(frame);},[running]);
  return <div ref={root} className="launch-ecosystem"><svg viewBox="0 0 600 280" preserveAspectRatio="none" aria-hidden="true"><g fill="none" stroke="currentColor" opacity=".18"><ellipse cx="300" cy="140" rx="222" ry="95"/><ellipse cx="300" cy="140" rx="180" ry="70"/><ellipse cx="300" cy="140" rx="220" ry="55" transform="rotate(-17 300 140)"/></g>{names.map((name,i)=><g key={name} fill="none" stroke="currentColor"><path data-line={i} opacity=".35"/><path data-line={i} className="launch-signal" strokeWidth="1.5"/></g>)}</svg><Orb symbol/>{names.map((name,i)=><span className="launch-node" data-tone={i%6} data-orbit={i} key={name}>{name}</span>)}</div>;
}
function Product({chapter,running}: {chapter:number;running:boolean}) {
  if(chapter===10)return <Ecosystem running={running}/>;
  if(chapter===9)return <Security/>;
  switch(chapter){
    case 1:return <><Card title="TODAY’S TASKS"><strong>Your priorities</strong><Rows items={["Review your plans","Prepare an application","Work on your project"]}/></Card><Card side="right" title="DAILY PLANNER"><strong>A little more focus</strong><Events items={["Morning · Plan your day","Afternoon · Deep work","Evening · Review progress"]}/></Card></>;
    case 2:return <><Card title="YOUR CALENDAR"><strong>Your week</strong><div className="launch-week">{["M","T","W","T","F","S","S","23","24","25","26","27","28","29"].map((day,i)=><span key={i} data-selected={day==="28"}>{day}</span>)}</div><Events items={["Saturday · Your plans"]}/></Card><Card side="right" title="TODAY"><Events items={["9:00 · Focus time","11:30 · Project review","14:00 · Career planning"]}/></Card></>;
    case 3:return <Card side="center" title="AEGIS · ASSISTANT"><div className="launch-prompt">Help me organize my week</div><div className="launch-answer"><Sparkles size={28}/><div><strong>Let’s make your week more focused</strong><p>Start with your priorities, career goals and personal commitments.</p></div></div><div className="launch-pills">Daily priorities · Weekly plan · Ideas</div></Card>;
    case 4:return <><Card title="DISCOVER OPPORTUNITIES"><strong>Software Engineer</strong><p>Example opportunity · Engineering</p><Events items={["Job description","Resume review"]}/></Card><Card side="right" title="YOUR APPLICATIONS"><div className="launch-stages">{["Saved","Applied","Interview","Offer","Rejected","Withdrawn"].map(x=><span key={x}><i aria-hidden="true"/>{x}</span>)}</div></Card></>;
    case 5:return <><Card title="PROJECT WORKSPACE"><strong>Aegis</strong><pre>{"src/\n  components/\n  services/\n  app/\nREADME.md"}</pre></Card><Card side="right" title="DEVELOPMENT NOTES"><Rows items={["Frontend references","Backend services","Implementation notes"]}/></Card></>;
    case 6:return <><Card title="RESEARCH COLLECTION"><strong>Explore an idea</strong><Rows items={["Technical insights","Market research","Reference material"]}/></Card><Card side="right" title="SAVED WEB RESOURCES"><Events items={["Architecture guide","Research notes","Useful references"]}/></Card></>;
    case 7:return <><Card title="EMAIL WORKSPACE"><strong>Your drafts</strong><Rows items={["Application follow-up","Project update","Meeting response"]}/></Card><Card side="right" title="DRAFT MESSAGE"><strong>Following up</strong><p>Thank you for your time. I wanted to follow up regarding our conversation…</p><div className="launch-pills">Draft</div></Card></>;
    case 8:return <><Card title="RESUME LIBRARY"><div className="launch-paper"><strong>Master resume</strong><small>PROFESSIONAL EXPERIENCE</small>{Array.from({length:5},(_,i)=><i key={i}/>)}</div></Card><Card side="right" title="YOUR KNOWLEDGE"><Rows items={["Master resume","Application documents","Saved knowledge"]}/></Card></>;
    default:return null;
  }
}

export function AegisLaunchStory() {
  const [chapter, setChapter] = useState(0);
  const elapsed = useRef(0);
  const progress = useRef<HTMLDivElement>(null);
  const [paused, setPaused] = useState(false);
  const [visible, setVisible] = useState(true);
  const motion = useVisualMotion();
  const reduced = useSyncExternalStore(subscribeReduced, readReduced, () => true);
  useEffect(() => {
    const sync = () => setVisible(!document.hidden);
    sync(); document.addEventListener("visibilitychange", sync);
    return () => document.removeEventListener("visibilitychange", sync);
  }, []);
  useEffect(() => {
    if (!motion || reduced || paused || !visible) return;
    let frame = 0;
    let previous = performance.now();
    function tick(now: number) {
      const delta = Math.min(100, Math.max(0, now - previous));
      previous = now;
      const container = progress.current;
      const modal = container?.closest("main")?.querySelector("dialog:modal");
      if (!document.hidden && !modal) {
        elapsed.current += delta;
        const fill = container?.querySelector<HTMLElement>("button[aria-current] .film-progress-fill");
        if (fill) fill.style.transform = `scaleX(${Math.min(1, elapsed.current / durations[chapter])})`;
        if (elapsed.current >= durations[chapter]) {
          elapsed.current = 0;
          setChapter(value => (value + 1) % stories.length);
          return;
        }
      }
      frame = requestAnimationFrame(tick);
    }
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [chapter, motion, reduced, paused, visible]);
  const story = stories[chapter];
  const running = motion && !reduced && !paused && visible;
  useEffect(()=>{const main=progress.current?.closest("main");if(main){main.style.setProperty("--launch-light-one",stories[chapter][4]);main.style.setProperty("--launch-light-two",stories[chapter][5]);}},[chapter]);
  return <div className="aegis-film-story" data-film-running={running} data-film-static={!motion || reduced}>
    <div key={chapter} className={`aegis-film-scene film-scene-${chapter}`}>
      <div className="aegis-film-copy">
        <div className="aegis-film-kicker">{story[0]}</div>
        {chapter===0 ? <><h2 className="launch-brand">Aegis</h2><div className="launch-intro-orb"><Orb/></div><h3 className="launch-tagline">Intelligence.<br/><span>Made personal.</span></h3></> : <h2>{story[1]}<br/><span>{story[2]}</span></h2>}
        <p>{story[3]}</p>
      </div>
      {chapter!==0 && <div className="launch-visual" aria-label="Illustrative product presentation"><Product chapter={chapter} running={running}/></div>}
    </div>
    <div ref={progress} className="aegis-film-progress" aria-label="Presentation chapters">{stories.map((item,index) => <button type="button" key={item[0]} aria-label={`Chapter ${index+1}: ${item[0]}`} aria-current={index === chapter ? "step" : undefined} onClick={() => {
      elapsed.current = 0;
      const fill = progress.current?.querySelector<HTMLElement>("button[aria-current] .film-progress-fill");
      if (fill) fill.style.transform = "scaleX(0)";
      setChapter(index);
    }}><span key={`${chapter}-${index}`} className="film-progress-fill" data-complete={index < chapter}/></button>)}{motion && !reduced && <button type="button" className="film-pause" aria-label={paused ? "Resume presentation" : "Pause presentation"} onClick={() => setPaused(value => !value)}>{paused ? <Play size={13}/> : <Pause size={13}/>}</button>}</div>
  </div>;
}
function readReduced() { return window.matchMedia("(prefers-reduced-motion: reduce)").matches; }
function subscribeReduced(callback: () => void) { const media = window.matchMedia("(prefers-reduced-motion: reduce)"); media.addEventListener("change", callback); return () => media.removeEventListener("change", callback); }

export default function AegisIntelligence({
  children,
}: {
  children: ReactNode;
}) {
  const stage = useRef<HTMLElement>(null);

  const motion = useVisualMotion();

  const appearance = useBrowserAppearance() ?? "system";

  const systemDark = useSyncExternalStore(subscribeDark, readDark, () => true);
  const dark = appearance === "system" ? systemDark : appearance === "dark";

  useEffect(() => {
    const element = stage.current;

    if (!element) return;

    let visible = true;

    function sync() {
      if (!element) return;

      element.dataset.visibility =
        document.hidden || !visible
          ? "hidden"
          : "visible";
    }

    const observer = new IntersectionObserver(entries => {
      visible = entries[0]?.isIntersecting ?? false;
      sync();
    });

    observer.observe(element);

    document.addEventListener(
      "visibilitychange",
      sync,
    );

    sync();

    return () => {
      observer.disconnect();

      document.removeEventListener(
        "visibilitychange",
        sync,
      );
    };
  }, []);

  return (
    <main
      ref={stage}
      className="aegis-auth-screen aegis-cinematic aegis-intelligence"
      data-motion={motion ? "running" : "paused"}
      data-appearance={appearance}
    >
      <div className="aegis-launch-atmosphere" aria-hidden="true">
        <div className="launch-studio-light launch-studio-one"/><div className="launch-studio-light launch-studio-two"/>
        <div className="aegis-launch-vignette" />
      </div>

      {children}

      <div className="aegis-launch-controls">
        <button
          type="button"
          className="aegis-launch-appearance"
          aria-label="Toggle color theme"
          onClick={() => setBrowserAppearance(dark ? "light" : "dark")}
        >
          {dark ? <Sun size={19}/> : <Moon size={19}/>}
        </button>
      </div>
    </main>
  );
}

function readDark() { return window.matchMedia("(prefers-color-scheme: dark)").matches; }
function subscribeDark(callback: () => void) { const media = window.matchMedia("(prefers-color-scheme: dark)"); media.addEventListener("change", callback); return () => media.removeEventListener("change", callback); }
