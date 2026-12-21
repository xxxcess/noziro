(() => {
  // Curated desktop changes, newest first. These do not establish installer availability.
  const notes = [
    ['2054','14 Dec 2026','Evidence labels wrap',
      'Long methods, revisions and limitations now wrap inside the evidence panel on smaller screens.',
      '1.0.1-nightly.2054.gdb11330fd606c9a3410dd658e207d706ea8770e1'],
    ['2007','14 Dec 2026','Clearer CSV errors',
      'Dataset Studio explains why a CSV preview failed when the header contains invalid UTF-8.',
      '0.7.1-nightly.2007.g5f5829667af36645ba980bc742bc5d8891c48b18'],
    ['2006','13 Dec 2026','Keyboard access to Apps',
      'Tab navigation reaches Apps again. Workstation panels line up and Studio labels are clearer.',
      '0.7.0-nightly.2006.g3b2d49fdb6a758b747840696e25972754e010052']
  ];
  const scene=document.querySelector('#download');
  const orbit=scene.querySelector('.orbit');
  const changes=document.querySelector('#changes');
  const historyButton=document.querySelector('#history');
  const builds=changes.querySelector('.builds');
  const article=changes.querySelector('article');
  const trail=changes.querySelector('path');
  const still=matchMedia('(prefers-reduced-motion: reduce)');
  const buttons=notes.map(([number],index)=>{
    const button=document.createElement('button');
    button.type='button';
    button.textContent='Nightly '+number;
    button.onclick=()=>select(index);
    builds.append(button);
    return button;
  });
  let current=0;
  function select(index){
    current=index;
    const [,date,title,body,version]=notes[index];
    buttons.forEach((button,i)=>button.setAttribute('aria-pressed',String(index===i)));
    const heading=document.createElement('h2');
    const text=document.createElement('p');
    const when=document.createElement('time');
    const link=document.createElement('a');
    heading.textContent=title;
    text.textContent=body;
    when.textContent=date;
    link.href='https://github.com/xxxcess/argos-osint/releases/tag/fleetworks-nightly-v'+version;
    link.textContent='View release';
    article.replaceChildren(when,heading,text,link);
    const end=100+index*200;
    trail.setAttribute('d','M300 0 C300 52 '+(end+(300-end)*.16)+' 35 '+end+' 100');
    document.dispatchEvent(new CustomEvent('tidechange',{detail:{
      open:true,offset:builds.clientWidth*(index-1)/3
    }}));
    if(still.matches)return;
    trail.animate([{strokeDasharray:'0 360'},{strokeDasharray:'360 360'}],{duration:600,easing:'ease-out'});
    article.animate([{opacity:0,transform:'translateY(12px)'},{opacity:1,transform:'none'}],{duration:460});
    orbit.animate([{filter:'brightness(1.8)'},{filter:'brightness(1)'}],{duration:850});
  }
  function toggle(open){
    if(open===!changes.hidden)return;
    const start=orbit.getBoundingClientRect().top;
    changes.hidden=!open;
    document.querySelector('#install').hidden=open;
    scene.classList.toggle('reading',open);
    orbit.setAttribute('aria-expanded',String(open));
    orbit.setAttribute('aria-label',open?'Back to downloads':'Open changelog');
    historyButton.textContent=open?'Downloads':'Changelog';
    if(open)select(current);
    else document.dispatchEvent(new CustomEvent('tidechange',{detail:{open:false,offset:0}}));
    if(!still.matches){
      const distance=start-orbit.getBoundingClientRect().top;
      orbit.animate([{transform:'translateY('+distance+'px)'},{transform:'none'}],
        {duration:760,easing:'cubic-bezier(.16,.77,.24,1)'});
    }
    if(open)buttons[current].focus({preventScroll:true});
    else orbit.focus({preventScroll:true});
  }
  orbit.hidden=historyButton.hidden=false;
  orbit.onclick=historyButton.onclick=()=>toggle(changes.hidden);
  changes.querySelector('.back').onclick=()=>toggle(false);
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&!changes.hidden)toggle(false);
  });
  if(location.hash==='#changes')toggle(true);
})();
