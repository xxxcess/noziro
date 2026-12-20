'use strict';
const $ = id => document.getElementById(id);
const products = [
  ['Workstation','Venture','Start with a spreadsheet. Inspect the fields, follow a change back to its source and turn the evidence into a report in Dataset Studio.',
    [['Dataset Studio','studio.png','Dataset Studio profile with example data'],['Launcher','venture.webp','Venture application library']]],
  ['Local security','Vigil','Review a warning, trace a connection to a local application and replay the checks behind it. You choose when observation begins.',
    [['Threat graph','vigil.webp','Vigil Studio connecting a request to its host and application']]],
  ['Bombs, Banners & Knights','BBK','Choose a squad and use terrain to control what your opponent can see. Revisit a saved match one turn at a time in BBK Studio.',
    [['Classic','bbk.webp','BBK Classic with the Bomber selected'],['Match history','replay.webp','Turn history and replay in BBK Studio']]]
];
const tabs = [...document.querySelectorAll('.switch button')];
function choose(i) {
  tabs.forEach((tab,k) => tab.setAttribute('aria-pressed',String(k===i)));
  const [kind,name,copy,views] = products[i];
  $('kind').textContent = '0'+(i+1)+' / '+kind;
  $('name').textContent = name;
  $('copy').textContent = copy;
  $('views').textContent = '';
  views.forEach(([title,file,alt],index) => {
    const btn = document.createElement('button');
    btn.textContent = title;
    btn.onclick = () => {
      for (const sibling of $('views').children) sibling.setAttribute('aria-pressed',String(btn===sibling));
      $('preview').src = 'assets/'+file;
      $('preview').alt = alt;
      $('caption').textContent = title + (file==='studio.png'?' · Rune test capture':' · Design preview');
    };
    if (views.length>1) $('views').append(btn);
    if (!index) btn.click();
  });
}
tabs.forEach((tab,i)=>tab.onclick=()=>choose(i));
choose(0);
const modal = document.querySelector('dialog');
for (const shot of document.querySelectorAll('.shot')) {
  shot.onclick = () => {
    const img = shot.querySelector('img');
    if (!modal.showModal) return window.open(img.src,'_blank','noopener');
    modal.querySelector('img').src = img.src;
    modal.querySelector('img').alt = img.alt;
    modal.showModal();
  };
}
modal.onclick = () => modal.close();
const platforms = {'aarch64-apple-darwin':'macOS · Apple silicon','x86_64-apple-darwin':'macOS · Intel','x86_64-unknown-linux-gnu':'Linux · x86_64'};
async function downloads(){
  const response = await fetch('catalog/index.json',{cache:'no-cache'});
  if(!response.ok) throw Error('Catalog unavailable');
  const data = await response.json();
  if(data.format!==1 || !/^v\d+\.\d+\.\d+$/.test(data.tag)) return;
  for (const entry of data.packages) {
    if(!Object.hasOwnProperty.call(platforms,entry.target) || !/^Fleetworks-[A-Za-z0-9._-]+$/.test(entry.name) || !/^[0-9a-f]{64}$/.test(entry.sha256)) continue;
    const row=document.createElement('div'), a=document.createElement('a'), hash=document.createElement('code');
    row.className='package';
    a.href='https://github.com/xxxcess/noziro/releases/download/'+data.tag+'/'+entry.name;
    a.textContent='Download '+platforms[entry.target]+' · '+(entry.bytes/1048576).toFixed(1)+' MiB ↓';
    hash.textContent='SHA-256  '+entry.sha256;
    row.append(a,hash);
    $('packages').append(row);
  }
  if ($('packages').children.length) $('availability').textContent='Fleetworks Desktop '+data.tag+' combines the workstation and apps. These archives may be unsigned. Standalone Venture, Vigil and BBK are still in development.';
}
if(location.protocol!=='file:') downloads().catch(()=>{$('availability').textContent='The catalog is unavailable. Check project releases for current builds.'});
