// Each height shares the recorded traverse and the longest matching retreat.
// The packer checks every shorter trace and every common camera frame.
export function hydrate(sweep,c,samples,tail){
  const [axis,candidate]=c.tracks;
  const {mm,steps}=c.release;
  const band=sweep.bands[mm], item=band.variants[steps];
  if(samples){
    const common=new Map(axis.samples);
    const frames=tail??band.samples;
    candidate.samples=item.frames.map(index=>[index,frames[index]??common.get(index)]);
  }else{
    const prefix=atob(axis.poses).slice(0,sweep.prefix);
    const bytes=prefix+atob(tail??band.poses);
    candidate.poses=btoa(bytes.slice(0,item.bytes));
  }
}

export function variants(sweep,cases,hosted){
  const entries=new Map();
  if(!sweep)return entries;
  const base=cases.find(c=>c.seed===sweep.seed);
  const axis=base.tracks[0];
  for(const [height,band] of Object.entries(sweep.bands)){
    for(const [wait,item] of Object.entries(band.variants)){
      const release={mm:Number(height),steps:Number(wait)};
      const candidate={...item.track};
      const pair={
        seed:base.seed,initial:base.initial,grid:true,release,
        tracks:[axis,candidate],
        verdict:candidate.verification==='passed'?'improvement':'both_failed'
      };
      if(!hosted){
        hydrate(sweep,pair,false);
        hydrate(sweep,pair,true);
      }
      entries.set(height+'-'+wait,pair);
    }
  }
  return entries;
}

export function commandFor(c){
  const prefix='./robo compare stack --seeds '+c.seed;
  if(c.release){
    return prefix+' --release-mm '+c.release.mm+' --settle-steps '+c.release.steps+' --orbit --open';
  }
  const names=c.files?.map(file=>file?'examples/robo/stack-'+file+'.py.txt':null)||
    [c.tracks[0].mode==='custom'?'baseline.py':null,'candidate.py'];
  return prefix+(names[0]?' --baseline '+names[0]:'')+' --candidate '+names[1]+' --orbit --open';
}

export const recipeKey=c=>c.release?c.release.mm+'-'+c.release.steps:'';
export const stable=t=>t.details?.find(d=>d.name==='stable_stack')?.cycles;
export const cycles=t=>t.actions.at(-1)?.end??0;

export function createExperiment({$,t,entries,sweep,show,copy,results}){
  const dialog=$('tuning');
  let choice, metric='cycles';
  const grid=$('grid');
  const cells=new Map();
  const buttons=[...document.querySelectorAll('[data-metric]')];
  const item=c=>c.tracks[1];
  const title=c=>c.release.mm+' mm · '+c.release.steps+' '+t('stepUnit');
  const stats=c=>cycles(item(c))+' '+t('cycles')+' · '+stable(item(c))+' '+t('stable');
  const heights=Object.keys(sweep.bands);
  const steps=Object.keys(sweep.bands[heights[0]].variants);
  function display(pair){
    choice=pair;
    const side=item(pair);
    $('setting').textContent=title(pair);
    $('settingState').dataset.state=side.verification;
    $('settingState').textContent=t(side.verification);
    $('settingStats').textContent=stats(pair);
    $('tuneCopied').textContent='';
    $('tuneCommand').textContent=commandFor(pair);
    for(const button of buttons)button.setAttribute('aria-pressed',button.dataset.metric===metric);
    for(const [entry,b] of cells){
      const track=item(entry);
      b.setAttribute('aria-pressed',entry===pair);
      b.tabIndex=entry===pair?0:-1;
      b.title=title(entry)+' · '+t(track.verification)+' · '+stats(entry);
      b.setAttribute('aria-label',b.title);
      b.textContent=(track.verification==='passed'?'✓':'×')+(metric==='cycles'?cycles(track):stable(track));
    }
  }
  function cell(parent,tag,text){
    const node=document.createElement(tag);
    node.textContent=text;
    parent.append(node);
    return node;
  }
  function render(){
    grid.replaceChildren();
    cells.clear();
    const head=grid.createTHead().insertRow();
    const corner=cell(head,'th',t('wait'));
    corner.title=t('waitLabel');
    corner.scope='col';
    for(const mm of heights)cell(head,'th',mm).scope='col';
    const body=grid.createTBody();
    for(const step of steps){
      const row=body.insertRow();
      cell(row,'th',step).scope='row';
      for(const mm of heights){
        const pair=entries.get(mm+'-'+step);
        const button=cell(row.insertCell(),'button','');
        button.dataset.recipe=recipeKey(pair);
        button.dataset.state=item(pair).verification;
        button.onclick=()=>display(pair);
        cells.set(pair,button);
      }
    }
  }
  grid.onkeydown=event=>{
    const delta={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[event.key];
    if(!delta)return;
    event.preventDefault();
    const target=entries.get((choice.release.mm+delta[0])+'-'+(choice.release.steps+delta[1]));
    if(target){display(target);cells.get(target).focus()}
  };
  for(const button of buttons)button.onclick=()=>{metric=button.dataset.metric;display(choice)};
  $('fastest').onclick=()=>display(entries.get(sweep.selected.join('-')));
  $('tryRecipe').onclick=()=>{dialog.close();show(choice,false)};
  $('tuneCode').onclick=()=>{dialog.close();show(choice,true)};
  $('tuneCopy').onclick=async()=>{
    const target=choice;
    const ok=await copy(commandFor(target));
    if(target===choice)$('tuneCopied').textContent=t(ok?'copied':'failedCopy');
  };
  $('newScores').onclick=()=>{dialog.close();results()};
  $('tuneClose').onclick=()=>dialog.close();
  return current=>{
    render();
    display(current.grid?current:entries.get(sweep.selected.join('-')));
    dialog.showModal();
    dialog.scrollTop=0;
    cells.get(choice).focus({preventScroll:true});
  };
}
