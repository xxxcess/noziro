(async () => {
  // Curated desktop changes, newest first. These do not establish installer availability.
  const curated = [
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
  const previewFor=await suitePreviews;
  const selector=document.querySelector('#platform');
  let suite,notes;
  const scene=document.querySelector('#download');
  const orbit=scene.querySelector('.orbit');
  const changes=document.querySelector('#changes');
  const historyButton=document.querySelector('#history');
  const builds=changes.querySelector('.builds');
  const article=changes.querySelector('article');
  const still=matchMedia('(prefers-reduced-motion: reduce)');
  const buttons=curated.map((_,index)=>{
    const button=document.createElement('button');
    button.type='button';
    const label=document.createElement('span');
    button.append(document.createElement('i'),label);
    button.onclick=()=>select(index);
    builds.append(button);
    return button;
  });
  let current=0;
  function updateNotes(){
    suite=previewFor(selector.value);
    notes=curated.slice();
    if(suite){
      const date=suite.date.toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',year:'numeric'});
      notes.pop();
      notes.unshift([suite.number,date,'Venture suite preview',
        'Install BBK and Vigil from Applications in Venture. Both apps are packaged locally and open in separate windows.',
        null]);
    }
    buttons.forEach((button,index)=>button.querySelector('span').textContent='Nightly '+notes[index][0]);
    current=0;
    if(!changes.hidden)select(current);
  }
  selector.addEventListener('change',updateNotes);
  updateNotes();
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
    link.href='https://github.com/xxxcess/argos-osint/releases/tag/'+(version?'fleetworks-nightly-v'+version:suite.tag);
    link.textContent='View release';
    article.replaceChildren(when,heading,text,link);
    if(!still.matches)article.animate([{opacity:.1},{opacity:1}],{duration:400});
  }
  function toggle(open){
    if(open===!changes.hidden)return;
    changes.hidden=!open;
    scene.querySelector('.hero').inert=open;
    scene.classList.toggle('reading',open);
    orbit.setAttribute('aria-expanded',String(open));
    historyButton.textContent=open?'Downloads':'Changelog';
    if(open)select(current);
    (open?buttons[current]:orbit).focus({preventScroll:true});
    window.scrollTo({top:0,behavior:'instant'});
  }
  orbit.hidden=historyButton.hidden=false;
  orbit.onclick=historyButton.onclick=()=>toggle(changes.hidden);
  changes.querySelector('.back').onclick=()=>toggle(false);
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&!changes.hidden)toggle(false);
  });
  if(location.hash==='#changes')toggle(true);
})();
