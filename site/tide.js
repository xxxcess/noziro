// Tides
(() => {
  'use strict';
  const canvas = document.querySelector('canvas');
  const ctx = canvas?.getContext('2d', {alpha: false});
  if (!ctx) return;
  const background = document.createElement('canvas');
  const sky = background.getContext('2d');
  const quiet = matchMedia('(prefers-reduced-motion: reduce)');
  const {sin, cos, PI, exp, abs, min, max, sqrt} = Math;
  const tau = PI * 2;
  let w, h, scale, horizon, center, spread, points, glints, stars;
  let frame, last = 0, time = 0, seed, crest, energy;
  const ripples = [];
  let baseline, rise = 0, target = 0;
  // Compress the cached sky as the tide rises, keeping the water in perspective.
  function waterline(){
    horizon = baseline + (.40*h - baseline)*rise;
  }
  const rand = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
  const dot = (c,x,y,r) => {
    c.beginPath();
    c.arc(x,y,r,0,tau);
    c.fill();
  };
  function haze(c,x,y,rx,ry,color) {
    c.save();
    c.translate(x,y);
    c.scale(rx,ry);
    const light = c.createRadialGradient(0,0,0,0,0,1);
    light.addColorStop(0,color);
    light.addColorStop(1,'transparent');
    c.fillStyle = light;
    c.fillRect(-1,-1,2,2);
    c.restore();
  }
  function paintSky() {
    seed = 42051;
    const gradient = sky.createLinearGradient(0,0,0,h);
    for (const [stop,color] of [[0,'#04070d'],[.35,'#060d19'],[.56,'#091623'],
      [horizon/h-.035,'#123043'],[horizon/h,'#337585'],[horizon/h+.003,'#0b2a39'],
      [.805,'#03121f'],[1,'#020a12']]) gradient.addColorStop(stop,color);
    sky.fillStyle=gradient;
    sky.fillRect(0,0,w,h);
    haze(sky,.06*w,horizon*.78,w*.44,h*.49,'#0b506963');
    haze(sky,center,horizon,w*.36,h*.3,'#1963c557');
    haze(sky,center,horizon,w*.23,h*.052,'#429fec81');
    // A long band of stardust with wispy, offset substructures.
    sky.globalCompositeOperation='lighter';
    for(let i=0;i<95;i++) {
      const x=rand()*w, y=h*(.58-.94*x/w+.065*sin(10*x/w)+.23*(rand()-.5));
      haze(sky,x,y,w*(.05+.16*rand()),h*(.035+.09*rand()),i%3?'#1152810b':'#53467b0b');
    }
    stars=[];
    for(let i=0;i<w*h/365;i++) {
      const x=rand()*w, y=rand()*horizon;
      const size=.26+rand()**9*1.15;
      const amount=(.22+.66*rand())*min(1,(horizon-y)/(.28*h));
      sky.globalAlpha=amount;
      sky.fillStyle=i%7?'#bddeff':'#91d8ff';
      dot(sky,x,y,size);
      if(size>1.2 && amount>.47) {
        haze(sky,x,y,7,7,'#6caaff50');
        if(rand()<.35) {
          haze(sky,x,y,1,7,'#caecffab');
          haze(sky,x,y,6,1,'#caecffab');
        }
        stars.push([x,y,size,rand()*tau]);
      }
    }
    sky.globalAlpha=1;
    sky.globalCompositeOperation='source-over';
    for(let i=0;i<86;i++) {
      const px=rand()*w,py=horizon-h*rand()**2*.14;
      haze(sky,px,py,w*(.025+rand()*.17),.7+rand()*4,
        abs(px-center)<.17*w?'#75bfff27':'#87d8e510');
    }
    // Faint layered headlands framing an open channel.
    for(let k=0;k<3;k++){
      sky.fillStyle=['#0b203661','#06182791','#03121ed1'][k];
      sky.beginPath();
      sky.moveTo(0,horizon+1);
      for(let i=0;i<=w+3;i+=3){
        const v=i/w;
        const taper=max(0,1-v*(2.2+k))+max(0,1-(1-v)*(6+2*k));
        const ridge=.052+.018*sin(24*v+2*k)+.012*cos(58*v-4*k)+.006*sin(117*v+3*k)+rand()*.004;
        sky.lineTo(i,horizon-h*taper*ridge*(1-.24*k));
      }
      sky.lineTo(w,horizon+1);sky.closePath();sky.fill();
    }
    // The centered Fleetworks mark is the only moon.
    haze(sky,center,horizon-.17*h,max(w*.31,250),h*.46,'#14397880');
    haze(sky,center,horizon,.16*w,2,'#9adeffde');
    haze(sky,center,horizon+.07*h,spread*2.6,h*.26,'#3f92ff54');
    haze(sky,.19*w,.78*h,.35*w,h*.16,'#05577070');
    glints=Array.from({length:480},()=>[rand()**1.55,(rand()+rand()-1),tau*rand(),rand()]);
    points=Array.from({length:Math.round(w*1.2)},()=>[rand(),rand(),rand()*tau,rand()]);
  }
  function paint(t) {
    ctx.globalAlpha=1;
    ctx.globalCompositeOperation='source-over';
    const split = Math.round(baseline*scale);
    ctx.drawImage(background,0,0,background.width,split,0,0,w,horizon);
    ctx.drawImage(background,0,split,background.width,background.height-split,0,horizon-.5,w,h-horizon+.5);
    ctx.globalCompositeOperation='lighter';
    ctx.fillStyle='#b9dfff';
    if(!quiet.matches) for(const [x,y,s,p] of stars) {
      ctx.globalAlpha=.16+.15*sin(p+1.2*t);
      dot(ctx,x,y*horizon/baseline,s);
    }
    const depth=h-horizon;
    // Broken specular highlights running down the face of the water.
    ctx.fillStyle='#a4dfff';
    for(const [d,u,p,a] of glints){
      const x=center+u*spread*(1.15+5*d)+sin(p+t*.95)*spread*.1;
      const y=horizon+depth*d+sin(p-t)*(.35+1.6*d);
      ctx.globalAlpha=(.3+.24*sin(t*1.7+p))*(1-abs(u))*(1-d);
      ctx.fillRect(x,y,(1+12*a)*(.4+d),.45+d*1.2);
    }
    const n=crest.length;
    const step=w/(n-1);
    const rows=w>700?68:52;
    const span=max(w,600)/min(w,1240);
    const amp=min(1,w/810);
    // Far rows are compressed in perspective. Each row occludes the previous ones.
    for(let j=0;j<rows;j++) {
      const q=j/(rows-1), z=q*q;
      const y0=horizon+depth*z;
      const phase=q*15-t*.53;
      const height=depth*(.003+z*.23)*(.69+.31*amp);
      const p=sin(q*11+t*.41);
      ctx.beginPath();
      for(let i=0;i<n;i++) {
        const u=i/(n-1), x=u*w;
        const a=(u-.5)*span*min(1,w/600);
        const edge=.34+.66*min(1,abs(u-.5)*3.1);
        const swell=.78*sin(9*a+phase*.66)+.56*cos(16*a-phase*.49+t*.15)+
          .26*sin(25*a+q*22+t*.4+p)+.105*sin(61*a-q*11-t*.7);
        let lift=swell*edge;
        for(const ring of ripples) {
          const age=t-ring.t,dx=x-ring.x,dy=(y0-ring.y)*2.8;
          const wave=sqrt(dx*dx+dy*dy)-age*102;
          if(abs(wave)<85)lift+=.42*cos(wave*.135)*exp(-wave*wave/1300-age*1.3);
        }
        crest[i]=y0-lift*height;
        energy[i]=max(0,min(1,.32+.66*lift+.24*cos(17*a+phase*.4+p)));
        ctx.lineTo(x,crest[i]);
      }
      ctx.globalCompositeOperation='source-over';
      ctx.lineTo(w,h+height*2);ctx.lineTo(0,h+height*2);
      ctx.fillStyle='#00121f';ctx.globalAlpha=.045+.11*z;ctx.fill();
      ctx.globalCompositeOperation='lighter';
      ctx.beginPath();
      for(let i=0;i<n;i++)ctx.lineTo(i*step,crest[i]);
      ctx.strokeStyle='#0ccde0';ctx.lineWidth=.45+.43*q;
      ctx.globalAlpha=.028+.075*q;ctx.stroke();
      // Light catches on wave tops, scattered as plankton-sized sparks.
      const stride=j%2?2:3;
      ctx.fillStyle='#54edff';
      for(let i=j%stride;i<n;i+=stride) {
        const v=energy[i],x=i*step;
        const scatter=points[(i*13+j*37)%points.length];
        const strength=(.02+v*v*(.33+.52*scatter[0]))*(.25+.75*q);
        ctx.globalAlpha=strength;
        const size=.52+q*(.65+1.3*v*scatter[1]);
        ctx.fillRect(x,crest[i],size*1.16,size*.72);
        if(v>.65 && scatter[3]>.8){
          ctx.globalAlpha=strength*.18;
          ctx.fillRect(x-1,crest[i]-1.2,size*2.6,size*2);
          ctx.globalAlpha=strength*.64;
          dot(ctx,x+1,crest[i]-scatter[1]*q*9,.42+q*.64*scatter[0]);
        }
      }
    }
    for(const [u,v,p,s] of points) {
      const spark=s>.78;
      ctx.fillStyle=spark?'#83bcff':'#7bf4ff';
      const drift=.5+.5*sin(p+t*.7);
      const x=u*w+5*sin(p+t*.33),y=horizon+depth*(v*.97-(spark?.32:.06)*drift);
      ctx.globalAlpha=(.1+.56*drift)*s*s*min(1,3*abs(.5-u));
      dot(ctx,x,y,.3+1.08*s**4);
    }
    ctx.globalAlpha=1;
    ctx.globalCompositeOperation='source-over';
  }
  function resize(){
    w=canvas.clientWidth;h=canvas.clientHeight;
    if(!w||!h)return;
    scale=min(2,devicePixelRatio||1,2400/w);
    canvas.width=background.width=Math.round(w*scale);
    canvas.height=background.height=Math.round(h*scale);
    for(const c of [ctx,sky]) c.setTransform(scale,0,0,scale,0,0);
    baseline=horizon=h*(w<=740?.73:.665);
    center=w/2;
    spread=min(h*.075,w*.10,80);
    crest=new Float32Array(min(540,Math.ceil(w/2.7))+1);
    energy=new Float32Array(crest.length);
    paintSky();
    waterline();
    paint(time);
  }
  function animate(now){
    if(quiet.matches||document.hidden)return;
    frame=requestAnimationFrame(animate);
    if(now-last<32)return;
    if(last)time+=min(.065,(now-last)/1000);
    rise+=(target-rise)*(1-exp(-min(80,now-last)/176));
    waterline();
    last=now;
    while(ripples.length&&time-ripples[0].t>2.5)ripples.shift();
    if(w&&h)paint(time);
  }
  function resume(){
    cancelAnimationFrame(frame);
    last=0;
    if(document.hidden)return;
    if(quiet.matches){
      ripples.length=0;rise=target;
      if(w&&h){waterline();paint(time);}
    }
    else frame=requestAnimationFrame(animate);
  }
  function disturb(event){
    if(quiet.matches||document.hidden||!w)return;
    const rect=canvas.getBoundingClientRect();
    const y=event.clientY-rect.top, x=event.clientX-rect.left;
    if(y<horizon-10||y>h||x<0||x>w)return;
    const previous=ripples[ripples.length-1];
    if(event.type==='pointermove'&&previous&&time-previous.t<.39)return;
    ripples.push({x,y,t:time});
    if(ripples.length>3)ripples.shift();
  }
  document.addEventListener('tidechange',event=>{
    target=event.detail.open?1:0;
    if(quiet.matches){resume();return;}
    ripples.length=0;
    ripples.push({x:center+event.detail.offset,y:horizon+24,t:time});
  });
  window.addEventListener('pointermove',disturb,{passive:true});
  window.addEventListener('pointerdown',disturb,{passive:true});
  document.addEventListener('visibilitychange',resume);
  quiet.addEventListener('change',resume);
  new ResizeObserver(resize).observe(canvas);
  resume();
})();
