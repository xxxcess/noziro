'use strict';
const $ = id => document.getElementById(id);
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
function showProduct(product,entries) {
  if (product!=='venture') {
    $(product).querySelector('.status').textContent=entries.length?'Available in Venture':'';
    return;
  }
  if (!entries.length) return;
  const details=element('details','');
  details.append(element('summary','Download details'));
  const formats={deb:'Debian package',run:'Per-user installer',dmg:'Disk image'};
  const primary=entries.find(e=>e.format==='run') || entries[0];
  for (const entry of entries) {
    const row=element('div','');
    row.className='package';
    const button=element('a',entry===primary?'Download Venture':'Download .deb',entry.mirror_url);
    button.className='cta';
    if (entry===primary) $('products').append(button);
    else row.append(button);
    row.append(element('span',formats[entry.format]+' · v'+entry.version+' · '+size(entry.bytes)),
      element('span','Requires '+(entry.os==='macos'?'macOS ':'')+entry.minimum_os+
      ' · Staging space '+size(entry.staging_bytes)),
      element('a','Release notes',entry.notes),element('code','SHA-256  '+entry.sha256));
    details.append(row);
  }
  $('products').append(details);
}
function showDesktop(data,selected) {
  if (data?.format!==1 || !/^v\d+\.\d+\.\d+$/.test(data.tag) || !Array.isArray(data.packages)) return;
  for (const entry of data.packages) {
    if (!verifiedFields(entry) || entry.target!==selected || !/^Fleetworks-[A-Za-z0-9._-]+$/.test(entry.name)) continue;
    const row=element('div','');
    row.className='package';
    row.append(element('a','Fleetworks Desktop '+data.tag+' · '+platforms[selected]+' · '+size(entry.bytes)+'',
      mirror+data.tag+'/'+entry.name),element('a','Release notes',releases+data.tag),
      element('code','SHA-256  '+entry.sha256));
    let details=$('combined').querySelector('details');
    if (!details) {
      details=element('details','');
      details.append(element('summary','Combined desktop archive'),element('span','May be unsigned.'));
      $('combined').append(details);
    }
    details.append(row);
  }
}
function renderDownloads(feed,desktop) {
  const selected=$('platform').value;
  for (const id of ['products','combined']) $(id).replaceChildren();
  for (const status of document.querySelectorAll('.status')) status.textContent='';
  $('fallback').hidden=false;
  if (!Object.hasOwn(systems,selected)) {
    $('availability').textContent='For macOS and Linux';
    return;
  }
  const fresh=feed?.format===3 && feed.channel==='stable' && Array.isArray(feed.packages) &&
    (!feed.packages.length || Date.parse(feed.expires)>Date.now());
  if (fresh) {
    for (const product of ['venture','vigil','bbk']) {
      showProduct(product,feed.packages.filter(entry=>available(entry,product,...systems[selected])));
    }
  }
  const ready=!!$('products').querySelector('a');
  $('fallback').hidden=ready;
  $('availability').textContent=ready?'':fresh?'No stable installer yet.':'Installer could not be verified.';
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

// Static stars and the cyan limb of the Fleetworks orbit. No animation loop.
function sky() {
  const canvas=document.querySelector('canvas');
  const ctx=canvas.getContext('2d');
  if (!ctx) return;
  const w=canvas.clientWidth,h=canvas.clientHeight;
  const scale=Math.min(devicePixelRatio,2);
  canvas.width=w*scale;
  canvas.height=h*scale;
  ctx.scale(scale,scale);
  const radius=Math.max(w*1.4,h*1.2);
  const center=h*.855+radius;
  const glow=ctx.createRadialGradient(w/2,center,0,w/2,center,radius+h);
  for (const [offset,color] of [[-radius,'#060709'],[-80,'#060709'],[-12,'#091720'],[-2,'#164657'],[0,'#b2faff'],[2,'#46cbd9'],[12,'#22768c'],[55,'#113849'],[160,'#0b1c29'],[h*.72,'#070b11'],[h,'#060709']]) {
    glow.addColorStop((radius+offset)/(radius+h),color);
  }
  ctx.fillStyle=glow;
  ctx.fillRect(0,0,w,h);
  let seed=71;
  const rand=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
  for (let i=0;i<w*h/660;i++) {
    const x=rand()*w,y=rand()*h;
    if (Math.hypot(x-w/2,y-center)<radius) continue;
    ctx.fillStyle=rand()<.14?'#edc482':'#e1f5ff';
    ctx.globalAlpha=.15+.7*rand();
    ctx.beginPath();
    ctx.arc(x,y,.28+Math.pow(rand(),6)*1.05,0,2*Math.PI);
    ctx.fill();
  }
}
new ResizeObserver(sky).observe($('download'));
