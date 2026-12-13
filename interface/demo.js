import {PGlite} from './engine/index.js';
const db = new PGlite();
const view = document.querySelector('#view');
const status = document.querySelector('#status');
const money = value => new Intl.NumberFormat('en-GB',{style:'currency',currency:'GBP'}).format(Number(value)/100);
const areas = {'Canal Yard':['Main office','Meeting room'],'Northgate Court':['Entrance lobby','Communal stairs'],'Riverside Works':['Reception','First-floor corridor']};
const notes = {'Canal Yard':'','Northgate Court':'','Riverside Works':'Reception and corridor are ready for use.'};
const query = async (sql, values=[]) => (await db.query(sql,values)).rows;
const role = (tx,name) => tx.query("select set_config('app.principal',$1,true)",[name]);
let sites;
function section(title, content, action, fn){
  const phase = title.startsWith('Site handovers') ? 0 : title.startsWith('Client view') ? 1 : 2;
  document.querySelectorAll('aside li').forEach((item, index) => {
    item.className = index === phase ? 'current' : index < phase ? 'done' : '';
    if (index === phase) item.setAttribute('aria-current','step');
    else item.removeAttribute('aria-current');
  });
  view.replaceChildren();
  const box=document.createElement('section');
  const heading=document.createElement('h2');heading.textContent=title;const eyebrow=document.createElement('p');eyebrow.className='caption';
  eyebrow.textContent=['Supervisor workspace','Client workspace','Operations review'][phase];
  box.append(eyebrow,heading);
  if(phase===0){
    heading.textContent='Site handovers';
    const summary=document.createElement('div');summary.className='summary';
    summary.innerHTML='<strong>2 <small>/ 3</small></strong><span>sites signed off</span><div class="track" aria-hidden="true"><i></i><i></i><i></i></div>';
    box.append(summary);
  } else if(phase===1){heading.textContent='Invoice & evidence';}
  const guide = document.createElement('p');
  guide.className = 'task-guide';
  guide.textContent = phase === 0
    ? 'You’re the supervisor. Sign off Riverside Works to see how the client checks the invoice against the finished work.'
    : phase === 1 ? 'You’re viewing the client’s invoice. Open a site charge to see the work behind it, then continue to the weekly review.'
    : title.startsWith('Simulated') ? 'Review complete. Compare how many handovers were missing a readiness note before and after the simulated change.'
    : title.startsWith('Workflow') ? 'The new rule is ready. Run the following week to see the effect on three fictional handovers.'
    : 'You’re reviewing operations. Check what was missing and approve the proposed readiness-note rule to try it.';
  box.append(guide);
  for(const [label,detail] of content){
    if(phase === 1 && label !== 'Contract total'){
      const charge = document.createElement('details');
      const name = document.createElement('summary');
      const evidence = document.createElement('p');
      name.textContent = label;
      evidence.textContent = detail;
      charge.append(name, evidence); box.append(charge);
      continue;
    }
    const row=document.createElement('article'), name=document.createElement('b');
    name.textContent=label;
    const text=document.createElement('span');text.className='detail';row.append(name,text);
    if(phase===0){
      const [state,scope]=detail.split(' · ');
      text.textContent=scope;
      const chip=document.createElement('span');
      chip.className=state==='Signed off'?'chip signed':'chip ready';
      chip.textContent=state;row.append(chip);
    }else{text.textContent=detail;}
    if(label==='Contract total')row.className='total';
    box.append(row);
  }
  if(action){
    const button=document.createElement('button');button.textContent=action;
    button.onclick=async()=>{button.disabled=true;try{await fn();status.textContent=''}catch(error){console.error(error);status.textContent='This step could not finish. Reload to restart the demo.'}};
    box.append(button);
  }
  view.append(box);heading.tabIndex=-1;heading.focus({preventScroll:true});if(phase>0)heading.scrollIntoView({block:"start"});
}
async function publish(tx,site,note){
  await role(tx,'demo-supervisor');
  const scope=areas[site.name].map(name=>({name,complete:true}));
  await tx.query('select handover_save($1,0,$2::jsonb,$3)',[site.job,JSON.stringify(scope),note]);
  await tx.query('select * from handover_publish($1,1)',[site.job]);
}
async function invoice(){
  await db.transaction(async tx=>{
    await publish(tx,sites[2],notes[sites[2].name]);
    await tx.query('select draft_contract_invoice(id) from service_contract');
  });
  const [bill]=await query('select lines,total_pence from contract_invoice');
  const evidence=await db.transaction(async tx=>{
    await role(tx,'demo-buyer');
    const rows=[];
    for(const line of bill.lines){
      const {rows:[record]}=await tx.query('select r_areas,r_note from handover_read($1)',[line.work_order_id]);
      rows.push([line.name+' · '+money(line.total_pence),record.r_areas.map(a=>a.name).join(' · ')+(record.r_note?' — '+record.r_note:'')]);
    }return rows;
  });
  section('Client view · Invoice draft',[['Contract total',money(bill.total_pence)],...evidence],'Open weekly review',review);
}
async function review(){
  const [counts]=await query("select count(*) total,count(*) filter(where btrim(client_note)='') missing from handover_snapshot");
  section('Weekly review',[[counts.missing+' of '+counts.total+' handovers lacked a client note','Canal Yard and Northgate Court had completed areas but no readiness note.'],['Recommended change','Require a readiness note before the next handover can be published.']],'Approve note requirement',async()=>{
    await db.exec("create temp table next_week(site text primary key, note text not null check(length(btrim(note))>0))");
    let blocked = false;
    try { await db.query("insert into next_week values ($1,$2)", ['Practice site',' ']); }
    catch(error) { if(error.code !== '23514') throw error; blocked = true; }
    if(!blocked) throw Error('Empty note was accepted');
    section('Workflow change approved',[['Before','Supervisors could publish without a client note.'],['After','The database rejected a practice handover with a blank note. Each new handover now needs a readiness note.']],'Run simulated following week',async()=>{
      await db.transaction(async tx=>{for(const site of sites)await tx.query('insert into next_week values($1,$2)',[site.name,areas[site.name].join(' and ')+' ready for use.'])});
      const [follow]=await query("select count(*) total,count(*) filter(where btrim(note)='') missing from next_week");
      section('Simulated following week',[['Missing readiness notes',counts.missing+' of '+counts.total+' before · '+follow.missing+' of '+follow.total+' after'],['What changed','Each simulated handover now records what the client can use. These figures come from fictional records.']],'Restart demo',()=>location.reload());
    });
  });
}
try{
  const response=await fetch('contract.sql');if(!response.ok)throw Error('Schema unavailable');
  await db.exec(await response.text());
  sites=await query('select s.name,s.id,q.id revision,q.total_pence from site s join quote_revision q on q.id=s.current_revision_id order by s.name');
  await db.transaction(async tx=>{
    for(const [index,site] of sites.entries()){
      await role(tx,'demo-buyer');
      const {rows:[result]}=await tx.query('select * from accept_quote($1,$2,$3,$4)',[site.id,site.revision,site.total_pence,site.revision]);
      site.job=result.r_work_order_id;
      if(index<2)await publish(tx,site,notes[site.name]);
    }
  });
  status.textContent='';
  section('Site handovers · 2 of 3 signed off',sites.map((site,i)=>[site.name,i<2?'Signed off · '+areas[site.name].join(' and '):'Ready for sign-off · '+areas[site.name].join(' and ')]),'Sign off Riverside Works',invoice);
}catch(error){console.error(error);status.textContent='The demo could not open. Try reloading in a current browser.'}
