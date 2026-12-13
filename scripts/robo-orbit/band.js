// Plot only the red points observed in the top three millimetres.
export function showBand($,t,cloud){
  const chart=$('points');
  const controls=[...document.querySelectorAll('[data-filter]')];
  const points=cloud.map(([x,y])=>[x*1000,y*1000]);
  const mean=i=>points.reduce((sum,p)=>sum+p[i],0)/points.length;
  const cx=mean(0),cy=mean(1);
  const keep=([x,y])=>Math.abs(x-cx)<=40&&Math.abs(y-cy)<=40;
  const sx=x=>190+x*2.55,sy=y=>145-y*2.55;
  function draw(tag,attrs,label){
    const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
    if(label!=null)node.textContent=label;
    chart.append(node);
  }
  function render(filtered){
    for(const button of controls)button.setAttribute('aria-pressed',Number(button.dataset.filter)===filtered);
    const visible=filtered?points.filter(keep):points;
    const xs=visible.map(p=>p[0]),ys=visible.map(p=>p[1]);
    const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
    const ok=visible.length*10>=9*points.length&&visible.length>=8&&x1-x0>20&&x1-x0<80&&y1-y0>20&&y1-y0<80;
    const state=ok?'passed':'failed',color=ok?'#08745c':'#ae4028';
    chart.replaceChildren();
    for(let n=-40;n<=40;n+=20){
      draw('line',{x1:44,y1:sy(n),x2:340,y2:sy(n),stroke:'#d3dddf'});
      draw('line',{x1:sx(n),y1:20,x2:sx(n),y2:289,stroke:'#d3dddf'});
      draw('text',{x:35,y:sy(n)+4,'text-anchor':'end',fill:'#52676a'},n);
      draw('text',{x:sx(n),y:307,'text-anchor':'middle',fill:'#52676a'},n);
    }
    draw('text',{x:24,y:21,fill:'#52676a'},'Y');
    draw('text',{x:335,y:307,fill:'#52676a'},'X');
    draw('rect',{x:sx(x0),y:sy(y1),width:(x1-x0)*2.55,height:(y1-y0)*2.55,fill:'none',stroke:color,'stroke-dasharray':'5 3','stroke-width':1.5});
    draw('path',{d:'M311 '+sy(y1)+'h12m-6 0V'+sy(y0)+'m-6 0h12',stroke:color,fill:'none','stroke-width':1.5});
    draw('text',{x:326,y:sy((y0+y1)/2)+4,fill:color},(y1-y0).toFixed(2));
    for(const p of points){
      const x=sx(p[0]),y=sy(p[1]);
      if(!keep(p)&&filtered)draw('path',{d:'M'+(x-5)+' '+(y-5)+'l10 10m0 -10l-10 10',stroke:'#a45143','stroke-width':1.7});
      else draw('circle',{cx:x,cy:y,r:keep(p)?3.7:5,fill:keep(p)?'#285792':'#c13924'});
    }
    const box=$('readings');
    box.replaceChildren();
    for(const [name,value] of [['points',visible.length+' / '+points.length],['spread',(y1-y0).toFixed(3)+' mm'],['widthCheck',t(state)]]){
      const title=document.createElement('dt'),metric=document.createElement('dd');
      title.textContent=t(name);
      metric.textContent=value;
      if(name==='widthCheck')metric.dataset.state=state;
      box.append(title,metric);
    }
  }
  for(const b of controls)b.onclick=()=>render(Number(b.dataset.filter));
  render(0);
}
