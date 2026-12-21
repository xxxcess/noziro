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
function showProduct(entries) {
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
    row.append(element('a','Desktop '+data.tag+' · '+platforms[selected]+' · '+size(entry.bytes)+'',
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
  $('fallback').hidden=false;
  if (!Object.hasOwn(systems,selected)) {
    $('availability').textContent='For macOS and Linux';
    return;
  }
  const fresh=feed?.format===3 && feed.channel==='stable' && Array.isArray(feed.packages) &&
    (!feed.packages.length || Date.parse(feed.expires)>Date.now());
  if (fresh) {
    showProduct(feed.packages.filter(entry=>available(entry,'venture',...systems[selected])));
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
