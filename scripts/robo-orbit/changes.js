import {diffArrays} from 'diff';

// Keep a decimal literal together so a 6 mm change stands out inside a long call.
function highlightEdits(rows){
  const tokens=line=>line.match(/\d+(?:\.\d+)?|[a-zA-Z_]\w*|\s+|./gu)||[];
  let removed=[],added=[];
  function flush(){
    if(removed.length===added.length){
      removed.forEach((a,i)=>{
        const b=added[i];
        if(a.source.length+b.source.length>2000)return;
        const parts=diffArrays(tokens(a.source),tokens(b.source),{maxEditLength:48});
        if(!parts||!parts.some(p=>!p.added&&!p.removed&&p.value.join('').trim().length>3))return;
        a.parts=parts.filter(p=>!p.added);
        b.parts=parts.filter(p=>!p.removed);
      });
    }
    removed=[];
    added=[];
  }
  for(const row of rows){
    if(row.kind==='same'||row.kind==='gap')flush();
    else if(row.source.trim()&&!row.source.trimStart().startsWith('#')){
      (row.kind==='add'?added:removed).push(row);
    }
  }
  flush();
}

// Policy source is inert text. Only the recorded action list supplies seek targets.
export function policyChanges(a,b,full){
  const lines=s=>s.replace(/\r\n/g,'\n').replace(/\n$/,'').split('\n');
  const parts=diffArrays(lines(a),lines(b),{maxEditLength:1600,timeout:120});
  if(!parts)return null;
  const rows=[];
  let left=0,right=0,added=0,removed=0;
  for(const [i,part] of parts.entries()){
    const kind=part.added?'add':part.removed?'remove':'same';
    if(part.added)added+=part.count;
    if(part.removed)removed+=part.count;
    // Preserve the original line numbers across the collapsed sections.
    const before=i>0?2:0,after=i<parts.length-1?2:0;
    for(let j=0;j<part.count;j++){
      const a=part.added?null:++left;
      const b=part.removed?null:++right;
      if(!full&&kind==='same'&&j>=before&&j<part.count-after){
        if(j===before)rows.push({kind:'gap'});
        continue;
      }
      rows.push({a,b,kind,source:part.value[j]});
    }
  }
  highlightEdits(rows);
  return {rows,added,removed};
}

export function createComparison({t,seconds,seek}){
  const $=id=>document.getElementById(id);
  const dialog=$('changes');
  const picks=[$('policyA'),$('policyB')];
  const code=$('patch');
  let tracks;
  function render(){
    const files=picks.map((s,i)=>tracks[i].policies[s.selectedIndex].source);
    const changes=policyChanges(files[0],files[1],$('showAll').checked);
    code.replaceChildren();
    code.scrollTop=0;
    $('counts').textContent='';
    if(!changes||(!changes.added&&!changes.removed&&!$('showAll').checked)){
      code.textContent=t(changes?'sameSource':'tooDifferent');
      return;
    }
    $('counts').textContent='+'+changes.added+'  −'+changes.removed;
    for(const item of changes.rows){
      const row=document.createElement('div');
      code.append(row);
      row.className=item.kind;
      if(item.kind==='gap'){
        row.textContent='⋯';
        continue;
      }
      const side=item.kind==='remove'?0:1;
      const number=side===0?item.a:item.b;
      const marker=document.createElement('span');
      const line=document.createElement('code');
      marker.textContent=item.kind==='same'?'':side===0?'− A'+number:'+ B'+number;
      if(item.parts){
        for(const part of item.parts){
          const content=part.value.join('');
          if(part.added||part.removed){
            const mark=document.createElement('mark');
            mark.textContent=content;
            line.append(mark);
          }else line.append(content);
        }
      }else line.textContent=item.source;
      row.append(marker,line);
      if(item.kind==='same')continue;
      const actions=tracks[side].actions.filter(a=>a.policy===picks[side].selectedIndex&&a.line===number);
      if(!actions.length)continue;
      const targets=document.createElement('div');
      row.append(targets);
      for(const action of actions){
        const button=document.createElement('button');
        const stamp=seconds(action.end)+' s';
        button.append($('after').querySelector('svg').cloneNode(true),stamp);
        button.title=t('seekEnd')+' · '+(side?'B':'A')+' L'+number+' · '+stamp;
        button.setAttribute('aria-label',button.title);
        button.onclick=()=>{
          dialog.close();
          seek(action.end);
        };
        targets.append(button);
      }
    }
  }
  $('changeClose').onclick=()=>dialog.close();
  $('showAll').onchange=render;
  for(const pick of picks)pick.onchange=render;
  return function open(pair,indices,names){
    tracks=pair;
    picks.forEach((s,i)=>{
      const letter=i?'B':'A';
      s.replaceChildren();
      const files=tracks[i].policies;
      files.forEach((_,j)=>{
        s.add(new Option(letter+' · '+names[i]+(files.length>1?' ('+(j+1)+')':''),j));
      });
      s.selectedIndex=indices[i];
      s.disabled=files.length===1;
      s.setAttribute('aria-label',letter+' · '+t('policy'));
    });
    $('showAll').checked=false;
    render();
    dialog.showModal();
    dialog.scrollTop=0;
  };
}
