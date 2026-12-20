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
const systems = {
  'aarch64-apple-darwin':['macos','aarch64'],
  'x86_64-apple-darwin':['macos','x86_64'],
  'x86_64-unknown-linux-gnu':['linux','x86_64']
};
const mirror = 'https://github.com/xxxcess/noziro/releases/download/';
const releases = 'https://github.com/xxxcess/argos-osint/releases/tag/';
const version = /^\d+\.\d+\.\d+$/;
const size = bytes => (bytes / 1048576).toFixed(1)+' MiB';
const verifiedFields = entry => entry && Number.isSafeInteger(entry.bytes) && entry.bytes>0 &&
  /^[0-9a-f]{64}$/.test(entry.sha256);

function element(tag,label,href) {
  const node=document.createElement(tag);
  node.textContent=label;
  if (href) node.href=href;
  return node;
}
function available(entry,product,os,arch) {
  const formats = product==='venture' ? (os==='macos'?['dmg']:['deb','run']) : ['zip'];
  const target=arch+(os==='macos'?'-apple-darwin':'-unknown-linux-gnu');
  return verifiedFields(entry) && entry.product===product && entry.os===os && entry.arch===arch &&
    entry.channel==='stable' && entry.rollout==='active' && version.test(entry.version) &&
    formats.includes(entry.format) && entry.signature===product+'-'+entry.version+'-'+target+'.'+entry.format &&
    entry.mirror_url===mirror+product+'-v'+entry.version+'/'+entry.signature &&
    entry.notes===releases+'v'+entry.version && typeof entry.minimum_os==='string' && entry.minimum_os.trim() &&
    Number.isSafeInteger(entry.staging_bytes) && entry.staging_bytes>0;
}
function showProduct(title,entries) {
  const section=element('article','');
  const product=title.toLowerCase();
  section.append(element('h3',title));
  if (!entries.length) section.append(element('span','No stable package for this platform.'));
  for (const entry of entries) {
    const row=element('div','');
    row.className='package';
    const formats={deb:'Debian package',run:'Per-user installer',dmg:'Disk image'};
    if (product==='venture') {
      const button=element('a','Download Venture · '+formats[entry.format]+' ↓',entry.mirror_url);
      button.className='cta';
      row.append(button);
    } else {
      row.append(element('span','Available in Venture → Applications'));
    }
    row.append(element('span','v'+entry.version+' · '+size(entry.bytes)+' · Requires '+
      (entry.os==='macos'?'macOS ':'')+entry.minimum_os+
      ' · Staging space '+size(entry.staging_bytes)),
      element('a','Release notes ↗',entry.notes),element('code','SHA-256  '+entry.sha256));
    section.append(row);
  }
  $('products').append(section);
}
function showDesktop(data,selected) {
  if (data?.format!==1 || !/^v\d+\.\d+\.\d+$/.test(data.tag) || !Array.isArray(data.packages)) return;
  for (const entry of data.packages) {
    if (!verifiedFields(entry) || entry.target!==selected || !/^Fleetworks-[A-Za-z0-9._-]+$/.test(entry.name)) continue;
    const row=element('div','');
    row.className='package';
    row.append(element('a','Fleetworks Desktop '+data.tag+' · '+platforms[selected]+' · '+size(entry.bytes)+' ↓',
      mirror+data.tag+'/'+entry.name),element('a','Release notes ↗',releases+data.tag),
      element('code','SHA-256  '+entry.sha256));
    $('packages').append(row);
    $('combined').textContent='Combined desktop archive. Includes the workstation and apps together and may be unsigned.';
  }
}
function renderDownloads(feed,desktop) {
  const selected=$('platform').value;
  for (const id of ['products','combined','packages']) $(id).textContent='';
  if (!Object.hasOwn(systems,selected)) {
    $('availability').textContent='Choose your operating system and processor to see stable packages.';
    return;
  }
  const fresh=feed?.format===3 && feed.channel==='stable' && Array.isArray(feed.packages) &&
    (!feed.packages.length || Date.parse(feed.expires)>Date.now());
  $('availability').textContent=fresh ? 'Stable packages for '+platforms[selected]+'.' :
    'Standalone availability could not be verified. Check project releases or try again later.';
  if (fresh) {
    for (const [,title] of products) {
      const entries=feed.packages.filter(entry=>available(entry,title.toLowerCase(),...systems[selected]));
      showProduct(title,entries);
    }
  }
  showDesktop(desktop,selected);
}
async function listing(name) {
  try {
    const response=await fetch('catalog/'+name+'.json',{cache:'no-cache'});
    if (response.ok) return await response.json();
  } catch { /* The other catalog can still be displayed. */ }
  return null;
}
async function downloads() {
  const selector=$('platform');
  if (/Linux x86_64/i.test(navigator.userAgent) && !selector.value) selector.value='x86_64-unknown-linux-gnu';
  $('availability').textContent='Checking stable packages…';
  const [feed,desktop]=await Promise.all([listing('products'),listing('index')]);
  selector.onchange=()=>renderDownloads(feed,desktop);
  selector.onchange();
  // A tab can remain open beyond the timestamp's expiration.
  if (Date.parse(feed?.expires)>Date.now()) {
    const timer=setInterval(()=>{
      if (Date.parse(feed.expires)<=Date.now()) {
        clearInterval(timer);
        selector.onchange();
      }
    },60000);
  }
}
if (location.protocol!=='file:') downloads();
