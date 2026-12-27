"use client";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { demo, demoFile } from "./demo";
import { Activity, BriefcaseBusiness, CircleStop, FileText, Inbox, ListChecks, Orbit, Settings2, UserRound } from "lucide-react";

type Fact = { id: string; label: string; value: string; verified: boolean; excerpt: string; location: string };
type Posting = { id: string; title: string; company: string; location: string; url: string; description: string; active: boolean; match: {score:number;points:Record<string,number>; skills:string[]; qualified:boolean; eligibility:string} };
type Field = { id:string; label:string; type:string; required:boolean; value:unknown; options:{value:string;label:string}[] };
type Portal = {url:string; fields:Field[]};
type Application = {id:string; job_id:string; state:string; snapshot?:Portal & {pages:Portal[]}};
type DocumentItem = {id:string; job_id:string; type:string; approved:boolean; lines:string[]};
type Settings = {locations:string[]; roles:string[]; season:string; min_score:number; refresh_hours:number; auto_refresh:boolean; gmail_label:string; local_ai_daily_limit:number};
type Dashboard = { facts:Fact[]; jobs:Posting[]; applications:Application[]; documents:DocumentItem[]; mail:{id:string;subject:string;sender:string;snippet:string;category:string;application_id?:string}[]; events:{id:number;at:string;category:string}[]; settings:Settings; stopped:boolean; usage:{id:string;provider:string;at:string;input:number|null;output:number|null}[]; boards:{id:string;company:string;provider:string}[] };
const tabs = [
  ["Command center", Activity], ["Opportunities", BriefcaseBusiness], ["Applications", ListChecks],
  ["Documents", FileText], ["Knowledge base", UserRound], ["Inbox", Inbox], ["Settings", Settings2]
] as const;
const prefix = "/api/v1";
const DEMO = process.env.NEXT_PUBLIC_ORBIT_DEMO === "1";
const file = (path:string) => DEMO ? demoFile(path) : prefix + path;

async function api<T>(path:string, method = "GET", body?:unknown):Promise<T> {
  if (DEMO) return await demo(path, method, body) as T;
  const request = await fetch(prefix + path, {method, ...(body instanceof FormData ? {body} : body === undefined ? {} :
    {body: JSON.stringify(body), headers: {"Content-Type":"application/json"}})});
  const data = await request.json();
  if (!request.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Orbit could not process this request.");
  return data;
}

function Form({submit,children,className=""}:{submit:(form:FormData)=>void;children:React.ReactNode;className?:string}) {
  return <form className={className} onSubmit={(event:FormEvent<HTMLFormElement>)=>{
    event.preventDefault(); submit(new FormData(event.currentTarget));
  }}>{children}</form>;
}
const str = (form:FormData, key:string) => String(form.get(key) ?? "").trim();
const display = (state:string) => state.toLowerCase().replaceAll("_"," ");
const answer = (value:unknown) => Array.isArray(value) ? value.map((entry)=>Array.isArray(entry) ? entry[0] : String(entry)).join(", ") : String(value ?? "");
const input = (label:string,name:string,props:React.InputHTMLAttributes<HTMLInputElement>={}) =>
  <label>{label}<input name={name} {...props}/></label>;

export default function Home() {
  const [data,setData] = useState<Dashboard>();
  const [tab,setTab] = useState<typeof tabs[number][0]>("Command center");
  const [selected,setSelected] = useState("");
  const [form,setForm] = useState<Portal>();
  const [preview,setPreview] = useState(false);
  const [frame,setFrame] = useState(0);
  const [notice,setNotice] = useState("");
  const [busy,setBusy] = useState(false);
  const [search,setSearch] = useState("");
  const [output,setOutput] = useState("");
  const [guidance,setGuidance] = useState("");
  const [suggestions,setSuggestions] = useState<{field_id:string;fact_id:string}[]>([]);
  const refresh = useCallback(async()=>setData(await api<Dashboard>("/dashboard")),[]);
  useEffect(()=>{
    let timer:ReturnType<typeof setInterval> | undefined;
    let cancelled=false;
    async function start() {
      const token = new URLSearchParams(location.hash.slice(1)).get("session");
      if(token) {
        history.replaceState(null,"",location.pathname);
        const response = await fetch("/session",{method:"POST",body:token});
        if(!response.ok) throw new Error("The launcher session expired. Restart Orbit to reconnect.");
      }
      if(cancelled) return;
      await refresh();
      if(!cancelled) timer=setInterval(()=>void refresh().catch(()=>{}),3500);
    }
    start().catch((error:Error)=>setNotice(error.message));
    return ()=>{cancelled=true;if(timer)clearInterval(timer);};
  },[refresh]);
  useEffect(()=>{
    if (!preview) return;
    const timer=setInterval(()=>setFrame(Date.now()),2200);
    return ()=>clearInterval(timer);
  },[preview]);

  const app = data?.applications.find(item=>item.id===selected);
  const job = data?.jobs.find(item=>item.id===app?.job_id);
  const perform = async (task:()=>Promise<unknown>, locking=true) => {
    setNotice("");
    if(locking) setBusy(true);
    try { await task(); await refresh(); }
    catch(error) { setNotice(error instanceof Error ? error.message : String(error)); await refresh().catch(()=>{}); }
    finally { if(locking) setBusy(false); }
  };
  const action = (name:string, body?:unknown) => void perform(async()=>{
    const result = await api<{form?:Portal;fields?:Field[];url?:string}>(`/applications/${selected}/action/${name}`,"POST",body);
    if(result.form) setForm(result.form);
    if(result.fields && result.url) setForm({fields:result.fields,url:result.url});
  });
  const start = (item:Posting)=>void perform(async()=>{
    const record=await api<Application>(`/jobs/${item.id}/application`,"POST");
    setSelected(record.id);setForm(undefined);setGuidance("");setSuggestions([]);setPreview(false);setTab("Applications");
  });
  const post = (path:string,body?:unknown)=>void perform(()=>api(path,"POST",body));

  return <div className="shell">
    <aside><div className="brand"><Orbit size={29}/> Orbit</div>
      <nav aria-label="Workspace">{tabs.map(([name,Icon])=><button key={name} aria-current={tab===name} onClick={()=>setTab(name)}><Icon size={17}/>{name}</button>)}</nav>
    </aside>
    <main>
      <header><div><h1>{tab}</h1><p className="muted">{tab==="Command center"?"Your internship search workspace":data?.settings.season || "Local workspace"}</p></div>
      <div className="row"><span className="badge">{data ? data.stopped ? "Control stopped" : DEMO ? "Demo data" : "Local service online" : "Connecting"}</span>
      <button className="btn stop" onClick={()=>void perform(async()=>{await api("/control/stop","POST");setPreview(false);setForm(undefined);},false)}><CircleStop size={16}/>Emergency stop</button></div></header>
      {DEMO && <p className="card legal">Demo with a made-up applicant, employers and portal. It runs in your browser, and nothing is sent anywhere. The real app runs on your own Windows computer: <a href="https://github.com/youssef061204/Orbit">code and setup</a>.</p>}
      {notice && <div className="notice" role="alert">{notice}</div>}
      {data?.stopped && <p><button className="btn" disabled={busy} onClick={()=>post("/control/resume")}>Resume computer control</button></p>}
      {!data && !notice && <p>Connecting to the Orbit service…</p>}
      {data && tab==="Command center" && <>
        <div className="grid">
          {[["Active opportunities",data.jobs.filter(j=>j.active).length],["Ready for review",data.applications.filter(a=>a.state==="REVIEW_REQUIRED").length],
            ["Tracked applications",data.applications.length],["Verified facts",data.facts.filter(f=>f.verified).length]].map(([label,num])=><div className="card" key={label}><div className="metric">{num}</div><span className="muted">{label}</span></div>)}
        </div>
        <section className="card"><h2>Local model usage</h2><p>{data.usage.length} completed requests · {data.usage.reduce((sum,entry)=>sum+(entry.input||0)+(entry.output||0),0).toLocaleString()} reported tokens</p></section>
        <div className="split"><section className="card"><div className="row between"><h2>Portal preview</h2>
          {selected&&form&&!data.stopped&&<button className="btn" onClick={()=>{setFrame(Date.now());setPreview(!preview);}}>{preview?"Hide preview":"Show preview"}</button>}</div>
          <div className="stage">{preview && selected && form && !data.stopped ? /* eslint-disable-next-line @next/next/no-img-element */
            <img key={selected} alt="Active application portal with form controls masked" src={file(`/applications/${selected}/preview?frame=${frame}`)} onError={()=>{setPreview(false);setNotice("Preview is unavailable for this portal state.");}}/>
            : <div><Activity size={30} style={{margin:"0 auto 10px"}}/><p>{job?.title || "No active application selected"}</p><small>{form ? new URL(form.url).hostname : "Open a portal from Applications to see its progress."}</small></div>}</div>
        </section><section className="card"><h2>Recent activity</h2>{data.events.slice(-10).reverse().map(event=><div className="line row between" key={event.id}><span>{display(event.category)}</span><small>{new Date(event.at).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})}</small></div>)}{!data.events.length&&<small>Import your profile or add a job board to begin.</small>}</section></div>
      </>}
      {data && tab==="Opportunities" && <>
        <div className="row between"><h2>Job feed</h2><button className="btn primary" disabled={busy} onClick={()=>void perform(async()=>{const result=await api<{company:string;count?:number;error?:string}[]>("/discover","POST");setOutput(result.map(r=>r.error?`${r.company}: ${r.error}`:`${r.company}: ${r.count} listings`).join("\n") || "Add a board in Settings first.");})}>Refresh boards</button></div>
        <p><button className="btn" disabled={busy} onClick={()=>void perform(async()=>{const result=await api<{title:string}[]>("/prepare-shortlist","POST");setOutput(result.length ? result.map(item=>item.title).join("\n") : "No new matches with enough verified résumé facts.");})}>Prepare top matches offline</button></p>
        {output&&<pre className="card">{output}</pre>}
        <label>Search listings<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Company, title, or location"/></label>
        {data.jobs.filter(j=>`${j.title} ${j.company} ${j.location}`.toLowerCase().includes(search.toLowerCase())).map(item=>
          <article className="card" key={item.id}><div className="row between"><div><h3>{item.title}</h3><small>{item.company} · {item.location || "Location unspecified"}</small></div>
            <span className="badge">{item.active ? `${item.match.score}/100 match`:"Expired"}</span></div>
            <details><summary>Match explanation and description</summary><p>{Object.entries(item.match.points).map(([k,v])=>`${k} ${v}`).join(" · ")}</p><p>{item.match.eligibility}</p><p>{item.description.slice(0,6000)}</p></details>
            <div className="row"><a href={item.url} target="_blank" rel="noreferrer">View original</a><button disabled={busy||!item.active} className="btn" onClick={()=>start(item)}>Track application</button></div>
          </article>)}
        <details className="card" open={!data.jobs.length}><summary>Import a listing manually</summary>
        <Form submit={f=>post("/jobs",{title:str(f,"title"),company:str(f,"company"),location:str(f,"location"),url:str(f,"url"),description:str(f,"description")})}>
          <div className="grid">{input("Role title","title",{required:true})}{input("Employer","company",{required:true})}{input("Location","location")}{input("Application URL","url",{required:true,type:"url"})}</div>
          <label>Description<textarea name="description"/></label><button className="btn" disabled={busy}>Import listing</button></Form></details>
      </>}
      {data && tab==="Applications" && <div className="split"><section>
        {data.applications.map(a=>{const listing=data.jobs.find(j=>j.id===a.job_id);return <button className="card row between" style={{width:"100%",textAlign:"left"}} key={a.id} aria-pressed={a.id===selected}
          onClick={()=>{setSelected(a.id);setForm(undefined);setGuidance("");setSuggestions([]);setPreview(false);}}><div><h3>{listing?.title || "Application"}</h3><small>{listing?.company}</small></div><span className="badge">{display(a.state)}</span></button>;})}
        {!data.applications.length&&<p className="card muted">Track a job from Opportunities to start an application.</p>}
      </section><section>
        {job&&app&&<><div className="card"><h2>{job.title}</h2><p className="muted">{job.company} · {job.location}</p>
          <p className="legal">Authorizing this employer and portal allows Orbit to enter answers and upload documents. The portal may save drafts automatically. Final submission requires separate approval.</p>
          <div className="row"><button className="btn" disabled={busy} onClick={()=>post(`/jobs/${job.id}/authorize`)}>Authorize employer and portal</button>
          <button className="btn" disabled={busy||data.stopped} onClick={()=>action("open")}>Open portal</button>
          <button className="btn" disabled={busy} onClick={()=>void perform(()=>api(`/jobs/${job.id}/authorize`,"DELETE"))}>Revoke access</button></div></div>
          <div className="card"><h2>Application documents</h2><div className="row">{["resume","cover"].map(type=><button key={type} className="btn" disabled={busy} onClick={()=>post(`/jobs/${job.id}/documents/${type}`)}>{type==="resume"?"Generate résumé":"Generate cover letter"}</button>)}</div>
          {data.documents.filter(d=>d.job_id===job.id).map(d=><div key={d.id} className="row between line"><a href={file(`/documents/${d.id}/pdf`)} target="_blank">{d.type==="resume"?"Résumé PDF":"Cover letter PDF"}</a><button className="btn" disabled={busy||d.approved} onClick={()=>post(`/documents/${d.id}/approve`)}>{d.approved?"Approved":"Approve PDF"}</button></div>)}</div>
          {form&&app.state==="APPLYING"&&<div className="card"><h2>Detected fields</h2><div className="row"><button className="btn" disabled={busy} onClick={()=>action("observe")}>Refresh fields</button><button className="btn" disabled={busy} onClick={()=>action("autofill")}>Fill verified matches</button></div>
            <details><summary>Windows desktop controls</summary><p className="legal">Focus the dedicated Chromium portal before using its keyboard controls. The global shortcut Ctrl+Alt+F12 stops control.</p><div className="row">{["up","down"].map(dir=><button key={dir} className="btn" disabled={busy||data.stopped} onClick={()=>{setNotice("Focus the Orbit Chromium portal within 3 seconds.");window.setTimeout(()=>post(`/applications/${selected}/desktop-scroll/${dir}`),3000);}}>Scroll {dir}</button>)}</div></details>
            <details><summary>Local form assistance</summary><Form submit={f=>void perform(async()=>{
              const mode=str(f,"mode"); const result=await api<{text?:string;suggestions?:{field_id:string;fact_id:string}[]}>(`/applications/${selected}/assist/${mode}`,"POST",{model:str(f,"model")});
              setGuidance(result.text||(!result.suggestions?.length?"No matching suggestions.":""));setSuggestions(result.suggestions||[]);
            })}><label>Task<select name="mode"><option value="fields">Suggest matches from verified field labels</option><option value="screen">Describe or read the masked preview</option></select></label>
            {input("Local Ollama model (leave blank for installed Tesseract OCR on screen tasks)","model")}<button className="btn" disabled={busy}>Get local assistance</button></Form>
            {guidance&&<pre>{guidance}</pre>}
            {suggestions.map(s=>{const field=form.fields.find(f=>f.id===s.field_id); const fact=data.facts.find(f=>f.id===s.fact_id&&f.verified);return field&&fact?<div className="line row between" key={s.field_id+s.fact_id}><span>{field.label} · {fact.value}</span><button className="btn" disabled={busy} onClick={()=>action("fill",{values:{[field.id]:fact.value}})}>Use verified answer</button></div>:null;})}</details>
            {form.fields.map(f=><Form key={f.id+answer(f.value)} className="line" submit={values=>action("fill",{values:{[f.id]:str(values,"value")}})}>
              <label>{f.label||"Unlabelled field"}{f.required?" *":""}
              {f.type==="file"?<select name="value" required><option value="">Choose an approved PDF</option>{data.documents.filter(d=>d.approved&&d.job_id===job.id).map(d=><option value={d.id} key={d.id}>{d.type} · {d.id.slice(0,8)}</option>)}</select>
              :f.options.length?<select name="value" defaultValue={answer(f.value)}>{f.options.map((o,i)=><option key={i} value={o.value}>{o.label}</option>)}</select>
              :<input name="value" defaultValue={answer(f.value)} placeholder={["radio","checkbox"].includes(f.type)?"true or false":""}/>}</label>
              {f.type==="file"&&<small>{answer(f.value)||"No file selected"}</small>}<button disabled={busy} className="btn">Set answer</button>
            </Form>)}
            <div className="row" style={{marginTop:12}}><button disabled={busy} className="btn" onClick={()=>action("next")}>Next step</button><button disabled={busy} className="btn primary" onClick={()=>action("review")}>Review application</button></div></div>}
          {app.snapshot&&<div className="card"><h2>Submission review</h2><small>{app.snapshot.url}</small>
            {[...app.snapshot.pages,app.snapshot].map((page,i)=><details key={i} open><summary>Page {i+1}</summary>{page.fields.map(f=><div className="line" key={f.id}><small>{f.label}</small>{answer(f.value)||"Blank"}</div>)}</details>)}
            {app.state==="REVIEW_REQUIRED"&&<button className="btn primary" disabled={busy} onClick={()=>action("approve")}>Approve this exact application</button>}
            {app.state==="APPROVED"&&<button className="btn primary" disabled={busy} onClick={()=>action("submit")}>Submit approved application</button>}
            {app.state==="SUBMISSION_UNKNOWN"&&<p>Check the portal or employer email before taking further action.</p>}</div>}</>}
      </section></div>}
      {data && tab==="Documents" && data.documents.map(doc=><section className="card" key={doc.id}><div className="row between"><h2>{doc.type==="resume"?"Résumé":"Cover letter"}</h2><a href={file(`/documents/${doc.id}/pdf`)} target="_blank">Open PDF</a></div>
        <div className="grid"><div><h3>Verified profile statements</h3>{data.facts.filter(f=>f.verified).map(f=><p key={f.id}>{f.label} · {f.value}</p>)}</div><div><h3>Prepared version</h3>{doc.lines.map((line,i)=><p key={i}>{line}</p>)}</div></div></section>)}
      {data && tab==="Documents" && !data.documents.length&&<p className="card muted">Generate a document from an application.</p>}
      {data && tab==="Knowledge base" && <><div className="grid"><section className="card"><h2>Import experience</h2><Form submit={f=>post("/sources",f)}><label>Résumé, transcript, or project notes<input type="file" name="file" accept=".pdf,.docx,.txt,.md,.csv" required/></label><button className="btn" disabled={busy}>Import for verification</button></Form></section>
        <section className="card"><h2>Add a verified answer</h2><Form submit={f=>post("/facts",{label:str(f,"label"),value:str(f,"value"),verified:true})}>{input("Field label","label",{required:true})}{input("Answer","value",{required:true})}<button className="btn" disabled={busy}>Save verified answer</button></Form></section></div>
        <section className="card"><h2>Profile facts</h2><div className="facts">{data.facts.map(f=><Form key={f.id+f.verified} className="line" submit={v=>void perform(()=>api(`/facts/${f.id}`,"PUT",{label:str(v,"label"),value:str(v,"value"),verified:true}))}><div className="grid">{input("Label","label",{defaultValue:f.label,required:true})}{input("Statement","value",{defaultValue:f.value,required:true})}</div><div className="row between"><small>{f.location} · {f.excerpt}</small><button className="btn" disabled={busy}>{f.verified?"Save verified edit":"Verify and save"}</button></div></Form>)}</div></section></>}
      {data && tab==="Inbox" && <><section className="card"><h2>Recruitment mail</h2><p className="legal">Gmail grants mailbox read access. Orbit fetches message metadata and snippets under your dedicated recruitment label.</p>
        <Form submit={f=>void perform(async()=>{const file=f.get("client");if(file instanceof File)await api("/gmail/connect","POST",JSON.parse(await file.text()));})}>
        <label>Google desktop OAuth client JSON<input name="client" type="file" accept=".json" required/></label><div className="row"><button className="btn" disabled={busy}>Connect Gmail read access</button>
        <button className="btn" type="button" disabled={busy} onClick={e=>{const f=e.currentTarget.form;if(f)void perform(async()=>{const file=new FormData(f).get("client");if(file instanceof File&&file.size)await api("/gmail/connect-send","POST",JSON.parse(await file.text()));else throw new Error("Select your desktop OAuth client JSON first.");});}}>Connect Gmail send access</button>
        <button className="btn" type="button" disabled={busy} onClick={()=>post("/gmail/sync")}>Sync {data.settings.gmail_label}</button>
        <button className="btn" type="button" disabled={busy} onClick={()=>void perform(()=>api("/gmail","DELETE"))}>Disconnect read access</button><button className="btn" type="button" disabled={busy} onClick={()=>void perform(()=>api("/gmail/send","DELETE"))}>Disconnect send access</button></div></Form></section>
        {data.mail.map(mail=><article className="card" key={mail.id}><span className="badge">{display(mail.category)}</span><h3>{mail.subject}</h3><small>{mail.sender}</small><p>{mail.snippet}</p><Form submit={f=>post(`/mail/${mail.id}/link/${str(f,"application")}`)}><label>Link to application<select name="application" defaultValue={mail.application_id||""} required><option value="">Select application</option>{data.applications.map(a=><option key={a.id} value={a.id}>{data.jobs.find(j=>j.id===a.job_id)?.title || a.id}</option>)}</select></label><button className="btn" disabled={busy}>Link and apply outcome</button></Form>
          {["INTERVIEW","INFORMATION_REQUEST","RECRUITER_MESSAGE"].includes(mail.category)&&<details><summary>Suggested reply</summary><Form submit={f=>{
            const reply={recipient:str(f,"recipient"),subject:str(f,"subject"),body:str(f,"body")};
            if(window.confirm(`Send this exact message via Gmail?\n\nTo ${reply.recipient}\nSubject ${reply.subject}\n\n${reply.body}`))post("/gmail/send",reply);
          }}>{input("Recipient email","recipient",{type:"email",required:true})}{input("Subject","subject",{required:true,defaultValue:`Re: ${mail.subject}`})}<label>Reply draft<textarea name="body" required defaultValue={"Hello,\n\nThank you for reaching out. I appreciate the update and will follow up with the requested details.\n\nBest regards"}/></label><button className="btn" disabled={busy}>Review and send reply</button></Form></details>}</article>)}</>}
      {data && tab==="Settings" && <div className="grid">
        <section className="card"><h2>Search preferences</h2><Form submit={f=>void perform(()=>api("/settings","PUT",{
          locations:str(f,"locations").split(",").map(s=>s.trim()).filter(Boolean),roles:str(f,"roles").split(",").map(s=>s.trim()).filter(Boolean),season:str(f,"season"),
          min_score:Number(str(f,"min_score")),refresh_hours:Number(str(f,"refresh_hours")),auto_refresh:f.has("auto_refresh"),gmail_label:str(f,"gmail_label"),local_ai_daily_limit:Number(str(f,"local_ai_daily_limit"))}))}>
          {input("Target term","season",{defaultValue:data.settings.season})}{input("Locations, comma separated","locations",{defaultValue:data.settings.locations.join(", ")})}
          {input("Role keywords, comma separated","roles",{defaultValue:data.settings.roles.join(", ")})}
          {input("Minimum score","min_score",{type:"number",min:0,max:100,defaultValue:data.settings.min_score})}
          {input("Refresh interval in hours","refresh_hours",{type:"number",min:1,max:168,defaultValue:data.settings.refresh_hours})}
          <label className="row"><input type="checkbox" name="auto_refresh" defaultChecked={data.settings.auto_refresh}/>Refresh while Orbit is running</label>
          {input("Daily local AI request limit","local_ai_daily_limit",{type:"number",min:0,max:200,defaultValue:data.settings.local_ai_daily_limit})}{input("Gmail recruitment label","gmail_label",{defaultValue:data.settings.gmail_label,required:true})}<button className="btn" disabled={busy}>Save preferences</button></Form></section>
        <section className="card"><h2>Job boards</h2><p><button className="btn" disabled={busy} onClick={()=>post("/boards/starter")}>Add starter boards</button></p><Form submit={f=>post("/boards",{company:str(f,"company"),provider:str(f,"provider"),slug:str(f,"slug")})}>
          {input("Employer","company",{required:true})}<label>Platform<select name="provider"><option value="greenhouse">Greenhouse</option><option value="lever">Lever</option><option value="ashby">Ashby</option></select></label>
          {input("Public board identifier","slug",{required:true})}<button className="btn" disabled={busy}>Add board</button></Form>
          {data.boards.map(board=><div className="line" key={board.id}>{board.company} · {board.provider}</div>)}</section>
        <section className="card"><h2>Provider diagnostics</h2><Form submit={f=>void perform(async()=>setOutput(JSON.stringify(await api("/providers/check","POST",{
          kind:str(f,"kind"),base_url:str(f,"base_url"),model:str(f,"model")||null}),null,2)))}>
          <label>Provider<select name="kind"><option value="ollama">Ollama</option><option value="compatible">OpenAI-compatible</option></select></label>
          {input("Base URL","base_url",{defaultValue:"http://127.0.0.1:11434",type:"url",required:true})}{input("Model for optional inference test","model")}<button className="btn" disabled={busy}>Check provider</button></Form>
          {output&&<pre>{output}</pre>}</section></div>}
    </main>
  </div>;
}
