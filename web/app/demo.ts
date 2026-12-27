// Stands in for the local service in the public demo. Everything is made up and stays in this tab.
import seed from "./demo-data.json";

type Item = Record<string, any>;
const now = () => new Date().toISOString();
const URL_ = "https://careers.example.com/apply";
const field = (id: string, label: string, type: string, required: boolean, options: string[] = []): Item =>
  ({ id, label, type, required, value: "", options: options.map((o) => ({ value: o, label: o })) });
const STEPS = () => [
  [field("name", "Name", "text", true), field("email", "Email", "email", true), field("phone", "Phone", "tel", false), field("resume", "Resume", "file", true)],
  [field("school", "School", "text", true), field("auth", "Are you authorized to work in Canada?", "select-one", true, ["", "Yes", "No"]), field("why", "Why this role?", "textarea", true)],
];

let n = 0;
const state: Item = {
  settings: seed.settings, facts: structuredClone(seed.facts), jobs: seed.jobs, applications: [], documents: [], events: [], usage: [], stopped: false,
  boards: [{ id: "b1", company: "Quillon Robotics", provider: "greenhouse" }, { id: "b2", company: "Tessera Maps", provider: "lever" }],
  mail: [{ id: "m1", subject: "Interview invitation: Data Engineering Intern", sender: "Harbourlight Energy <talent@example.com>", snippet: "We enjoyed your application and would like to arrange a 30-minute call.", category: "INTERVIEW" }],
};
const allowed = new Set<string>();
const portals: Record<string, { step: number; steps: Item[][] }> = {};
const log = (category: string) => { state.events.push({ id: ++n, at: now(), category }); };
["boards", "discovery_refresh", "sources", "facts"].forEach(log);

const get = (kind: string, id: string): Item => {
  const item = state[kind].find((x: Item) => x.id === id);
  if (!item) throw new Error("That record is gone. Reload the demo.");
  return item;
};
const only = (what: string) => { throw new Error(`${what} works only in the real app, on your own computer.`); };
const page = (app: Item) => ({ url: URL_, fields: structuredClone(portals[app.id].steps[portals[app.id].step]) });

function track(job: Item) {
  let app = state.applications.find((a: Item) => a.job_id === job.id);
  if (!app) { app = { id: `app-${job.id}`, job_id: job.id, state: job.match.qualified ? "QUALIFIED" : "PREPARING", pages: [] }; state.applications.unshift(app); log("application_created"); }
  return app;
}
function document_(job: Item, type: string) {
  const id = `${job.id}-${type}`;
  const old = state.documents.find((d: Item) => d.id === id);
  if (old) return old;
  const made = { id, job_id: job.id, type, approved: false, lines: (seed.documents as Record<string, string[]>)[id] };
  state.documents.unshift(made); log("documents");
  return made;
}

function act(app: Item, action: string, body?: Item) {
  const job = get("jobs", app.job_id);
  if (state.stopped) throw new Error("Computer control is stopped. Resume it first.");
  if (["SUBMITTED", "INTERVIEW", "CONFIRMED"].includes(app.state)) throw new Error("A submission has already started for this posting.");
  if (!allowed.has(job.company)) throw new Error("Authorize this employer and portal first.");
  if (action === "open") { portals[app.id] = { step: 0, steps: STEPS() }; app.pages = []; }
  const portal = portals[app.id];
  if (!portal) throw new Error("Open the portal first.");
  const fields = portal.steps[portal.step];
  if (action === "observe") return page(app);
  if (action === "submit") {
    if (app.state !== "APPROVED") throw new Error("Review and approve first.");
    app.state = "SUBMITTED"; log("submitted"); return app;
  }
  if (action === "approve") { app.state = "APPROVED"; log("application_approved"); return app; }
  const blank = fields.find((f) => f.required && !f.value);
  if (action === "review") {
    if (portal.step < portal.steps.length - 1) throw new Error("This form has another step. Choose Next step first.");
    if (blank) throw new Error(`“${blank.label}” is required.`);
    app.state = "REVIEW_REQUIRED"; app.snapshot = { ...page(app), pages: app.pages }; log("review_required"); return app;
  }
  app.state = "APPLYING"; app.snapshot = undefined;
  if (action === "autofill") for (const f of fields) { const fact = state.facts.find((x: Item) => x.verified && x.label.toLowerCase() === f.label.toLowerCase()); if (fact) f.value = fact.value; }
  if (action === "fill") for (const [id, value] of Object.entries(body?.values ?? {})) { const f = fields.find((x) => x.id === id); if (f) f.value = f.type === "file" && value ? [[get("documents", String(value)).type + ".pdf"]] : value; }
  if (action === "next") {
    if (blank) throw new Error(`“${blank.label}” is required.`);
    if (portal.step === portal.steps.length - 1) throw new Error("This is the last step. Review the application.");
    app.pages.push(page(app)); portal.step++;
  }
  log(`portal_${action}`);
  return { application: app, form: page(app) };
}

export const demoFile = (path: string) => path.includes("/preview") ? "/demo/portal.svg" : `/demo/${path.split("/")[2]}.pdf`;

export async function demo(path: string, method: string, body?: any): Promise<unknown> {
  const [, kind, id, verb, last] = path.split("/");
  const result = (() => {
    if (kind === "dashboard") return state;
    if (kind === "settings") return (state.settings = body);
    if (kind === "control") { state.stopped = id === "stop"; log(state.stopped ? "control_stopped" : "control_resumed"); return state; }
    if (kind === "discover") { log("discovery_refresh"); return state.boards.map((b: Item) => ({ company: b.company, count: state.jobs.filter((j: Item) => j.company === b.company).length })); }
    if (kind === "prepare-shortlist") {
      const fresh = state.jobs.filter((j: Item) => j.match.qualified && !state.applications.some((a: Item) => a.job_id === j.id));
      return fresh.map((j: Item) => { document_(j, "resume"); track(j); return { title: j.title }; });
    }
    if (kind === "jobs" && !id) return only("Importing a listing");
    if (kind === "jobs") {
      const job = get("jobs", id);
      if (verb === "application") return track(job);
      if (verb === "documents") return document_(job, last);
      if (method === "DELETE") allowed.delete(job.company); else allowed.add(job.company);
      log(method === "DELETE" ? "access_revoked" : "permissions"); return {};
    }
    if (kind === "documents") { get("documents", id).approved = true; log("document_approved"); return {}; }
    if (kind === "facts" && !id) { state.facts.unshift({ id: `fact-new-${++n}`, ...body, location: "Added by you", excerpt: body.value }); log("facts"); return {}; }
    if (kind === "facts") { Object.assign(get("facts", id), body); log("facts"); return {}; }
    if (kind === "mail") {
      const mail = get("mail", id), app = get("applications", last);
      mail.application_id = app.id; if (app.state === "SUBMITTED") app.state = mail.category; log("mail_linked"); return mail;
    }
    if (kind === "applications" && verb === "action") return act(get("applications", id), last, body);
    if (kind === "applications") return only("Local form help and desktop control");
    if (kind === "sources") return only("Reading documents");
    if (kind === "gmail") return only("Gmail");
    if (kind === "boards") return only("Adding job boards");
    return only("This");
  })();
  return structuredClone(result);
}
