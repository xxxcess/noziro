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
// Explicit, pinned preview downloads. Never insert these into a stable feed.
const nightly2054 = {
  "aarch64-apple-darwin": {
    "url": "https://github.com/xxxcess/argos-osint/releases/download/fleetworks-nightly-v1.0.1-nightly.2054.gdb11330fd606c9a3410dd658e207d706ea8770e1/Fleetworks-1.0.1-nightly.2054.gdb11330fd606c9a3410dd658e207d706ea8770e1-db11330fd606-49272125780.1-aarch64-apple-darwin.zip",
    "bytes": 632224680,
    "sha256": "51c40416042b0d82efaf0463bf932594d219ee43822530e3c6bffee2d26015c2"
  },
  "x86_64-apple-darwin": {
    "url": "https://github.com/xxxcess/argos-osint/releases/download/fleetworks-nightly-v1.0.1-nightly.2054.gdb11330fd606c9a3410dd658e207d706ea8770e1/Fleetworks-1.0.1-nightly.2054.gdb11330fd606c9a3410dd658e207d706ea8770e1-db11330fd606-49272125780.1-x86_64-apple-darwin.zip",
    "bytes": 724833512,
    "sha256": "22243fc46e79d9d530ce123dbcd7c86661aa537cbbb3c6a3c4f1ec6011316a58"
  },
  "x86_64-unknown-linux-gnu": {
    "url": "https://github.com/xxxcess/argos-osint/releases/download/fleetworks-nightly-v1.0.1-nightly.2054.gdb11330fd606c9a3410dd658e207d706ea8770e1/Fleetworks-1.0.1-nightly.2054.gdb11330fd606c9a3410dd658e207d706ea8770e1-db11330fd606-49272125780.1-x86_64-unknown-linux-gnu.tar.gz",
    "bytes": 733886462,
    "sha256": "329ac2b005903e23e001635a4e2bf6d73d6d4b2d3c7b47e9ffa799ddb70d2992"
  }
};
function verifiedSuite(data,target=null) {
  if (data?.format!==1 || data.channel!=='nightly' || !Array.isArray(data.packages) ||
      data.packages.length!==(target?1:3) || typeof data.version!=='string' ||
      typeof data.published_at!=='string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z$/.test(data.published_at)) return null;
  const date=new Date(data.published_at);
  if (!Number.isFinite(+date) || date.toISOString().slice(0,19)!==data.published_at.slice(0,19)) return null;
  const match=/^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)-nightly\.([1-9]\d*)\.g([0-9a-f]{40})$/.exec(data.version);
  if (!match || match[2]!==data.revision || !Number.isSafeInteger(Number(match[1]))) return null;
  const tag=(target?'venture-platform-'+target+'-v':'venture-suite-v')+data.version;
  const archives={};
  for (const entry of data.packages) {
    if (typeof entry?.sha256!=='string' || !verifiedFields(entry) || entry.bytes>2**31 ||
        typeof entry.target!=='string' || !Object.hasOwn(systems,entry.target) || archives[entry.target] ||
        (target && target!==entry.target)) return null;
    const name='Venture-'+data.version+'-'+entry.target+(entry.target.endsWith('darwin')?'.dmg':'.run');
    if (entry.name!==name) return null;
    archives[entry.target]={...entry,url:'https://github.com/xxxcess/argos-osint/releases/download/'+tag+'/'+name};
  }
  return {number:Number(match[1]),tag,archives,date};
}
// Each verified platform can advance independently. A failed or incomplete
// platform entry cannot displace the combined build on any architecture.
const suitePreviews=Promise.all([listing('venture-nightly'),listing('venture-platforms')]).then(([all,catalog])=>{
  const combined=verifiedSuite(all);
  const entries=catalog?.format===1 && catalog.platforms && typeof catalog.platforms==='object' &&
    !Array.isArray(catalog.platforms) ? catalog.platforms : {};
  const choices=new Map();
  let newest=combined;
  for (const target of Object.keys(systems)) {
    const single=verifiedSuite(entries[target],target);
    const best=single && (!combined || single.number>combined.number) ? single : combined;
    choices.set(target,best);
    if (best && (!newest || best.number>newest.number)) newest=best;
  }
  return selected=>selected?choices.get(selected):newest;
});
function showNightly(selected,suite) {
  const archive=(suite?.archives || nightly2054)[selected];
  const link=$('fallback');
  link.href=archive.url;
  link.hidden=false;
  const mac=selected.endsWith('darwin');
  link.textContent=suite?'Download Venture nightly':'Download nightly';
  const label=suite?'Suite preview '+suite.number+' · '+(mac?'Unsigned DMG':'Linux installer'):
    'Preview 2054 · '+(mac?'Unsigned ZIP':'TAR.GZ');
  $('availability').textContent=label+' · '+size(archive.bytes);
  const details=element('details','');
  const row=element('div','');
  row.className='package';
  if (suite) row.append(element('span','Venture includes local installers for BBK and Vigil. Open Applications to choose either app.'),
                        element('a','Suite release notes',releases+suite.tag));
  row.append(element('a','All releases','https://github.com/xxxcess/argos-osint/releases'),
             element('code','SHA-256  '+archive.sha256));
  if (suite) {
    row.append(element('span','BBK works offline. Vigil needs a registered Embedded workstation for observation. Keep your current workstation for Embedded and Assistant.'),
               element('span',mac?'Open the DMG and drag Venture to Applications.':'Open the .run installer with Python 3 and Tk.'));
  }
  if (mac) {
    row.append(element('span','Apple has not notarized this preview. If blocked, choose Done.'),
               element('span','In Terminal, type shasum -a 256 and a space, drag in the original '+(suite?'DMG':'ZIP')+', then press Return. Compare the result above.'),
               element('span','Only if it matches and you trust the source, go to System Settings → Privacy & Security → Open Anyway for '+(suite?'Venture.':'Fleetworks.')),
               element('a','Apple’s guide to opening apps','https://support.apple.com/en-us/102445'));
  }
  details.append(element('summary',mac?'Download details · Opening on Mac':'Download details'),row);
  $('combined').append(details);
}
function renderDownloads(feed,desktop,suite) {
  const selected=$('platform').value;
  for (const id of ['products','combined']) $(id).replaceChildren();
  $('fallback').hidden=true;
  $('fallback').removeAttribute('href');
  $('fallback').textContent='';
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
  $('availability').textContent=ready?'':fresh?'No stable installer yet.':'Installer could not be verified.';
  if (fresh && !feed.packages.length && desktop?.format===1 &&
      Array.isArray(desktop.packages) && !desktop.packages.length) {
    showNightly(selected,suite);
  } else {
    showDesktop(desktop,selected);
  }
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
  const [feed,desktop,previewFor]=await Promise.all([listing('products'),listing('index'),suitePreviews]);
  selector.onchange=()=>renderDownloads(feed,desktop,previewFor(selector.value));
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
