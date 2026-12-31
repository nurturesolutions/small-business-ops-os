import React, {createContext, useContext, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {createLibrary, defineComponent, Renderer} from '@openuidev/react-lang';
import {z} from 'zod/v4';

const Navigate = createContext(() => {});
const Metric = defineComponent({name:'Metric',description:'A synthetic operational count',props:z.object({label:z.string(),value:z.number(),detail:z.string()}),component:({props})=><div className="ou-metric"><span>{props.label}</span><strong>{props.value}</strong><small>{props.detail}</small></div>});
const Note = defineComponent({name:'Note',description:'Administrative guidance; never clinical advice',props:z.object({text:z.string()}),component:({props})=><p className="ou-note">{props.text}</p>});
const Row = defineComponent({name:'Row',description:'Read-only synthetic queue entry',props:z.object({label:z.string(),detail:z.string(),status:z.string()}),component:({props})=><li className="ou-row"><div><strong>{props.label}</strong><small>{props.detail}</small></div><span className="badge neutral">{props.status}</span></li>});
const Queue = defineComponent({name:'Queue',description:'Read-only work queue',props:z.object({label:z.string(),rows:z.array(Row.ref)}),component:({props,renderNode})=><section className="ou-queue"><h3>{props.label}</h3><ul>{renderNode(props.rows)}</ul></section>});
const OpenPage = defineComponent({name:'OpenPage',description:'Navigate to an allowed staff page, no mutations',props:z.object({label:z.string(),destination:z.enum(['referrals','schedule','communications','audit'])}),component:({props})=>{const go=useContext(Navigate);return <button className="secondary small" type="button" onClick={()=>go(props.destination)}>{props.label} →</button>;}});
const Brief = defineComponent({name:'Brief',description:'Operational briefing assembled from typed components',props:z.object({title:z.string(),description:z.string(),items:z.array(z.union([Metric.ref,Note.ref,Queue.ref,OpenPage.ref]))}),component:({props,renderNode})=><section className="ou-brief"><h2>{props.title}</h2><p className="muted">{props.description}</p><div className="ou-grid">{renderNode(props.items)}</div></section>});
export const library=createLibrary({root:'Brief',components:[Brief,Metric,Note,Row,Queue,OpenPage]});
const literal=v=>JSON.stringify(v);
const call=(name,...args)=>`${name}(${args.map(literal).join(', ')})`;
const arr=expressions=>`[${expressions.join(', ')}]`;
const queue=(label,rows)=>`Queue(${literal(label)}, ${arr(rows.length?rows:[call('Row','Nothing to review','No matching loaded records','Clear')])})`;
export const prompts=[['review','Prioritize referral queue'],['schedule','Review mock schedule'],['handoff','Prepare staff handoff']];
export function programFor(intent,cases){
  // Only bounded, already-loaded synthetic records are interpreted here. No HTTP/LLM tools.
  const records=cases.slice(0,100),pending=records.filter(c=>c.status==='pending'),approved=records.filter(c=>c.status==='approved');
  const row=c=>call('Row',`Case #${c.id} · ${c.demo_patient}`,`${c.source==='voice'?'Voice':'Email'} · ${c.requested_slot}`,'Pending review');
  const assemble=(title,description,items)=>`root = Brief(${literal(title)}, ${literal(description)}, ${arr(items)})`;
  if(intent==='schedule')return assemble('Scheduling review','Review the two fixed mock slots before approving requests.',[
    call('Metric','Mock reservations',approved.length,'Loaded approved cases'),call('Metric','Pending requests',pending.length,'Requires staff decision'),
    queue('Mock appointment slots',['2030-01-15 09:00 UTC','2030-01-15 10:00 UTC'].map(slot=>call('Row',slot,`${pending.filter(c=>c.requested_slot===slot).length} pending requests`,approved.some(c=>c.requested_slot===slot)?'Reserved in loaded data':records.length>=100?'Unknown':'Unreserved'))),call('Note','No appointment is created by this briefing. The backend validates slot conflicts.'),call('OpenPage','Review schedule','schedule')]);
  if(intent==='handoff')return assemble('Staff handoff','Administrative handoff based on loaded synthetic cases.',[
    call('Metric','Voice referrals',records.filter(c=>c.source==='voice').length,'Loaded cases'),call('Metric','Email referrals',records.filter(c=>c.source==='email').length,'Loaded cases'),
    queue('Follow-up items',pending.slice(0,6).map(row)),call('Note','Confirm each request using the practice workflow. No messages are sent automatically.'),call('OpenPage','Review communications','communications'),call('OpenPage','Review audit','audit')]);
  return assemble('Referral priorities','Review pending requests in the order they appear in your loaded workspace.',[
    call('Metric','Needs approval',pending.length,'Loaded synthetic requests'),call('Metric','Mock booked',approved.length,'Loaded approved requests'),
    queue('Awaiting review',pending.slice(0,6).map(row)),call('Note','This is an administrative suggestion, not triage or medical guidance. A staff member must approve or reject every booking.'),call('OpenPage','Open referral board','referrals')]);
}
class RenderBoundary extends React.Component {
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true};}
  render(){return this.state.failed?<p role="alert" className="ou-note">The OpenUI renderer could not display this briefing. Use Referrals or Schedule to continue.</p>:this.props.children;}
}
function Copilot({cases,go}){
  const [intent,setIntent]=useState('review');const program=programFor(intent,cases);
  return <Navigate.Provider value={go}><div className="ou-shell"><div role="group" aria-label="Sample workflow questions" className="ou-prompts">{prompts.map(([id,title])=><button type="button" key={id} aria-pressed={intent===id} className={intent===id?'primary':'secondary'} onClick={()=>setIntent(id)}>{title}</button>)}</div><div aria-live="polite"><RenderBoundary key={intent}><Renderer library={library} response={program} isStreaming={false}/></RenderBoundary></div><details className="ou-source"><summary>Inspect the generated OpenUI Lang program</summary><pre>{program}</pre></details></div></Navigate.Provider>;
}
let root;
if(typeof window!=='undefined')window.NurtureOpenUI={render(container,cases,go){if(!root){root=createRoot(container);}root.render(<Copilot cases={cases} go={go}/>);},clear(){if(root){root.unmount();root=undefined;}}};
